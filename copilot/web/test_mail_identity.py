"""MEETONTRACK-241: the report message names who the call was with and what about, not the window title."""
import json
import tempfile
import unittest
from pathlib import Path

from archive import MeetingArchive


class MailIdentityTests(unittest.TestCase):
    def test_subject_names_the_person_and_the_gist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", root / "config")
            recording = root / "recordings" / "call"
            recording.mkdir(parents=True)
            (recording / "summary.md").write_text(
                "## О чём была встреча\nАнна Смирнова и Борис обсудили пилот для склада. Потом говорили о цене.\n",
                encoding="utf-8")
            (recording / "speakers.json").write_text(json.dumps({"speakers": {"me": {"name": "Борис"}}}))
            detail = {"meeting_id": "m-123", "title": "Claude Code", "recording_dir": str(recording),
                      "started_at": "2026-12-08T13:39:00+01:00", "ended_at": "2026-12-08T14:20:00+01:00",
                      "duration_seconds": 2460, "journal": [], "frames": [], "meeting_chat": [],
                      "transcript": [{"speaker": "Борис", "source": "microphone", "text": "Привет"},
                                     {"speaker": "Анна Смирнова", "source": "system", "text": "Добрый день, начнем"}]}
            subject, header = archive.mail_identity(detail)
            self.assertEqual(subject, "Анна Смирнова · Анна Смирнова и Борис обсудили пилот для склада"
                                      " · 08.12.2026 13:39 · MeetOnTrack")
            self.assertNotIn("Claude Code", subject)
            self.assertIn("С кем: Анна Смирнова", header)
            self.assertIn("Длительность: 41 мин", header)
            self.assertIn("Окно звонка: Claude Code", header)
            self.assertIn("ID встречи: m-123", header)


if __name__ == "__main__":
    unittest.main()
