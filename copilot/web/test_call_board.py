import json
import tempfile
import unittest
from pathlib import Path

from server import MeetingJournal, live_spelling, parse_journal_blocks


class CallBoardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "journal.json"
        self.journal = MeetingJournal(self.path)
        self.transcript = {"meeting_id": "one", "meeting": "Test", "segments": [
            {"text": "Майк, когда вы сможете начать пилот?", "speaker_id": "remote-1"},
            {"text": "Мы сможем начать пилот в следующий понедельник", "speaker_id": "self"},
        ]}

    def tearDown(self):
        self.temp.cleanup()

    def test_status_is_durable_meeting_scoped_and_manual_wins(self):
        item = self.journal.add("ASK", "Когда стартуем?", "one", "Test", "copilot")
        self.journal.set_status("one", item["id"], "clarify")
        reloaded = MeetingJournal(self.path)
        self.assertEqual(reloaded.snapshot("one")[0]["status"], "clarify")
        with self.assertRaises(ValueError):
            reloaded.set_status("other", item["id"], "resolved")
        update = 'SIGNAL_UPDATE: ' + json.dumps({"id": item["id"], "status": "resolved",
                                               "evidence": self.transcript["segments"][1]["text"]})
        reloaded.apply_analysis(self.transcript, update)
        self.assertEqual(reloaded.snapshot("one")[0]["status"], "clarify")

    def test_automatic_resolution_requires_real_current_speech(self):
        item = self.journal.add("RISK", "Срок неизвестен", "one", "Test", "copilot")
        for evidence, expected in [("Подготовка обещает завтра", 0),
                                   (self.transcript["segments"][1]["text"], 1)]:
            answer = 'SIGNAL_UPDATE: ' + json.dumps({"id": item["id"], "status": "resolved", "evidence": evidence})
            self.assertEqual(self.journal.apply_analysis(self.transcript, answer), expected)
        self.assertEqual(self.journal.snapshot("one")[0]["status"], "resolved")

    def test_question_direction_and_deduplication_require_speech(self):
        quote = self.transcript["segments"][0]["text"]
        answer = 'QUESTION_CAPTURE: ' + json.dumps({"kind": "substantive", "direction": "incoming", "evidence": quote})
        self.assertEqual(self.journal.capture_questions(self.transcript, answer), 1)
        self.assertEqual(self.journal.capture_questions(self.transcript, answer), 0)
        self.assertEqual(self.journal.snapshot("one")[0]["category"], "INCOMING_QUESTION")
        self.assertEqual(self.journal.capture_questions(self.transcript,
                         'QUESTION_CAPTURE: {"direction":"incoming","evidence":"Какой ваш адрес электронной почты?"}'), 0)
        self.journal.add_answer("INCOMING_QUESTION — Придуманный вопрос?", "one", "Test")
        self.assertEqual(len(self.journal.snapshot("one")), 1)

    def test_glossary_edits_do_not_recapture_or_answer_the_question(self):
        raw = {"text": "When will zel map launch?", "source": "system", "timestamp": "2026-12-01T10:01:00Z"}
        for start in ([], [{"name": "Zelmap", "mishearings": ["zel map"]}]):
            journal = MeetingJournal(self.path.with_name(f"journal-{len(start)}.json"))
            for glossary in (start, [{"name": "Zelmora", "mishearings": ["zel map"]}], []):
                other = {**raw, "text": "Zel Map has a demo."}
                snap = live_spelling(dict(meeting_id="one", segments=[raw, other]), glossary)
                quote = snap["segments"][0]["text"]
                for direction in ("general", "incoming"):
                    capture = dict(kind="substantive", direction=direction, evidence=quote)
                    journal.capture_questions(snap, "QUESTION_CAPTURE: " + json.dumps(capture))
                journal.add_answer("FACT — " + quote.replace("When will", "We know when"), "one", "Test",
                                   transcript=snap)
                journal = MeetingJournal(journal.path)
                self.assertEqual(len(journal.items), 3)
                update = dict(id=journal.items[0]["id"], status="resolved", evidence=quote)
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(journal.apply_analysis(snap, "SIGNAL_UPDATE: " + json.dumps(update)), 0)
                self.assertNotIn("status", journal.items[0])
            snap["segments"].append({**raw, "timestamp": "2026-12-01T10:05:00Z"})
            self.assertEqual(journal.capture_questions(snap, "QUESTION_CAPTURE: " + json.dumps(capture)), 1)

    def test_fragment_and_answer_in_one_window(self):
        lines = [
            {"text": "Search is live already?", "source": "system", "timestamp": "2026-12-01T10:01:00Z"},
            {"text": "Is the export live already?", "source": "system", "timestamp": "2026-12-01T10:05:00Z"},
            {"text": "Yes, we shipped on Friday.", "source": "microphone", "timestamp": "2026-12-01T10:06:00Z"},
        ]
        data = dict(direction="incoming", kind="substantive", question="Is the export live already?",
                    evidence="live already?", answer="The export shipped Friday.", answer_quote=lines[2]["text"])
        self.assertEqual(self.journal.capture_questions(dict(meeting_id="one", segments=lines),
                                                        "QUESTION_CAPTURE: " + json.dumps(data)), 1)
        item, = MeetingJournal(self.path).snapshot("one")
        self.assertEqual(item["anchor_at"], lines[1]["timestamp"])
        self.assertEqual(item["status"], "resolved")
        for field in ("question", "evidence", "answer", "answer_quote"):
            self.assertEqual(item[field], data[field])

    def test_next_pass_keeps_question_and_checks_owner_quote(self):
        import server
        question, answer = self.transcript["segments"]
        data = dict(kind="substantive", direction="incoming", question="Когда начнется пилот?",
                    evidence=question["text"], reply="Уточним дату.")
        self.journal.capture_questions({**self.transcript, "segments": [question]}, "QUESTION_CAPTURE: " + json.dumps(data))
        item, = self.journal.snapshot("one")
        update = dict(id=item["id"], status="RESOLVED", answer="В понедельник.", evidence=answer["text"])
        line = "  - **SIGNAL_UPDATE:** " + json.dumps(update)
        self.assertEqual(server.strip_protocol(line), "")
        with self.assertLogs(level="WARNING") as logs:
            self.assertEqual(self.journal.apply_analysis(self.transcript, "SIGNAL_UPDATE: broken\nSIGNAL_UPDATE: "
                             + json.dumps(dict(update, evidence=question["text"]))), 0)
        self.assertEqual(len(logs.output), 2)
        self.assertEqual(self.journal.apply_analysis(self.transcript, line), 1)
        stored, = MeetingJournal(self.path).snapshot("one")
        self.assertEqual(stored["evidence"], question["text"])
        self.assertEqual(stored["answer_quote"], answer["text"])
        self.assertEqual(stored["answer"], update["answer"])

    def test_owner_question_is_not_incoming_and_user_request_is_not_actionable(self):
        self.transcript["segments"].append({"text": "Когда вы сможете передать данные?", "speaker_id": "self"})
        answer = 'QUESTION_CAPTURE: ' + json.dumps({"kind": "substantive", "direction": "incoming", "evidence": self.transcript["segments"][-1]["text"]})
        self.journal.capture_questions(self.transcript, answer)
        self.assertEqual(self.journal.snapshot("one")[0]["category"], "OPEN_QUESTION")
        item = self.journal.add("QUESTION", "Что они сказали?", "one", "Test", "user")
        with self.assertRaises(ValueError):
            self.journal.set_status("one", item["id"], "resolved")
        self.assertEqual(parse_journal_blocks("OBJECTION — Нет ресурсов\n\nASK — Какой срок?"),
                         [("OBJECTION", "Нет ресурсов"), ("ASK", "Какой срок?")])
