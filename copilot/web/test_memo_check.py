"""MEETONTRACK-163: one memo check per meeting, offline, kept in the report.

All names, texts and addresses are invented.
"""

import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import memo_check
from ai_providers import PURPOSES, AIChoiceError, default_adapters
from archive import MeetingArchive

SCHEMA = Path(__file__).resolve().parents[2] / "docs" / "config.schema.json"
PLAN = {
    "items": [
        {"id": "q1", "kind": "question", "text": "What budget is set for the pilot this year?"},
        {"id": "r1", "kind": "risk", "text": "Legal review may delay the pilot."},
        {"id": "q2", "kind": "question", "text": "Who signs off the purchase?"},
    ],
    "memo_markdown": "Anna Petrova said in October that the start is in April.",
}
SEGMENTS = [
    {"speaker": "Anna Petrova", "timestamp": "2026-11-20T10:01:00Z", "text": "The budget is approved for one quarter."},
    {"speaker": "Anna Petrova", "timestamp": "2026-11-20T10:02:00Z", "text": "We plan to start in March."},
]


def answer(questions=(), differs=()):
    return "Here it is:\n" + json.dumps({"questions": list(questions), "differs": list(differs)}) + "\nDone."


class MemoCheckTests(unittest.TestCase):
    def test_purpose_is_listed(self):
        self.assertIn("memo_check", PURPOSES)
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        self.assertIn("memo_check", schema["$defs"]["task"]["enum"])

    def test_prompt_numbers_lines(self):
        text = memo_check.prompt(PLAN, SEGMENTS)
        self.assertIn("q1: What budget", text)
        self.assertIn("[0] Anna Petrova: ", text)
        self.assertIn("[1] Anna Petrova: We plan to start in March.", text)
        self.assertNotIn("r1:", text)
        lowered = text.casefold()
        for adapter in default_adapters():
            for name in (adapter.name, adapter.label):
                self.assertNotIn(name.casefold(), lowered)
        with self.assertRaises(ValueError) as caught:
            memo_check.prompt(PLAN, [{"speaker": "Anna Petrova", "text": "word " * 50_000}])
        self.assertEqual(str(caught.exception), "too_long")

    def test_answered_needs_quote_from_its_line(self):
        result = memo_check.parse(answer([{"id": "q1", "status": "answered", "segment": 0,
                                           "quote": "budget  is APPROVED"}]), PLAN, SEGMENTS)
        self.assertEqual(result["state"], "done")
        first = result["questions"][0]
        self.assertEqual((first["id"], first["status"], first["speaker"], first["at"]),
                         ("q1", "answered", "Anna Petrova", "2026-11-20T10:01:00Z"))
        self.assertEqual(first["quote"], "budget is APPROVED")

    def test_invented_quote_is_dropped(self):
        for entry in ({"id": "q1", "status": "answered", "segment": 0, "quote": "budget is unlimited"},
                      {"id": "q1", "status": "answered", "segment": 1, "quote": "budget is approved"},
                      {"id": "q1", "status": "answered", "segment": 7, "quote": "budget is approved"}):
            first = memo_check.parse(answer([entry]), PLAN, SEGMENTS)["questions"][0]
            self.assertEqual((first["status"], first["quote"]), ("open", ""), entry)

    def test_unknown_and_missing_ids(self):
        result = memo_check.parse(answer([{"id": "q9", "status": "answered", "segment": 0,
                                           "quote": "budget is approved"}]), PLAN, SEGMENTS)
        self.assertEqual([(q["id"], q["status"]) for q in result["questions"]], [("q1", "open"), ("q2", "open")])

    def test_differs_needs_memo_words(self):
        kept = memo_check.parse(answer(differs=[{"memo": "the start is in April", "segment": 1,
                                                 "quote": "start in March"}]), PLAN, SEGMENTS)["differs"]
        self.assertEqual(len(kept), 1)
        self.assertTrue(kept[0]["key"].startswith("differs:"))
        self.assertEqual(len(kept[0]["key"]), len("differs:") + 12)
        self.assertEqual((kept[0]["memo"], kept[0]["quote"], kept[0]["speaker"]),
                         ("the start is in April", "start in March", "Anna Petrova"))
        dropped = memo_check.parse(answer(differs=[{"memo": "the start is in May", "segment": 1,
                                                    "quote": "start in March"}]), PLAN, SEGMENTS)["differs"]
        self.assertEqual(dropped, [])

    def test_verdict_keeps_the_model_that_made_it(self):
        """Owner audit rule: the stored verdict names the exact model the AI service reported (L)."""
        from ai_providers import Reply
        detail = {"meeting_id": "m1", "transcript": SEGMENTS}
        reply = Reply(answer([{"id": "q1", "status": "answered", "segment": 0, "quote": "budget is approved"}]),
                      "synthetic-model-7", "")
        result = memo_check.check(detail, PLAN, lambda prompt: reply)
        self.assertEqual((result["state"], result["model"]), ("done", "synthetic-model-7"))
        failed = memo_check.check(detail, PLAN, lambda prompt: Reply("no json", "synthetic-model-7", ""))
        self.assertEqual(failed, {"state": "failed", "reason": "ai_no_answer", "model": "synthetic-model-7"})

    def test_incoming_without_plan_and_manual_change_during_final_pass(self):
        import server
        from ai_providers import Reply
        with tempfile.TemporaryDirectory() as folder:
            journal = server.MeetingJournal(Path(folder) / "journal.json")
            questions = [journal.add("INCOMING_QUESTION", text, "m1", "Test", "transcript",
                                     evidence=text, anchor_at="2026-11-20T10:00:00Z")
                         for text in ("Already live?", "Which region?", "When?")]
            detail = {"meeting_id": "m1", "journal": journal.snapshot("m1"), "transcript": [
                {"source": "system", "text": "In the west."},
                {"source": "microphone", "text": "The export shipped on Friday."}]}

            def run(task, prompt, **kwargs):
                self.assertEqual(task, "memo_check")
                self.assertIn("Already live?", prompt)
                self.assertIn("The export shipped on Friday.", prompt)
                journal.set_status("m1", questions[2]["id"], "clarify")
                return Reply(json.dumps({"incoming": [
                    dict(id=q["id"], status="answered", question="Is the export live?", answer="Shipped Friday.",
                         segment=i, quote=detail["transcript"][i]["text"]) for q, i in zip(questions, [1, 0, 1])
                ]}), "synthetic-model", "")

            with patch.object(server, "JOURNAL", journal), patch.object(server.ARCHIVE, "memo_plan", return_value=None), \
                    patch.object(server.AI, "run", side_effect=run) as ai:
                result = server.ARCHIVE.memo_checker(detail)
            ai.assert_called_once()
            self.assertIsNone(memo_check.current(result, detail["transcript"]))
            manual, unknown, answered = server.MeetingJournal(journal.path).snapshot("m1")
            self.assertEqual((manual["status"], manual["status_source"]), ("clarify", "manual"))
            self.assertEqual((unknown["status"], unknown["answer"]), ("open", ""))
            self.assertEqual((answered["question"], answered["answer"]), ("Is the export live?", "Shipped Friday."))
            self.assertEqual(answered["answer_quote"], detail["transcript"][1]["text"])
            self.assertEqual(answered["answer_model"], "synthetic-model")

    def test_server_passes_the_reply_with_its_model(self):
        import server
        from ai_providers import Reply
        detail = {"meeting_id": "m1", "transcript": SEGMENTS}
        reply = Reply(answer(), "synthetic-model-7", "")
        with patch.object(server.ARCHIVE, "memo_plan", return_value=PLAN), \
                patch.object(server.AI, "run", return_value=reply) as run:
            result = server.ARCHIVE.memo_checker(detail)
        self.assertEqual(run.call_args.args[0], "memo_check")
        self.assertEqual(result["model"], "synthetic-model-7")

    def test_general_questions_share_the_memo_call_but_have_their_own_windows(self):
        first = {"category": "OPEN_QUESTION", "id": "a", "source": "meeting_chat",
                 "text": "How do agents exchange messages?", "evidence": "Чат · 10:00 · chat-1"}
        second = {"category": "OPEN_QUESTION", "id": "b", "source": "transcript",
                  "text": "Как запустить задачу?", "anchor_at": "2026-11-20T10:09:00Z"}
        lines = [
            {"speaker": "Lee", "timestamp": "2026-11-20T10:05:00Z", "text": "They use a shared queue."},
            {"speaker": "Ира", "timestamp": "2026-11-20T10:19:00Z", "text": "Нажмите кнопку запуска."},
        ]
        detail = {"transcript": lines, "journal": [first, second], "meeting_chat": [
            {"id": "chat-1", "sender": "Pat", "text": first["text"], "captured_at": "2026-11-20T10:00:00Z"}]}
        prompts = []
        answers = [dict(id=q["id"], status="answered", segment=i, quote=lines[i]["text"])
                   for i, q in enumerate((first, second))]
        result = memo_check.check(detail, PLAN, lambda p: prompts.append(p) or json.dumps({"general": answers}))
        self.assertEqual(len(prompts), 1)
        self.assertIn("q1: What budget", prompts[0])
        self.assertIn(first["text"], prompts[0])
        self.assertIn(second["text"], prompts[0])
        self.assertEqual([(a["id"], a["answer_quote"]) for a in result["general"]],
                         [("a", lines[0]["text"]), ("b", lines[1]["text"])])
        # An oversized transcript must not produce a memo verdict from the windows alone.
        long_call = {**detail, "transcript": lines + [dict(lines[1], timestamp="2026-11-20T11:00:00Z",
                                                            text="unrelated " * 300)]}
        with patch.object(memo_check, "MAX_PROMPT", 2200):
            partial = memo_check.check(long_call, PLAN, lambda p: prompts.append(p) or json.dumps({"general": answers}))
        self.assertEqual(len(prompts), 2)
        self.assertNotIn("unrelated", prompts[-1])
        self.assertEqual(partial, {"state": "failed", "reason": "too_long", "general": result["general"]})
        # If both parts fit separately, keep the full memo and batch all general questions once.
        from ai_providers import Reply
        prompts.clear()
        def run(prompt):
            prompts.append(prompt)
            if '"general"' in prompt:
                return Reply(json.dumps({"general": answers}), "window-model", "")
            return Reply(answer(), "memo-model", "")

        with patch.object(memo_check, "MAX_PROMPT", 2200):
            split = memo_check.check(detail, {**PLAN, "memo_markdown": "m" * 800}, run)
        self.assertEqual(len(prompts), 2)
        self.assertEqual((split["model"], split["general_model"]), ("memo-model", "window-model"))
        self.assertEqual(split["general"], result["general"])
        answers[0]["id"], answers[1]["id"] = "b", "a"
        result = memo_check.check(detail, PLAN, lambda p: json.dumps({"general": answers}))
        self.assertEqual(result["general"], [])  # one before the question, one too late

    def test_general_question_stays_open_without_a_verified_answer(self):
        question = {"id": "a", "category": "OPEN_QUESTION", "source": "transcript",
                    "text": "How do agents exchange messages?", "anchor_at": "2026-11-20T10:00:00Z"}
        spoken = {"speaker": "Lee", "timestamp": "2026-11-20T10:04:00Z", "text": "They use a shared queue."}
        for line, quote in [
                (spoken, "They use HTTP."), (spoken, "hared queue"), (spoken, ""),
                (dict(spoken, text="Agents exchange messages."), "Agents exchange messages."),
                (dict(spoken, text=question["text"]), question["text"].rstrip("?")),
                (dict(spoken, text="Как общаются агенты?"), "Как общаются агенты?"),
                (dict(spoken, text="I will tell you later."), "I will tell you later."),
                (dict(spoken, text="Я расскажу об этом позже."), "Я расскажу об этом позже."),
                (dict(spoken, timestamp=question["anchor_at"]), spoken["text"]),
                (dict(spoken, timestamp="2026-11-20T10:10:01Z"), spoken["text"]),
                (dict(spoken, timestamp=""), spoken["text"]), (dict(spoken, speaker=""), spoken["text"]),
                (dict(spoken, provisional=True), spoken["text"]), (dict(spoken, source="meeting_chat"), spoken["text"])]:
            with self.subTest(line=line, quote=quote):
                result = memo_check.check({"journal": [question], "transcript": [line, spoken]}, None,
                    lambda p: json.dumps({"general": [{"id": "a", "status": "answered", "segment": 0, "quote": quote}]}))
                self.assertEqual(result["general"], [])
        for change in ({"status": "resolved"}, {"status": "closed"}, {"status_source": "manual"}, {"anchor_at": ""}):
            self.assertIsNone(memo_check.check({"journal": [{**question, **change}], "transcript": [spoken]},
                                               None, lambda p: self.fail("unexpected check")))

    def test_final_pass_keeps_open_questions_and_concurrent_answers(self):
        import server
        with tempfile.TemporaryDirectory() as folder:
            journal = server.MeetingJournal(Path(folder) / "journal.json")
            first, second = [journal.add("OPEN_QUESTION", text, "m1", "Talk", "transcript",
                                         anchor_at="2026-11-20T10:00:00Z")
                             for text in ("When does the pilot start?", "Who is in charge?")]
            detail = {"journal": journal.snapshot("m1"), "transcript": SEGMENTS}
            journal.set_status("m1", first["id"], "resolved", source="analysis", evidence="A live answer")
            before = journal.snapshot("m1")
            journal.settle(memo_check.check(detail, None, lambda p: json.dumps({"general": [
                {"id": first["id"], "status": "answered", "segment": 1, "quote": SEGMENTS[1]["text"]},
                {"id": second["id"], "status": "open", "segment": 0, "quote": SEGMENTS[0]["text"]},
            ]})))
            self.assertEqual(journal.snapshot("m1"), before)

    def test_split_call_does_not_take_the_earlier_part_memo(self):
        """The memo lookup keeps the logical call boundaries (C, Codex P1)."""
        import server
        from call_plan import CallPlans
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "plans.json").write_text(json.dumps({"version": 1, "plans": [{
                "id": "plan-a", "starts_at": "2026-09-29T10:00:00+02:00", "attendee_aliases": ["Alex Sample"],
                "title": "Sample preparation", "items": [{"id": "q1", "kind": "question", "text": "Budget?"}]}]}))
            plans = CallPlans(root / "plans.json", root / "state.json")
            first = {"meeting_id": "part-a", "title": "Generic video call", "started_at": "2026-09-29T08:04:00Z",
                     "remote_attendees": ["Alex Sample"]}
            with patch.object(server, "PLANS", plans):
                self.assertEqual(server._archive_plan(first)["id"], "plan-a")
                second = {**first, "meeting_id": "part-b", "physical_meeting_id": "part-a", "explicit_boundary": True}
                self.assertIsNone(server._archive_plan(second))

    def test_outcomes(self):
        detail = {"meeting_id": "m1", "transcript": SEGMENTS}

        def raising(error):
            def run(prompt):
                raise error
            return run

        self.assertEqual(memo_check.check(detail, PLAN, lambda prompt: "no json"),
                         {"state": "failed", "reason": "ai_no_answer"})
        self.assertEqual(memo_check.check(detail, PLAN, raising(TimeoutError("slow"))),
                         {"state": "failed", "reason": "timeout"})
        self.assertEqual(memo_check.check(detail, PLAN, raising(AIChoiceError("needs_choice", ""))),
                         {"state": "unavailable", "reason": "ai_needs_choice"})
        # A choice exists, but the provider cannot run it now: that reason is kept, not "no AI chosen" (M).
        why = "Synthetic AI does not offer the model synthetic-1 now. Choose a model again."
        self.assertEqual(memo_check.check(detail, PLAN, raising(AIChoiceError("unavailable", why))),
                         {"state": "unavailable", "reason": "ai_unavailable", "detail": why})
        self.assertEqual(memo_check.check(detail, PLAN, raising(RuntimeError("boom"))),
                         {"state": "failed", "reason": "error"})
        calls = []
        no_questions = {"items": [PLAN["items"][1]], "memo_markdown": PLAN["memo_markdown"]}
        for plan in (no_questions, None):
            self.assertIsNone(memo_check.check(detail, plan, lambda prompt: calls.append(prompt) or "{}"))
        self.assertEqual(calls, [])


def iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


class MemoCheckReportTests(unittest.TestCase):
    """The archive as in test_after_archive: invented meeting m1, PDF and delivery faked."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        config = root / "config"
        config.mkdir()
        (config / "delivery.json").write_text(json.dumps({"email_enabled": True, "email_to": "owner@example.org"}))
        self.archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", config)
        self.reports = root / "reports"
        ended = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=15)
        started = ended - timedelta(minutes=20)
        self.at = iso(started + timedelta(minutes=1))
        meeting = root / "archive" / "m1"
        meeting.mkdir(parents=True)
        (meeting / "meeting.json").write_text(json.dumps({
            "version": 1, "meeting_id": "m1", "meeting": "Pilot review", "status": "finished",
            "started_at": iso(started), "updated_at": iso(ended), "latest_at": iso(ended),
            "final_transcript": "synthetic-final",
            "segments": [{"source": "system", "speaker": "Anna Petrova", "timestamp": self.at,
                          "text": "The budget is approved for one quarter."}],
        }))
        self.now = time.time()
        self.archive.after.clock = lambda: self.now
        self.ready = True
        self.calls = 0
        self.result = {"state": "done", "differs": [], "questions": [
            {"id": "q1", "text": "What budget is set for the pilot this year?", "status": "answered",
             "quote": "budget is approved for one quarter", "speaker": "Anna Petrova", "at": self.at},
            {"id": "q2", "text": "Who signs off the purchase?", "status": "open", "quote": "",
             "speaker": "", "at": ""}]}

        def checker(detail):
            self.calls += 1
            return self.result

        self.archive.memo_checker = checker
        for name, fake in (("_print_pdf", lambda html, pdf: pdf.write_bytes(b"%PDF synthetic")),
                           ("deliver", lambda detail, meta, **kwargs: {"mail_status": "sent"}),
                           ("_ready_for_delivery", lambda detail: self.ready)):
            patcher = patch.object(self.archive, name, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def report(self) -> dict:
        return json.loads((self.reports / "m1" / "report.json").read_text())

    def page(self) -> str:
        return (self.reports / "m1" / "index.html").read_text(encoding="utf-8")

    def test_chat_question_answered_aloud_minutes_later(self):
        import server
        from ai_providers import Reply

        meeting = self.archive.archive_root / "m1" / "meeting.json"
        data = json.loads(meeting.read_text())
        end = datetime.fromisoformat(data["updated_at"])
        asked = end - timedelta(minutes=45)
        said = iso(asked + timedelta(minutes=4))
        question = "Как агенты передают сообщения друг другу?"
        quote = "The sender writes to a queue and the recipient reads from it."
        data.update(started_at=iso(end - timedelta(minutes=136)), segments=[
            {"source": "system", "timestamp": iso(asked - timedelta(minutes=1)),
             "text": "Unrelated speech. " * 120},
            {"source": "system", "speaker": "Anna Petrova", "timestamp": said, "text": quote},
        ])
        meeting.write_text(json.dumps(data))
        journal = server.MeetingJournal(self.archive.config_root / "journal.json")
        chat = server.MeetingChat(self.archive.config_root / "meeting-chat.json")
        self.archive.memo_checker = server.check_call
        with patch.object(server, "JOURNAL", journal), patch.object(server, "ARCHIVE", self.archive), \
                patch.object(server.AI, "run") as run:
            chat.add_many([{"sender": "Иван", "text": question, "captured_at": iso(asked)}], "m1", "Talk", "f")
            item, = journal.snapshot("m1")
            run.return_value = Reply(json.dumps({"general": [
                {"id": item["id"], "status": "answered", "segment": 1, "quote": quote,
                 "speaker": "Invented", "at": "wrong"}]}), "synthetic-model", "")
            with patch.object(memo_check, "MAX_PROMPT", 2000):
                self.archive.finalize_history()
            run.assert_called_once()
            task, prompt = run.call_args.args
            self.assertEqual(task, "memo_check")
            self.assertIn(question, prompt)
            self.assertIn("[1] Anna Petrova: " + quote, prompt)
            self.assertNotIn("Unrelated speech", prompt)
            saved, = server.MeetingJournal(journal.path).snapshot("m1")
            self.assertEqual((saved["status"], saved["answer_quote"], saved["answer_speaker"], saved["answer_at"]),
                             ("resolved", quote, "Anna Petrova", said))
            self.assertEqual((saved["speaker"], saved["answer_model"]), ("Иван", "synthetic-model"))
            self.assertIn(f"«{quote}»", self.page())
            self.assertIn("Anna Petrova · " + datetime.fromisoformat(said).astimezone().strftime("%H:%M:%S"), self.page())
            detail = self.archive.report_detail("m1")
            self.assertNotIn(question, detail["overview"]["questions"])
            self.assertNotIn(question, self.archive.outcome_markdown(detail))
            self.archive.generate_report("m1")
            run.assert_called_once()

    def test_chat_check_timeout_still_builds_one_report_with_the_question_open(self):
        import server
        journal = server.MeetingJournal(self.archive.config_root / "journal.json")
        asked = iso(datetime.fromisoformat(self.at) - timedelta(seconds=30))
        question = "Which team is responsible?"
        journal.add("OPEN_QUESTION", question, "m1", "Talk", "meeting_chat", anchor_at=asked)
        self.archive.memo_checker = server.check_call
        with patch.object(server, "JOURNAL", journal), patch.object(server, "ARCHIVE", self.archive), \
                patch.object(server.AI, "run", side_effect=TimeoutError) as run:
            self.archive.generate_report("m1")
            self.archive.generate_report("m1")
            run.assert_called_once()
        self.assertEqual(self.report()["memo_check"]["reason"], "timeout")
        self.assertNotIn("Отвечено на звонке", self.page())
        self.assertIn(question, self.archive.outcome_markdown(self.archive.report_detail("m1")))

    def test_report_runs_check_once(self):
        self.ready = False
        meeting = self.reports.parent / "archive" / "m1" / "meeting.json"
        live = json.loads(meeting.read_text())
        meeting.write_text(json.dumps({**live, "updated_at": "", "latest_at": ""}))  # no end time yet
        self.archive.generate_report("m1")
        self.assertEqual(self.calls, 0)
        self.assertNotIn("memo_check", self.report())  # not marked "not checked": it still can be
        meeting.write_text(json.dumps(live))
        self.ready = True
        self.archive.generate_report("m1")
        self.archive.generate_report("m1")
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.report()["memo_check"], self.result)
        self.assertIn("Сверка с мемо", self.page())
        self.assertIn("«budget is approved for one quarter»", self.page())  # the transcript has it unquoted
        self.assertIn("Who signs off the purchase?", self.page())
        self.archive.after.remove("m1", "memo:q1", True)
        self.archive.generate_report("m1")
        self.assertNotIn("«budget is approved for one quarter»", self.page())
        self.assertEqual(self.calls, 1)

    def test_first_ready_report_keeps_check(self):
        self.archive.generate_report("m1")  # no report.json yet: the result reaches it with the first meta
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.report()["memo_check"], self.result)
        self.assertIn('href="#memo-check"', self.page())

    def test_failed_check_does_not_hold_report(self):
        self.result = {"state": "failed", "reason": "timeout"}
        self.archive.generate_report("m1")
        self.assertIn("Сверки с мемо нет", self.page())
        self.archive.generate_report("m1")
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.report()["memo_check"], self.result)

    def test_report_on_request_is_not_checked(self):
        self.archive.generate_report("m1", on_request=True)
        self.archive.generate_report("m1", deliver=False)
        self.assertEqual(self.calls, 0)
        self.assertEqual(self.report()["memo_check"], memo_check.NOT_CHECKED)
        self.assertNotIn("memo-check", self.page())

    def test_meeting_delivered_before_release_is_not_checked(self):
        """Delivered inside its window long ago, before the memo check existed: no AI run, ever."""
        meeting = self.reports.parent / "archive" / "m1" / "meeting.json"
        stored = json.loads(meeting.read_text())
        ended = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=10)
        stored.update(started_at=iso(ended - timedelta(minutes=20)), updated_at=iso(ended), latest_at=iso(ended))
        meeting.write_text(json.dumps(stored))
        folder = self.reports / "m1"
        folder.mkdir(parents=True)
        (folder / "report.json").write_text(json.dumps({
            "mail_status": "sent", "delivery_started_at": iso(ended + timedelta(minutes=5))}))
        self.archive.generate_report("m1")  # the report button and the delivery-health recreate
        self.archive.generate_report("m1", deliver=False)  # a speaker rename
        self.assertEqual(self.calls, 0)
        self.assertEqual(self.report()["memo_check"], memo_check.NOT_CHECKED)
        self.assertNotIn("delivery_on_request", self.report())
        # What the After screen reads: the final reason from report.json, not "waiting".
        from after_state import after_payload
        self.archive.memo_plan = lambda detail: PLAN
        self.assertEqual(after_payload(self.archive, "m1", {}, self.now)["memo_check"], memo_check.NOT_CHECKED)
        self.assertNotIn("memo-check", self.page())

    def test_report_names_the_speaker_as_corrected(self):
        """The report shows the quoted line's current speaker, not the one stored with the check (N)."""
        line = self.archive.report_detail("m1")["transcript"][0]
        self.result["questions"][0].update(speaker="Speaker 1", segment_id=line["segment_id"])
        self.archive.generate_report("m1")
        self.assertIn("Anna Petrova", self.page())
        self.assertNotIn("Speaker 1", self.page())

    def test_report_says_the_chosen_ai_is_unavailable(self):
        self.result = {"state": "unavailable", "reason": "ai_unavailable", "detail": "Synthetic AI is signed out."}
        self.archive.generate_report("m1")
        self.assertIn("Сверки с мемо нет: выбранный ИИ сейчас недоступен.", self.page())

    def test_checker_error_does_not_hold_report(self):
        def broken(detail):
            raise RuntimeError("synthetic")
        self.archive.memo_checker = broken
        self.archive.generate_report("m1")
        self.assertNotIn("memo_check", self.report())
        self.assertNotIn("memo-check", self.page())


if __name__ == "__main__":
    unittest.main()
