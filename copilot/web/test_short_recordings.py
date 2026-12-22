import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
