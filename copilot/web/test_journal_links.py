import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import server
from fact_check import FactChecks
from journal_links import collapse_links

FORM = "https://docs.google.com/forms/d/e/FAlg"


def item(category, text, index=0):
    return {"id": f"{category}-{index}", "category": category, "text": text, "meeting_id": "m",
            "source": "screen", "created_at": f"2026-10-22T10:00:{index:02d}+02:00"}


class CollapseLinksTests(unittest.TestCase):
    def test_same_url_as_service_and_link_is_one_card_with_the_label(self):
        for order in ((item("URL", FORM, 1), item("SERVICE", f"Google Docs — {FORM}", 2)),
                      (item("SERVICE", f"Google Docs — {FORM}/", 1), item("URL", "http://" + FORM[8:], 2))):
            with self.subTest(order=[i["category"] for i in order]):
                self.assertEqual([i["category"] for i in collapse_links(list(order))], ["SERVICE"])

    def test_ocr_variant_on_same_host_keeps_earliest(self):
        kept = collapse_links([item("SERVICE", f"Google Docs — {FORM}", 1),
                               item("SERVICE", "Google Docs — https://docs.google.com/torms/d/e/FAlg", 2),
                               item("URL", "docs.google.com/forms/d/e/FAIg", 3)])
        self.assertEqual([i["id"] for i in kept], ["SERVICE-1"])

    def test_call_links_never_show(self):
        calls = ["https://app.zoom.us/wc/123/join", "https://us02web.zoom.us/j/8812", "https://meet.google.com/abc-defg-hij",
                 "https://teams.microsoft.com/l/meetup-join/19%3a", "https://teams.live.com/meet/9341",
                 "https://telemost.yandex.ru/j/5512", "https://telemost.360.yandex.ru/j/5512",
                 "https://acme.webex.com/meet/bob", "https://meet.jit.si/standup", "https://whereby.com/acme",
                 "https://join.skype.com/abcDEF", "https://acme.webex.com/acme/j.php?MTID=m1",
                 "https://us05web.zoom.com/j/8812", "https://us06web.zoom.com/w/9812", "https://acme.ktalk.ru/room1"]
        stored = [item("URL", url, n) for n, url in enumerate(calls)]
        stored.append(item("SERVICE", "Google Meet — https://meet.google.com/abc-defg-hij", 30))
        self.assertEqual(collapse_links(stored), [])
        for url in calls:
            with self.subTest(url=url):
                self.assertEqual(server.extract_urls(f"join {url}?pwd=x"), [])

    def test_distinct_links_and_other_items_are_kept(self):
        stored = [item("URL", "https://example.com/v1", 1), item("URL", "https://example.com/v2", 2),
                  item("URL", "https://example.org/v1", 3), item("URL", "https://example.com/pricing", 4),
                  item("SERVICE", "Miro", 5), item("PRODUCT", "Google Sheets", 6), item("RISK", "Срок", 7),
                  item("SERVICE", f"Google Docs — {FORM}", 8),
                  item("SERVICE", "Google Docs — https://docs.google.com/forms/d/e/1FAIpQLSxyz", 9)]
        self.assertEqual(collapse_links(stored), stored)

    def test_fuzzy_match_needs_screen_ocr_and_ocr_confusion(self):
        copilot = [dict(item("URL", "https://docs.google.com/document/d/abcl/edit", 1), source="copilot"),
                   dict(item("URL", "https://docs.google.com/document/d/abcI/edit", 2), source="copilot")]
        self.assertEqual(len(collapse_links(copilot)), 2)
        screen = [item("URL", "https://docs.google.com/document/d/abcG/edit", 1),
                  item("URL", "https://docs.google.com/document/d/abcP/edit", 2)]
        self.assertEqual(len(collapse_links(screen)), 2)

    def test_multi_link_card_stays_while_any_link_is_new(self):
        first = item("SERVICE", "Miro — https://miro.com/app/board/ABC", 1)
        mixed = item("SERVICE", "Miro и документ: https://miro.com/app/board/ABC https://docs.google.com/document/d/x/edit", 2)
        repeat = item("SERVICE", "Снова: https://miro.com/app/board/ABC https://docs.google.com/document/d/x/edit", 3)
        self.assertEqual(collapse_links([first, mixed, repeat]), [first, mixed])

    def test_product_sites_of_call_vendors_are_not_call_links(self):
        for url in ("https://www.webex.com/pricing/index.html", "https://help.webex.com/en-us/article/x",
                    "https://www.zoom.com/en/products", "https://ktalk.ru/pricing"):
            with self.subTest(url=url):
                self.assertEqual(server.extract_urls(url), [url])
                self.assertEqual(len(collapse_links([item("URL", url)])), 1)


class JournalLinkCaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "journal.json"
        self.journal = server.MeetingJournal(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def test_screen_needs_domain_evidence_even_at_high_confidence(self):
        rows = [{"text": text, "confidence": .99} for text in
                ("index.company", "list.community", "word.com", "see label.com here", "label.com.other",
                 "dots . com", "www.quivox.com", "https://quivox.dev/?key=secret", "quivox.app/help",
                 "team@inbox.quivox.io", "early.com", "SpindleFox.com")]
        rows += [{"text": "address.dev", "y": .9, "confidence": .98},
                 {"text": "weak.dev/help", "confidence": .3}]
        speech = [{"source": "system", "text": "We use SpindleFox and earlybird."},
                  {"source": "microphone", "text": "word", "provisional": True}]
        urls = server.extract_observed_urls(rows, speech, window={"owner": "Browser"})
        self.assertCountEqual(urls, ["https://www.quivox.com", "https://quivox.dev", "https://quivox.app/help",
                                     "https://inbox.quivox.io", "https://address.dev", "https://SpindleFox.com"])
        visual = "\n".join(server.sanitised_visual_lines(rows, urls))
        self.assertNotIn("https://word.com", visual)
        self.assertNotIn("secret", visual)
        with patch.object(server, "JOURNAL", self.journal):
            server.capture_mentions("label.com index.company", "m", "Talk", "screen")
            frames = server.MeetingFrames(self.path.parent / "frames.json")
            frames.items = [{"id": "frame", "meeting_id": "m", "urls": urls,
                             "visual_text": visual + "\nhttps://unverified.com"}]
            frames.ingest_artifacts("m", "Talk")
        self.assertCountEqual([row["text"].split(" — ")[-1] for row in self.journal.snapshot("m")], urls)

    def test_screen_preserves_recognised_links_but_height_alone_is_not_an_address_bar(self):
        explicit = [FORM, "https://www.zoom.com/en/products", "https://workspace.google.com/products/meet",
                    "https://www.youtube.com/@KiteFlock"]
        rows = [{"text": url, "confidence": .74} for url in [
            *explicit, "docs.google.com", "https://meet.google.com/zzz-zzzz-zzz", "https://zoom.us/j/77"]]
        rows.append({"text": "label.com", "confidence": .99, "y": .88})
        self.assertEqual(server.extract_observed_urls(rows), [*explicit, "https://docs.google.com"])

    def test_punctuated_email_hosts_and_at_paths(self):
        path = "https://kite.example/people/team@flock.io"
        rows = [{"confidence": .97, "text": text} for text in
                ("<info@flock.io>", "(help@wing.dev)", "mail:note@leaf.app", path)]
        self.assertEqual(server.extract_observed_urls(rows),
                         ["https://flock.io", "https://wing.dev", "https://leaf.app", path])

    def test_capture_adds_one_card_per_link_and_no_call_links(self):
        with patch.object(server, "JOURNAL", self.journal):
            server.capture_mentions(f"Анкета {FORM} звонок https://meet.google.com/abc-defg-hij "
                                    "https://teams.microsoft.com/l/meetup-join/1 telemost.yandex.ru/j/42",
                                    "m", "Встреча", "screen")
            server.capture_mentions("docs.google.com/torms/d/e/FAlg", "m", "Встреча", "screen")
            server.capture_mentions("https://acme-crm.io/pricing", "m", "Встреча", "screen")
        self.assertEqual([(i["category"], i["text"]) for i in reversed(self.journal.snapshot("m"))], [
            ("SERVICE", f"Google Docs — {FORM}"),
            ("SERVICE", "Acme Crm — https://acme-crm.io/pricing"),
        ])
        self.assertEqual(len(json.loads(self.path.read_text())["items"]), 2)

    def test_labelled_card_replaces_bare_link_from_copilot(self):
        self.journal.add_answer(f"URL — {FORM}", "m", "Встреча")
        with patch.object(server, "JOURNAL", self.journal):
            server.capture_mentions(FORM, "m", "Встреча", "screen")
        self.assertEqual([i["category"] for i in self.journal.snapshot("m")], ["SERVICE"])

    def test_stored_duplicates_and_call_links_are_hidden_without_rewriting(self):
        stored = [item("URL", FORM, 1), item("SERVICE", f"Google Docs — {FORM}", 2),
                  item("URL", "https://docs.google.com/torms/d/e/FAlg", 3),
                  item("URL", "https://app.zoom.us/wc/88/join", 4), item("NOTE", "моя заметка", 5)]
        self.path.write_text(json.dumps({"version": 1, "items": stored}), encoding="utf-8")
        before = self.path.read_text(encoding="utf-8")
        journal = server.MeetingJournal(self.path)
        self.assertEqual([i["id"] for i in journal.snapshot("m")], ["NOTE-5", "SERVICE-2"])
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)


class SpokenSiteTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.journal = server.MeetingJournal(self.root / "journal.json")
        self.now = 0
        self.checks = FactChecks(self.root / "fact-checks.json", clock=lambda: self.now)
        self.ai = Mock()
        self.ai.resolve.return_value.state = "ready"
        self.ai.web_search.return_value = (True, [])
        self.ai.run.return_value.model = "fixture"
        self.url = "https://spindlefox.example"
        self.quote = "SpindleFox builds paper kites"
        self.ai.run.return_value.text = json.dumps({"confidence": "high", "url": self.url, "quote": self.quote})
        self.snap = {"meeting_id": "m", "meeting": "Quivox planning", "live": True, "status": "recording",
                     "segments": [{"source": "system", "speaker": "Vexa Elmkin", "text": "Private notes on SpindleFox."}]}
        self.transcript = Mock()
        self.transcript.snapshot.return_value = self.snap
        self.fetch = Mock(return_value=self.quote)
        self.archive = server.MeetingArchive(self.root / "recordings", self.root / "archive", self.root / "reports", self.root)
        self.enterContext(patch.multiple(server, JOURNAL=self.journal, FACT_CHECKS=self.checks, AI=self.ai,
            TRANSCRIPT=self.transcript, ARCHIVE=self.archive, REPORTS_ROOT=self.archive.reports_root,
            PLANS=Mock(calendar=None, snapshot=Mock(return_value=None)), fetch_text=self.fetch,
            MANIFEST_FILE=self.root / "repos.json", REPOSITORIES=server.RepositoryScope(self.root / "active.json")))

    def analyse(self, name="SpindleFox", category="SERVICE"):
        answer = f"{category} — {name}\nSITE_CAPTURE: " + json.dumps({"name": name})
        return server.apply_analysis(self.snap, answer, [])

    def test_spoken_name_lookup_is_private_and_reaches_the_saved_report(self):
        from test_state_poll import response
        with patch.object(server, "COPILOT") as copilot, patch.object(server.REBUILDS, "analysed"):
            copilot.ask.return_value = 'PRODUCT — SpindleFox\nSITE_CAPTURE: {"name":"SpindleFox"}'
            raw = response("POST", "/api/analyze", body={"force": True})
            self.assertEqual(json.loads(raw.split(b"\r\n\r\n")[1])["answer"], "PRODUCT — SpindleFox")
            self.assertIn("SITE_CAPTURE", copilot.ask.call_args.args[0])
            self.assertIn("SpindleFox", copilot.ask.call_args.args[1])
        self.ai.run.assert_not_called()
        self.assertTrue(self.checks.check_one())
        self.fetch.assert_called_once_with(self.url)
        (purpose, prompt), options = self.ai.run.call_args
        self.assertEqual((purpose, options["web"]), ("fact_check", True))
        self.assertIn("SpindleFox", prompt)
        for private in ("Quivox", "Vexa", "Private notes", "spindle faux"):
            self.assertNotIn(private, prompt)
        self.assertEqual(self.checks.snapshot("m"), [])
        row, = server.MeetingJournal(self.journal.path).snapshot("m")
        self.assertEqual((row["text"], row["url"], row["url_source"], row["url_model"]),
                         ("SpindleFox", self.url, "web", "fixture"))
        detail = self.archive.detail("m")
        self.assertEqual(detail["journal"], [row])
        self.assertIn(f'href="{self.url}"', self.archive._report_html(detail, []))
        self.analyse(category="PRODUCT")
        self.assertFalse(self.checks.check_one())
        self.assertEqual(len(self.journal.snapshot("m")), 1)

    def test_private_context_excludes_variants_and_internal_speech(self):
        self.snap.update(started_at="2026-10-22T10:00:00+02:00", remote_attendees=["Сёргин Флюмов"])
        server.PLANS.calendar = Mock()
        server.PLANS.calendar.cached_calls.return_value = [{"title": "Glimmer Bud planning",
            "attendees": [{"name": "Wisp Kivon", "email": "w@twig-star.example"}]}]
        server.PLANS.snapshot.return_value = {"memo_markdown": "Client: Violet Grove"}
        server.PLANS.source_context.return_value = "Sun Petal"
        self.enterContext(patch.object(server.FRAMES, "_poll_frames", return_value=[{"participant_labels": ["WoolThorn"]}]))
        server.save_preferences(self.root / "config.json", {"glossary": [
            {"name": "Rayne Dorn", "mishearings": ["Mist Pine"]}]})
        server._atomic_json(self.archive.archive_root / "m" / "participants.json",
                            {"participants": [{"name": "Elmspire Vale"}]})
        server._atomic_json(server.MANIFEST_FILE, {"repositories": [{"name": "shell",
            "remotes": [{"url": "git@forge.example:team/red-finch.git"}]}]})
        crm = '[CRM]\n[{"company":{"name":"Cinder Bud"}}]'
        self.enterContext(patch.object(server.TWENTY_CONTEXT, "_results", {"m": (0, crm)}))
        names = ["Сергину", "Sergin", "GlimmerBud", "Kivon", "TwigStar", "VioletGrove", "Rayne Dorn",
                 "MistPine", "Elmspire", "RedFinch", "CinderBud", "ProCinderBud", "Cindery", "SunPetal", "WoolThorn"]
        self.snap["segments"][0]["text"] = ", ".join(names)
        self.snap["segments"] += [{"source": "system", "text": line} for line in
            ("Our internal codename is CoralDrop.", "Наш клиент — Пухолист.", "LeafQuill is a client.",
             "Кодовое название Ледовей.", "Будолёт — внутренний сервис.")]
        for name in names + ["CoralDrop", "Пухолист", "LeafQuill", "Ледовей", "Будолёт"]:
            with self.subTest(name=name):
                answer = "SITE_CAPTURE: " + json.dumps({"name": name})
                self.assertEqual(server.spoken_products(self.snap, answer, []), [])

    def test_common_words_of_the_memo_do_not_block_a_product(self):
        self.snap["segments"][0]["text"] = "We open Noticeboard next, the plan for the client is a separate topic for another day."
        server.PLANS.snapshot.return_value = {"memo_markdown": "Notice the board, spin it, ask who opens what."}
        answer = 'SITE_CAPTURE: {"name": "Noticeboard"}'
        self.assertEqual(server.spoken_products(self.snap, answer, []), ["Noticeboard"])

    def test_structured_stems_and_whole_names_in_running_text(self):
        self.snap.update(started_at="2026-10-22T10:00:00+02:00", remote_attendees=["Тавел Флюмов", "x@birch.example"])
        server.PLANS.calendar = Mock()
        server.PLANS.calendar.cached_calls.return_value = [{"title": "Glimmer Bud", "description": "Review Moon Reed"}]
        server.PLANS.snapshot.return_value = {"memo_markdown": "Meet on Tuesday with ChalkLeaf."}
        server.PLANS.source_context.return_value = "Use Wind and Paper. Keep Frost Seed local."
        crm = '[CRM]\n[{"type":"person","name":"Лавел"},{"type":"company","name":"Cloud Fern"},' \
              '{"type":"note","excerpt":"Pitch to DriftBell"}]'
        self.enterContext(patch.object(server.TWENTY_CONTEXT, "_results", {"m": (0, crm)}))
        server._atomic_json(server.MANIFEST_FILE, {"repositories": [{"name": "my-ai-dev-kit"}]})
        blocked = ["Тавлу", "Лавлу", "Cloud Tools", "Glimpse", "Birchwood", "MyAIDevKit", "MoonReed",
                   "Chalk Leaf", "FrostSeed", "Drift Bell"]
        allowed = ["Kite Meet", "Wind Chime", "Pitch Box", "Moon Beam", "Glisten", "BirdSeed", "Chalk"]
        self.snap["segments"][0]["text"] = ", ".join(blocked + allowed)
        self.assertEqual(server.public_products(self.snap, blocked + allowed, []), allowed)

    def test_speech_cues_target_the_named_entity_across_segments(self):
        for lines, allowed in [
                (["Our internal code name is", "SpindleFox."], False),
                (["Our client is", "SpindleFox."], False),
                (["SpindleFox is a client."], False),
                (["Codename SpindleFox."], False),
                (["SpindleFox — внутренний сервис."], False),
                (["The client uses SpindleFox."], True),
                (["We use SpindleFox for internal chat."], True),
                (["Наш клиент — Ледовей, он использует SpindleFox."], True)]:
            with self.subTest(lines=lines):
                self.snap["segments"] = [{"source": "system", "text": text} for text in lines]
                self.assertEqual(server.public_products(self.snap, ["SpindleFox"], []),
                                 ["SpindleFox"] if allowed else [])

    def test_final_report_blocks_the_entire_late_live_answer(self):
        from test_state_poll import response
        risk = self.journal.add("RISK", "Missing materials", "m", "Talk", "copilot")
        before = self.journal.path.read_bytes()

        def finish(*args, **kwargs):
            server._atomic_json(server.REPORTS_ROOT / "m/report.json", {"mail_status": "sent", "drive_status": "pending"})
            return ('SERVICE — SpindleFox\nPRODUCT — MistWing\nFACT — The kite is blue\n'
                    'SITE_CAPTURE: {"name":"SpindleFox"}\nSIGNAL_UPDATE: ' +
                    json.dumps({"id": risk["id"], "status": "resolved", "evidence": "Private notes on SpindleFox."}))

        with patch.object(server, "COPILOT") as copilot, patch.object(server.REBUILDS, "analysed"):
            copilot.ask.side_effect = finish
            raw = response("POST", "/api/analyze", body={"force": True})
        self.assertIn(b" 200 ", raw.splitlines()[0])
        copilot.ask.assert_called_once()
        self.assertEqual(self.journal.path.read_bytes(), before)
        self.assertFalse(self.checks.check_one())

    def test_late_queue_and_bookkeeping_leave_report_signatures_unchanged(self):
        self.journal.add("SERVICE", "SpindleFox", "m", "Talk", "copilot")
        before = self.journal.path.read_bytes()
        for live in (False, True):
            self.transcript.snapshot.return_value = dict(self.snap, live=live, status="recording" if live else "finished")
            if live:
                server._atomic_json(server.REPORTS_ROOT / "m/report.json", {"generated_while_recording": False})
            self.analyse()
            self.assertEqual(self.journal.path.read_bytes(), before)
            self.assertFalse(self.checks.check_one())
        detail = self.archive.detail("m")
        self.journal.items[0]["site_checked"] = "spindlefox"
        self.journal._save()
        after = self.archive.detail("m")
        self.assertEqual(after["raw_signature"], detail["raw_signature"])
        self.assertEqual(self.archive.source_signature(after), self.archive.source_signature(detail))

    def test_recheck_before_search_and_fetch(self):
        for stage, change in (("queued", "private"), ("resolve", "finished"), ("run", "private"),
                              ("run", "disabled"), ("run", "finished")):
            with self.subTest(stage=stage, change=change):
                self.snap.update(meeting_id=stage + change, live=True, status="recording", remote_attendees=[])
                self.ai.reset_mock(side_effect=True)
                self.ai.web_search.return_value = (True, [])
                self.now += 61
                self.analyse()

                def revoke(*args, **kwargs):
                    if change == "private":
                        self.snap["remote_attendees"] = ["Spindle Fox"]
                    elif change == "disabled":
                        self.ai.web_search.return_value = (False, [])
                    else:
                        self.snap.update(live=False, status="finished")
                    return getattr(self.ai, stage).return_value

                if stage == "queued":
                    revoke()
                else:
                    getattr(self.ai, stage).side_effect = revoke
                self.assertTrue(self.checks.check_one())
                self.assertEqual(self.ai.run.call_count, int(stage == "run"))
                self.fetch.assert_not_called()

    def test_budget_follows_continuous_recording_chain(self):
        self.ai.run.return_value.text = "{}"
        for identity, start, end in (("m", "00:00", "01:00"), ("next", "01:30", "02:00")):
            self.snap.update(meeting_id=identity, started_at=f"2026-10-22T10:{start}+02:00",
                             latest_at=f"2026-10-22T10:{end}+02:00", recording_dir=str(self.root / identity))
            names = ["SpindleFox", "WindSpire", "LoomStar"] if identity == "m" else ["spindlefox", "SkyStitch"]
            self.snap["segments"][0]["text"] = ", ".join(names)
            server._atomic_json(self.archive.archive_root / identity / "meeting.json", self.snap)
            for name in names:
                self.now += 61
                self.analyse(name)
                self.checks.check_one()
        self.assertEqual(self.ai.run.call_count, 3)

    def test_restart_retries_only_undispatched_names(self):
        self.snap["segments"][0]["text"] = "SpindleFox and WindSpire"
        self.ai.run.return_value.text = "{}"
        self.analyse()
        self.analyse("WindSpire")
        self.assertTrue(self.checks.check_one())
        server.JOURNAL = server.MeetingJournal(self.journal.path)
        server.FACT_CHECKS = FactChecks(self.checks.path)
        self.analyse()
        self.analyse("WindSpire")
        self.assertTrue(server.FACT_CHECKS.check_one())
        self.assertIn("WindSpire", self.ai.run.call_args.args[1])
        self.assertFalse(server.FACT_CHECKS.check_one())

    def test_unwritten_attempt_never_dispatches_or_consumes_a_slot(self):
        self.analyse()
        with patch.object(self.journal, "_save", side_effect=OSError()):
            self.checks.check_one()
        self.ai.run.assert_not_called()
        self.assertFalse(self.checks.started)
        self.analyse()
        self.assertTrue(self.checks.check_one())
        self.ai.run.assert_called_once()

    def test_chat_and_memo_urls_survive_without_a_frame(self):
        memo = "https://kite.example/prep"
        self.snap["meeting_chat"] = [{"source": "ocr", "text": FORM + " label.com"}]
        server.PLANS.snapshot.return_value = {"id": "p", "items": []}
        server.PLANS.source_context.return_value = memo
        context, chat = server.analysis_context(self.snap, "")
        server.analysis_question(self.snap, context)
        server.apply_analysis(self.snap, f"URL — {FORM}\nURL — {memo}\nURL — https://zoom.us/j/42\nURL — label.com", chat)
        self.assertCountEqual([row["text"] for row in self.journal.snapshot("m")], [FORM, memo])

    def test_claim_precedes_stale_site_without_charging_it(self):
        self.analyse()
        self.snap["meeting_id"] = "next"
        self.checks.verify_row = Mock(return_value={"status": "unclear"})
        self.checks.add(self.snap, [{"claim": "Kites have tails"}])
        self.assertTrue(self.checks.check_one())
        self.checks.verify_row.assert_called_once()
        self.checks.check_one()
        self.assertEqual(len(self.checks.started), 1)
        self.ai.run.assert_not_called()

    def test_one_verified_card_across_categories(self):
        from test_state_poll import request
        self.journal.add("SERVICE", "SpindleFox", "m", "Talk", "transcript")
        self.analyse("spindlefox", "PRODUCT")
        self.assertTrue(self.checks.check_one())
        self.analyse("SPINDLEFOX")
        self.assertEqual(len(self.archive.detail("m")["journal"]), 3)
        for rows in (self.journal.snapshot("m"), request("GET", "/api/archive/m")["meeting"]["journal"]):
            row, = rows
            self.assertEqual(row["url"], self.url)
        verified = dict(item("PRODUCT", "Spindle-Fox"), url=self.url, url_source="web")
        self.assertEqual(collapse_links([item("SERVICE", "Spindle Fox"), verified,
                                         item("SERVICE", "SpindleFox")]), [verified])

    def test_plus_and_hash_keep_verified_site_on_the_right_card(self):
        for name in ("SpindleFox+", "SpindleFox#"):
            self.journal.add("PRODUCT", name, "m", "Talk", "transcript")
        self.analyse()
        self.assertTrue(self.checks.check_one())
        self.assertEqual({row["text"]: row.get("url") for row in self.journal.snapshot("m")},
                         {"SpindleFox+": None, "SpindleFox#": None, "SpindleFox": self.url})

    def test_chat_strips_site_protocol_before_journalling(self):
        from test_state_poll import response
        with patch.object(server, "COPILOT") as copilot:
            copilot.ask.return_value = 'PRODUCT — SpindleFox\nSITE_CAPTURE: {"name":"SpindleFox"}'
            raw = response("POST", "/api/chat", body={"question": "Which kite?"})
        self.assertEqual(json.loads(raw.split(b"\r\n\r\n")[1])["answer"], "PRODUCT — SpindleFox")
        self.assertEqual(self.journal.snapshot("m")[0]["text"], "SpindleFox")

    def test_preliminary_report_allows_frames_final_frames_are_display_only(self):
        from test_state_poll import request
        frames = server.MeetingFrames(self.root / "frames.json")
        frames.items = [{"id": "f", "meeting_id": "m", "urls": [FORM]}]
        server._atomic_json(server.REPORTS_ROOT / "m/report.json", {"generated_while_recording": True})
        frames.ingest_artifacts("m", "Talk")
        self.assertIn(FORM, self.journal.snapshot("m")[0]["text"])
        before = self.journal.path.read_bytes()
        server._atomic_json(server.REPORTS_ROOT / "m/report.json", {"generated_while_recording": False})
        frames.items.append({"id": "f2", "meeting_id": "m", "urls": [self.url]})
        server._atomic_json(frames.index_path, {"items": frames.items})
        report = server.REPORTS_ROOT / "m/report.json"
        saved = report.read_bytes()
        frames.ingest_artifacts("m", "Talk")
        detail = request("GET", "/api/archive/m")["meeting"]
        self.assertTrue(any(self.url in row["text"] for row in detail["journal"]))
        self.assertEqual(self.journal.path.read_bytes(), before)
        self.assertEqual(report.read_bytes(), saved)

    def test_no_lookup_for_people_clients_repositories_or_non_speech(self):
        (self.root / "repos.json").write_text(json.dumps({"repositories": [{"name": "seed-flake", "path": "/test"}]}))
        (self.root / "active.json").write_text(json.dumps({"projects": [{"name": "Secret", "aliases": ["SapFly"]}]}))
        self.snap["remote_attendees"] = ["Rovyn Wisp"]
        self.enterContext(patch.object(server.TWENTY_CONTEXT, "_results", {"m": (0, "CinderBud")}))
        self.snap["segments"] += [{"source": "microphone", "text": "My name is Kelva."},
            {"source": "system", "text": "Vexa Elmkin Rovyn Quivox SeedFlake SapFly PaperTwig CinderBud."},
            {"source": "microphone", "text": "IceGlint", "provisional": True},
            {"source": "meeting_chat", "text": "DriftKey"}]
        for name in ("Rovyn", "Vexa Elmkin", "Kelva", "Quivox", "SeedFlake", "SapFly", "IceGlint", "DriftKey",
                     "OnlyOnScreen", "CinderBud", "Paper", "Private notes", "PaperTwig / Vexa", "https://word.com"):
            self.analyse(name)
        server.apply_analysis(self.snap, "SERVICE — PaperTwig", [])
        self.assertFalse(self.checks.check_one())
        self.ai.run.assert_not_called()
        self.fetch.assert_not_called()

    def test_analysis_cannot_invent_a_link_or_replace_a_screen_resource(self):
        self.snap["segments"][0]["text"] = "We use SpindleFox."
        with patch.object(server.FRAMES, "visual_context", return_value=self.url + "/demo"):
            server.analysis_context(self.snap, self.snap["segments"][0]["text"])
        server.apply_analysis(self.snap, f"URL — {self.url}/demo\nURL — word.com\nSERVICE — SpindleFox — https://word.com", [])
        self.assertEqual({i["text"] for i in self.journal.snapshot("m")}, {"SpindleFox", self.url + "/demo"})
        server.add_link(self.url, "m", "Talk", "screen")
        self.analyse()
        self.assertTrue(self.checks.check_one())
        rows = self.journal.snapshot("m")
        self.assertEqual([(i["category"], i.get("url")) for i in rows], [("SERVICE", self.url), ("URL", None)])
        self.assertEqual(len(self.archive.detail("m")["journal"]), 2)

    def test_web_access_is_checked_before_queueing_and_again_on_the_worker(self):
        self.snap["segments"][0]["text"] = "SpindleFox"
        self.ai.web_search.return_value = (False, [])
        self.analyse()
        self.assertFalse(self.checks.check_one())
        self.ai.web_search.return_value = (True, [])
        self.analyse()
        self.ai.web_search.return_value = (False, [])
        self.assertTrue(self.checks.check_one())
        self.ai.run.assert_not_called()
        self.fetch.assert_not_called()

    def test_sites_and_claims_share_one_worker_and_start_budget(self):
        self.snap["segments"][0]["text"] = "SpindleFox and LoomStar"
        self.checks.verify_row = Mock(return_value={"status": "unclear"})
        self.checks.add(self.snap, [{"claim": "Kites have tails"}])
        self.analyse()
        self.analyse("LoomStar")
        self.checks.idle = lambda: False
        self.assertFalse(self.checks.check_one())
        self.checks.idle = lambda: True
        self.assertTrue(self.checks.check_one())
        self.assertTrue(self.checks.check_one())
        self.assertFalse(self.checks.check_one())
        self.assertEqual(self.ai.run.call_count, 1)
        self.assertEqual(self.checks.claims("m"), ["Kites have tails"])

    def test_unclear_and_failed_lookups_count_once_across_passes_and_restart(self):
        self.snap["segments"][0]["text"] = "SpindleFox, WindSpire, LoomStar, SkyStitch."
        self.ai.run.return_value.text = '{"confidence":"low"}'
        self.analyse()
        self.analyse("spindlefox", "PRODUCT")
        self.assertTrue(self.checks.check_one())
        with patch.object(server, "JOURNAL", server.MeetingJournal(self.journal.path)):
            self.analyse()
            for name in ("WindSpire", "LoomStar", "SkyStitch"):
                self.analyse(name)
        self.ai.run.side_effect = TimeoutError()
        self.assertTrue(self.checks.check_one())
        self.assertFalse(self.checks.check_one(), "two starts per minute")
        self.now = 61
        self.assertTrue(self.checks.check_one())
        self.assertFalse(self.checks.check_one(), "three per call")
        self.assertEqual(self.ai.run.call_count, 3)
        self.assertEqual(self.ai.run.call_args_list[1].args[1].count("WindSpire"), 1)
        self.fetch.assert_not_called()
        self.assertFalse(any(row.get("url") for row in self.journal.snapshot("m")))

    def test_stale_queue_and_finished_analysis_never_search_or_change_an_old_report(self):
        self.snap["segments"][0]["text"] = "SpindleFox"
        self.analyse()
        self.assertFalse(FactChecks(self.checks.path).check_one())
        self.snap.update(live=False, status="finished")
        self.checks.check_one()
        self.ai.run.assert_not_called()
        old = dict(item("SERVICE", "SpindleFox"), source="copilot")
        server._atomic_json(self.journal.path, {"version": 1, "items": [old]})
        self.archive.sync_transcript(self.snap)
        before = self.archive.detail("m")
        with patch.object(server, "JOURNAL", server.MeetingJournal(self.journal.path)), \
                patch.object(server.CodexSession, "ask", return_value='SERVICE — SpindleFox\nSITE_CAPTURE: {"name":"SpindleFox"}') as ask:
            server.rebuild_analysis("m")
            self.assertNotIn("SITE_CAPTURE", ask.call_args.args[0])
            self.assertFalse(self.checks.check_one())
        after = self.archive.detail("m")
        self.assertEqual(self.archive.source_signature(after), self.archive.source_signature(before))
        self.assertEqual(after["raw_signature"], before["raw_signature"])
        self.assertIn("SpindleFox", self.archive._report_html(after, []))
        self.fetch.assert_not_called()

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_journal_and_boards_use_only_the_verified_site(self):
        probe = """
        const assert = require("node:assert/strict"), read = name => require("fs").readFileSync(name,"utf8");
        const app = read("app.js"), after = read("after.js"), uiLanguage = "en", callStartIso = () => "";
        const document = { createElement: tag => ({ tag, children: [], append(...nodes) {this.children.push(...nodes)},
          querySelector(tag) {return this.children.find(node => node.tag === tag)},
          get childElementCount() {return this.children.length} }) };
        const textNode = (tag, cls, textContent) => ({tag, textContent});
        eval(app.slice(app.indexOf("function journalLinks"), app.indexOf("function renderJournal")));
        eval(after.slice(after.indexOf("function afterBoard"), after.indexOf("const AFTER_WAITS")));
        const row = {category:"PRODUCT", text:"SpindleFox", id:"p"};
        assert.equal(journalLinks(row).querySelector("a"), undefined);
        const site = {...row, url:"https://spindlefox.example/desktop_(mac)/download", url_source:"web"};
        assert.match(journalLinks(site).children[0].textContent, /Service website/);
        const journal = [site, row];
        for (const items of [journal, afterBoard({journal}, {}).sites]) {
          const [group] = productSites(items);
          assert.equal(group.childElementCount, 1);
          assert.equal(group.children[0].href, site.url);
          assert.equal(group.children[0].textContent, site.text);
        }
        assert.deepEqual(productSites(afterBoard({journal}, {removed:["journal:p"]}).sites), []);
        """
        subprocess.run(["node", "-e", probe], cwd=Path(__file__).parent, check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
