"""Private, synthetic call reviews. No listening socket, provider or delivery credentials."""
import io
import json
from pathlib import Path
import subprocess
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cloud_sync
import library_ask
import markdown_export
import mcp_server
import server
from ai_providers import AIChoiceError, Reply
from archive import MeetingArchive, _atomic_json
from call_review import CallReviews, ReviewError, parse

QUOTE = "I will send the proposal by Friday."
AT = "2026-02-01T10:01:05Z"
ROW = {"step": 1, "score": 2, "quote": QUOTE}
PROMISE = {"who": "Anna", "what": "send the proposal", "when": "Friday", "quote": QUOTE}
PRIVATE = "private-correction-marker"


def reply(rows=None, promises=None):
    return Reply(json.dumps({"rows": rows if rows is not None else [ROW], "promises": promises or []}),
                 "fixture-model", "")


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = MeetingArchive(self.root / "recordings", self.root / "archive",
                                      self.root / "reports", self.root / "config")
        self.call = {"meeting_id": "m1", "meeting": "Example", "status": "finished",
                     "started_at": "2026-02-01T10:00:00Z", "updated_at": "2026-02-01T10:15:00Z",
                     "segments": [{"source": "system", "speaker": "Anna", "text": QUOTE, "timestamp": AT}]}
        self.archive.sync_transcript(self.call)
        self.run_ai = Mock(return_value=reply(promises=[PROMISE]))
        self.jobs = CallReviews(self.archive, self.run_ai)
        self.version = self.jobs.save_checklist("My checklist", "Next step agreed")

    def api(self, action=None, **values):
        method = "POST" if action else "GET"
        body = json.dumps(dict(action=action, meeting_id="m1", language="en", **values)).encode()
        raw = (f"{method} /api/call-review?meeting_id=m1&language=en HTTP/1.0\r\n"
               f"Host: localhost:8000\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body
        output = io.BytesIO()
        connection = SimpleNamespace(makefile=lambda *_: io.BytesIO(raw), sendall=output.write)
        with patch.object(server, "CALL_REVIEWS", self.jobs):
            server.Handler(connection, ("127.0.0.1", 1), SimpleNamespace(server_port=8000))
        return json.loads(output.getvalue().split(b"\r\n\r\n")[1])

    def review(self, version=None, **kwargs):
        self.jobs.submit("m1", "en", version or self.version, **kwargs).join(5)
        self.assertFalse(self.jobs.worker.is_alive())
        return self.jobs.snapshot("m1", "en")

    def test_strict_json_rows_types_order_and_bounds(self):
        invalid = [reply([{**ROW, "score": value}]).text for value in (True, 1.0, -1, 3, "2", None)]
        invalid += [reply(rows).text for rows in ([], [ROW, ROW], [{**ROW, "step": True}], [{**ROW, "step": 2}],
                    [{**ROW, "quote": "x" * 301}], [{**ROW, "quote": []}], [{**ROW, "speaker": "Invented"}])]
        invalid += ["null", "[]", "", "} {", '{"rows": [], "rows": [], "promises":[]}',
                    reply().text.replace('"score": 2', '"score": 1, "score": 2'),
                    reply(promises=[PROMISE] * 31).text, reply(promises=[{**PROMISE, "when": 2}]).text,
                    reply(promises=[{**PROMISE, "who": "x" * 101}]).text, reply(promises=[{}]).text]
        for raw in invalid:
            with self.subTest(raw=raw[:90]), self.assertRaises(ValueError):
                parse(raw, 1, [])
        with self.assertRaises(ValueError):
            parse(reply([ROW, ROW]).text, 2, [])
        self.assertEqual(parse(reply([{"step": 1, "score": 0}]).text, 1, [])["rows"], [{"score": 0, "proof": None}])
        self.assertEqual(parse("```json\n" + reply([{"step": 1, "score": 0}]).text + "\n```", 1, [])["promises"], [])

    def test_partial_words_signs_provisional_and_missing_time_are_not_proof(self):
        line = {"speaker": "Anna", "timestamp": AT, "text": "The balance is -100 units today."}
        for quote, overrides in (("100 units today", {}), ("balance is +100 units", {}),
                                 ("units today", {"provisional": True}), ("units today", {"timestamp": ""}),
                                 ("units today", {"speaker": ""}), ("balance is -10", {})):
            raw = reply([{**ROW, "quote": quote}]).text
            self.assertIsNone(parse(raw, 1, [{**line, **overrides}])["rows"][0]["proof"])
        raw = reply([{**ROW, "quote": "THE BALANCE IS -100 UNITS"}]).text
        self.assertEqual(parse(raw, 1, [line])["rows"][0]["proof"]["quote"], "The balance is -100 units")

    def test_proof_is_unique_spoken_evidence_and_dates_are_literal(self):
        invented = "I promise to deliver by Monday."
        _atomic_json(self.archive.config_root / "meeting-chat.json", {"items": [
            {"meeting_id": "m1", "sender": "Pat", "text": invented, "captured_at": AT}]})
        version = self.jobs.save_checklist("Review", "Deadline\nOwner\nBudget\nApproval")
        self.run_ai.return_value = reply([ROW, {"step": 2, "score": 1, "quote": invented},
                                          {"step": 3, "score": 2, "quote": "Made up quote"},
                                          {"step": 4, "score": 0, "quote": ""}],
                                         [PROMISE, {**PROMISE, "when": "2026-02-06"},
                                          {**PROMISE, "quote": invented, "who": "Pat", "what": "deliver"},
                                          {**PROMISE, "what": "ship it next week"}, {**PROMISE, "who": "Pat"}])
        result = self.review(version)["review"]
        self.assertIn(invented, self.run_ai.call_args.args[0])
        self.assertNotIn(invented, str(result))
        expected = {"speaker": "Anna", "at": AT, "quote": QUOTE}
        self.assertEqual([row["proof"] for row in result["rows"]], [expected, None, None, None])
        self.assertEqual([row["score"] for row in result["rows"]], [2, 1, 2, 0])
        self.assertEqual([p["when"] for p in result["promises"]], ["Friday", ""])
        self.assertEqual(result["promises"][0]["proof"], expected)
        self.assertEqual(result["model"], "fixture-model")
        self.call["segments"].append({**self.call["segments"][0], "speaker": "Bob", "timestamp": "2026-02-01T10:02:00Z"})
        self.archive.sync_transcript(self.call)
        self.run_ai.return_value = reply(promises=[PROMISE])
        ambiguous = self.review()["review"]
        self.assertIsNone(ambiguous["rows"][0]["proof"])
        self.assertEqual(ambiguous["promises"], [])

    def test_checklists_are_data_and_snapshots_survive_edits_and_restarts(self):
        en, ru = (self.jobs.checklists(lang) for lang in ("en", "ru"))
        self.assertEqual([c["name"] for c in en[:3]], ["Discovery", "Demo", "Follow-up"])
        self.assertEqual([len(c["steps"]) for c in en[:3] + ru[:3]], [10] * 6)
        self.assertNotEqual(en[0]["version"], ru[0]["version"])
        self.assertEqual(en[-1], ru[-1])
        self.assertFalse(self.api("save", name="Overwrite", steps="Step", previous=en[0]["version"])["ok"])
        self.assertFalse(self.api("save", name="Blank", steps="  ")["ok"])
        self.assertFalse(self.api("save", name="Long", steps="A\n" * 31)["ok"])
        saved = self.review()["review"]
        edit = self.api("save", name="New name", steps="Edited\nAnother", previous=self.version)
        self.assertNotEqual(edit["version"], self.version)
        again = CallReviews(self.archive, self.run_ai)
        self.assertEqual(again.snapshot("m1", "ru")["review"], saved)
        self.assertEqual(saved["checklist"], en[-1])
        self.assertEqual(again.checklists("en")[-1]["steps"], ["Edited", "Another"])
        self.assertFalse(self.api("run", version=self.version)["ok"])
        self.jobs.custom.write_text("[")
        self.assertFalse(self.api("save", name="New", steps="Hello")["ok"])
        self.assertEqual(self.jobs.custom.read_text(), "[")

    def test_api_corrections_require_confirmation_and_survive_rerun(self):
        self.assertTrue(self.api("run", version=self.version)["ok"])
        self.jobs.worker.join(5)
        first = self.api()["review"]
        params = dict(step=1, score=1, reason=PRIVATE, revision=first["revision"])
        for bad in ({"reason": " "}, {"reason": "x" * 501}, {"step": False}, {"step": -1}, {"score": True}):
            self.assertFalse(self.api("correct", **{**params, **bad})["ok"])
        self.assertTrue(self.api("correct", **params)["ok"])
        self.assertFalse(self.api("correct", **params)["ok"])
        saved = self.api()["review"]
        correction = saved["rows"][0]["correction"]
        self.assertEqual((correction["score"], correction["reason"], correction["ai_score"]), (1, PRIVATE, 2))
        self.assertTrue(correction["at"])
        for confirm, revision in ((False, saved["revision"]), ("true", saved["revision"]), (True, first["revision"])):
            self.assertEqual(self.api("run", version=self.version, confirm=confirm, revision=revision)["error"], "confirm")
        self.run_ai.assert_called_once()
        self.run_ai.return_value = reply([{**ROW, "score": 0, "quote": ""}])
        self.assertTrue(self.api("run", version=self.version, confirm=True, revision=saved["revision"])["ok"])
        self.jobs.worker.join(5)
        updated = self.api()["review"]
        self.assertEqual(updated["rows"][0]["correction"], correction)
        self.assertEqual(updated["rows"][0]["score"], 0)
        self.assertNotIn(PRIVATE, self.run_ai.call_args.args[0])
        self.run_ai.return_value = "bad"
        failed = self.review(confirm=True, revision=updated["revision"])
        self.assertEqual(failed["state"], "failed")
        self.assertEqual(failed["review"], updated)

    def test_one_worker_and_transcript_changes_during_and_after_review(self):
        prior = self.review()["review"]
        finish = threading.Event()
        self.run_ai.side_effect = lambda _: (finish.wait(8), reply())[1]
        worker = self.jobs.submit("m1", "en", self.version)
        try:
            self.assertEqual(self.api()["state"], "running")
            self.assertEqual(self.api("run", version=self.version)["error"], "busy")
            self.assertEqual(self.api("correct", revision=prior["revision"], step=1, reason="x", score=1)["error"], "busy")
            self.call["segments"][0]["text"] = "The proposal was cancelled."
            self.archive.sync_transcript(self.call)
        finally:
            finish.set()
            worker.join(5)
        result = self.api()
        self.assertEqual((result["state"], result["reason"], result["stale"]), ("failed", "stale", True))
        self.assertEqual(prior, result["review"])
        self.assertEqual(self.api("correct", revision=prior["revision"], step=1, reason="x", score=1)["error"], "stale")

    def test_ai_purpose_and_failures_are_plain(self):
        with patch.object(server.AI, "run", return_value=reply()) as run:
            server.CALL_REVIEWS.run("sample")
            run.assert_called_once_with("summary_rewrite", "sample", timeout=180)
        for error, reason in [(AIChoiceError("needs_choice", PRIVATE), "ai_needs_choice"),
                              (AIChoiceError("unavailable", PRIVATE), "ai_unavailable"),
                              (TimeoutError(PRIVATE), "timeout"), (RuntimeError(PRIVATE), "error")]:
            self.run_ai.side_effect = error
            state = self.review()
            self.assertEqual(state["reason"], reason)
            self.assertNotIn(PRIVATE, str(state))
        for value in ("../m1", "", {}, False):
            with self.assertRaises(ReviewError):
                self.jobs.snapshot(value, "en")
        self.archive.sync_transcript({**self.call, "status": "paused"})
        self.assertEqual(self.api("run", version=self.version)["error"], "not_ready")

    def test_complete_long_call_or_plain_refusal(self):
        self.call["segments"][0]["text"] = "first " + "1234 " * 34_000 + "last words"
        self.archive.sync_transcript(self.call)
        self.assertEqual(self.review()["state"], "done")
        self.assertIn(self.call["segments"][0]["text"], self.run_ai.call_args.args[0])
        self.call["segments"][0]["text"] *= 2
        self.archive.sync_transcript(self.call)
        self.assertEqual(self.review()["reason"], "too_long")
        self.run_ai.assert_called_once()

    def test_lost_audio_and_joined_recording_chunks(self):
        self.assertFalse(self.api()["weak"])
        self.call["capture_warnings"] = [{"reason": "system-audio-lost", "started_at": "2026-02-01T10:09:00Z"}]
        self.archive.sync_transcript(self.call)
        self.assertTrue(self.api()["weak"])
        self.call["capture_warnings"] = []
        folder = self.archive.recordings_root / "one"
        _atomic_json(folder / "meta.json", {"started": self.call["started_at"], "ended": self.call["updated_at"],
                                            "capture_problems": ["far_end_not_recorded"]})
        self.archive.sync_transcript({**self.call, "recording_dir": str(folder)})
        self.assertTrue(self.api()["weak"])
        self.archive.sync_transcript({**self.call, "meeting_id": "m2", "started_at": self.call["updated_at"],
                                      "updated_at": "2026-02-01T10:20:00Z", "recording_dir": str(folder.parent / "two"),
                                      "segments": [{"timestamp": "2026-02-01T10:16:00Z", "text": "Second part"}]})
        result = self.review()
        self.assertIn("Second part", self.run_ai.call_args.args[0])
        self.assertEqual(result["review"], self.jobs.snapshot("m2", "en")["review"])
        self.assertTrue(self.jobs.snapshot("m2", "en")["weak"])

    def test_review_never_enters_delivery_exports_mcp_or_cloud(self):
        archive = self.archive
        before = archive.source_signature(archive.report_detail("m1"))
        review = self.review()["review"]
        self.jobs.correct("m1", review["revision"], 1, 0, PRIVATE)
        self.assertIn(PRIVATE, str(self.api()["review"]))
        self.assertEqual(before, archive.source_signature(archive.report_detail("m1")))
        with patch.object(archive, "_print_pdf", side_effect=lambda html, pdf: pdf.write_bytes(html.read_bytes())):
            report = archive.generate_report("m1", deliver=False)
        detail = archive.report_detail("m1")
        drive = self.root / "drive"
        telegram = archive.config_root / "telegram.env"
        telegram.write_text("# fixture")
        _atomic_json(archive.config_root / "delivery.json", {
            "email_to": "owner@example.org", "drive_local_path": str(drive), "telegram_account": "synthetic",
            "telegram_config": str(telegram), "twenty_enabled": True, "twenty_key_saved": True,
            "twenty_url": "https://crm.example.org"})
        sent = subprocess.CompletedProcess([], 0, '{"id":"sent","ok":true,"status":"sent","message_id":7}', "")
        with patch.object(archive.delivery_settings, "executable", return_value="/fake/gws-work"), \
                patch("archive.subprocess.run", return_value=sent) as calls, \
                patch.object(archive.delivery_settings, "twenty_client"), \
                patch("twenty_crm.deliver", return_value={"twenty_status": "sent"}) as crm:
            result = archive.deliver(detail, report, manual=True)
        self.assertEqual([result[k + "_status"] for k in ("drive", "mail", "telegram", "twenty")],
                         ["uploaded", "sent", "sent", "sent"])
        self.assertEqual({p.name for p in drive.rglob("*") if p.is_file()},
                         {"index.html", "meeting-report.pdf", "transcript.txt"})
        cloud = dict(cloud_sync.parts(archive, detail))
        self.assertEqual(set(cloud), {"title", "started_at", "seconds", "index.html", "transcript.txt"})
        markdown = self.root / "markdown"
        markdown.mkdir()
        self.assertEqual(markdown_export.copy_all(archive, str(markdown)), 1)
        meeting = archive.detail("m1")
        with patch("mcp_server.api", return_value={"meeting": meeting, "meetings": archive.list_meetings()}):
            mcp = [mcp_server.call(tool, {"meeting_id": "m1"}) for tool in ("list_meetings", "get_meeting", "get_transcript")]
        outputs = [detail, archive.outcome_markdown(detail), calls.call_args_list, crm.call_args, mcp,
                   library_ask.retrieve([meeting], "proposal"), cloud]
        for folder in (archive.reports_root, archive.archive_root, archive.recordings_root, drive, markdown):
            outputs.extend(p.read_bytes() for p in folder.rglob("*") if p.is_file())
        for output in outputs:
            for marker in (PRIVATE, "My checklist", "fixture-model"):
                self.assertNotIn(marker, str(output))
