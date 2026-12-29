import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server


class CanonicalTranscriptTests(unittest.TestCase):
    def test_silent_mic_final_does_not_restore_live_words_in_report_or_talk_share(self):
        from teleprompter import talk_share

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        recording = root / "recordings" / "fixture"
        recording.mkdir(parents=True)
        archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
        started = "2026-10-16T09:00:00Z"
        (recording / "meta.json").write_text(json.dumps({"started": started}))
        mic = {"source": "microphone", "timestamp": started, "end_timestamp": "2026-10-16T09:00:01Z",
               "text": "phantom"}
        remote = {"source": "system", "timestamp": started, "text": "Вопрос"}
        for index, others in enumerate([[], [remote]]):
            meeting = f"synthetic-{index}"
            live = {"version": 1, "source": "fixture", "meeting_id": meeting, "status": "finished", "started_at": started,
                    "updated_at": started, "recording_dir": str(recording), "remote_attendees": ["Guest"],
                    "segments": [mic, *others]}
            path = root / "live.json"
            path.write_text(json.dumps(live))
            archive.sync_transcript(live)
            final = {"engine": "fixture", "segments": []}
            target = recording / "transcript.json"
            for value in [None, [], [[0, 0]], [[-1, 1000]], [[True, 1000]], ["invalid"]]:
                target.write_text(json.dumps(dict(final, quiet_mic_ranges_ms=value)))
                self.assertIsNone(server.canonical_segments(live))
            target.write_text(json.dumps(dict(final, quiet_mic_ranges_ms=[[0, 1000]])))
            replies = [dict(mic, text="yes", end_timestamp="2026-10-16T09:00:01.001Z"),
                       dict(mic, text="da", end_timestamp="unknown"),
                       {"source": "microphone", "timestamp": started, "text": "да"}]
            self.assertEqual(server.canonical_segments(dict(live, segments=[mic, *replies])), replies)
            with patch.object(server, "capture_mentions"), patch.object(server, "RECOVERED_TRANSCRIPTS_ROOT", root):
                bridge = server.TranscriptState(path)
                bridge.refresh()
                self.assertEqual(bridge.snapshot()["meeting_id"], meeting)
                lines = bridge.snapshot()["segments"]
                self.assertEqual([s["text"] for s in lines], [s["text"] for s in others])
                self.assertEqual(talk_share(lines, server.datetime.fromisoformat(started).timestamp()), 0)
            self.assertTrue(archive.import_final_transcript(live))
            archive.sync_transcript(live)
            detail = archive.report_detail(meeting)
            self.assertEqual([s["text"] for s in detail["transcript"]], [s["text"] for s in others])
            self.assertNotIn("phantom", archive._report_html(detail, []))

    def test_a_finished_report_does_not_change_on_replay(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
        start = "2026-10-16T09:00:00Z"
        old = {"meeting_id": "m", "status": "finished", "meeting": "Talk", "started_at": start,
               "updated_at": "2026-10-16T09:10:00Z", "final_transcript": "old",
               "capture_warnings": [{"reason": "system-audio-lost", "started_at": start}],
               "segments": [{"source": "system", "timestamp": start, "text": "Hello"}]}
        path = root / "archive/m/meeting.json"
        server._atomic_json(path, old)
        server._atomic_json(root / "frames.json", {"items": [
            {"meeting_id": "m", "window_title": "Ana Ruiz's Personal Meeting Room"}]})
        meta = root / "reports/m/report.json"
        server._atomic_json(meta, {"html": "index.html", "source_signature": "old"})
        detail = archive.report_detail("m")
        detail["transcript"][0].update(speaker="Ana Ruiz", speaker_confidence="zoom-room-host")
        signature = archive.source_signature(detail)
        server._atomic_json(meta, {"html": "index.html", "source_signature": signature})
        before = path.read_bytes()
        archive.sync_transcript({k: v for k, v in old.items() if k != "final_transcript"})
        self.assertEqual(before, path.read_bytes())
        self.assertEqual(archive.source_signature(archive.report_detail("m")), signature)

    def test_lost_system_audio_cannot_be_named_from_an_invitation_or_room_title(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        start = "2026-10-16T09:00:00Z"
        (root / "meta.json").write_text(json.dumps({"started": start}))
        (root / "transcript.json").write_text(json.dumps({"engine": "fixture", "segments": [
            {"speaker": "them", "start_ms": 1000, "end_ms": 2000, "text": "Hello"}]}))
        snapshot = {"meeting_id": "m", "status": "finished", "started_at": start, "recording_dir": str(root),
                    "capture_warnings": [{"reason": "system-audio-lost", "started_at": start}],
                    "remote_attendees": ["Ana Ruiz"]}
        with self.subTest("invite"):
            self.assertFalse(server.canonical_segments(snapshot)[0].get("speaker"))
        with self.subTest("host"):
            detail = dict(snapshot, frames=[{"window_title": "Ana Ruiz's Personal Meeting Room"}],
                          transcript=[{"source": "system", "timestamp": start}])
            server.MeetingArchive._name_zoom_host(detail)
            self.assertFalse(detail["transcript"][0].get("speaker"))
        with self.subTest("archive"):
            archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
            archive.sync_transcript(dict(snapshot, segments=[{"source": "system", "timestamp": start,
                "speaker": "Ana Ruiz", "speaker_confidence": "calendar-one-on-one", "text": "Hello"}]))
            detail = archive.report_detail("m")
            self.assertEqual(detail["transcript"][0]["speaker_id"], "unassigned")
            self.assertNotIn("<strong>Ana Ruiz</strong>", archive._report_html(detail, []).split('class="utterance"')[-1])

    def test_missing_live_end_does_not_assign_a_voice_across_a_recognition_gap(self):
        from canonical_transcript import canonical_segments
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            started = "2026-10-16T09:00:00Z"
            (root / "meta.json").write_text(json.dumps({"started": started}))
            (root / "transcript.json").write_text(json.dumps({"engine": "parakeet", "segments": [
                {"speaker": "them", "start_ms": 6000, "end_ms": 8000, "text": "Covered voice"},
                {"speaker": "them", "start_ms": 60000, "end_ms": 70000, "text": "Unobserved later voice"}]}))
            payload = {"status": "finished", "started_at": started, "recording_dir": directory,
                       "segments": [{"source": "system", "timestamp": "2026-10-16T09:00:05Z",
                                     "voice_id": "remote-1"}]}
            segments = canonical_segments(payload)
            self.assertNotIn("voice_id", segments[0])
            self.assertNotIn("voice_id", segments[1])

    def test_one_malformed_line_is_skipped_not_the_whole_transcript(self):
        """User report 2026-12-10: one line without usable timing or with an unknown label lost the transcript."""
        from canonical_transcript import canonical_segments
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            started = "2026-10-16T09:00:00Z"
            (root / "meta.json").write_text(json.dumps({"started": started}))
            good = [{"speaker": "me", "start_ms": i * 1000, "end_ms": i * 1000 + 500, "text": f"Line {i}"} for i in range(60)]
            bad = [{"speaker": "narrator", "start_ms": 0, "end_ms": 1, "text": "?"},
                   {"speaker": "them", "start_ms": None, "end_ms": 5, "text": "no time"}]
            payload = {"status": "finished", "started_at": started, "recording_dir": directory, "segments": []}
            (root / "transcript.json").write_text(json.dumps({"engine": "parakeet", "segments": good + bad}))
            self.assertEqual(len(canonical_segments(payload)), 60)
            (root / "transcript.json").write_text(json.dumps({"engine": "parakeet", "segments": good[:5] + bad * 30}))
            self.assertIsNone(canonical_segments(payload))  # mostly malformed: not read

    def test_recorder_names_reach_far_end_lines(self):
        from canonical_transcript import canonical_segments
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            started = "2026-10-16T09:00:00Z"
            (root / "meta.json").write_text(json.dumps({"started": started}))
            (root / "transcript.json").write_text(json.dumps({"engine": "parakeet", "segments": [
                {"speaker": "me", "start_ms": 0, "end_ms": 1000, "text": "Hello"},
                {"speaker": "them A", "start_ms": 2000, "end_ms": 3000, "text": "Hi"},
                {"speaker": "them B", "start_ms": 4000, "end_ms": 5000, "text": "Hey"}]}))
            (root / "speakers.json").write_text(json.dumps({"speakers": {
                "me": {"name": "Owner", "source": "config"},
                "them A": {"name": "Alice Example", "source": "model", "confidence": "high"},
                "them B": {"name": "Bob Guess", "source": "model", "confidence": "medium"}}}))
            payload = {"status": "finished", "started_at": started, "recording_dir": directory, "segments": []}
            segments = canonical_segments(payload)
            self.assertEqual([s.get("speaker") for s in segments], [None, "Alice Example", None])
            self.assertEqual(segments[1]["speaker_confidence"], "recorder-naming")

    def test_one_invited_person_names_the_one_far_voice(self):
        from canonical_transcript import canonical_segments
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            started = "2026-10-16T09:00:00Z"
            (root / "meta.json").write_text(json.dumps({"started": started}))

            def final(far, invited):
                (root / "transcript.json").write_text(json.dumps({"engine": "parakeet", "segments": [
                    {"speaker": "me", "start_ms": 0, "end_ms": 1000, "text": "Hello"},
                    *({"speaker": label, "start_ms": 2000 + i, "end_ms": 3000 + i, "text": "Hi"}
                      for i, label in enumerate(far))]}))
                return [s.get("speaker") for s in canonical_segments({
                    "status": "finished", "started_at": started, "recording_dir": directory,
                    "segments": [], "remote_attendees": invited})]

            self.assertEqual(final(["them", "them"], ["Alice Example"]), [None, "Alice Example", "Alice Example"])
            self.assertEqual(final(["them A", "them B"], ["Alice Example"]), [None, None, None])
            self.assertEqual(final(["them"], ["Alice Example", "Bob Example"]), [None, None])
            self.assertEqual(final(["them"], ["alice@example.com"]), [None, None])
            # One far-end track, but the live transcript heard two voices: two people.
            (root / "transcript.json").write_text(json.dumps({"engine": "parakeet", "segments": [
                {"speaker": "them", "start_ms": 2000, "end_ms": 4000, "text": "First"},
                {"speaker": "them", "start_ms": 6000, "end_ms": 8000, "text": "Second"}]}))
            two = canonical_segments({"status": "finished", "started_at": started, "recording_dir": directory,
                                      "remote_attendees": ["Alice Example"], "segments": [
                                          {"source": "system", "timestamp": "2026-10-16T09:00:01Z",
                                           "end_timestamp": "2026-10-16T09:00:05Z", "voice_id": "remote-1"},
                                          {"source": "system", "timestamp": "2026-10-16T09:00:05Z",
                                           "end_timestamp": "2026-10-16T09:00:09Z", "voice_id": "remote-2"}]})
            self.assertEqual([s.get("speaker") for s in two], [None, None])
            (root / "speakers.json").write_text(json.dumps({"speakers": {
                "them": {"name": "Carol Example", "source": "manual"}}}))
            self.assertEqual(final(["them"], ["Alice Example"]), [None, "Carol Example"])

    def test_per_track_final_keeps_unambiguous_live_remote_voices(self):
        from canonical_transcript import canonical_segments
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            started = "2026-10-16T09:00:00Z"
            (root / "meta.json").write_text(json.dumps({"started": started}))
            (root / "transcript.json").write_text(json.dumps({"engine": "parakeet", "segments": [
                {"speaker": "them", "start_ms": 2000, "end_ms": 4000, "text": "First speaker"},
                {"speaker": "them", "start_ms": 6000, "end_ms": 8000, "text": "Second speaker"}]}))
            payload = {"status": "finished", "started_at": started, "recording_dir": directory,
                       "segments": [
                           {"source": "system", "timestamp": "2026-10-16T09:00:01Z",
                            "end_timestamp": "2026-10-16T09:00:05Z", "voice_id": "remote-2"},
                           {"source": "system", "timestamp": "2026-10-16T09:00:05Z",
                            "end_timestamp": "2026-10-16T09:00:09Z", "voice_id": "remote-1"}]}
            self.assertEqual([s.get("voice_id") for s in canonical_segments(payload)], ["remote-2", "remote-1"])

    def test_final_arriving_during_refresh_is_not_cached_as_already_read(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            live = root / "live.json"
            started = "2026-10-16T09:00:00Z"
            live.write_text(json.dumps({"version": 1, "source": "test", "meeting_id": "synthetic-race",
                "status": "finished", "started_at": started, "recording_dir": directory,
                "segments": [{"source": "microphone", "timestamp": started, "text": "Live"}]}))
            (root / "meta.json").write_text(json.dumps({"started": started}))
            def arriving_after_read(payload):
                (root / "transcript.json").write_text(json.dumps({"engine": "parakeet", "segments": [
                    {"speaker": "me", "start_ms": 0, "end_ms": 1000, "text": "Final"}]}))
                return None
            with patch.object(server, "capture_mentions"), patch.object(server, "RECOVERED_TRANSCRIPTS_ROOT", root):
                bridge = server.TranscriptState(live)
                with patch.object(server, "canonical_segments", side_effect=arriving_after_read):
                    bridge.refresh()
                self.assertEqual(bridge.snapshot()["segments"][0]["text"], "Live")
                bridge.refresh()
                self.assertEqual(bridge.snapshot()["segments"][0]["text"], "Final")

    def test_late_final_transcript_replaces_live_gibberish_without_live_rewrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            recording = root / "recording"
            recording.mkdir()
            live = root / "live.json"
            payload = {"version": 1, "source": "test", "meeting_id": "synthetic-en",
                       "status": "finished", "started_at": "2026-10-16T09:00:00Z",
                       "recording_dir": str(recording), "segments": [
                           {"source": "microphone", "timestamp": "2026-10-16T09:00:01Z",
                            "text": "ошибочное распознавание"}]}
            live.write_text(json.dumps(payload))
            (recording / "meta.json").write_text(json.dumps({"started": payload["started_at"]}))
            with patch.object(server, "capture_mentions"), patch.object(server, "RECOVERED_TRANSCRIPTS_ROOT", root):
                bridge = server.TranscriptState(live)
                bridge.refresh()
                self.assertEqual(bridge.snapshot()["segments"][0]["text"], "ошибочное распознавание")
                final = {"engine": "parakeet", "segments": [
                    {"speaker": "me", "start_ms": 1000, "end_ms": 2000, "text": "The project is on track."},
                    {"speaker": "them A", "start_ms": 2500, "end_ms": 4000, "text": "Let us review the schedule."}]}
                (recording / "transcript.json").write_text(json.dumps(final))
                bridge.refresh()
                segments = bridge.snapshot()["segments"]
                self.assertEqual([s["text"] for s in segments], ["The project is on track.", "Let us review the schedule."])
                self.assertEqual([s["source"] for s in segments], ["microphone", "system"])
                self.assertEqual(segments[1]["timestamp"], "2026-10-16T09:00:02.500+00:00")
                self.assertEqual(segments[1]["end_timestamp"], "2026-10-16T09:00:04+00:00")
                self.assertEqual(segments[1]["voice_id"], "remote-1")
                revision = bridge.snapshot()["revision"]
                bridge.refresh()
                self.assertEqual(bridge.snapshot()["revision"], revision)
                self.assertEqual(json.loads(live.read_text()), payload)

    def test_active_mismatched_or_invalid_final_never_replaces_live(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            live = root / "live.json"
            canonical = root / "transcript.json"
            payload = {"version": 1, "source": "test", "meeting_id": "synthetic-en",
                       "status": "recording", "started_at": "2026-10-16T09:00:00Z",
                       "recording_dir": str(root), "segments": [
                           {"source": "system", "timestamp": "2026-10-16T09:00:01Z", "text": "Live speech"}]}
            final = {"engine": "parakeet", "segments": [
                {"speaker": "me", "start_ms": 0, "end_ms": 1000, "text": "Different speech"}]}
            for status, started, content in [
                ("recording", payload["started_at"], json.dumps(final)),
                ("finished", "2026-10-15T09:00:00Z", json.dumps(final)),
                ("finished", payload["started_at"], "{unfinished"),
                ("finished", payload["started_at"], json.dumps({"segments": []})),
            ]:
                with self.subTest(status=status, started=started, content=content):
                    payload["status"] = status
                    live.write_text(json.dumps(payload))
                    canonical.write_text(content)
                    (root / "meta.json").write_text(json.dumps({"started": started}))
                    with patch.object(server, "capture_mentions"), patch.object(server, "RECOVERED_TRANSCRIPTS_ROOT", root):
                        bridge = server.TranscriptState(live)
                        bridge.refresh()
                        self.assertEqual([s["text"] for s in bridge.snapshot()["segments"]], ["Live speech"])


class InviteLookupTests(unittest.TestCase):
    """The live call takes its invitees from the calendar when the recorder sent none (MEETONTRACK-197)."""

    def test_invitees_fill_the_current_call_and_a_failed_read_is_retried(self):
        from calendar_meetings import CalendarUnavailable

        class Calendar:
            answer = ["Alice Example"]

            def attendees_at(self, started_at, link):
                if self.answer is None:
                    raise CalendarUnavailable()
                return self.answer

        state = server.TranscriptState()
        state.meeting_id = "call-1"
        state._invited["call-1"] = []
        with patch.object(server.PLANS, "calendar", Calendar()) as calendar:
            state._invite("call-1", "2026-10-16T09:00:00Z", "")
            self.assertEqual(state.remote_attendees, ["Alice Example"])
            calendar.answer = None
            state._invite("call-2", "2026-10-16T09:00:00Z", "")
            self.assertNotIn("call-2", state._invited)
