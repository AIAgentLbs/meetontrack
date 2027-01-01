import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from archive import MeetingArchive


class ShortRecordingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "config"
        self.config.mkdir()
        self.recordings = self.root / "recordings"
        self.recordings.mkdir()
        self.archive = MeetingArchive(self.recordings, self.root / "archive", self.root / "reports", self.config)

    def test_boundary_and_manual_or_unknown_origin(self):
        for duration, expected in ((0, True), (299, True), (300, False), (301, False)):
            for trigger in ("mic-activity", "calendar"):
                self.assertEqual(self.archive._short_automatic({"recording_trigger": trigger,
                                                               "duration_seconds": duration}), expected)
        for trigger in ("manual", "", None):
            self.assertFalse(self.archive._short_automatic({"recording_trigger": trigger, "duration_seconds": 10}))

    def test_live_call_does_not_inherit_previous_short_recording(self):
        previous = self.recordings / "previous"
        previous.mkdir()
        (previous / "meta.json").write_text(json.dumps({
            "started": "2026-10-06T14:34:07Z", "ended": "2026-10-06T14:35:08Z",
            "duration_seconds": 61, "trigger": "mic-activity", "stop_reason": "call-ended",
        }))
        current = self.recordings / "current"
        current.mkdir()
        (current / ".recording.json").write_text(json.dumps({
            "started": "2026-10-06T14:40:19Z", "trigger": "mic-activity",
        }))
        self.archive.sync_transcript({
            "meeting_id": "current", "status": "recording", "recording_dir": str(current),
            "started_at": "2026-10-06T14:40:19Z", "latest_at": "2026-10-06T15:09:29Z",
            "segments": [{"source": "system", "timestamp": "2026-10-06T15:09:29Z", "text": "Fixture"}],
        })
        detail = self.archive.detail("current")
        self.assertFalse(self.archive._short_automatic(detail), "a long active call must be eligible for analysis")
        self.assertEqual(detail["recording_dir"], str(current))
        self.assertEqual(detail["duration_seconds"], 1750)
        self.assertEqual(detail["ended_at"], "2026-10-06T15:09:29Z")
        self.assertEqual(detail["stop_reason"], "")

    def test_wait_before_stopping_does_not_make_dictation_a_meeting(self):
        for reason, quiet in (("call-ended", 15), ("silence", 300), ("calendar-event-ended", 60)):
            for duration, expected in ((quiet + 299, True), (quiet + 300, False)):
                self.assertEqual(self.archive._short_automatic({"recording_trigger": "mic-activity",
                                                               "stop_reason": reason, "duration_seconds": duration}), expected)

    def test_window_stop_excludes_absence_and_actual_countdown(self):
        for elapsed in (None, 5, 120):
            meta = {"trigger": "mic-activity", "stop_reason": "call-window-closed"}
            if elapsed is not None:
                meta["countdown_elapsed_seconds"] = elapsed
            minimum = 300 + 8 + (120 if elapsed is None else elapsed)
            for duration, short in ((minimum - 1, True), (minimum, False)):
                detail = self.archive._capture_fields({}, {"meta": meta, "duration_seconds": duration})
                self.assertEqual(self.archive._short_automatic(detail), short)

    def test_silence_wait_is_read_in_seconds_and_old_minutes_still_count(self):
        for auto in ({"silence_stop_seconds": 120}, {"silence_stop_minutes": 2},
                     {"silence_stop_seconds": 120, "silence_stop_minutes": 9}):
            (self.config / "config.json").write_text(json.dumps({"auto_record": auto}))
            for duration, expected in ((419, True), (420, False)):
                self.assertEqual(self.archive._short_automatic({"recording_trigger": "mic-activity",
                                                               "stop_reason": "silence", "duration_seconds": duration}), expected)

    def test_runtime_configuration_and_invalid_values(self):
        for value, expected in ((600, True), (60, False), ("bad", True), (-1, True), (True, True)):
            (self.config / "config.json").write_text(json.dumps({"auto_record": {"min_duration_seconds": value}}))
            self.assertEqual(self.archive._short_automatic({"recording_trigger": "mic-activity",
                                                           "duration_seconds": 120}), expected)

    def test_discarded_native_session_cannot_reappear_from_transcript(self):
        directory = self.recordings / "fixture"
        directory.mkdir()
        started = "2026-10-02T10:00:00Z"
        marker = directory / ".recording.json"
        marker.write_text(json.dumps({"trigger": "mic-activity", "started": started}))
        transcript = {"meeting_id": "fixture", "started_at": started, "recording_dir": str(directory),
                      "status": "recording", "latest_at": "2026-10-02T10:01:00Z",
                      "segments": [{"timestamp": "2026-10-02T10:01:00Z", "text": "Synthetic dictation"}]}
        self.archive.sync_transcript(transcript)
        self.assertEqual(self.archive.detail("fixture")["recording_trigger"], "mic-activity")
        marker.unlink()
        directory.rmdir()
        self.archive.sync_transcript({**transcript, "status": "finished"})
        self.assertEqual(self.archive.list_meetings(), [])
        self.assertFalse(self.archive.needs_report("fixture"))
        self.assertEqual(len(self.archive.detail("fixture")["transcript"]), 1)

    def discarded(self, identity, trigger="", **changes):
        ended = datetime.now(timezone.utc) - timedelta(weeks=2)
        self.archive._final_wait_since = ended - timedelta(days=1)
        path = self.archive.archive_root / identity / "meeting.json"
        path.parent.mkdir()
        path.write_text(json.dumps({
            "meeting_id": identity, "meeting": identity, "recording_dir": str(self.recordings / identity),
            "recording_trigger": trigger, "status": "finished", "segments": [],
            "started_at": (ended - timedelta(seconds=18)).isoformat(), "updated_at": ended.isoformat(), **changes,
        }))
        return path

    def test_discarded_empty_history_is_hidden_without_changing_the_archive(self):
        for trigger in ("", "manual"):
            identity = trigger or "unknown"
            path = self.discarded(identity, trigger)
            original = path.read_bytes()
            detail = self.archive.detail(identity)
            self.assertTrue(detail["recording_discarded"])
            self.assertIsNone(detail["final_wait"])
            self.assertTrue(self.archive._short_automatic(self.archive.report_detail(identity)))
            self.assertEqual(self.archive.list_meetings(), [])
            self.assertEqual(self.archive.delivery_health()["undelivered"], [])
            self.assertEqual(path.read_bytes(), original)

    def test_discarded_blank_text_does_not_reach_library_or_export(self):
        import library_ask
        import markdown_export

        self.discarded("blank", segments=[{"text": " "}])
        (self.config / "journal.json").write_text(json.dumps({"items": [
            {"meeting_id": "blank", "category": "FACT", "text": "Synthetic highlight"}]}))
        self.assertTrue(library_ask.ask(self.archive, self.fail, "highlight")["empty"])
        self.assertIsNone(markdown_export.copy_meeting(self.archive, "blank", str(self.root)))

    def test_discarded_with_content_or_offline_disk_stays_visible(self):
        self.discarded("words", segments=[{"text": "Hi"}])
        for identity, filename in (("note", "journal.json"), ("recovered", "journal-recovered.json")):
            self.discarded(identity, "manual")
            (self.config / filename).write_text(json.dumps({"items": [
                {"meeting_id": identity, "source": "user_note", "category": "NOTE", "text": "Remember"}]}))
        self.discarded("offline", recording_dir=str(self.root / "offline" / "call"))
        self.discarded("split", explicit_boundary=True)
        for identity, filename, data in (("sent", "report.json", {"mail_status": "sent"}),
                                         ("draft", "report.json", {"html": "index.html"}),
                                         ("receipt", "delivery-receipts.json", {"drive_status": "uploaded"})):
            self.discarded(identity, "manual")
            folder = self.archive.reports_root / identity
            folder.mkdir()
            (folder / filename).write_text(json.dumps(data))
        rows = {item["meeting_id"]: item["final_wait"] for item in self.archive.list_meetings()}
        self.assertEqual(set(rows), {"words", "note", "recovered", "offline", "split", "sent", "draft", "receipt"})
        self.assertFalse(any(wait and wait["state"] == "retrying" for wait in rows.values()))
        self.assertEqual(rows["words"], {"state": "missing", "reason": "final_transcript"})
        # The recorder threw the 18 seconds away itself: kept in the library, not a delivery problem.
        self.assertEqual(self.archive.delivery_health()["undelivered"], [])
        self.assertEqual(self.archive.final_retries_due(), [])

    def test_only_a_long_or_manual_call_without_its_recording_is_a_delivery_problem(self):
        began = (datetime.now(timezone.utc) - timedelta(weeks=2, minutes=40)).isoformat()
        words = {"segments": [{"text": "Hi"}]}
        self.discarded("short", **words)
        self.discarded("manual", "manual", **words)
        self.discarded("long", started_at=began, **words)
        self.assertEqual({item["meeting_id"] for item in self.archive.delivery_health()["undelivered"]},
                         {"manual", "long"})

    def test_short_raw_auto_session_is_hidden_without_deleting_audio(self):
        directory = self.recordings / "raw"
        directory.mkdir()
        audio = directory / "mic.caf"
        audio.write_bytes(b"fixture")
        (directory / "meta.json").write_text(json.dumps({"trigger": "mic-activity", "duration_seconds": 120,
                                                         "files": {"mic": "mic.caf"}}))
        self.assertEqual(self.archive.list_meetings(), [])
        self.assertTrue(audio.exists())

    def test_short_auto_delivery_is_blocked_and_long_merged_call_survives(self):
        ended = datetime.now(timezone.utc) - timedelta(minutes=5)
        detail = {"recording_trigger": "mic-activity", "duration_seconds": 120, "status": "finished",
                  "started_at": (ended - timedelta(seconds=120)).isoformat(), "ended_at": ended.isoformat()}
        self.assertFalse(self.archive._ready_for_delivery(detail))
        merged = {**detail, "duration_seconds": 3600, "recording_discarded": True,
                  "source_meeting_ids": ["long", "short"]}
        self.assertFalse(self.archive._short_automatic(merged))


class SilentRecordingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.config = root / "config"
        self.config.mkdir()
        self.folder = root / "recordings" / "call"
        self.folder.mkdir(parents=True)
        self.archive = MeetingArchive(self.folder.parent, root / "archive", root / "reports", self.config)
        self.path = self.archive.archive_root / "id" / "meeting.json"
        self.reports = self.archive.reports_root / "id"
        self.reports.mkdir()
        self.trash = root / "Trash"
        self.trash.mkdir()
        self.move = self.enterContext(patch("archive._trash_recording", side_effect=lambda p: p.rename(self.trash / p.name)))
        self.enterContext(patch("archive.sys.platform", "darwin"))
        start = datetime.now(timezone.utc) - timedelta(hours=2)
        self.meta = {"meeting_id": "id", "started": start.isoformat(), "ended": (start + timedelta(seconds=16)).isoformat(),
                     "files": {"mic": "mic.caf", "system": "system.caf"}, "trigger": "manual",
                     "transcription_input": "per-track"}
        self.final = {"engine": "fixture", "segments": [], "empty_tracks_for": "id"}
        for name in self.meta["files"].values():
            (self.folder / name).write_bytes(b"fixture")
        (self.folder / "meta.json").write_text(json.dumps(self.meta))
        (self.folder / "transcript.json").write_text(json.dumps(self.final))
        self.live = {"meeting_id": "id", "started_at": self.meta["started"], "updated_at": self.meta["ended"],
                     "status": "finished", "segments": [], "capture_warnings": [], "recording_dir": str(self.folder)}
        self.archive.sync_transcript(self.live)

    def safe(self, **changes):
        return self.archive._silent_safe_to_remove(self.path, {**self.live, **changes}, self.folder)

    def restart(self):
        self.archive = MeetingArchive(self.folder.parent, self.archive.archive_root, self.archive.reports_root, self.config)
        self.archive.sync_transcript(self.live)
        self.archive.finalize_history()

    def test_short_and_long_silence_cancel_all_queues_and_stay_gone(self):
        self.assertTrue(self.safe())
        (self.folder / "meta.json").write_text(json.dumps({**self.meta, "ended": (
            datetime.fromisoformat(self.meta["started"]) + timedelta(minutes=30)).isoformat()}))
        (self.config / "delivery.json").write_text(json.dumps({
            "email_enabled": True, "drive_enabled": True, "telegram_enabled": True,
            "twenty_enabled": True, "twenty_url": "https://crm.example.test", "twenty_key_saved": True}))
        (self.reports / "report.json").write_text(json.dumps({
            "generated_at": self.meta["ended"], "mail_status": "pending", "drive_status": "pending",
            "telegram_status": "pending", "twenty_status": "needs_choice"}))
        (self.reports / "report-failure.json").write_text('{"attempts": 1}')
        self.archive.after.blocked("id", None)
        self.assertEqual(self.archive.check_delivery_health()["channels"]["twenty"]["action_required"], 1)
        self.archive.finalize_history()
        self.assertEqual(self.archive.after.due(), set())
        self.assertFalse(self.reports.exists())
        self.assertEqual((self.trash / "call" / "mic.caf").read_bytes(), b"fixture")
        self.restart()
        self.move.assert_called_once_with(self.folder)
        self.assertIsNone(self.archive.detail("id"))
        self.assertEqual(self.archive.list_meetings(), [])
        self.assertEqual(self.archive.final_retries_due(), [])
        self.assertFalse(self.archive.create_due_report("id"))
        self.assertEqual(self.archive.retry_pending_deliveries(), 0)
        health = self.archive.delivery_health()
        self.assertEqual((health["issue_count"], health["undelivered"], health["notifications"]), (0, [], []))

    def test_restart_after_move_before_archive_update(self):
        def interrupted(folder):
            folder.rename(self.trash / folder.name)
            raise SystemExit
        self.move.side_effect = interrupted
        with self.assertRaises(SystemExit):
            self.archive.finalize_history()
        self.restart()
        self.assertEqual(self.archive.list_meetings(), [])
        self.move.assert_called_once()

    def test_restart_cancels_recreated_jobs_without_overwriting_previous_cancellation(self):
        (self.reports / "report.json").write_text('{"mail_status":"pending"}')
        self.move.side_effect = SystemExit
        with self.assertRaises(SystemExit):
            self.archive.finalize_history()
        self.reports.mkdir()
        (self.reports / "report.json").write_text('{"twenty_status":"needs_choice"}')
        self.move.side_effect = lambda p: p.rename(self.trash / p.name)
        self.restart()
        self.assertFalse(self.reports.exists())
        self.assertTrue((self.trash / "call").is_dir())
        self.assertEqual((self.path.parent / "cancelled-report" / "report.json").read_text(),
                         '{"mail_status":"pending"}')

    def test_restart_before_move_rechecks_the_recording(self):
        self.move.side_effect = SystemExit
        with self.assertRaises(SystemExit):
            self.archive.finalize_history()
        self.move.side_effect = lambda p: p.rename(self.trash / p.name)
        (self.folder / ".transcribing.json").touch()
        self.restart()
        self.assertTrue(self.folder.exists())
        (self.folder / ".transcribing.json").unlink()
        self.restart()
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.archive.list_meetings(), [])

    def test_an_inferred_stop_or_shared_folder_is_not_enough(self):
        self.archive.sync_transcript({**self.live, "status": "recording"})
        self.archive.finalize_history()
        self.archive.finalize_history()
        self.move.assert_not_called()
        self.archive.sync_transcript(self.live)
        self.archive.sync_transcript({**self.live, "meeting_id": "another"})
        self.archive.finalize_history()
        self.move.assert_not_called()

    def test_unsupported_platform_keeps_the_recording(self):
        with patch("archive.sys.platform", "win32"):
            self.archive.finalize_history()
        self.move.assert_not_called()
        self.assertTrue(self.folder.exists())

    def test_unavailable_trash_keeps_audio_without_retry_or_wait(self):
        self.move.side_effect = PermissionError()
        self.archive.finalize_history()
        self.restart()
        self.move.assert_called_once()
        self.assertTrue((self.folder / "mic.caf").is_file())
        self.assertTrue(self.archive.silence_handled("id"))
        self.assertIsNone(self.archive.detail("id")["final_wait"])
        self.assertEqual(len(self.archive.list_meetings()), 1)
        self.assertEqual(self.archive.final_retries_due(), [])

    def test_pending_failed_or_ambiguous_final_is_kept(self):
        final = self.folder / "transcript.json"
        final.unlink()
        self.assertFalse(self.safe())
        for result in ({}, {"engine": "fixture", "segments": []}, {**self.final, "empty_tracks_for": "other"},
                       {**self.final, "segments": [{"text": "words"}]}, {**self.final, "segments": [{}]}):
            with self.subTest(result=result):
                final.write_text(json.dumps(result))
                self.assertFalse(self.safe())

    def test_old_recording_and_capture_faults_are_kept(self):
        for change in ({"meeting_id": None}, {"started": self.meta["ended"]}, {"ended": None}, {"transcription_input": "mixed"},
                       {"transcription_failed": "timeout"}, {"transcription_failed": "No speech was recognized"},
                       {"transcription_failed": "no_audio_captured"}, {"transcription_deferred": {"kind": "network"}},
                       {"mic_start": "denied"}, {"far_end_cause": "system_audio_permission"},
                       {"stalled_tracks": ["mic"]}, {"capture_problems": ["far_end_not_recorded"]},
                       {"files": {"mic": "mic.caf"}}):
            with self.subTest(change=change):
                (self.folder / "meta.json").write_text(json.dumps({**self.meta, **change}))
                self.archive.finalize_history()
                self.move.assert_not_called()

    def test_active_shared_warned_or_nonempty_is_kept(self):
        for change in ({"status": "recording"}, {"status": "paused"}, {"explicit_boundary": True},
                       {"segments": [{"text": "live"}]}, {"capture_warnings": [{"reason": "system-audio-lost"}]}):
            with self.subTest(change=change):
                self.assertFalse(self.safe(**change))
        for name in (".recording.json", ".transcribing.json"):
            marker = self.folder / name
            marker.touch()
            self.assertFalse(self.safe())
            marker.unlink()
        track = self.folder / "system.caf"
        track.write_bytes(b"")
        self.assertFalse(self.safe())
        track.unlink()
        self.assertFalse(self.safe())
        track.symlink_to(self.folder / "mic.caf")
        self.assertFalse(self.safe())

    def test_notes_and_unreadable_journal_are_kept(self):
        journal = self.config / "journal.json"
        for content in ('{"items":[{"category":"NOTE","source":"user_note","meeting_id":"id","text":"Keep"}]}', '{'):
            journal.write_text(content)
            self.archive.finalize_history()
            self.move.assert_not_called()

    def test_delivered_or_uncertain_is_kept_even_if_only_receipt_survived(self):
        for name in ("after.json", "cloud.json"):
            path = self.reports / name
            path.write_text("{}")
            self.assertFalse(self.safe())
            path.unlink()
        for filename in ("report.json", "delivery-receipts.json"):
            path = self.reports / filename
            for record in ({"mail_status": "sent"}, {"telegram_status": "sent"}, {"drive_status": "uploaded"},
                           {"twenty_status": "sent"}, {"mail_status": "unknown"}, {"twenty_note_id": "saved"}):
                with self.subTest(filename=filename, record=record):
                    path.write_text(json.dumps(record))
                    self.assertFalse(self.safe())
            path.write_text("{")
            self.assertFalse(self.safe())
            path.unlink()


if __name__ == "__main__":
    unittest.main()
