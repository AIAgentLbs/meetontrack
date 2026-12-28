"""Synthetic Vision rows, in bottom-left coordinates (MEETONTRACK-244)."""
import json
from html import escape
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import memo_check
import server
from summary_rewrite import SummaryRewrites


AT = "2026-12-09T14:50:00Z"


def row(text, y, x=.84):
    return {"text": text, "x": x, "y": y, "height": .018, "width": .1}


class ZoomChatTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
        self.chat = server.MeetingChat(root / "meeting-chat.json")
        self.enterContext(patch.object(server, "JOURNAL", server.MeetingJournal(root / "journal.json")))
        self.enterContext(patch.object(server, "MEETING_CHAT", self.chat))

    def capture(self, *rows, frame="a"):
        self.chat.add_many(server.parse_zoom_chat(rows, AT), "m", "Talk", frame)
        return [(m["sender"], m["text"]) for m in self.chat.snapshot("m")]

    def test_wide_panel_requires_a_header_and_excludes_the_slide(self):
        slide = [row("Project Plan", .64, .54), row("Launch 14:30", .6, .52), row("Next phase", .56, .55)]
        self.assertEqual(self.capture(*slide, row("Meeting Chat", .91, .73), row("orphan", .8, .68)), [])
        self.assertEqual(self.capture(*slide, row("Ana Díaz to Everyone 2:30 PM", .7, .66),
                                      row("¿Cuándo empieza?", .62, .68)), [("Ana Díaz", "¿Cuándo empieza?")])

    def test_clock_and_author_variants(self):
        self.assertEqual(self.capture(row("Ирина Иванова to Everyone 14:31", .76),
                                      row("Первый вопрос", .72), row("José Núñez 14:32", .64),
                                      row("Segundo mensaje", .60), row("José Núñez to Everyone 2:32 PM", .52),
                                      row("Segundo mensaje", .48)),
                         [("Ирина Иванова", "Первый вопрос"), ("José Núñez", "Segundo mensaje")])

    def test_bare_name_and_clock_in_a_wide_panel_and_a_body_ending_in_a_time(self):
        self.assertEqual(self.capture(row("Meeting Chat", .93, .79), row("Ana Ruiz 14:30", .72, .62),
                                      row("We meet at 15:00", .68, .64), row("in Madrid", .65, .64)),
                         [("Ana Ruiz", "We meet at 15:00 in Madrid")])

    def test_two_visible_prefixes_survive_a_scroll_and_replay(self):
        header = "Ana to Everyone 2:31 PM"
        self.capture(row(header, .2), row("Una pregunta", .14))
        pair = [row(header, .65), row("Una pregunta más", .6), row(header, .5), row("Una pregunta", .45)]
        for frame in ("b", "c"):
            self.assertCountEqual(self.capture(*pair, frame=frame), [("Ana", "Una pregunta más"), ("Ana", "Una pregunta")])

    def test_split_clock_tall_panel_and_join_link(self):
        self.assertEqual(self.capture(row("Ana Ruiz to Everyone", .87, .70), row("14:01", .871, .91),
                                      row("First line", .82, .71), row("Ana Ruiz to Everyone 14:02", .18, .70),
                                      row("Last line", .11, .71)), [("Ana Ruiz", "First line"), ("Ana Ruiz", "Last line")])
        self.capture(row("Ana Ruiz to Everyone 2:03 PM", .6), row("See https://zoom.us/j/123?pwd=hidden", .55))
        self.assertNotIn("hidden", self.chat.path.read_text())

    def test_wide_chat_cannot_supply_a_tile(self):
        frames = server.MeetingFrames(self.chat.path.parent / "frames.json")
        rows = [row("Mute", .02, .02), row("Chat", .02, .12), row("Ana to Everyone 14:30", .77, .65),
                row("Chat Author", .7, .67), row("Slide Label", .7, .3)]
        self.assertEqual(frames._people_from_frame(Path("unused"), {}, rows)[2], [])

    def test_wraps_replies_and_links(self):
        self.assertEqual(self.capture(row("Аня to Everyone 2:31 PM", .74), row("Где найти", .7),
                                      row("API", .66), row("для интеграции?", .62), row("2 Replies", .58),
                                      row("José (Direct Message) 2:32 PM", .50), row("Reply", .46),
                                      row("https://example.org/api", .42), row("Reply...", .38)),
                         [("Аня", "Где найти API для интеграции?"), ("José", "https://example.org/api")])

    def test_interface_words_in_prose_and_short_shouts_are_messages(self):
        self.assertEqual(self.capture(row("Ana to Everyone 2:31 PM", .7), row("Can everyone hear?", .65),
                                      row("Ana to Everyone 2:32 PM", .6), row("СПАСИБО БОЛЬШОЕ", .55),
                                      row("Ana to Everyone 2:33 PM", .5), row("OK", .45),
                                      row("Ana to Everyone 2:34 PM", .4), row("FELICIDADES", .35),
                                      row("Type message here", .15)),
                         [("Ana", "Can everyone hear?"), ("Ana", "СПАСИБО БОЛЬШОЕ"), ("Ana", "OK"),
                          ("Ana", "FELICIDADES")])

    def test_similar_authors_are_distinct(self):
        self.assertEqual(self.capture(row("Ana Torres to Everyone 2:31 PM", .7), row("Sí, gracias", .65),
                                      row("Anna Torres to Everyone 2:31 PM", .6), row("Sí, gracias", .55)),
                         [("Ana Torres", "Sí, gracias"), ("Anna Torres", "Sí, gracias")])

    def test_two_messages_same_minute_survive_reload_without_rewriting_history(self):
        header = "Ana to Everyone 2:31 PM"
        self.capture(row(header, .70), row("Una pregunta", .65), row(header, .60), row("Una pregunta más", .55))
        before = self.chat.path.read_bytes()
        self.assertEqual([item["text"] for item in server.MeetingChat(self.chat.path).snapshot("m")],
                         ["Una pregunta", "Una pregunta más"])
        self.assertEqual(self.chat.path.read_bytes(), before)

    def test_scroll_replaces_only_the_clipped_edges_in_either_order(self):
        header = "Ana to Everyone 2:31 PM"
        bottom = [row(header, .19), row("Where is the", .14)]
        top = [row(header, .82), row("the public link?", .78)]
        full = [row(header, .6), row("Where is the public link?", .56)]
        for rows in (bottom, top, full, bottom, top):
            messages = self.capture(*rows, frame=str(rows[0]["y"]))
        self.assertEqual(messages, [("Ana", "Where is the public link?")])
        self.assertEqual(len(server.MeetingChat(self.chat.path).snapshot("m")), 1)

    def test_standalone_capture_and_server_do_not_overwrite_each_other(self):
        other = server.MeetingChat(self.chat.path)
        self.capture(row("Guest to Everyone 2:31 PM", .7), row("First message", .65))
        other.add_many(server.parse_zoom_chat([row("Guest to Everyone 2:32 PM", .6),
                                              row("Second message", .55)], AT), "m", "Talk", "b")
        for chat in (self.chat, other, server.MeetingChat(self.chat.path)):
            self.assertEqual([m["text"] for m in chat.snapshot("m")], ["First message", "Second message"])

    def test_polling_a_reported_meeting_does_not_import_legacy_frame_chat(self):
        frames = server.MeetingFrames(self.chat.path.parent / "frames.json")
        frames.items = [{"id": "f", "meeting_id": "m", "chat_messages": [
            {"sender": "Ana", "displayed_at": "14:30", "text": "Legacy fragment"}]}]
        server._atomic_json(self.archive.reports_root / "m" / "report.json", {"html": "index.html"})
        with patch.object(server, "REPORTS_ROOT", self.archive.reports_root):
            frames.ingest_artifacts("m", "Talk")
        self.assertEqual(self.chat.snapshot("m"), [])

    def test_a_page_poll_reads_each_frame_once(self):
        frames = server.MeetingFrames(self.chat.path.parent / "frames.json")
        frames.items = [{"id": name, "meeting_id": "m", "chat_messages": [
            {"sender": "Ana", "displayed_at": "14:30", "text": name}]} for name in ("first", "second")]
        with patch.object(server, "REPORTS_ROOT", self.archive.reports_root), \
                patch.object(self.chat, "add_many", wraps=self.chat.add_many) as add:
            for _ in range(3):
                frames.ingest_artifacts("m", "Talk")
        self.assertEqual(add.call_count, 2)
        self.assertEqual([m["text"] for m in self.chat.snapshot("m")], ["first", "second"])

    def test_overlapping_views_reach_one_report_section(self):
        for first in range(0, 41, 4):
            rows = []
            for i in range(5):
                y = .78 - i * .13
                rows.extend([row(f"Ирина to Everyone 14:{first+i:02}", y, .65),
                             row(f"Message {first+i:02}", y - .04, .66)])
            self.capture(*rows, frame=str(first))
        self.archive.sync_transcript({"meeting_id": "m", "meeting": "Talk", "status": "finished",
                                      "started_at": "2026-12-09T14:00:00Z", "updated_at": AT})
        detail = self.archive.report_detail("m")
        page = self.archive._report_html(detail, [])
        self.assertEqual(page.count('id="chat"'), 1)
        self.assertEqual(page.count('class="chat"'), 45)
        for i in range(45):
            self.assertEqual(page.count(f"Message {i:02}"), 1)

    def test_history_and_prompt_do_not_hide_early_messages(self):
        self.chat.add_many([{"sender": "Ana", "displayed_at": "14:30", "text": f"Message {i:04}"}
                            for i in range(201)], "m", "Talk", "f")
        self.chat.add_many([{"sender": "Other", "text": f"Later {i}"} for i in range(800)], "other", "", "g")
        context, chat = server.analysis_context({"meeting_id": "m"}, "Transcript")
        self.assertEqual(len(chat), 201)
        self.assertIn("Message 0000", context)

    def test_summary_memo_and_fact_check_cite_one_message(self):
        quote = "The library opened in 1992."
        self.capture(row("Ana to Everyone 2:31 PM", .7), row(quote, .65))
        self.archive.sync_transcript({"meeting_id": "m", "meeting": "Talk", "status": "finished",
                                      "started_at": "2026-12-09T14:00:00Z", "updated_at": AT,
                                      "segments": [{"source": "system", "timestamp": AT, "text": "Hello"}]})
        detail = self.archive.detail("m")
        prompts = []
        SummaryRewrites(self.archive, lambda p: prompts.append(p) or '{"points":[],"questions":[]}').submit(
            "m", "Include dates").join(3)
        with self.subTest("summary"):
            self.assertIn(quote, prompts[0])
        plan = {"items": [{"kind": "question", "id": "q", "text": "When?"}]}
        answer = {"id": "q", "status": "answered", "segment": 1, "quote": quote}
        result = memo_check.check(detail, plan, lambda p: prompts.append(p) or json.dumps({"questions": [answer]}))
        with self.subTest("memo"):
            self.assertIn(quote, prompts[1])
            self.assertEqual(result["questions"][0]["speaker"], "Ana")
            self.assertEqual(result["questions"][0]["segment_id"], detail["meeting_chat"][0]["id"])
            self.assertIn("2:31 PM", self.archive._memo_check_html(result, [], escape))
        with self.subTest("fact"):
            with patch.object(server, "PLANS"), patch.object(server, "FACT_CHECKS") as facts:
                server.apply_analysis({"meeting_id": "m", "meeting": "Talk", "segments": []},
                                      'CLAIM_CAPTURE: ' + json.dumps({"quote": quote}), detail["meeting_chat"])
                claims = facts.add.call_args.args[1]
            self.assertEqual([(c["segment"]["source"], c["segment"]["speaker"], c["timestamp"])
                              for c in claims], [("meeting_chat", "Ana", AT)])
            self.assertEqual(claims[0]["segment"]["segment_id"], detail["meeting_chat"][0]["id"])
            self.assertEqual(claims[0]["segment"]["displayed_at"], "2:31 PM")
            page = self.archive._fact_checks_html([dict(claims[0], status="unclear")], escape)
            self.assertIn("2:31 PM", page)
            self.assertIn('href="#chat"', page)

    def test_fact_quote_needs_one_matching_message(self):
        messages = [{"id": name, "sender": name, "text": "The library opened in 1992."} for name in ("Ana", "Bob")]
        def claim(quote, **kwargs):
            return server.parse_claims("CLAIM_CAPTURE: " + json.dumps(dict(quote=quote, **kwargs)),
                                       {"meeting_chat": messages})
        self.assertFalse(claim("opened in 1992"))
        self.assertFalse(claim("opened in 1993", chat_id="Bob"))
        self.assertFalse(claim("opened in 1992", chat_id="missing"))
        self.assertEqual(claim("opened in 1992", chat_id="Bob")[0]["segment"]["speaker"], "Bob")
