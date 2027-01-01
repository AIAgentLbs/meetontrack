import json
from pathlib import Path
from datetime import datetime
import tempfile
import unittest
from unittest.mock import patch
import archive as archive_module
import threading
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from summary_rewrite import SummaryRewrites

from archive import MeetingArchive


class MeetingLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = self.root / "config"
        self.config.mkdir()
        self.archive = MeetingArchive(self.root / "recordings", self.root / "archive", self.root / "reports", self.config)
        self.snapshot = {"meeting_id": "example", "meeting": "Customer discussion", "status": "finished",
                         "started_at": "2026-10-16T10:00:00Z", "updated_at": "2026-10-16T10:12:00Z",
                         "segments": [{"timestamp": "2026-10-16T10:01:00Z", "speaker": "Alice", "text": "We discussed the lighthouse integration."}]}
        self.archive.sync_transcript(self.snapshot)
        (self.config / "journal.json").write_text(json.dumps({"items": [
            {"id": "fact", "meeting_id": "example", "category": "FACT", "text": "A pilot was discussed.", "created_at": "2026-10-16T10:01:00Z"},
            {"id": "question", "meeting_id": "example", "category": "ASK", "text": "Who will approve the integration?", "created_at": "2026-10-16T10:02:00Z"},
            {"id": "resolved", "meeting_id": "example", "category": "ASK", "text": "When will the pilot start?", "status": "resolved"}]}))

    def test_app_titles_use_participants_without_changing_the_chunk_key(self):
        self.archive.owner_names = lambda: ["Bob Ray"]
        self.archive.frames_provider = lambda: [{"meeting_id": "example", "speaker": "Slide Heading"}]
        for title in ("Bob Ray's Zoom Meeting", "Конференция Zoom – Bob Ray", "Bob Ray’s Personal Meeting Room"):
            self.archive.sync_transcript({**self.snapshot, "meeting": title, "segments": [
                {"timestamp": "2026-10-16T10:01:00Z", "source": "microphone", "speaker": "Bob Ray", "text": "Hi"},
                {"timestamp": "2026-10-16T10:01:01Z", "source": "system", "speaker": "Ann Lee", "text": "Hello"}]})
            detail = self.archive.report_detail("example")
            self.assertEqual(detail["source_title"], title)
            self.assertEqual(detail["title"], "Zoom: Ann Lee — Bob Ray")
            self.assertEqual(self.archive.list_meetings()[0]["title"], detail["title"])
        self.assertEqual(self.archive._delivery_label("example")["title"], detail["title"])
        self.assertEqual(self.archive.rename_meeting("example", "My title")["title"], "My title")

    def test_zoom_host_and_guest_need_corroboration_for_old_recordings(self):
        snapshot = {**self.snapshot, "meeting": "Bob Ray's Zoom Meeting", "segments": [
            {"source": "system", "speaker": "Ann Lee", "text": "Hi"},
            {"source": "system", "speaker": "XZZ", "text": "Yes", "speaker_confidence": "zoom-floating-speaker"}]}
        panel = {"participant_platform": "zoom", "participant_labels": ["Bob Ray", "Slide Heading", "Jo Hart", "XZZ"]}
        frames = [dict(panel, speaker="Jo Hart"), dict(panel, speaker="XZZ")] * 2
        self.assertEqual(self.archive.display_title(snapshot, frames), "Zoom: Ann Lee, Jo Hart — Bob Ray")

    def test_owner_aliases_and_guests_with_the_same_first_name(self):
        for owner, alias, guest in [("Марк Харроу", "Max Harrow", "Mark Hill"),
                                    ("Max Trofyev", "Марк Трофьев", "Анна Трофьев"),
                                    ("Ann Green", "Ann", "Ann Gray")]:
            with self.subTest(owner=owner):
                self.archive.owner_names = lambda: [owner]
                detail = {"transcript": [{"speaker": name, "text": "Hi"} for name in (alias, guest)]}
                self.assertEqual(self.archive._app_title("Zoom", detail), f"Zoom: {guest} — {owner}")

    def test_titles_and_mail_reject_screen_text_and_deduplicate_spacing(self):
        names = ["go to tab", "Later, please", "Day 12.", "Ann&Co", "ANN& Co", "Jo Lee @jotest", "Max Post.ai"]
        detail = {"title": "Zoom", "journal": [], "transcript": [
            {"speaker": name, "text": "x" * (len(names) - i)} for i, name in enumerate(names)]}
        people = "Ann&Co, Jo Lee @jotest, Max Post.ai"
        self.assertEqual(self.archive._app_title("Zoom", detail), "Zoom: " + people)
        self.assertEqual(self.archive.mail_identity(detail)[1][0], "С кем: " + people)
        self.assertEqual(self.archive._meeting_people({"transcript": [{"speaker": "Jo42", "text": "Hi"}]})[0], ["Jo42"])

    def test_default_app_date_or_real_event(self):
        when = datetime.fromisoformat(self.snapshot["started_at"].replace("Z", "+00:00")).astimezone()
        for title, app in [("Zoom Meeting", "Zoom"), ("Yandex Telemost", "Yandex Telemost"),
                           ("Microsoft Teams", "Microsoft Teams"), ("Google Meet", "Google Meet"),
                           ("Meet - abc-defg-hij", "Google Meet")]:
            snapshot = {**self.snapshot, "meeting": title, "segments": []}
            self.assertEqual(self.archive.display_title(snapshot, [{"speaker": "Single Frame"}]),
                             f"{app}: {when:%d.%m.%Y %H:%M}")
            self.assertEqual(self.archive.display_title(snapshot, [{"window_title": "Pilot webinar"}]), "Pilot webinar")
        self.assertEqual(self.archive.display_title(self.snapshot, [{"window_title": "Zoom Meeting"}]), "Customer discussion")

    def test_search_matches_contents_speaker_and_title_but_never_returns_full_transcript(self):
        for query in ["LIGHTHOUSE", "alice", "customer", "pilot"]:
            with self.subTest(query=query):
                meetings = self.archive.list_meetings(query=query)
                self.assertEqual([item["meeting_id"] for item in meetings], ["example"])
                self.assertNotIn("transcript", meetings[0])
        self.assertEqual(self.archive.list_meetings(query="not present"), [])

    def test_rename_survives_capture_refresh_without_changing_audio_or_transcript(self):
        before = (self.root / "archive/example/meeting.json").read_bytes()
        signature = self.archive.source_signature(self.archive.detail("example"))
        self.archive.rename_meeting("example", "Integration pilot")
        self.archive.sync_transcript(self.snapshot)
        self.assertEqual(self.archive.detail("example")["title"], "Integration pilot")
        self.assertEqual(self.archive.list_meetings()[0]["title"], "Integration pilot")
        self.assertEqual((self.root / "archive/example/meeting.json").read_bytes(), before)
        self.assertEqual(self.archive.source_signature(self.archive.detail("example")), signature,
                         "Renaming the library must not trigger automatic report regeneration/delivery")

    def test_rename_renames_the_delivery_label(self):
        # The menu bar names a report waiting for the person by this label (MEETONTRACK-211).
        self.assertEqual(self.archive._delivery_label("example")["title"], "Customer discussion")
        self.archive.rename_meeting("example", "Integration pilot")
        self.assertEqual(self.archive._delivery_label("example")["title"], "Integration pilot")

    def test_rename_during_a_label_read_does_not_cache_the_old_title(self):
        real = self.archive.detail

        renaming = []

        def renamed_mid_read(meeting_id):
            old = real(meeting_id)
            if not renaming:  # The rename's own detail() reads go straight through.
                renaming.append(True)
                self.archive.rename_meeting("example", "Renamed meanwhile")
            return old
        with patch.object(self.archive, "detail", side_effect=renamed_mid_read):
            self.assertEqual(self.archive._delivery_label("example")["title"], "Customer discussion")
        self.assertEqual(self.archive._delivery_label("example")["title"], "Renamed meanwhile")

    def test_restart_without_translation_cache_keeps_archived_translation(self):
        # Live translations live only in memory; after a service restart (or with no
        # translation provider chosen) the re-saved snapshot lacks them.
        translated = json.loads(json.dumps(self.snapshot))
        translated["segments"][0].update(translation_en="We discussed it.", translation_partial=False, language="bg")
        self.archive.sync_transcript(translated)
        path = self.root / "archive/example/meeting.json"
        before = path.read_bytes()
        signature = self.archive.source_signature(self.archive.detail("example"))
        self.archive.sync_transcript(self.snapshot)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.archive.source_signature(self.archive.detail("example")), signature,
                         "A restart must not trigger report regeneration")
        changed = json.loads(json.dumps(self.snapshot))
        changed["segments"][0]["text"] = "Different words now."
        self.archive.sync_transcript(changed)
        self.assertNotIn("translation_en", json.loads(path.read_text())["segments"][0])

    def test_a_stored_translation_repeating_its_source_is_not_shown(self):
        # MEETONTRACK-64: no-op "EN:" lines kept from before the fix are dropped on read.
        echoed = json.loads(json.dumps(self.snapshot))
        echoed["segments"][0].update(translation_en="We discussed the lighthouse integration", language="bg")
        self.archive.sync_transcript(echoed)
        self.assertNotIn("translation_en", self.archive.detail("example")["transcript"][0])

    def test_empty_or_unknown_rename_is_rejected(self):
        for identity, title in [("missing", "Test"), ("example", " "), ("example", "x" * 201)]:
            with self.subTest(identity=identity, title=title):
                with self.assertRaises(ValueError):
                    self.archive.rename_meeting(identity, title)

    def test_zoom_chunks_with_different_display_titles_still_join(self):
        first = dict(self.snapshot, meeting="Zoom Meeting", recording_dir=str(self.root / "recordings/one"))
        self.archive.sync_transcript(first)
        self.archive.sync_transcript(dict(first, meeting_id="second", recording_dir=str(self.root / "recordings/two"),
                                          started_at="2026-10-16T10:12:30Z", updated_at="2026-10-16T10:25:00Z",
                                          segments=[{"speaker": "Jo", "text": "Hi", "timestamp": "2026-10-16T10:13:00Z"}]))
        report = self.archive.report_detail("example")
        self.assertEqual(report["source_meeting_ids"], ["example", "second"])
        self.assertEqual(report["title"], "Zoom: Alice, Jo")
        self.archive.rename_meeting("example", "Pilot")
        self.assertEqual(self.archive.report_detail("example")["title"], "Pilot")

    def test_rename_does_not_change_continuous_recording_chain(self):
        first = dict(self.snapshot, recording_dir=str(self.root / "recordings/one"))
        second = dict(self.snapshot, meeting_id="second", recording_dir=str(self.root / "recordings/two"),
                      started_at="2026-10-16T10:12:30Z", updated_at="2026-10-16T10:25:00Z")
        self.archive.sync_transcript(first)
        self.archive.sync_transcript(second)
        before = self.archive.report_detail("example")["source_meeting_ids"]
        self.assertEqual(before, ["example", "second"])
        self.archive.rename_meeting("example", "Different label")
        self.assertEqual(self.archive.report_detail("example")["source_meeting_ids"], before)
        # MEETONTRACK-287: calls from other days are not built to find the chunks of this one.
        for day in range(1, 9):
            self.archive.sync_transcript(dict(self.snapshot, meeting_id=f"day{day}",
                                              recording_dir=str(self.root / f"recordings/day{day}"),
                                              started_at=f"2026-10-0{day}T10:00:00Z", updated_at=f"2026-10-0{day}T10:12:00Z"))
        with patch.object(self.archive, "detail", side_effect=self.archive.detail) as built:
            self.assertEqual(self.archive.report_detail("example")["source_meeting_ids"], before)
        self.assertFalse([call for call in built.call_args_list if call.args[0].startswith("day")])

    def test_overview_contains_source_grounded_points_and_only_unresolved_questions(self):
        detail = self.archive.detail("example")
        self.assertEqual(detail["overview"]["points"], ["A pilot was discussed."])
        self.assertEqual(detail["overview"]["questions"], ["Who will approve the integration?"])
        self.assertEqual(self.archive.list_meetings()[0]["library_status"], "analysis_ready")

    def test_library_summary_fallback_and_personal_edits(self):
        directory = self.root / "recordings/one"
        directory.mkdir(parents=True)
        (directory / "summary.md").write_text("## About\nThe kite is ready.\n")
        self.archive.sync_transcript(dict(self.snapshot, recording_dir=str(directory)))
        journal = self.config / "journal.json"
        notes = journal.read_text()
        journal.unlink()

        def check(lines):
            self.assertEqual(self.archive.detail("example")["overview"]["points"], lines)
            with patch.object(self.archive, "report_detail", side_effect=AssertionError("rescan on poll")):
                self.assertEqual(self.archive.list_meetings()[0]["preview"], lines[0])

        with patch.object(self.archive, "report_summary", wraps=self.archive.report_summary) as summary:
            check(["The kite is ready."])
            self.assertEqual(summary.call_count, 1)
        (directory / "summary.md").write_text("## About\nThe kite flew.\n")
        check(["The kite flew."])
        journal.write_text(notes)
        check(["A pilot was discussed."])
        self.archive.after.edit("example", "summary", "New design.\nTest on Friday.")
        check(["New design.", "Test on Friday."])

    def test_no_speech_is_not_presented_as_a_completed_summary(self):
        self.snapshot["segments"] = []
        (self.config / "journal.json").write_text('{"items": []}')
        self.archive.sync_transcript(dict(self.snapshot, meeting_id="empty"))
        detail = self.archive.detail("empty")
        self.assertEqual(detail["library_status"], "no_speech")
        self.assertTrue(detail["overview"]["insufficient"])

    def test_search_scans_recording_metadata_once_per_operation_not_per_meeting(self):
        directory = self.root / "recordings/one"
        directory.mkdir(parents=True)
        (directory / "meta.json").write_text('{"started":"2026-10-16T10:00:00Z","duration_seconds":720}')
        for number in range(4):
            self.archive.sync_transcript(dict(self.snapshot, meeting_id=f"m{number}"))
        reads = []
        original = archive_module._json
        def read(path, fallback):
            if path.name == "meta.json": reads.append(str(path))
            return original(path, fallback)
        with patch.object(archive_module, "_json", side_effect=read):
            self.archive.list_meetings(query="alice")
            self.assertEqual(len(reads), 1)
            self.archive.list_meetings(query="alice")
            self.assertEqual(len(reads), 2)

    def test_local_actions_only_resolve_existing_audio_or_folders_in_allowed_roots(self):
        directory = self.root / "recordings/one"
        directory.mkdir(parents=True)
        (directory / "audio.wav").write_bytes(b"synthetic")
        (directory / "meta.json").write_text(json.dumps({"started": self.snapshot["started_at"], "duration_seconds": 720, "files": {"audio": "audio.wav"}}))
        self.archive.sync_transcript(dict(self.snapshot, recording_dir=str(directory)))
        self.assertEqual(self.archive.local_target("example", "audio"), (directory / "audio.wav").resolve())
        self.assertEqual(self.archive.local_target("example", "folder"), directory.resolve())
        with self.assertRaises(ValueError): self.archive.local_target("example", "execute")
        outside = self.root / "outside.txt"
        outside.write_text("not meeting material")
        (directory / "meta.json").write_text(json.dumps({"started": self.snapshot["started_at"], "files": {"audio": str(outside)}}))
        with self.assertRaises(ValueError): self.archive.local_target("example", "audio")

    def test_http_search_rename_rewrite_and_origin_guards(self):
        import server
        jobs = SummaryRewrites(self.archive, lambda _: '{"points":["Approval pending"],"questions":[]}')
        with patch.object(server, "ARCHIVE", self.archive), patch.object(server, "SUMMARY_REWRITES", jobs):
            http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
            worker = threading.Thread(target=http.serve_forever, daemon=True); worker.start()
            base = f"http://127.0.0.1:{http.server_port}"
            try:
                with urlopen(base + "/api/archive?q=lighthouse") as response:
                    self.assertEqual([item["meeting_id"] for item in json.load(response)["meetings"]], ["example"])
                for action, payload in [("rename", {"meeting_id": "example", "title": "A new title"}),
                                        ("rewrite", {"meeting_id": "example", "instructions": "Shorten"})]:
                    request = Request(base + "/api/archive/" + action, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", "Origin": base})
                    with urlopen(request) as response: self.assertTrue(json.load(response)["ok"])
                jobs.worker.join(3)
                with urlopen(base + "/api/summary-rewrite?meeting_id=example") as response:
                    self.assertEqual(json.load(response)["rewrite"]["state"], "done")
                for action in ("rename", "rewrite", "open-local"):
                    request = Request(base + "/api/archive/" + action, data=b'{}', headers={"Origin": "https://untrusted.example"})
                    with self.assertRaises(HTTPError) as failure: urlopen(request)
                    self.assertEqual(failure.exception.code, 403); failure.exception.close()
            finally:
                http.shutdown(); http.server_close(); worker.join()


if __name__ == "__main__":
    unittest.main()
