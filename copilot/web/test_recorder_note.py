"""MEETONTRACK-238: with nothing in the live journal, the report opens with the recorder's own note."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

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

    def test_talk_uses_key_points_and_actual_qa_before_closing_business(self):
        (self.recording / "summary.md").write_text(
            "## Topic\nWater storage\n## Points\n- Clay slows drainage.\n- Sand drains quickly.\n"
            "## Decisions\n- End early.\n", encoding="utf-8")
        self.detail.update(duration_seconds=8160, transcript=[
            {"source": "system", "voice_id": "remote-1", "text": "a" * 80000},
            {"source": "system", "voice_id": "remote-2", "text": "b" * 20000}],
            journal=[{"category": "OPEN_QUESTION", "text": "Which soil?", "question": "Which soil for herbs?",
                      "answer_quote": "Use sandy soil.", "status": "resolved"},
                     {"category": "DECISION", "text": "Close the room."}])
        summary = self.archive.report_summary(self.detail)
        self.assertEqual(summary[:2], ["Clay slows drainage.", "Sand drains quickly."])
        self.assertIn("Which soil for herbs?", summary[2])
        self.assertIn("Use sandy soil.", summary[2])
        self.detail["transcript"][0]["text"] = "a" * 20000
        self.assertEqual(self.archive.report_summary(self.detail), ["Close the room."])

    def test_talk_without_recorder_note_uses_the_whole_journal_and_respects_edits(self):
        self.detail.update(transcript=[{"source": "microphone", "text": "a" * 90000}],
                           journal=[{"category": "FACT", "text": text} for text in
                                    ("На экране: sample", "Early thesis.", "Example.", "Middle thesis.",
                                     "Detail.", "Goodbye.")])
        self.detail["journal"].append({"category": "INCOMING_QUESTION", "text": "Any limits?",
                                       "answer": "Only in winter.", "reply": "Invented suggestion."})
        summary = self.archive.report_summary(self.detail)
        self.assertEqual(summary[:2], ["Early thesis.", "Middle thesis."])
        self.assertEqual(summary[-1], "Any limits? Only in winter.")
        self.assertNotIn("Invented suggestion.", " ".join(summary))
        self.assertNotIn("Goodbye.", summary)
        self.detail["after_edits"] = {"summary": "Reviewed."}
        self.assertEqual(self.archive.report_summary(self.detail), ["Reviewed."])

    def test_questions_do_not_displace_a_thesis_or_truncate_each_other(self):
        points = ["El suelo retiene agua.", "La arena drena rápido.", "La sombra reduce la evaporación."]
        questions = [{"category": "OPEN_QUESTION", "question": "¿Cuándo regar?", "answer_quote": "Al amanecer."},
                     {"category": "INCOMING_QUESTION", "text": "¿Dónde plantar?", "answer": "En la sombra."}]
        self.detail.update(transcript=[{"source": "system", "voice_id": "remote-1", "text": " ".join(points) * 100}],
                           journal=[{"category": "FACT", "text": p} for p in points] + questions +
                                   [{"category": "DECISION", "text": "Pasemos a las preguntas."}])
        expected = points + ["¿Cuándo regar? Al amanecer.", "¿Dónde plantar? En la sombra."]
        self.assertEqual(self.archive.report_summary(self.detail), expected)
        (self.recording / "summary.md").write_text(
            "## Tema\nAgua\n## Ideas\n- " + "\n- ".join(points) + "\n## Decisiones\n- Cerrar la sala.\n")
        self.detail["journal"] = questions
        self.assertEqual(self.archive.report_summary(self.detail), expected)

    def test_named_and_unnamed_lines_of_one_voice_count_towards_the_same_talk(self):
        voice = {"source": "system", "voice_id": "remote-1", "text": "a" * 4000}
        lines = [dict(voice, speaker="Lina Mossvale"), voice,
                 dict(voice, voice_id="remote-2", speaker="Tavi Quill", text="b" * 2000)]
        self.detail.update(transcript=lines, journal=[{"category": "FACT", "text": text}
                           for text in ("Main thesis", "Methods", "Thanks", "Bye")])
        self.assertEqual(self.archive.speech_leader(lines), ("Lina Mossvale", .8))
        self.assertEqual(self.archive.report_summary(self.detail)[:2], ["Main thesis", "Methods"])
        lines[-1]["speaker"] = "Lina Mossvale"
        self.assertEqual(self.archive.speech_leader(lines)[1], .8)

    def test_contiguous_recordings_keep_earlier_points_invitees_and_audio_warnings(self):
        later = self.recording / "later"
        later.mkdir()
        pieces = {}
        for directory, point in [(self.recording, "Opening thesis."), (later, "Second thesis.")]:
            (directory / "summary.md").write_text(f"## Topic\nSoil\n## Points\n- {point}\n")
            pieces[directory.name] = {"meeting_id": directory.name, "source_title": "Soil",
                                      "recording_dir": str(directory),
                                      "transcript": [{"source": "microphone", "text": point * 200}]}
        pieces["call"].update(remote_attendees=["Tavi Quill"], capture_warnings=[{"reason": "system-audio-lost"}])
        with patch.object(MeetingArchive, "_speech", wraps=MeetingArchive._speech) as measure, \
                patch.object(self.archive, "detail", side_effect=pieces.get), \
                patch.object(self.archive, "_continuous_chain", return_value=list(pieces.values())):
            detail = self.archive.report_detail("later")
            people, main = self.archive._front_participants(detail)
            self.assertEqual(self.archive.report_summary(detail), ["Opening thesis.", "Second thesis."])
            measure.assert_called_once_with(detail["transcript"])
        self.assertEqual([p["name"] for p in people], ["Tavi Quill"])
        self.assertEqual(main, "Не определен по записи")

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
