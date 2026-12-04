import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import archive as archive_module
from archive import MeetingArchive
from respell import name_words, respell_text


class RespellTests(unittest.TestCase):
    def test_misspelled_names_inside_a_sentence_only(self):
        known = name_words(["Sergei Ivanov", "Anna Kowalska", "Борис Петров"])
        self.assertEqual(respell_text("Then Sergey said Kovalska agreed.", known), "Then Sergei said Kowalska agreed.")
        self.assertEqual(respell_text("Sergey opened.", known), "Sergey opened.")
        self.assertEqual(respell_text("и Барис сказал, что Петрову и Борису", known), "и Борис сказал, что Петрову и Борису")
        self.assertEqual(respell_text("we met Ivanova there", known), "we met Ivanova there")
        self.assertEqual(respell_text("the Marketing plan", name_words(["Markin"])), "the Marketing plan")

    def test_archive_shows_fixed_names_but_reports_keep_their_signature(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config").mkdir()
            archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", root / "config")
            archive.sync_transcript({"meeting_id": "m", "meeting": "Pilot", "status": "finished",
                                     "started_at": "2026-11-02T10:00:00Z", "updated_at": "2026-11-02T10:10:00Z",
                                     "segments": [{"timestamp": "2026-11-02T10:01:00Z", "speaker": "You",
                                                   "text": "Then Sergey agreed to the pilot."}]})
            (root / "archive/m/participants.json").write_text(json.dumps({"participants": [{"name": "Sergei Ivanov"}]}))
            before = (root / "archive/m/meeting.json").read_bytes()
            detail = archive.detail("m")
            line = detail["transcript"][0]
            self.assertEqual((line["text"], line["original_text"]),
                             ("Then Sergei agreed to the pilot.", "Then Sergey agreed to the pilot."))
            self.assertEqual((root / "archive/m/meeting.json").read_bytes(), before, "the stored transcript is untouched")
            with patch.object(archive_module, "respell_segments", lambda detail, segments: segments):
                unfixed = archive.detail("m")
            self.assertEqual(archive.source_signature(detail), archive.source_signature(unfixed),
                             "a spelling fix must not make old reports look stale and resend them")


if __name__ == "__main__":
    unittest.main()
