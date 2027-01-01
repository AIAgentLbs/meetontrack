"""MEETONTRACK-98: Chrome printing a long report with many frames.

On 2026-10-22 Chrome needed about 20 s for such reports under the server's
load; the old fixed 20 s window then failed every one of them, again every
minute. Time and Chrome are faked here, so the test runs instantly.
"""

import json
import re
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageFilter

import archive
import cloud_sync
from archive import MeetingArchive


class ReportFrameTests(unittest.TestCase):
    """MEETONTRACK-198: synthetic shares, camera tiles and archived frames."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.archive = MeetingArchive(self.root / "recordings", self.root / "archive", self.root / "reports", self.root)
        self.clear = Image.new("RGB", (480, 270), "white")
        self.clear.paste("black", (40, 40, 240, 190))
        self.clear.save(self.root / "clear.jpg")
        self.clear.filter(ImageFilter.GaussianBlur(4)).save(self.root / "blur.jpg")

    def frame(self, minute, image="clear", kind="shared", **fields):
        return {"meeting_id": "sample", "id": f"f{minute}", "kind": kind, "path": str(self.root / f"{image}.jpg"),
                "captured_at": f"2026-01-01T10:{minute:02d}:00Z", **fields}

    def test_latest_readable_share_keeps_small_text_changes_and_new_diagrams(self):
        moved = self.clear.copy()
        moved.paste("black", (300, 100, 304, 106))
        moved.save(self.root / "cursor.jpg")
        Image.new("RGB", self.clear.size, "blue").save(self.root / "diagram.jpg")
        frames = [self.frame(1, visual_text="Step 1\n10:01", image_digest="first"),
                  self.frame(2, "cursor", visual_text="Step 1\n10:02", image_digest="second"),
                  self.frame(3, "blur", visual_text=""),
                  self.frame(4, visual_text="Step 2"), self.frame(5, "diagram", visual_text="Step 2"),
                  self.frame(6, "missing"), self.frame(7, kind="discard")]
        self.assertEqual(self.archive._choose_frames(frames), [frames[1], frames[3], frames[4]])

    def test_a_growing_diagram_keeps_its_last_view(self):
        diagram = self.clear.copy()
        diagram.paste("black", (260, 40, 440, 190))
        diagram.save(self.root / "boxes.jpg")
        diagram.paste("black", (240, 110, 260, 116))
        diagram.save(self.root / "connected.jpg")
        frames = [self.frame(1, "boxes", visual_text="Flow"), self.frame(2, "connected", visual_text="Flow")]
        self.assertEqual(self.archive._choose_frames(frames), frames[1:])

    def test_sent_report_keeps_legacy_signature_after_label_cleanup(self):
        ended = datetime.now(timezone.utc) - timedelta(minutes=5)
        frames = [self.frame(i, kind=None, participant_platform="zoom", participant_labels=["Lina Mossvale."])
                  for i in (1, 2)]
        self.archive.frames_provider = lambda: frames
        archive._atomic_json(self.root / "archive/sample/meeting.json", {
            "meeting_id": "sample", "meeting": "Example", "status": "finished", "final_transcript": "final",
            "started_at": (ended - timedelta(minutes=20)).isoformat(), "updated_at": ended.isoformat(),
            "segments": [{"source": "system", "text": "Hi"}]})
        detail = self.archive.report_detail("sample")
        # Older reports used the exact account label on the far line too.
        original = self.archive.speaker_edits.annotate({"meeting_id": "sample", "segments": [
            {"source": "system", "text": "Hi", "speaker": "Lina Mossvale.", "speaker_confidence": "zoom-one-on-one"}]})
        signature = self.archive.source_signature(dict(detail, frames=frames, transcript=original["segments"]))
        archive._atomic_json(self.root / "reports/sample/report.json", {
            "source_signature": signature, "mail_status": "sent", "drive_status": "uploaded"})
        self.assertEqual(detail["frames"][0]["participant_labels"], ["Lina Mossvale"])
        with patch.object(self.archive, "generate_report") as generate:
            self.assertFalse(self.archive.create_due_report("sample"))
            generate.assert_not_called()
        self.assertEqual(self.archive.report_detail("sample")["report"]["source_signature"], signature)
        frames[0]["participant_labels"] = ["Orin Ashbell"]
        self.assertTrue(self.archive.needs_report("sample"))

    def test_delivered_report_adopts_raw_inputs_once_then_detects_edits(self):
        ended = datetime.now(timezone.utc) - timedelta(minutes=5)
        path = self.archive.archive_root / "sample/meeting.json"
        saved = {"meeting_id": "sample", "meeting": "Example", "status": "finished", "final_transcript": "final",
                 "started_at": (ended - timedelta(minutes=20)).isoformat(), "updated_at": ended.isoformat(),
                 "speaker_names": {"self": "Tavi Quill"}, "segments": [{"source": "system", "text": "Hi"}]}
        archive._atomic_json(path, saved)
        frames = [self.frame(i, kind=None, participant_platform="zoom",
                             participant_labels=["Tavi Quill", "Lina Mossvale"]) for i in (1, 2)]
        self.archive.frames_provider = lambda: frames
        meta = self.archive.reports_root / "sample/report.json"
        archive._atomic_json(meta, {"source_signature": "older attribution", "drive_status": "uploaded"})
        with patch.object(self.archive, "generate_report") as generate:
            self.archive.finalize_history()
            generate.assert_not_called()
        adopted = json.loads(meta.read_text())
        self.assertTrue(adopted["raw_signature"])
        self.assertFalse(self.archive.needs_report("sample"))
        archive._atomic_json(path, dict(saved, speaker_names={"self": "Orin Ashbell"}))
        self.assertTrue(self.archive.needs_report("sample"))
        archive._atomic_json(path, saved)
        self.assertFalse(self.archive.needs_report("sample"))
        self.archive.after.edit("sample", "summary", "Updated")
        self.assertTrue(self.archive.needs_report("sample"))
        self.assertEqual(json.loads(meta.read_text()), adopted)

    def test_new_report_compares_raw_frames_and_analysis_before_annotation(self):
        frames = [self.frame(1, kind="participants", participant_labels=["Lina Mossvale."], shared_screen=False)]
        self.archive.frames_provider = lambda: frames
        with patch.object(self.archive, "_print_pdf", side_effect=lambda html, pdf: pdf.write_bytes(b"%PDF")):
            meta = self.archive.generate_report("sample", deliver=False)
        self.assertTrue(self.archive.report_matches(self.archive.report_detail("sample"), meta))
        frames[0]["shared_screen"] = True
        self.assertFalse(self.archive.report_matches(self.archive.report_detail("sample"), meta))
        frames[0]["shared_screen"] = False
        archive._atomic_json(self.root / "journal.json", {"items": [
            {"meeting_id": "sample", "category": "FACT", "text": "Methods"}]})
        self.assertFalse(self.archive.report_matches(self.archive.report_detail("sample"), meta))

    def test_duplicate_legacy_path_does_not_request_an_unprinted_asset(self):
        frames = [self.frame(i, kind="participants") for i in range(2)]
        for frame in frames:
            del frame["id"]
        self.archive.frames_provider = lambda: frames
        with patch.object(self.archive, "_print_pdf", side_effect=lambda html, pdf: pdf.write_bytes(b"%PDF")):
            meta = self.archive.generate_report("sample", deliver=False)
        self.assertEqual(meta["included_frames"], 1)
        files = dict(cloud_sync.parts(self.archive, self.archive.report_detail("sample")))
        self.assertEqual([name for name in files if name.startswith("assets/")], ["assets/frame-01.jpg"])

    def test_cloud_reuses_selection_with_an_idless_frame(self):
        old = {"meeting_id": "sample", "path": str(self.root / "clear.jpg")}
        frames = [old, self.frame(1, kind="participants"), self.frame(2, kind="participants")]
        self.archive.frames_provider = lambda: frames
        with patch.object(self.archive, "_print_pdf", side_effect=lambda html, pdf: pdf.write_bytes(b"%PDF")):
            meta = self.archive.generate_report("sample", deliver=False)
        self.assertEqual(meta["included_frame_ids"], [old["path"], "f2"])
        with patch.object(self.archive, "_choose_frames", side_effect=AssertionError("reselected images")):
            parts = dict(cloud_sync.parts(self.archive, self.archive.report_detail("sample")))
        self.assertEqual(parts["assets/frame-02.jpg"], Path(meta["html_path"]).parent / "assets/frame-02.jpg")

    def test_one_clear_photo_per_set_and_no_sampling_out_shares(self):
        group = ["Tavi Quill", "Lina Mossvale"]
        clear = self.frame(1, kind="participants", participant_labels=group)
        blurred = self.frame(2, "blur", "participants", participant_labels=[" lina  mossvale ", "TAVI QUILL"])
        solo = self.frame(4, kind="participants", speaker=group[0])
        slide = self.frame(3, participant_labels=group)
        frames = [dict(blurred, captured_at="2026-01-01T10:00:00Z"), clear, *([blurred] * 109), slide, solo]
        self.assertEqual(self.archive._choose_frames(frames), [clear, slide, solo])
        self.assertEqual(self.archive._choose_frames(frames, limit=1), [slide])

    def test_cap_uses_the_whole_call_and_logs_lost_shares(self):
        shares = [self.frame(i, visual_text=f"Page {i}") for i in [*range(21), 30, 59]]
        frames = [self.frame(0, kind="participants"), *shares]
        with patch("builtins.print") as log:
            selected = self.archive._choose_frames(frames)
        self.assertEqual(len(selected), 18)
        self.assertTrue(all(item["kind"] == "shared" for item in selected))
        self.assertEqual([selected[0], selected[-1]], [shares[0], shares[-1]])
        self.assertRegex(str(log.call_args_list), r"5 of 23 .*shared")
        self.assertNotIn("Page", str(log.call_args_list))
        with patch("builtins.print"):
            self.assertEqual(self.archive._choose_frames(frames, limit=3), [shares[0], shares[-2], shares[-1]])

    def test_html_sent_to_printer_places_shares_in_time_and_uses_all_names(self):
        labels = ["Lina Mossvale"]
        shots = [self.frame(1, "blur", "participants", participant_labels=labels),
                 self.frame(2, kind="participants", participant_labels=labels),
                 self.frame(3, visual_text="Intro"), self.frame(5, visual_text="End")]
        archive._atomic_json(self.root / "frames.json", {"items": shots})
        archive._atomic_json(self.root / "archive/sample/meeting.json", {
            "meeting_id": "sample", "meeting": "Example", "started_at": shots[0]["captured_at"],
            "segments": [{"source": "system", "timestamp": "2026-01-01T11:02:30+01:00", "text": "Before"},
                         {"source": "system", "timestamp": "2026-01-01T10:04:00Z", "text": "After"}]})
        def printer(html, pdf):
            self.printed = html.read_text()
            pdf.write_bytes(b"%PDF synthetic")
        with patch.object(self.archive, "_print_pdf", side_effect=printer):
            meta = self.archive.generate_report("sample", deliver=False)
        self.assertEqual(meta["included_frames"], 3)
        self.assertEqual(Path(meta["html_path"]).read_text(), self.printed)
        self.assertEqual(self.printed.count("<figure>"), 3)
        self.assertIn("Lina Mossvale", self.printed.split('id="followups"')[0])
        self.assertIn("frame-01.jpg", self.printed.split('id="participants"')[1].split("</section>")[0])
        transcript = self.printed.split('id="transcript"')[1]
        self.assertRegex(transcript, r"Before.*frame-02.jpg.*After.*frame-03.jpg")
        self.assertNotIn('href="#frames"', self.printed)
        self.assertEqual(len(self.archive.detail("sample")["frames"]), 4)
        self.assertEqual(meta["included_frame_ids"], ["f2", "f3", "f5"])
        with patch.object(self.archive, "_choose_frames", side_effect=AssertionError("reselected images")):
            parts = dict(cloud_sync.parts(self.archive, self.archive.report_detail("sample")))
        self.assertEqual(parts["assets/frame-03.jpg"], Path(meta["html_path"]).parent / "assets/frame-03.jpg")

    def test_legacy_and_silent_shares_rebuild_with_bounded_copies(self):
        original = self.root / "large.jpg"
        Image.new("RGB", (3200, 1800), "blue").save(original)
        old = {"meeting_id": "sample", "path": str(original)}
        Image.effect_noise((1600, 1200), 90).save(self.root / "noisy.jpg", quality=95)
        frames = [old, self.frame(1, "noisy")]
        archive._atomic_json(self.root / "frames.json", {"items": frames})
        with patch.object(self.archive, "_print_pdf", side_effect=lambda html, pdf: pdf.write_bytes(b"%PDF")):
            meta = self.archive.generate_report("sample", deliver=False)
        report = Path(meta["html_path"])
        self.assertEqual(report.read_text().split('id="frames"')[1].count("<figure>"), 2)
        with Image.open(original) as source, Image.open(report.parent / "assets/frame-01.jpg") as copy:
            self.assertEqual(source.size, (3200, 1800))
            self.assertEqual(copy.size, (1600, 900))
        self.assertGreater((self.root / "noisy.jpg").stat().st_size, archive.REPORT_FRAME_BYTES)
        self.assertLessEqual((report.parent / "assets/frame-02.jpg").stat().st_size, archive.REPORT_FRAME_BYTES)
        self.assertNotEqual(self.archive.source_signature({"frames": [old]}),
                            self.archive.source_signature({"frames": [dict(old, kind="participants")]}))


class SlowChrome:
    """Writes the PDF after `delay` seconds of the fake clock, then exits 3 s later."""

    def __init__(self, clock: list[float], delay: float, command: list[str]):
        self.clock, self.delay, self.started = clock, delay, clock[0]
        self.target = Path(next(re.sub("^--print-to-pdf=", "", a) for a in command if a.startswith("--print-to-pdf=")))

    def poll(self):
        elapsed = self.clock[0] - self.started
        if elapsed >= self.delay and not self.target.exists():
            self.target.write_bytes(b"%PDF" + b"0" * 10000)
        return 0 if elapsed >= self.delay + 3 else None

    def terminate(self):
        pass

    def wait(self, timeout=None):
        return 0


class PrintPdfTests(unittest.TestCase):
    def print_with(self, delay: float) -> Path:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(folder, ignore_errors=True))
        html, pdf = folder / "index.html", folder / "meeting-report.pdf"
        html.write_text("<p>synthetic</p>")
        clock = [1000.0]
        self.profiles = folder / "tmp"
        self.profiles.mkdir()

        def sleep(seconds):
            clock[0] += seconds
        with patch.object(archive.Path, "is_file", lambda self: True if "Google Chrome" in str(self) else Path.exists(self)), \
             patch.object(archive.time, "sleep", sleep), patch.object(archive.time, "monotonic", lambda: clock[0]), \
             patch.object(archive.subprocess, "Popen", lambda command, **_: SlowChrome(clock, delay, command)), \
             patch.object(archive.tempfile, "tempdir", str(self.profiles)):
            MeetingArchive._print_pdf(html, pdf)
        return pdf

    def test_a_report_chrome_needs_25_seconds_for_still_gets_its_pdf(self):
        self.assertTrue(self.print_with(25).read_bytes().startswith(b"%PDF"))

    def test_chrome_that_never_writes_a_pdf_still_fails_plainly(self):
        with self.assertRaisesRegex(archive.ReportPdfError, "(?i)chrome не создал PDF"):
            self.print_with(10_000)

    def test_chrome_profile_is_removed_after_each_print(self):
        self.print_with(5)
        self.assertEqual(list(self.profiles.iterdir()), [])

    def test_start_removes_only_this_apps_leftover_profiles(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(folder, ignore_errors=True))
        (folder / f"{archive.PRINT_PROFILE_PREFIX}old1" / "Default").mkdir(parents=True)
        (folder / f"{archive.PRINT_PROFILE_PREFIX}old2").mkdir()
        (folder / "other-app-report-1").mkdir()
        (folder / f"{archive.PRINT_PROFILE_PREFIX}note.txt").write_text("not a folder")
        with patch.object(archive.tempfile, "tempdir", str(folder)):
            self.assertEqual(MeetingArchive.remove_print_leftovers(), 2)
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         [f"{archive.PRINT_PROFILE_PREFIX}note.txt", "other-app-report-1"])


class PrintOutsideTheLockTests(unittest.TestCase):
    """A slow print must not stall the library, and one meeting prints once at a time."""

    def setUp(self):
        from test_final_after_next_call import FinalTranscriptAfterNextCallTests
        case = FinalTranscriptAfterNextCallTests("test_dropout_in_the_last_minute_is_explained_not_flagged")
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.next_call_ends()
        self.case, self.archive = case, case.archive
        self.printing, self.release = threading.Event(), threading.Event()
        self.prints = 0

        def slow_print(html, pdf):
            self.prints += 1
            self.printing.set()
            self.assertTrue(self.release.wait(10))
            pdf.write_bytes(b"%PDF synthetic")
        patcher = patch.object(self.archive, "_print_pdf", side_effect=slow_print)
        patcher.start()
        self.addCleanup(patcher.stop)
        delivery = patch.object(self.archive, "deliver", return_value={"mail_status": "sent"})
        delivery.start()
        self.addCleanup(delivery.stop)

    def start(self) -> threading.Thread:
        worker = threading.Thread(target=self.archive.generate_report, args=("FIRST-CALL",))
        worker.start()
        return worker

    def test_the_library_answers_while_chrome_prints(self):
        worker = self.start()
        self.assertTrue(self.printing.wait(5))
        answered = []
        # Renaming takes the archive lock, like settings, resends and summaries.
        reader = threading.Thread(target=lambda: answered.append((self.archive.list_meetings(),
                                                                   self.archive.rename_meeting("NEXT-CALL", "Renamed"))))
        reader.start()
        reader.join(5)
        self.assertTrue(answered, "The library waited for Chrome")
        self.assertTrue(self.archive.delivery_health() is not None)
        self.release.set()
        worker.join(10)
        self.assertTrue((self.case.root / "reports/FIRST-CALL/report.json").exists())

    def test_a_second_request_for_the_same_meeting_waits_for_the_first(self):
        first = self.start()
        self.assertTrue(self.printing.wait(5))
        second = self.start()
        second.join(0.5)
        self.assertEqual(self.prints, 1, "Two Chrome prints of one meeting at once")
        self.release.set()
        first.join(10)
        second.join(10)
        self.assertEqual(self.prints, 2)

    def test_text_changed_during_the_print_is_printed_again_before_saving(self):
        worker = self.start()
        self.assertTrue(self.printing.wait(5))
        stored = json.loads((self.case.root / "archive/FIRST-CALL/meeting.json").read_text())
        stored["segments"].append({"source": "system", "timestamp": stored["segments"][-1]["timestamp"],
                                   "text": "Added while printing"})
        (self.case.root / "archive/FIRST-CALL/meeting.json").write_text(json.dumps(stored))
        self.release.set()
        worker.join(10)
        self.assertEqual(self.prints, 2)
        report = json.loads((self.case.root / "reports/FIRST-CALL/report.json").read_text())
        self.assertEqual(report["source_signature"], self.archive.source_signature(self.archive.report_detail("FIRST-CALL")))

    def backdate(self, marker: Path) -> None:
        from datetime import datetime, timedelta, timezone
        failure = json.loads(marker.read_text())
        marker.write_text(json.dumps({**failure, "failed_at": (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat()}))

    def fail_once(self, meeting_id: str) -> None:
        with patch.object(self.archive, "_print_pdf", side_effect=archive.ReportPdfError("Chrome не создал PDF")):
            with self.assertRaises(archive.ReportPdfError):
                self.archive.generate_report(meeting_id)

    def test_chunks_of_one_call_share_one_report_job_and_one_failure(self):
        from datetime import timedelta
        from test_final_after_next_call import iso
        case = self.case
        early = case.start - timedelta(minutes=30)
        chunk = case.recording("2026.10.22-1530 Google Chrome Helper (Ap", early, case.start - timedelta(seconds=30))
        self.archive.sync_transcript({**case.live, "meeting": "Synthetic sync"})  # Same title: one call.
        self.archive.sync_transcript({**case.live, "meeting": "Synthetic sync", "meeting_id": "EARLY-CHUNK",
                                      "started_at": iso(early), "updated_at": iso(case.start - timedelta(seconds=30)),
                                      "capture_warnings": [], "recording_dir": str(chunk), "segments": [
                                          {"source": "system", "timestamp": iso(early + timedelta(seconds=1)), "text": "Chunk"}]})
        self.assertEqual(self.archive.report_identity("EARLY-CHUNK"), "FIRST-CALL")
        first = threading.Thread(target=self.archive.generate_report, args=("EARLY-CHUNK",))
        first.start()
        self.assertTrue(self.printing.wait(5))
        second = self.start()
        second.join(0.5)
        self.assertEqual(self.prints, 1, "Two prints into one report folder at once")
        self.release.set()
        first.join(10)
        second.join(10)
        self.assertEqual(self.prints, 2)
        self.fail_once("EARLY-CHUNK")
        self.assertTrue((case.root / "reports/FIRST-CALL/report-failure.json").exists())
        self.assertFalse((case.root / "reports/EARLY-CHUNK/report-failure.json").exists())

    def test_a_failed_refresh_of_a_current_report_clears_itself_after_30_minutes(self):
        self.release.set()
        self.archive.finalize_history()  # Imports the final transcript and creates the report.
        self.assertEqual(self.prints, 1)
        marker = self.case.root / "reports/FIRST-CALL/report-failure.json"
        self.fail_once("FIRST-CALL")  # The person's button, while the saved report is still current.
        self.backdate(marker)
        prints = self.prints
        self.archive.finalize_history()
        self.assertFalse(marker.exists(), "The report on disk is current: the failure must not stay forever")
        self.assertEqual(self.prints, prints)

    def test_an_expired_failure_without_any_report_is_tried_again(self):
        marker = self.case.root / "reports/FIRST-CALL/report-failure.json"
        self.fail_once("FIRST-CALL")
        self.backdate(marker)
        self.release.set()
        self.archive.finalize_history()
        self.assertFalse(marker.exists())
        self.assertTrue((self.case.root / "reports/FIRST-CALL/report.json").exists())


if __name__ == "__main__":
    unittest.main()
