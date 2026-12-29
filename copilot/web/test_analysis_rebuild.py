"""MEETONTRACK-107: a meeting whose live analysis was lost is rebuilt from its stored transcript."""

import http.client
import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import ai_providers
import analysis_rebuild
import server
from ai_providers import AIService
from analysis_rebuild import WINDOW, AnalysisRebuilds, transcript_chunks
from fact_check import FactChecks
from test_ai_providers import M1, FakeAdapter

SEGMENTS = [{"id": f"s{n}", "timestamp": f"2026-10-28T13:{n // 60:02d}:{n % 60:02d}+03:00",
             "speaker": "Иван" if n % 2 else "Майк", "speaker_id": "remote-1" if n % 2 else "self",
             "text": f"Реплика номер {n}: обсуждаем пилот, сроки и бюджет проекта по поставкам"} for n in range(2684)]
DETAIL = {"meeting_id": "m-archived", "title": "Встреча 28.10.2026 13:00", "status": "finished",
          "transcript": SEGMENTS, "journal": [], "fact_checks": []}

THESES = ["Clay stores water between showers.", "Sand drains before roots can absorb the water.",
          "Mulch reduces evaporation on both soils."]
QA = [("Which plot needs shade?", "Shade the sandy plot."), ("多久浇一次水？", "每周两次。")]
CLOSING = "Let us move on to questions."


def webinar(local):
    start = datetime(2026, 10, 28, 12, tzinfo=timezone.utc)
    presenter = {"source": "microphone"} if local else {"source": "system", "voice_id": "remote-1"}
    audience = {"source": "system", "voice_id": "remote-2", "speaker": "Tavi Quill"}
    remarks = {5: THESES[0], 47: THESES[1], 88: THESES[2], 96: CLOSING,
               100: QA[0][0], 101: QA[0][1], 115: QA[1][0], 116: QA[1][1]}
    presenter["speaker"] = "Lina Mossvale"
    lines = []
    for minute in range(120):
        guest = minute in (30, 60, 90) or (minute >= 97 and minute not in (101, 116))
        text = remarks.get(minute, "The log lists each measurement. " * 22)
        lines.append(dict(audience if guest else presenter,
                          text=text.strip(), timestamp=(start + timedelta(minutes=minute)).isoformat()))
    return dict(DETAIL, title="Garden trials", transcript=lines, meeting_chat=[],
                duration_seconds=7200, started_at=start.isoformat())


class ScriptedAdapter(FakeAdapter):
    """Answers each window with a risk naming its last line; fails while `failing` is set."""
    def __init__(self):
        super().__init__()
        self.failing = False

    def call(self, choice, prompt, **options):
        if self.failing:
            raise RuntimeError("401 Unauthorized: sign in again")
        self.calls.append((choice, prompt, options))
        last = [line for line in prompt.split("<transcript>")[-1].split("</transcript>")[0].splitlines() if line.strip()][-1]
        return ai_providers.Reply(f"RISK — Окно до {last.split(']')[0][1:]}", "fake-m1", "thread-rebuild")


class ChunkTests(unittest.TestCase):
    def test_windows_cover_every_line_once_in_order_within_the_live_size(self):
        windows = transcript_chunks(SEGMENTS, server.transcript_line)
        self.assertGreater(len(windows), 10)
        self.assertEqual([item["id"] for window in windows for item in window], [item["id"] for item in SEGMENTS])
        for window in windows:
            self.assertLessEqual(len(server.Handler._transcript_text({"segments": window})), WINDOW)
            self.assertEqual(server.Handler._transcript_text({"segments": window}),
                             "\n".join(map(server.transcript_line, window)), "a window is never cut")


    def test_a_segment_longer_than_a_window_is_split_and_read_whole(self):
        long = {"id": "big", "timestamp": "2026-10-28T14:00:00+03:00", "speaker": "Иван",
                "text": "".join(f"слово{n} " for n in range(6000))}
        segments = SEGMENTS[:3] + [long] + SEGMENTS[3:6]
        windows = transcript_chunks(segments, server.transcript_line)
        for window in windows:
            self.assertEqual(server.Handler._transcript_text({"segments": window}),
                             "\n".join(map(server.transcript_line, window)), "a window is never cut")
        parts = [item for window in windows for item in window if item["id"].startswith("big#")]
        self.assertGreater(len(parts), 2)
        self.assertEqual("".join(item["text"] for item in parts), long["text"])
        self.assertEqual([item["id"] for item in parts], [f"big#{n}" for n in range(len(parts))])
        self.assertEqual(windows, transcript_chunks(segments, server.transcript_line), "stable for resuming")


class MarkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "rebuilds.json"

    def test_a_failed_meeting_stays_marked_across_a_restart(self):
        AnalysisRebuilds(self.path).failed("m1")
        self.assertEqual(AnalysisRebuilds(self.path).pending(), ["m1"])

    def test_a_later_window_reaching_back_over_the_failure_clears_the_mark(self):
        rebuilds = AnalysisRebuilds(self.path)
        rebuilds.analysed("m1", 0, 20000)
        rebuilds.failed("m1")  # nothing after character 20000 analysed yet
        rebuilds.analysed("m1", 30000, 44000)  # 20000..30000 never analysed
        self.assertEqual(rebuilds.pending(), ["m1"])
        rebuilds = AnalysisRebuilds(self.path)
        rebuilds.analysed("m2", 0, 20000)
        rebuilds.failed("m2")
        rebuilds.analysed("m2", 8000, 22000)  # covers everything after 20000
        self.assertEqual(rebuilds.pending(), ["m1"])

    def test_the_loop_retries_marked_meetings_only_when_nothing_is_recording(self):
        runs = []
        rebuilds = AnalysisRebuilds(self.path, lambda meeting_id, skip, progress: runs.append(meeting_id))
        rebuilds.failed("m1")
        stop, recording = threading.Event(), [True]
        worker = threading.Thread(target=rebuilds.loop, args=(stop, lambda: recording[0]), daemon=True)
        worker.start()
        rebuilds.wake.set()
        worker.join(0.2)
        self.assertEqual(runs, [])
        recording[0] = False
        rebuilds.wake.set()
        for _ in range(50):
            if runs:
                break
            worker.join(0.05)
        stop.set()
        rebuilds.wake.set()
        self.assertEqual(runs, ["m1"])
        self.assertEqual(rebuilds.snapshot("m1")["state"], "done")


    def test_a_state_file_that_cannot_be_written_keeps_the_meeting_and_the_worker(self):
        runs = []
        rebuilds = AnalysisRebuilds(self.path, lambda meeting_id, skip, progress: runs.append(meeting_id))
        rebuilds.failed("m1")
        real, broken = analysis_rebuild._atomic_json, [True]

        def save(path, payload):
            if broken[0]:
                raise OSError("disk full")
            real(path, payload)
        stop = threading.Event()
        with patch.object(analysis_rebuild, "_atomic_json", save):
            worker = threading.Thread(target=rebuilds.loop, args=(stop,), daemon=True)
            worker.start()
            rebuilds.wake.set()
            worker.join(0.3)
            self.assertTrue(worker.is_alive())
            self.assertEqual((runs, rebuilds.pending()), ([], ["m1"]), "still retryable")
            broken[0] = False
            rebuilds.wake.set()
            for _ in range(50):
                if runs:
                    break
                worker.join(0.05)
        stop.set()
        rebuilds.wake.set()
        self.assertEqual((runs, rebuilds.snapshot("m1")["state"]), (["m1"], "done"))

        def finish_unsaved(meeting_id, skip, progress):
            broken[0] = True
        rebuilds = AnalysisRebuilds(self.path, finish_unsaved)
        rebuilds.failed("m2")
        with patch.object(analysis_rebuild, "_atomic_json", save), self.assertRaises(OSError):
            rebuilds.run("m2")
        self.assertIn("m2", rebuilds.pending(), "not left running forever")

    def test_a_recording_pauses_the_rebuild_between_chunks_and_it_resumes(self):
        sent, recording = [], [False]

        def rebuild(meeting_id, skip, progress):
            for number, key in enumerate(["k1", "k2", "k3"], 1):
                if key not in skip:
                    sent.append((meeting_id, key))
                    recording[0] = recording[0] or len(sent) == 1  # a meeting starts during the first chunk
                progress(key, number, 3)
        rebuilds = AnalysisRebuilds(self.path, rebuild)
        rebuilds.failed("m1")
        rebuilds.failed("m2")
        self.assertTrue(rebuilds.run("m1", lambda: recording[0]))
        state = rebuilds.snapshot("m1")
        self.assertEqual((sent, state["state"], state["done"]), ([("m1", "k1")], "needed", 1))
        stop = threading.Event()
        worker = threading.Thread(target=rebuilds.loop, args=(stop, lambda: recording[0]), daemon=True)
        worker.start()
        rebuilds.wake.set()
        worker.join(0.2)
        self.assertEqual(len(sent), 1, "nothing runs while recording")
        recording[0] = False
        rebuilds.wake.set()
        for _ in range(400):  # pending() leaves out the meeting that is running now
            if all(rebuilds.snapshot(m)["state"] == "done" for m in ("m1", "m2")):
                break
            worker.join(0.05)
        stop.set()
        rebuilds.wake.set()
        worker.join(10)
        self.assertEqual(sorted(sent), sorted([("m1", "k1"), ("m1", "k2"), ("m1", "k3"),
                                               ("m2", "k1"), ("m2", "k2"), ("m2", "k3")]), "m1 resumed, not restarted")
        self.assertEqual(rebuilds.pending(), [])


class RebuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.adapter = ScriptedAdapter()
        service = AIService(root / "config.json", {}, adapters=[self.adapter])
        service.save(M1)
        self.copilot = server.CodexSession(root / "copilot.json")
        self.copilot.thread_id, self.copilot.meeting_id = "live-thread", "m-live"
        self.journal = server.MeetingJournal(root / "journal.json")
        self.reports = []
        archive = SimpleNamespace(
            glossary=[],
            detail=lambda meeting_id: dict(DETAIL, journal=self.journal.snapshot(meeting_id))
            if meeting_id == "m-archived" else None,
            generate_report=lambda *args, **kwargs: self.reports.append(args))
        self.rebuilds = AnalysisRebuilds(root / "rebuilds.json", server.rebuild_analysis)
        stubs = {
            "AI": service, "ARCHIVE": archive, "COPILOT": self.copilot, "JOURNAL": self.journal,
            "FACT_CHECKS": FactChecks(root / "fact-checks.json"), "REBUILDS": self.rebuilds,
            "FRAMES": SimpleNamespace(visual_context=lambda meeting_id: ""),
            "MEETING_CHAT": SimpleNamespace(snapshot=lambda meeting_id: []),
            "PLANS": SimpleNamespace(snapshot=lambda snapshot: None, apply_analysis=lambda snapshot, answer: 0),
            "REPOSITORIES": SimpleNamespace(resolve=lambda *args, **kwargs: {"kind": "all", "repositories": []}),
        }
        for name, value in stubs.items():
            patcher = patch.object(server, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target in (server.GOOGLE_CONTEXT, server.LOCAL_CONTEXT):
            patcher = patch.object(target, "augment", return_value="")
            patcher.start()
            self.addCleanup(patcher.stop)
        self.windows = transcript_chunks(SEGMENTS, server.transcript_line)

    def risks(self):
        return [item["text"] for item in self.journal.snapshot("m-archived") if item["category"] == "RISK"]

    def test_pre_glossary_analysis_already_used_the_participant_spelling(self):
        old = [{"id": "q", "text": "Then Zelmar spoke."}]
        self.rebuilds._update("m", state="done", chunks=["q"], source=analysis_rebuild.chunk_key(old))
        detail = {"participants": [{"name": "Zelmar"}], "transcript": [
            {"id": "q", "text": "Then Qoqri spoke.", "original_text": "Then Zelman spoke."}]}
        self.assertEqual(server.rebuild_state("m", detail)["state"], "done")
        detail["transcript"] = [{"id": "q", "text": "Then Zelman spoke."}]  # the glossary kept the recorded name
        self.assertEqual(server.rebuild_state("m", detail)["state"], "done")

    def test_a_glossary_edit_does_not_move_the_range_an_analysis_covered(self):
        said = {"timestamp": "2026-09-29T10:00:25+02:00", "source": "system", "text": "Xelmapia " * 9}
        shown = {**said, "text": "Zel " * 9, "original_text": said["text"]}
        self.assertEqual(server.analysis_window({"segments": [shown]}), server.analysis_window({"segments": [said]}))

    def test_glossary_fits_every_window_and_never_requeues_completed_analysis(self):
        root = Path(self.temp.name)
        archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
        lines = [dict(line, text="Xelmap " * 120 + f"end{n}") for n, line in enumerate(SEGMENTS[:36])]
        archive.sync_transcript({"meeting_id": "m", "status": "finished", "segments": lines})
        with patch.object(server, "ARCHIVE", archive):
            self.assertTrue(self.rebuilds.run("m"))
            self.assertNotIn("Names that may appear", self.adapter.calls[0][1])
            self.adapter.calls.clear()
            entries = [{"name": "Zelmapia", "mishearings": ["xelmap"]}] + [
                {"name": f"Qoqri{n}"} for n in range(1600)]
            server.save_preferences(root / "config.json", {"glossary": entries})
            self.assertEqual(server.rebuild_state("m")["state"], "done")
            self.assertTrue(self.rebuilds.run("m"))
            self.assertEqual(self.adapter.calls, [])
            server.rebuild_analysis("m")
            self.assertGreater(len(self.adapter.calls), 1)
            for _, prompt, _ in self.adapter.calls:
                hint = next(line for line in prompt.splitlines() if line.startswith("Names that may appear"))
                self.assertIn("Qoqri0", hint)
                self.assertIn("Zelmapia", hint)
                self.assertNotIn("xelmap", prompt.casefold())
                body = prompt.split("<transcript>\n")[1].split("\n</transcript>")[0]
                self.assertLessEqual(len(body) + len(hint) + 1, WINDOW)
            self.assertEqual(sum(p.count("Zelmapia ") for _, p, _ in self.adapter.calls), len(lines) * 120)

    def test_talk_prompt_applies_to_every_window_including_the_audience_questions(self):
        for local in (False, True):
            detail = webinar(local)
            lines = detail["transcript"]
            self.adapter.calls.clear()
            with self.subTest(local=local), patch.object(server.ARCHIVE, "detail", return_value=detail):
                self.assertAlmostEqual(server.MeetingArchive.speech_leader(lines)[1], .8, delta=.01)
                with patch.object(server.MeetingArchive, "is_talk", wraps=server.MeetingArchive.is_talk) as detect:
                    server.rebuild_analysis("m-archived")
                    detect.assert_called_once_with(lines)
                prompts = [prompt for _, prompt, _ in self.adapter.calls]
                windows = transcript_chunks(lines, server.transcript_line)
                self.assertEqual(len(prompts), len(windows))
                for prompt, window in zip(prompts, windows):
                    self.assertIn("тезис", prompt)
                    self.assertIn("вопросов и ответов", prompt)
                    self.assertIn("отдельным FACT", prompt)
                    self.assertIn("переход к вопросам", prompt)
                    body = prompt.split("<transcript>\n")[1].split("\n</transcript>")[0]
                    self.assertLessEqual(len(body), WINDOW)
                    self.assertEqual(body, "\n".join(map(server.transcript_line, window)))
                for text in [*THESES, *QA[0], *QA[1], CLOSING]:
                    self.assertIn(text, "".join(prompts))

    def test_ordinary_call_gets_no_talk_instructions(self):
        lines = [{"source": "microphone", "text": "Which plots were shaded? " * 100},
                 {"source": "system", "voice_id": "remote-1", "text": "Only the west plot. " * 100}]
        with patch.object(server.ARCHIVE, "detail", return_value=dict(DETAIL, title="Plot review", transcript=lines)), \
                patch.object(server, "session_rules", return_value="- нет"):
            server.rebuild_analysis("m-archived")
        (_, prompt, _), = self.adapter.calls
        self.assertNotIn("доклад", prompt)

    def test_without_ai_a_talk_has_no_summary_instead_of_its_closing_remark(self):
        root = Path(self.temp.name)
        archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
        for local in (False, True):
            detail = webinar(local)
            with self.subTest(local=local), patch.object(server.ARCHIVE, "detail", return_value=detail), \
                    patch.object(archive, "after_detail", return_value=(detail, True)):
                if local:
                    self.adapter.failing = True
                    self.assertFalse(self.rebuilds.run("m-archived"))
                    detail["journal"] = [{"category": "DECISION", "text": CLOSING}]
                summary = server.after_payload(archive, "m-archived", {}, 0)["summary"]["lines"]
                self.assertEqual(summary, [])
                page = archive._report_html(detail, []).split('id="summary"')[1].split("</div>")[0]
                self.assertIn("Проверенное краткое резюме пока не сформировано", page)
                self.assertNotIn(CLOSING, page)

    def test_a_partial_journal_shows_the_questions_and_no_closing_remark(self):
        root = Path(self.temp.name)
        archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
        detail = webinar(False)
        captures = ["QUESTION_CAPTURE: " + json.dumps(dict(kind="substantive", direction="general",
                    question=q, evidence=q, answer_quote=a)) for q, a in QA]
        server.apply_analysis(dict(detail, meeting=detail["title"], segments=detail["transcript"]),
                              "\n".join([*captures, "FACT — " + CLOSING]), [])
        detail["journal"] = archive.journal
        self.assertEqual(archive.report_summary(detail), [question for question, _ in QA])

    def test_the_whole_meeting_is_analysed_once_and_a_rerun_adds_nothing(self):
        self.assertTrue(self.rebuilds.run("m-archived"))
        self.assertEqual(len(self.adapter.calls), len(self.windows))
        self.assertEqual(sorted(self.risks()), sorted(f"Окно до {window[-1]['timestamp']}" for window in self.windows),
                         "every window reached Call overview, to the last line")
        self.assertIn(SEGMENTS[-1]["text"], self.adapter.calls[-1][1])
        self.assertEqual({options["resume"] for _, _, options in self.adapter.calls[1:]}, {"thread-rebuild"})
        state = self.rebuilds.snapshot("m-archived")
        self.assertEqual((state["state"], state["done"], state["total"]), ("done", len(self.windows), len(self.windows)))
        items = len(self.journal.snapshot("m-archived"))
        self.assertTrue(self.rebuilds.run("m-archived"))
        self.assertEqual((len(self.adapter.calls), len(self.journal.snapshot("m-archived"))), (len(self.windows), items))
        # The live meeting's thread and state are untouched; nothing was reported or delivered.
        self.assertEqual((self.copilot.thread_id, self.copilot.meeting_id, self.copilot.busy),
                         ("live-thread", "m-live", False))
        self.assertEqual(self.copilot.analysis["state"], "idle")
        self.assertEqual(self.reports, [])

    def test_a_rebuild_of_an_earlier_transcript_is_pending_again(self):
        self.assertTrue(self.rebuilds.run("m-archived"))
        self.assertEqual(server.rebuild_state("m-archived")["state"], "done")
        added = {"id": "late", "timestamp": "2026-10-28T15:00:00+03:00", "speaker": "Иван", "text": "Финальная реплика"}
        server.ARCHIVE.detail = lambda meeting_id: dict(DETAIL, transcript=SEGMENTS + [added],
                                                       journal=self.journal.snapshot(meeting_id))
        state = server.rebuild_state("m-archived")
        self.assertEqual((state["state"], state["suggested"]), ("needed", True))
        sent = len(self.adapter.calls)
        self.assertTrue(self.rebuilds.run("m-archived"))
        self.assertEqual(len(self.adapter.calls), sent + 1, "only the changed last window is sent")
        self.assertIn("Финальная реплика", self.adapter.calls[-1][1])
        self.assertEqual(server.rebuild_state("m-archived")["state"], "done")

    def test_a_failing_ai_keeps_the_mark_and_the_next_run_resumes(self):
        self.rebuilds.failed("m-archived")
        real = ScriptedAdapter.call
        calls = []

        def fail_on_third(adapter, choice, prompt, **options):
            calls.append(1)
            adapter.failing = len(calls) == 3
            return real(adapter, choice, prompt, **options)
        with patch.object(ScriptedAdapter, "call", fail_on_third):
            self.assertFalse(self.rebuilds.run("m-archived"))
        state = self.rebuilds.snapshot("m-archived")
        self.assertEqual((state["state"], state["done"]), ("error", 2))
        self.assertIn("401", state["message"])
        self.assertEqual(self.rebuilds.pending(), ["m-archived"])
        self.adapter.failing = False
        self.assertTrue(self.rebuilds.run("m-archived"))
        self.assertEqual(len(self.adapter.calls), len(self.windows), "the two analysed windows were not sent again")
        self.assertEqual(len(self.risks()), len(self.windows))
        self.assertEqual(self.rebuilds.pending(), [])

    def test_a_meeting_still_recording_or_gone_is_not_rebuilt(self):
        with patch.object(server.ARCHIVE, "detail", lambda meeting_id: dict(DETAIL, status="recording")):
            with self.assertRaises(ValueError):
                server.rebuild_analysis("m-archived")
        self.rebuilds.failed("gone")
        self.assertTrue(self.rebuilds.run("gone"))
        self.assertEqual(self.rebuilds.pending(), [])

    def test_the_endpoint_starts_a_rebuild_and_reports_progress(self):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        except PermissionError:
            httpd = None  # The sandbox can forbid even loopback sockets.
        else:
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            self.addCleanup(httpd.server_close)
            self.addCleanup(httpd.shutdown)

        def request(method, path, body=None, headers=None):
            if httpd is None:
                from test_state_poll import response as in_memory
                fields = "".join(f"{key}: {value}\r\n" for key, value in (headers or {}).items())
                raw = in_memory(method, path, headers=fields, body=body)
                return int(raw.split()[1]), raw.split(b"\r\n\r\n", 1)[1]
            conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=10)
            conn.request(method, path, json.dumps(body) if body is not None else None,
                         {"Content-Type": "application/json", **(headers or {})})
            response = conn.getresponse()
            return response.status, response.read()

        status, _ = request("POST", "/api/archive/analyze", {"meeting_id": "m-archived"}, {"Origin": "https://evil.example"})
        self.assertEqual(status, 403)
        status, body = request("POST", "/api/archive/analyze", {"meeting_id": "nope"})
        self.assertEqual(status, 400, body)
        status, body = request("POST", "/api/archive/analyze", {"meeting_id": "m-archived"})
        self.assertEqual(status, 200, body)
        for _ in range(200):
            state = json.loads(request("GET", "/api/archive/analyze?meeting_id=m-archived")[1])["analysis_rebuild"]
            if state["state"] != "running":
                break
            threading.Event().wait(0.05)
        self.assertEqual(state["state"], "done")
        self.assertEqual(len(self.risks()), len(self.windows))


if __name__ == "__main__":
    unittest.main()
