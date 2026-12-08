"""MEETONTRACK-238: with nothing in the live journal, the report opens with the recorder's own note."""
import os
import tempfile
import time
import unittest
from pathlib import Path

from archive import MeetingArchive

NOTE = """## О чём была встреча
Анна и Борис проверили демонстрацию перед выступлением.
## Ключевые моменты
- Показали дашборд.
## Решения
- В выступление войдет **архитектура** системы.
## Задачи
- **Борис:** прислать список вопросов до пятницы.
- **Анна:** следить за чатом.
## Открытые вопросы
- Что тормозило ноутбук?
"""


class RecorderNoteTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", root / "config")
        self.recording = root / "recordings" / "call"
        self.recording.mkdir(parents=True)
        self.detail = {"recording_dir": str(self.recording), "journal": []}

    def test_summary_and_next_steps_come_from_the_note(self):
        (self.recording / "summary.md").write_text(NOTE, encoding="utf-8")
        self.assertEqual(self.archive.report_summary(self.detail), [
            "Анна и Борис проверили демонстрацию перед выступлением.",
            "В выступление войдет архитектура системы."])
        self.assertEqual(self.archive.report_next_steps(self.detail), [
            "Борис: прислать список вопросов до пятницы.", "Анна: следить за чатом."])

    def test_report_waits_briefly_for_the_note(self):
        self.assertFalse(self.archive._summary_wait(self.detail), "no summarizer, no wait")
        log = self.recording / "transcribe.log"
        log.write_text("2026-12-08T13:11:02Z summarizing with codex (gpt)\n")
        self.assertTrue(self.archive._summary_wait(self.detail))
        with log.open("a") as handle:
            handle.write("2026-12-08T13:11:18Z summary written by codex (model gpt)\n")
        self.assertFalse(self.archive._summary_wait(self.detail))
        log.write_text("2026-12-08T13:11:02Z summarizing with codex (gpt)\n")
        old = time.time() - 600
        os.utime(log, (old, old))
        self.assertFalse(self.archive._summary_wait(self.detail), "a summarizer stuck for 3 minutes: go without it")


if __name__ == "__main__":
    unittest.main()
