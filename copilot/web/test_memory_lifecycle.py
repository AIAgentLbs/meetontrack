import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import server
from live_translation import LiveTranslation


class MemoryLifecycleTests(unittest.TestCase):
    def test_copilot_messages_match_existing_persisted_retention_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "copilot.json"
            session = server.CodexSession(path)
            session.messages = [{"role": "assistant", "meeting_id": "one", "text": str(i)} for i in range(250)]
            session._persist_locked()
            self.assertEqual(len(session.messages), 100)
            self.assertEqual(session.messages[0]["text"], "150")
            self.assertEqual(json.loads(path.read_text())["messages"], session.messages)

    def test_archive_reuses_live_frames_without_retaining_second_index(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            items = [{"meeting_id": "one", "id": "retained"}]
            archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root, frames_provider=lambda: list(items))
            with patch.object(Path, "read_text", side_effect=AssertionError("frame index reread")):
                self.assertEqual(archive.frames, items)
                items.append({"meeting_id": "two", "id": "new"})
                self.assertEqual(len(archive.frames), 2)

    def test_active_capture_does_not_build_reports_or_scan_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
            marker = root / "recordings" / "active" / ".recording.json"
            marker.parent.mkdir(parents=True)
            marker.write_text("{}")
            with patch.object(archive, "report_detail", side_effect=AssertionError("active archive scan")):
                self.assertFalse(archive.needs_report("one"))

    def test_idle_scans_only_parse_changed_meetings_outside_the_call_day(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
            paths = []
            for day in range(1, 16, 2):
                path = root / "archive" / str(day) / "meeting.json"
                path.parent.mkdir()
                path.write_text(json.dumps({"meeting_id": str(day), "meeting": "Example", "status": "finished",
                                            "started_at": f"2025-01-{day:02d}T12:00:00Z",
                                            "updated_at": f"2025-01-{day:02d}T12:30:00Z", "segments": []}))
                paths.append(path)

            def idle():
                self.assertFalse(archive.create_due_report("1"))
                archive.delivery_health()
                archive.finalize_history()

            idle()
            original = Path.read_text
            reads = []

            def count(path, *args, **kwargs):
                if path in paths[1:]:
                    reads.append(path)
                return original(path, *args, **kwargs)

            changed = paths[3]
            data = original(changed).replace("12:00:00", "13:00:00")
            with patch.object(Path, "read_text", count), patch.object(archive, "report_detail", wraps=archive.report_detail) as build:
                idle()
                build.assert_called_once_with("1")
                self.assertEqual(reads, [])
                stamp = changed.stat().st_mtime_ns + 2_000_000_000
                changed.write_text(data)
                os.utime(changed, ns=(stamp, stamp))
                idle()
                self.assertEqual(reads, [changed])
                header = archive._meeting_header(changed)
                self.assertEqual(header["started_at"], "2025-01-07T13:00:00Z")
                self.assertNotIn("segments", header)
                header.clear()
                self.assertIn("started_at", archive._meeting_header(changed))
                reads.clear()
                changed.write_text(data + " ")
                os.utime(changed, ns=(stamp, stamp))
                idle()
                self.assertEqual(reads, [changed])
                changed.unlink()
                idle()
                self.assertNotIn(changed, archive._headers)

    def test_idle_delivery_wait_uses_the_clock_and_fresh_recorder_files(self):
        from archive import FINAL_RETRIES, FINAL_WAIT_ATTENTION_SECONDS
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
            folder = root / "recordings" / "call"
            folder.mkdir(parents=True)
            now = datetime.now().astimezone()
            path = root / "archive" / "one" / "meeting.json"
            path.parent.mkdir()
            snapshot = {"meeting": "Example", "status": "finished", "recording_dir": str(folder),
                        "started_at": (now - timedelta(hours=1)).isoformat(), "updated_at": now.isoformat()}
            path.write_text(json.dumps(snapshot))
            (path.parent / FINAL_RETRIES).write_text('{"attempts": 10}')
            with patch("archive.datetime", wraps=datetime) as clock:
                clock.now.return_value = now
                with patch.object(archive, "detail", wraps=archive.detail) as build:
                    self.assertEqual(archive.delivery_health()["undelivered"], [])
                    build.assert_not_called()
                clock.now.return_value = now + timedelta(seconds=FINAL_WAIT_ATTENTION_SECONDS + 1)
                expected = archive.detail("one")
                cold = archive.delivery_health()
                self.assertEqual(cold["undelivered"][0]["final_wait"], expected["final_wait"])
                with patch.object(archive, "detail", wraps=archive.detail) as build:
                    self.assertEqual(archive.delivery_health(), cold)
                    build.assert_not_called()
                (folder / "meta.json").write_text('{"transcription_failed":"No speech"}')
                self.assertEqual(archive.delivery_health()["undelivered"], [])
                (folder / "meta.json").unlink()
                path.write_text(json.dumps(dict(snapshot, meeting="Changed title")))
                self.assertEqual(archive.delivery_health()["undelivered"][0]["title"], "Changed title")
                path.write_text(json.dumps(dict(snapshot, final_transcript="v1")))
                self.assertEqual(archive.delivery_health()["undelivered"], [])

    def test_state_reuses_zoom_labels_until_inputs_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
            state = server.TranscriptState(root / "live.json")
            state.meeting_id, state.status = "one", "finished"
            state.segments = [{"source": "microphone", "text": "Hi", "timestamp": "2026-01-01T10:00:00Z"}]
            frames = server.MeetingFrames(root / "frames.json")
            frames.items = [{"id": "a", "meeting_id": "one", "speaker": "Guest Lee",
                             "speaker_confidence": "zoom-floating-speaker", "participant_labels": ["Guest Lee"]}]
            journal = server.MeetingJournal(root / "journal.json")
            with patch.multiple(server, TRANSCRIPT=state, FRAMES=frames, ARCHIVE=archive, JOURNAL=journal,
                                ANNOTATED_CACHE=server.AnnotationCache(), TRANSLATIONS=LiveTranslation()), \
                    patch.object(server.COPILOT, "bind_meeting"), patch.object(server.PLANS, "calendar", None), \
                    patch.object(server, "snap_zoom_speakers", wraps=server.snap_zoom_speakers) as snap, \
                    patch.object(archive, "detail", wraps=archive.detail) as build:
                cold = server.state_payload()
                self.assertEqual(snap.call_count, 1)
                self.assertEqual(server.state_payload(), cold)
                build.assert_not_called()
                self.assertEqual(snap.call_count, 1)
                cold["frames"][0]["participant_labels"].clear()
                journal.items.append({"meeting_id": "one", "category": "FACT", "text": "Note"})
                frames.items.append(dict(frames.items[0], id="b", speaker="Guest Ray"))
                changed = server.state_payload()
                self.assertEqual(changed["journal"][0]["text"], "Note")
                self.assertEqual(changed["frames"][0]["speaker"], "Guest Ray")
                self.assertEqual(changed["frames"][1]["participant_labels"], ["Guest Lee"])
                path = archive.archive_root / "one" / "meeting.json"
                path.parent.mkdir(exist_ok=True)
                path.write_text('{"speaker_names":{"self":"Alex Green"}}')
                self.assertEqual(server.state_payload()["transcript"]["segments"][0]["speaker"], "Alex Green")
                self.assertEqual(snap.call_count, 2)

                # With no current call, ingestion reads the empty ID but the UI shows recent frames from all calls.
                state.meeting_id, state.segments = "", []
                frames.items = [dict(frames.items[0], id=str(i), meeting_id=f"call-{i % 41}", speaker=f"Guest {i % 41}")
                                for i in range(125)]
                idle = server.state_payload()
                self.assertEqual([frame["id"] for frame in idle["frames"]], [str(i) for i in range(124, 4, -1)])
                snap.reset_mock()
                self.assertEqual(server.state_payload(), idle)
                snap.assert_not_called()
                build.assert_not_called()
                frames.items.append(dict(frames.items[0], id="new"))
                self.assertEqual(server.state_payload()["frames"][0]["id"], "new")
                self.assertEqual(snap.call_count, 2)

    def test_idle_snapshot_only_snaps_calls_in_view_with_their_earlier_frames(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        frames = server.MeetingFrames(root / "frames.json")
        frames.items = [{"meeting_id": "old"}, {"meeting_id": "recent", "visual_text": "Lina Mossvale"}]
        frames.items.extend({"meeting_id": "recent", "speaker": "Lin Mossval",
                             "speaker_confidence": "visual-active-speaker"} for _ in range(120))
        with patch.object(server, "snap_zoom_speakers", wraps=server.snap_zoom_speakers) as snap:
            self.assertEqual(frames.snapshot()[0]["speaker"], "Lina Mossvale")
        self.assertEqual(len(snap.call_args.args[0]), 121)

    def test_idle_history_still_detects_recorder_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
            folder = root / "recordings" / "call"
            folder.mkdir(parents=True)
            path = root / "archive" / "one" / "meeting.json"
            path.parent.mkdir()
            path.write_text(json.dumps({"meeting_id": "one", "status": "finished", "recording_dir": str(folder)}))
            with patch.object(archive, "import_final_transcript", return_value=False) as ingest:
                archive.finalize_history()
                ingest.assert_not_called()
                (folder / "transcript.json").write_text("{}")
                archive.finalize_history()
                ingest.assert_called_once_with(json.loads(path.read_text()))

    def test_report_chain_reads_shared_indexes_once_and_refreshes_next_operation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
            for index in range(8):
                target = root / "archive" / str(index) / "meeting.json"
                target.parent.mkdir(parents=True)
                target.write_text(json.dumps({"meeting_id": str(index), "meeting": "Synthetic", "status": "finished", "segments": []}))
            frames_path = root / "frames.json"
            frames_path.write_text(json.dumps({"items": [{"meeting_id": "0", "id": "first"}]}))
            original = Path.read_text
            reads = []
            def read(path, *args, **kwargs):
                if path == frames_path:
                    reads.append(path)
                return original(path, *args, **kwargs)
            with patch.object(Path, "read_text", read):
                self.assertEqual(archive.report_detail("0")["frames"][0]["id"], "first")
                self.assertEqual(len(reads), 1)
                frames_path.write_text(json.dumps({"items": [{"meeting_id": "0", "id": "second"}]}))
                self.assertEqual(archive.report_detail("0")["frames"][0]["id"], "second")
                self.assertEqual(len(reads), 2)
            with patch.object(archive, "detail", wraps=archive.detail) as build:
                archive.after_detail("0")
                build.assert_called_once_with("0")

    def test_repository_count_reuses_unchanged_file_and_detects_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "repos.json"
            path.write_text(json.dumps({"repositories": [{"name": "one"}]}))
            self.assertEqual(server.repository_count(path), 1)
            with patch.object(Path, "read_text", side_effect=AssertionError("unchanged file reread")):
                self.assertEqual(server.repository_count(path), 1)
            path.write_text(json.dumps({"repositories": [{"name": "one"}, {"name": "two"}]}))
            self.assertEqual(server.repository_count(path), 2)
    def test_unchanged_export_does_not_reparse_or_replace_speech(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "live.json"
            payload = {"version": 1, "source": "meeting-copilot", "meeting_id": "one", "status": "recording", "segments": [{"source": "system", "timestamp": "2026-10-05T10:00:00Z", "text": "Original speech"}]}
            path.write_text(json.dumps(payload))
            state = server.TranscriptState(path)
            state.refresh()
            original = state.segments
            for _ in range(20):
                state.refresh()
            self.assertIs(state.segments, original)
            payload["segments"][0]["text"] = "Changed speech"
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(payload))
            temporary.replace(path)
            state.refresh()
            self.assertEqual(state.snapshot()["segments"][0]["text"], "Changed speech")

    def test_recovery_change_invalidates_unchanged_live_export(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "live.json"
            path.write_text(json.dumps({"version": 1, "source": "meeting-copilot", "meeting_id": "one", "status": "finished", "segments": []}))
            with patch.object(server, "RECOVERED_TRANSCRIPTS_ROOT", root):
                state = server.TranscriptState(path)
                state.refresh()
                (root / "one.json").write_text(json.dumps({"meeting_id": "one", "segments": [{"source": "system", "timestamp": "2026-10-05T10:00:00Z", "text": "Recovered tail"}]}))
                state.refresh()
                self.assertEqual(state.snapshot()["segments"][0]["text"], "Recovered tail")

    def test_live_self_name_invalidates_attribution_without_rereading_unchanged_files(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
        state = server.TranscriptState(root / "live.json")
        state.meeting_id, state.recording_dir, state.meeting = "one", str(root), "Zoom"
        state.segments = [{"source": "system", "text": "Hi"}]
        frames = server.MeetingFrames(root / "frames.json")
        frames.items = [{"meeting_id": "one", "participant_platform": "zoom", "participant_labels": ["Tavi Quill"]}] * 2
        path = root / "speakers.json"
        path.write_text('{"speakers":{}}')
        meeting = archive.archive_root / "one/meeting.json"
        server._atomic_json(meeting, {"segments": []})
        reads = []
        read = Path.read_text

        def counted(file, *args, **kwargs):
            if file in (path, meeting):
                reads.append(file)
            return read(file, *args, **kwargs)

        with patch.multiple(server, TRANSCRIPT=state, FRAMES=frames, ARCHIVE=archive,
                            ANNOTATED_CACHE=server.AnnotationCache(), TRANSLATIONS=LiveTranslation()), \
                patch.object(Path, "read_text", counted):
            def poll():
                snapshot = server.annotated_snapshot()
                archive.display_title(snapshot, frames=frames.items)
                return snapshot["segments"][0].get("speaker")

            self.assertEqual(poll(), "Tavi Quill")
            reads.clear()
            for _ in range(5):
                poll()
            self.assertEqual(reads, [])
            path.write_text('{"speakers":{"me":{"name":"Tavi Quill"}}}')
            self.assertFalse(poll())
            self.assertEqual(reads.count(path), 1)
            reads.clear()
            state.revision += 1
            server._atomic_json(meeting, {"segments": [], "speaker_revision": 1})
            self.assertFalse(poll())
            self.assertEqual(reads, [meeting])

    def test_annotations_are_not_recomputed_for_unchanged_input(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = server.TranscriptState(root / "live.json")
            frames = server.MeetingFrames(root / "frames.json")
            archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
            translator = LiveTranslation()
            self.addCleanup(lambda: translator.pool.shutdown(wait=True, cancel_futures=True))
            with patch.object(server, "TRANSCRIPT", state), patch.object(server, "FRAMES", frames), patch.object(server, "ARCHIVE", archive), patch.object(server, "TRANSLATIONS", translator):
                before = server.annotated_snapshot()
                after = server.annotated_snapshot()
                self.assertEqual(before["segments"], after["segments"])
                self.assertEqual(server.ANNOTATED_CACHE.builds, 1)

    def test_state_title_uses_existing_frame_index_without_disk_reparse(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
            self.assertEqual(archive.display_title({"meeting_id": "one", "meeting": "Zoom"}, frames=[{"window_title": "Customer call"}]), "Customer call")
            for helper in ("Google Chrome Helper (Ap", "Microsoft Edge Helper", "Brave Browser Helper (Renderer)", "Google Chrome-2"):
                self.assertEqual(archive.display_title({"meeting_id": "one", "meeting": helper}, frames=[{"window_title": "Meet - abc-defg-hij"}]), "Google Meet")

    def test_old_meeting_translation_results_released(self):
        translator = LiveTranslation()
        self.addCleanup(lambda: translator.pool.shutdown(wait=True, cancel_futures=True))
        with patch.object(translator, "_language", return_value=("ru", 1.0)):
            for meeting in range(8):
                snapshot = {"meeting_id": str(meeting), "status": "recording", "segments": [{"source": "system", "timestamp": "2026-10-05T10:00:00Z", "text": "Meaningful synthetic speech"}]}
                translator.annotate(snapshot)
                deadline = time.monotonic() + 2
                while translator.pending and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertEqual(len(translator.results), 1)

    def test_translation_work_queue_is_bounded(self):
        translator = LiveTranslation()
        self.addCleanup(lambda: translator.pool.shutdown(wait=True, cancel_futures=True))
        from threading import Event
        release = Event()
        self.addCleanup(release.set)
        with patch.object(translator, "_language", side_effect=lambda _: (release.wait(1), ("ru", 1.0))[1]):
            translator.annotate({"meeting_id": "one", "segments": [{"source": "system", "timestamp": str(i), "text": "Meaningful synthetic speech"} for i in range(100)]})
            self.assertLessEqual(len(translator.pending), 4)
            release.set()
