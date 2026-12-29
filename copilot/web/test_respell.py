import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import archive as archive_module
from archive import MeetingArchive
from respell import glossary_hint, name_words, original_segments, respell_segments, respell_text


class RespellTests(unittest.TestCase):
    def test_hint_fits_whole_names_and_never_exposes_alternatives(self):
        names = [{"name": "Xiqro", "mishearings": ["xiq row"]}, {"name": "Тувро"}]
        hint = glossary_hint(names)
        self.assertIn("Xiqro", hint)
        self.assertIn("Тувро", hint)
        self.assertNotIn("xiq row", hint)
        self.assertEqual(glossary_hint(names, len(hint) - 1), glossary_hint(names[:1]))
        self.assertEqual(glossary_hint(names, 1), "")
        self.assertEqual(glossary_hint([]), "")

    def test_unicode_literals_and_ambiguous_mishearings(self):
        names = [{"name": "Voro", "mishearings": ["xeßol", "कै", "noxo"]},
                 {"name": "Zepri", "mishearings": ["noxo"]}]
        line = {"text": "Xeßol, कै, कैसा, noxo."}
        self.assertEqual(respell_segments({}, [line], names)[0]["text"], "Voro, Voro, कैसा, noxo.")

    def test_only_listed_whole_mishearings_in_any_script_become_the_exact_name(self):
        names = [{"name": "Zelmap", "mishearings": ["xelmap", "zel map", "x.m"]},
                 {"name": "Зилва", "mishearings": ["силва"]}, {"name": "星曲", "mishearings": ["星区"]},
                 {"name": "Nuvoro"}]
        text = "Xelmap, XELMAP! (xelmap) Zel map? «СИЛВА», силва. 星区。X.M. xam"
        untouched = "Axelmap Xelmap2 _xelmap Xelmaps Зсилва Силвами 新星区 星区中 then Nuvaro"
        rows = [{"text": text}, {"text": untouched}]
        fixed = respell_segments({}, rows, names)
        self.assertEqual(fixed[0], {"text": "Zelmap, Zelmap! (Zelmap) Zelmap? «Зилва», Зилва. 星曲。Zelmap. xam",
                                    "original_text": text})
        self.assertEqual(fixed[1], {"text": untouched})
        self.assertEqual(original_segments(fixed), rows)

    def test_a_glossary_name_is_not_bent_into_a_similar_participant(self):
        detail = {"participants": [{"name": "Zelmar"}]}
        row = {"text": "Then Xelmap and Zelmap met Zelmak."}
        self.assertEqual(respell_segments(detail, [row], [{"name": "Zelmap", "mishearings": ["xelmap"]}])[0]["text"],
                         "Then Zelmap and Zelmap met Zelmar.")
        self.assertEqual(respell_segments(detail, [{"text": "Then Zelmap came."}], [{"name": "Zelmap"}])[0]["text"],
                         "Then Zelmap came.")

    def test_explicit_replacements_are_not_guessed_again_and_a_hand_named_speaker_is_corrected_too(self):
        detail = {"participants": [{"name": "Zelmar"}]}
        names = [{"name": "Zelmap", "mishearings": ["xel", "xel kit"]},
                 {"name": "Luvix", "mishearings": ["kit"]}]
        rows = [{"text": "Then Xel kit and Zelman.", "speaker_identity": "manual"}, {"text": "Then Xel kit and Zelman."}]
        fixed = respell_segments(detail, rows, names)
        self.assertEqual([line["text"] for line in fixed], ["Then Zelmap and Zelmar."] * 2)
        self.assertEqual(original_segments(fixed), rows)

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
            with patch.object(archive_module, "respell_segments", lambda detail, segments, glossary: segments):
                unfixed = archive.detail("m")
            self.assertEqual(archive.source_signature(detail), archive.source_signature(unfixed),
                             "a spelling fix must not make old reports look stale and resend them")


if __name__ == "__main__":
    unittest.main()
