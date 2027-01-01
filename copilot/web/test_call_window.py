"""Synthetic recorder exports through the local transcript and speaker editor."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import server
import mcp_server
import teleprompter
from canonical_transcript import canonical_segments


class CallWindowTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.frames = server.MeetingFrames(self.root / "frames.json")
        self.archive = server.MeetingArchive(self.root / "recordings", self.root / "archive",
                                             self.root / "reports", self.root, transcript_annotator=self.frames.annotate)
        self.start = "2026-10-16T09:00:00Z"
        self.payload = {"version": 1, "source": "meeting-copilot", "meeting_id": "sample", "meeting": "Example",
                        "started_at": self.start, "updated_at": self.start, "status": "recording",
                        "remote_attendees": ["Guest A", "Guest B"], "segments": [
                            {"source": "system", "timestamp": f"2026-10-16T09:00:0{i}Z", "voice_id": "remote-1",
                             "text": "Test words", "speaker": name, "speaker_confidence": "call-window"}
                            for i, name in enumerate(["Ira Moss", "Uma Pine"])]}

    def test_live_names_are_per_turn_and_never_rename_the_voice(self):
        path = self.root / "live.json"
        path.write_text(json.dumps(self.payload))
        bridge = server.TranscriptState(path)
        with patch.object(server, "capture_mentions"), patch.object(server, "RECOVERED_TRANSCRIPTS_ROOT", self.root):
            bridge.refresh()
        raw = bridge.snapshot()
        raw["segments"].append({"source": "system", "timestamp": "2026-10-16T09:01:05Z",
                                "text": "Other words", "voice_id": "remote-1"})
        self.frames.items = [{"meeting_id": "sample", "captured_at": line["timestamp"],
                              "speaker": "Fallback", "speaker_confidence": "visual-active-speaker"}
                             for line in raw["segments"]]
        local = self.archive.annotate_speakers(self.frames.annotate(raw))
        self.assertEqual([s["speaker_label"] for s in local["segments"]], ["Ira Moss", "Uma Pine", "Fallback"])
        self.assertEqual(len(local["speakers"]), 3)
        self.archive.sync_transcript(local)
        self.archive.speaker_edits.rename(local, local["segments"][0]["speaker_id"], "Typed")
        after = self.archive.annotate_speakers(self.frames.annotate(raw))
        self.assertEqual([s["speaker_label"] for s in after["segments"]], ["Typed", "Uma Pine", "Fallback"])

    def test_final_import_and_a_later_manual_edit(self):
        recording = self.root / "recordings" / "sample"
        recording.mkdir(parents=True)
        (recording / "meta.json").write_text(json.dumps({"started": self.start}))
        (recording / "transcript.json").write_text(json.dumps({"engine": "test", "segments": [
            {"speaker": label, "start_ms": i * 1000, "end_ms": i * 1000 + 500, "text": "New words"}
            for i, label in enumerate(["them", "them", "me", "them A", "them B"])]}))
        names = {"speakers": {"them A": {"name": "Typed", "source": "manual"},
                              "them B": {"name": "Fallback", "source": "model", "confidence": "high"}},
                 "callWindowLines": {"them:0:500": "Ira Moss", "them:1000:1500": "Uma Pine",
                                     "me:2000:2500": "Wrong", "them A:3000:3500": "Wrong",
                                     "them B:4000:4555": "Wrong"}}
        (recording / "speakers.json").write_text(json.dumps(names))
        final = dict(self.payload, recording_dir=str(recording), status="finished")
        self.archive.sync_transcript(final)
        self.assertTrue(self.archive.import_final_transcript(final))
        local = self.archive.detail("sample")
        self.assertEqual([s.get("speaker") for s in local["transcript"]],
                         ["Ira Moss", "Uma Pine", None, "Typed", "Fallback"])
        path = self.root / "live.json"
        path.write_text(json.dumps(final))
        bridge = server.TranscriptState(path)
        with patch.object(server, "capture_mentions"), patch.object(server, "RECOVERED_TRANSCRIPTS_ROOT", self.root):
            bridge.refresh()
            self.assertEqual(bridge.snapshot()["segments"][0]["speaker"], "Ira Moss")
            names["speakers"]["them"] = {"name": "Corrected", "source": "manual"}
            (recording / "speakers.json").write_text(json.dumps(names))
            bridge.refresh()
            self.assertEqual(bridge.snapshot()["segments"][0]["speaker"], "Corrected")
        # Lost far-end audio drops a window name, never a name typed by a person (MEETONTRACK-208).
        gap = {"reason": "system-audio-lost", "started_at": self.start}
        lost = lambda: canonical_segments(dict(final, capture_warnings=[gap]))[0].get("speaker")
        self.assertEqual(lost(), "Corrected")
        del names["speakers"]["them"]
        (recording / "speakers.json").write_text(json.dumps(names))
        self.assertIsNone(lost())

    def test_prior_voice_rename_outranks_a_late_window_mark(self):
        earlier = dict(self.payload, segments=[{"source": "system", "timestamp": "2026-10-16T08:59:59Z",
                                                "voice_id": "remote-1", "text": "Earlier"}])
        self.archive.sync_transcript(earlier)
        self.archive.speaker_edits.rename(earlier, "remote-1", "Typed")
        current = self.archive.annotate_speakers(self.payload)
        self.assertEqual([s["speaker_label"] for s in current["segments"]], ["Typed", "Typed"])

        # Reverse the order: once the editor shows three speakers, each rename is local.
        for order in ((2, 0), (0, 2)):
            with self.subTest(order=order):
                mixed = dict(self.payload, meeting_id=f"mixed-{order[0]}",
                             segments=self.payload["segments"] + earlier["segments"])
                self.archive.sync_transcript(mixed)
                expected = ["Ira Moss", "Uma Pine", "Собеседник 1"]
                for index in order:
                    shown = self.archive.annotate_speakers(mixed)
                    target = shown["segments"][index]["speaker_id"]
                    expected[index] = "Linn Vale" if index == 2 else "Rye Ash"
                    edited = self.archive.speaker_edits.rename(mixed, target, expected[index])
                    self.assertEqual(len(edited["speakers"]), 3)
                    refreshed = self.archive.annotate_speakers(mixed)
                    self.assertEqual([s["speaker_label"] for s in refreshed["segments"]], expected)
                later = dict(earlier["segments"][0], timestamp="2026-10-16T09:00:10Z")
                fresh = self.archive.annotate_speakers(dict(mixed, segments=self.payload["segments"] + [later]))
                self.assertEqual([s["speaker_label"] for s in fresh["segments"]], expected)

    def test_final_window_name_can_change_and_be_cleared_on_identical_lines(self):
        recording = self.root / "recordings" / "sample"
        recording.mkdir(parents=True)
        (recording / "meta.json").write_text(json.dumps({"started": self.start}))
        (recording / "transcript.json").write_text(json.dumps({"engine": "test", "segments": [
            {"speaker": "them", "start_ms": i * 1000, "end_ms": i * 1000 + 500, "text": "Test words"}
            for i in range(2)]}))
        final = dict(self.payload, recording_dir=str(recording), status="finished")
        names = {"speakers": {}, "callWindowLines": {"them:0:500": "Linn Vale", "them:1000:1500": "Uma Pine"}}
        path = recording / "speakers.json"
        path.write_text(json.dumps(names))
        final["segments"] = canonical_segments(final)
        final["segments"][0]["speaker"] = "Ira Moss"
        final["segments"][1]["speaker_confidence"] = "calendar-one-on-one"
        self.archive.sync_transcript(final)
        self.assertTrue(self.archive.import_final_transcript(final))
        lines = self.archive.detail("sample")["transcript"]
        self.assertEqual([s.get("speaker") for s in lines], ["Linn Vale", "Uma Pine"])
        names["speakers"]["them"] = {"name": None, "source": "manual"}
        path.write_text(json.dumps(names))
        self.assertTrue(self.archive.import_final_transcript(dict(final, segments=lines)))
        lines = self.archive.detail("sample")["transcript"]
        self.assertEqual([s.get("speaker") for s in lines], [None, "Uma Pine"])
        self.assertEqual(lines[1]["speaker_confidence"], "calendar-one-on-one")

    def test_cleared_recorder_name_follows_final_lines_and_keeps_web_edits(self):
        for case, expected in (("clear", None), ("calendar", "Linn Vale"), ("window", "Uma Pine"), ("web", None)):
            with self.subTest(case=case):
                recording = self.root / "recordings" / case
                recording.mkdir(parents=True)
                (recording / "meta.json").write_text(json.dumps({"started": self.start}))
                (recording / "transcript.json").write_text(json.dumps({"engine": "test", "segments": [
                    {"speaker": "them", "start_ms": i * 1000, "end_ms": i * 1000 + 500, "text": "Test words"}
                    for i in range(2)]}))
                final = dict(self.payload, meeting_id=case, recording_dir=str(recording), status="finished",
                             remote_attendees=["Linn Vale"] if case == "calendar" else [])
                path = recording / "speakers.json"
                names = {"speakers": {"them": {"name": "Ira Moss", "source": "manual"}},
                         "callWindowLines": {"them:0:500": "Uma Pine"}}
                path.write_text(json.dumps(names))
                final["segments"] = canonical_segments(final)
                self.archive.sync_transcript(final)
                stored = self.archive.archive_root / case / "meeting.json"
                if case == "web":
                    snapshot = json.loads(stored.read_text())
                    self.archive.speaker_edits.assign(snapshot, [snapshot["segments"][1]["segment_id"]], name="Rye Ash")
                if case == "window":
                    del names["speakers"]["them"]
                else:
                    names["speakers"]["them"]["name"] = None
                path.write_text(json.dumps(names))
                self.assertTrue(self.archive.import_final_transcript(json.loads(stored.read_text())))
                first, second = self.archive.detail(case)["transcript"]
                self.assertEqual(first.get("speaker"), expected)
                self.assertNotEqual(first.get("speaker_identity"), "manual")
                self.assertNotEqual(first.get("speaker_confidence"), "recorder-naming")
                if case == "web":
                    self.assertEqual(second.get("speaker"), "Rye Ash")

    def test_window_names_reach_model_and_report_per_line(self):
        live = self.archive.annotate_speakers(self.frames.annotate(self.payload))
        first, second = live["segments"]
        self.assertIn("Ira Moss: Test words", server.transcript_line(first))
        self.assertIn("Uma Pine: Test words", server.transcript_line(second))
        self.assertIn("Ira Moss", teleprompter._line(first))
        self.archive.sync_transcript(dict(self.payload, status="finished"))
        report = self.archive.report_detail("sample")
        self.assertEqual([s["speaker"] for s in report["transcript"]], ["Ira Moss", "Uma Pine"])
        self.assertIn("Uma Pine: Test words", mcp_server.transcript_text(report))
