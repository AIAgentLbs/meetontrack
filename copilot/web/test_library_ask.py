import http.client
import json
import threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import tempfile
import unittest
from pathlib import Path

import library_ask
from archive import MeetingArchive


def snapshot(meeting_id, title, started, lines):
    return {"meeting_id": meeting_id, "meeting": title, "status": "finished", "started_at": started,
            "updated_at": started, "segments": [
                {"timestamp": at, "speaker": who, "text": text} for at, who, text in lines]}


class LibraryAskTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "config").mkdir()
        self.archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", root / "config")
        self.archive.sync_transcript(snapshot("acme", "Acme renewal", "2026-11-02T10:00:00Z", [
            ("2026-11-02T10:00:30Z", "Anna", "Let us talk about the weather first."),
            ("2026-11-02T10:05:10Z", "Anna", "Our pricing for next year goes up by ten percent."),
            ("2026-11-02T10:05:40Z", "You", "We agreed the new prices start in March.")]))
        self.archive.sync_transcript(snapshot("ru", "Созвон с Борисом", "2026-11-03T09:00:00Z", [
            ("2026-11-03T09:02:00Z", "Борис", "Цена пилота остаётся прежней до конца квартала.")]))
        (root / "config" / "journal.json").write_text(json.dumps({"items": [
            {"id": "n1", "meeting_id": "acme", "category": "NOTE", "text": "Send the price sheet to Anna",
             "created_at": "2026-11-02T10:06:00Z"}]}))
        self.prompts = []

    def run_ai(self, answer):
        def run(prompt):
            self.prompts.append(prompt)
            return answer
        return run

    def test_parts_carry_meeting_and_moment_and_unknown_numbers_are_dropped(self):
        result = library_ask.ask(self.archive, self.run_ai("Prices rise **10%** from March [1][2] and [99]."),
                                 "What did we decide about pricing?")
        prompt = self.prompts[0]
        self.assertIn("Use only the numbers given", prompt)
        self.assertIn('<meeting title="Acme renewal"', prompt)
        self.assertIn("05:10 into the meeting", prompt)
        self.assertNotIn("weather", prompt, "a minute with no shared word is not sent")
        self.assertNotIn("[99]", result["answer"])
        cited = {s["n"]: s for s in result["sources"]}
        self.assertEqual(set(cited), {1, 2})
        self.assertTrue(all(s["meeting_id"] == "acme" for s in cited.values()))
        moments = [s["offset_seconds"] for s in cited.values() if s["kind"] == "transcript"]
        self.assertEqual(moments, [310])

    def test_an_empty_selection_and_a_live_call_send_nothing(self):
        """Review of PR 8: [] is no meetings, and a paused call is still live."""
        self.assertTrue(library_ask.ask(self.archive, self.run_ai("x"), "pricing?", meeting_ids=[])["empty"])
        self.archive.sync_transcript({**snapshot("acme", "Acme renewal", "2026-11-02T10:00:00Z", [
            ("2026-11-02T10:05:10Z", "Anna", "Our pricing for next year goes up by ten percent.")]),
            "status": "paused"})
        self.assertTrue(library_ask.ask(self.archive, self.run_ai("x"), "pricing?", meeting_ids=["acme"])["empty"])
        self.assertEqual(self.prompts, [])

    def test_word_forms_match_in_russian(self):
        library_ask.ask(self.archive, self.run_ai("Не меняется [1]."), "Какие цены обсуждали с Борисом?")
        self.assertIn("Цена пилота", self.prompts[0])

    def test_a_question_with_no_topic_gets_the_latest_summaries(self):
        parts = library_ask.retrieve([{"meeting_id": "a", "title": "A", "started_at": "2026-11-01",
                                       "overview": {"points": ["Deal closed"]}, "transcript": []},
                                      {"meeting_id": "b", "title": "B", "started_at": "2026-11-05",
                                       "overview": {"points": ["Hiring plan"]}, "transcript": []}], "how did it go?")
        self.assertEqual([p["meeting_id"] for p in parts], ["a", "b"])
        self.assertEqual([p["n"] for p in parts], [1, 2])

    def test_nothing_to_read_asks_no_ai(self):
        result = library_ask.ask(self.archive, self.run_ai("x"), "budget", meeting_ids=["missing"])
        self.assertTrue(result["empty"])
        self.assertEqual(self.prompts, [])

    def test_empty_question_is_refused(self):
        with self.assertRaises(ValueError):
            library_ask.ask(self.archive, self.run_ai("x"), "  ")

    def test_api_answers_with_sources_and_hides_raw_ai_errors(self):
        import server
        from ai_providers import Reply

        class FakeAI:
            fail = False

            def run(self, purpose, prompt, **options):
                assert purpose == "summary_rewrite"
                if self.fail:
                    raise RuntimeError("subprocess said: Our pricing for next year")
                return Reply("Up ten percent [1].", "fake-model", "")
        fake = FakeAI()
        with patch.object(server, "AI", fake), patch.object(server, "ARCHIVE", self.archive):
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()

            def post(payload):
                connection = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
                connection.request("POST", "/api/library/ask", json.dumps(payload), {"Content-Type": "application/json"})
                response = connection.getresponse()
                result = response.status, json.loads(response.read())
                connection.close()
                return result
            try:
                status, body = post({"question": "pricing next year"})
                self.assertEqual(status, 200)
                self.assertEqual((body["model"], body["sources"][0]["meeting_id"]), ("fake-model", "acme"))
                self.assertEqual(post({"question": "pricing", "meeting_ids": ["../x"]})[0], 400)
                fake.fail = True
                status, body = post({"question": "pricing"})
                self.assertEqual(status, 500)
                self.assertNotIn("pricing", body["error"])
            finally:
                httpd.shutdown()
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
