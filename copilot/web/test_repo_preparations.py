"""MEETONTRACK-267: label dated preparation sections off the request path."""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from ai_providers import Reply, Ticket
from call_plan import CallPlans, _script
from memo_writer import MemoWriter
from repo_preparations import LABEL_PROMPT, TALK_TRACK, _section


class PreparationLabels(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.active = self.root / "active.json"
        self.active.write_text(json.dumps({"repositories": [{"path": str(self.repo)}]}), encoding="utf-8")
        self.cache = self.root / "preparation-labels.json"
        self.now = datetime(2026, 9, 29, 9).astimezone()
        self.source = self.repo / "2026-09-29-pilot-prep.md"
        self.text = "# Pilot\n## Скрипт\nFallback\n### Что говорить\nHello Lina\n## Transcript\n" + "a" * 300 + "tail"
        self.source.write_text(self.text, encoding="utf-8")
        self.ai = Mock()
        self.ticket = Ticket("memo", "ready", "", {"provider": "fake", "model": "chosen"}, "key", "")
        self.ai.resolve.return_value = self.ticket
        self.ai.run.return_value = Reply('{"talk_track":[1]}', "actual", "")
        self.restart()

    def restart(self):
        self.plans = CallPlans(self.root / "config.json", self.root / "state.json", self.active, labels_path=self.cache)
        self.files = self.plans.repositories
        self.writer = MemoWriter(self.root / "memos.json", self.ai, lambda _: [], lambda: "en", preparations=self.files)

    def tick(self, busy=lambda: False):
        self.writer.tick(self.plans.agenda(self.now), self.now, busy)

    def plan(self):
        return self.files.for_date("2026-09-29")[0]

    def test_worker_labels_once_per_revision_across_restarts(self):
        self.assertIn("Fallback", self.plan()["talk_track_markdown"])
        self.plans.agenda(self.now)
        self.ai.resolve.assert_not_called()
        self.tick()
        self.ai.resolve.assert_called_once_with("memo")
        args, options = self.ai.run.call_args
        self.assertEqual(args[0], "memo")
        self.assertEqual(options, {"ticket": self.ticket, "web": False, "timeout": self.writer.AI_TIMEOUT})
        self.assertTrue(args[1].startswith(LABEL_PROMPT))
        sections = json.loads(args[1][len(LABEL_PROMPT):])
        self.assertEqual(sections[1], {"index": 1, "heading": "Что говорить", "excerpt": "Hello Lina"})
        self.assertEqual(sections[2]["excerpt"], "a" * 300)
        stored = self.cache.read_text(encoding="utf-8")
        self.assertNotIn("Hello Lina", stored)
        self.assertEqual(next(iter(json.loads(stored).values()))["model"], "actual")
        self.restart()
        self.tick()
        self.ai.run.assert_called_once()
        self.assertEqual(_script(self.plan())["steps"][0]["say"], "Hello Lina")
        self.assertEqual(self.files.from_active_file(str(self.source))["talk_track_markdown"], "Hello Lina")
        self.source.write_text(self.text.replace("Hello Lina", "Welcome"), encoding="utf-8")
        self.assertIn("Fallback", self.plan()["talk_track_markdown"])
        self.tick()
        self.tick()
        self.assertEqual(self.ai.run.call_count, 2)
        self.assertEqual(self.plan()["talk_track_markdown"], "Welcome")

    def test_unrecognized_questions_and_shared_context(self):
        self.source.unlink()
        source = self.repo / "pilot.md"
        source.write_text("""call_date: 2026-09-30
# Pilot
## Brief
Meet Lina
## Что говорить
Welcome
### Next
Let's begin
## Discover
1. Who leads?
## Concerns
**What if we wait?**
## Checklist
- [ ] Check access
## Transcript
Old words
""", encoding="utf-8")
        (self.repo / "2026-10-01-other-prep.md").write_text(self.text, encoding="utf-8")
        self.ai.run.return_value = Reply(json.dumps({"memo": [0], "talk_track": [2, 1], "questions": [3],
                                                     "objections": [4], "preflight": [5]}), "actual", "")
        self.assertEqual(self.files.for_date("2026-09-30"), [])
        self.tick()
        self.ai.run.assert_called_once()
        plan = self.files.for_date("2026-09-30")[0]
        self.assertEqual(plan["memo_markdown"], "Meet Lina")
        self.assertEqual(plan["talk_track_markdown"], "Welcome\n\nLet's begin")
        self.assertEqual([item["kind"] for item in plan["items"]], ["question", "risk", "objection"])
        context = self.files.context_from_active_file(str(source))
        self.assertIn(plan["talk_track_markdown"], context)
        self.assertNotIn("Old words", context)

    def test_bad_answers_use_fallback_without_immediate_retries(self):
        for index, text in enumerate(("broken", '{"talk_track":[3]}', '{"talk_track":[-1]}',
                                      '{"talk_track":[true]}', '{"talk_track":"1"}')):
            with self.subTest(text=text):
                self.source.write_text(self.text + str(index), encoding="utf-8")
                self.ai.run.return_value = Reply(text, "actual", "")
                self.tick()
                self.tick()
                self.assertIn("Fallback", self.plan()["talk_track_markdown"])
                self.assertEqual(self.ai.run.call_count, index + 1)

    def test_edit_during_inference_cannot_apply_old_indices(self):
        def edit(*args, **kwargs):
            self.source.write_text(self.text.replace("Hello Lina", "New content"), encoding="utf-8")
            return Reply('{"talk_track":[1]}', "actual", "")

        self.ai.run.side_effect = edit
        self.tick()
        self.assertIn("Fallback", self.plan()["talk_track_markdown"])
        self.tick(lambda: True)
        self.ai.run.assert_called_once()
        self.ai.run.side_effect = None
        self.tick()
        self.assertEqual(self.plan()["talk_track_markdown"], "New content")

    def test_fenced_json_with_commentary(self):
        self.ai.run.return_value = Reply('Here are the labels.\n```json\n{"talk_track":[1]}\n```', "actual", "")
        self.tick()
        self.assertEqual(self.plan()["talk_track_markdown"], "Hello Lina")

    @patch("repo_preparations.time.time", return_value=10000)
    def test_timeout_retries_after_pause_across_restart(self, clock):
        self.ai.run.side_effect = TimeoutError()
        self.tick()
        self.restart()
        self.ai.run.side_effect = None
        clock.return_value += 1799
        self.tick()
        self.ai.run.assert_called_once()
        self.assertIn("Fallback", self.plan()["talk_track_markdown"])
        clock.return_value += 1
        self.tick()
        self.assertEqual(self.plan()["talk_track_markdown"], "Hello Lina")
        clock.return_value += 3600
        self.tick()
        self.assertEqual(self.ai.run.call_count, 2)

    @patch("repo_preparations.time.time", return_value=10000)
    def test_three_failed_attempts_per_revision(self, clock):
        self.ai.run.side_effect = [Reply("broken", "actual", ""), RuntimeError("offline"),
                                   Reply('{"talk_track":[99]}', "actual", "")]
        for attempt in range(1, 4):
            self.tick()
            entry = next(iter(json.loads(self.cache.read_text(encoding="utf-8")).values()))
            self.assertEqual((entry["attempts"], entry["failed_at"]), (attempt, clock.return_value))
            clock.return_value += 1800
        self.restart()
        self.ai.run.side_effect = None
        self.tick()
        self.assertEqual(self.ai.run.call_count, 3)
        self.assertIn("Fallback", self.plan()["talk_track_markdown"])
        self.source.write_text(self.text + " edit", encoding="utf-8")
        self.tick()
        self.assertEqual(self.ai.run.call_count, 4)
        self.assertEqual(self.plan()["talk_track_markdown"], "Hello Lina")

    def test_busy_before_or_during_discovery(self):
        self.tick(lambda: True)
        self.ai.resolve.assert_not_called()
        self.tick(lambda: self.ai.resolve.called)
        self.ai.run.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_unavailable_choice_can_become_ready(self):
        self.ai.resolve.return_value = self.ticket._replace(state="needs_choice")
        self.tick()
        self.ai.run.assert_not_called()
        self.ai.resolve.return_value = self.ticket
        self.ai.run.return_value = Reply('{"talk_track":[]}', "actual", "")
        self.tick()
        self.assertEqual(self.plan()["talk_track_markdown"], "")

    def test_whole_words_only(self):
        text = "## Полный транскрипт\nOld\n## Transcript\nOld\n## Scripts\nOld"
        self.assertEqual(_section(text, *TALK_TRACK), "")
        for title in ("## Скрипт", "### 2. Script", "## Шпаргалка ведущего"):
            self.assertEqual(_section(text + "\n" + title + "\nWelcome", *TALK_TRACK), "Welcome")
