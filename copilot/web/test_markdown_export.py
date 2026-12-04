import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from archive import MeetingArchive
import markdown_export
from markdown_export import copy_all, copy_meeting, file_stem


class MarkdownExportTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        (root / "config").mkdir()
        self.folder = root / "vault"
        self.folder.mkdir()
        self.archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", root / "config")
        self.archive.sync_transcript({"meeting_id": "m", "meeting": "Pilot: Q1/plan", "status": "finished",
                                      "started_at": "2026-11-02T10:00:00Z", "updated_at": "2026-11-02T10:10:00Z",
                                      "segments": [{"timestamp": "2026-11-02T10:01:05Z", "speaker": "Anna",
                                                    "text": "We start the pilot on Monday."}]})

    def tearDown(self):
        self.directory.cleanup()

    def test_a_meeting_becomes_one_markdown_file_it_owns(self):
        path = copy_meeting(self.archive, "m", str(self.folder))
        self.assertEqual(path.parent, self.folder)
        self.assertNotIn(":", path.name.split(" ", 2)[2], "no reserved characters in the file name")
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith('---\nmeetontrack_id: "m"\n'))
        self.assertIn("[01:05] **Anna:** We start the pilot on Monday.", text)
        self.assertEqual(copy_meeting(self.archive, "m", str(self.folder)), path, "a new report rewrites the same file")
        self.assertEqual(len(list(self.folder.glob("*.md"))), 1)

    def test_a_file_someone_else_wrote_is_never_overwritten(self):
        stem = file_stem(self.archive.detail("m")["title"], "2026-11-02T10:00:00Z")
        mine = self.folder / f"{stem}.md"
        mine.write_text("my own notes", encoding="utf-8")
        path = copy_meeting(self.archive, "m", str(self.folder))
        self.assertEqual(path.name, f"{stem} (2).md")
        self.assertEqual(mine.read_text(encoding="utf-8"), "my own notes")

    def test_the_file_keeps_its_name_after_a_rename(self):
        first = copy_meeting(self.archive, "m", str(self.folder))
        (Path(self.directory.name) / "archive/m/library.json").write_text(json.dumps({"title": "Renamed"}))
        self.assertEqual(copy_meeting(self.archive, "m", str(self.folder)), first)
        self.assertIn("# Renamed", first.read_text(encoding="utf-8"))

    def test_a_missing_folder_is_an_error_and_earlier_meetings_are_copied(self):
        with self.assertRaises(OSError):
            copy_meeting(self.archive, "m", str(self.folder / "gone"))
        self.assertEqual(copy_all(self.archive, str(self.folder)), 1)

    def test_a_note_removed_after_the_call_is_not_copied(self):
        (Path(self.directory.name) / "config/journal.json").write_text(json.dumps({"items": [
            {"id": "n1", "meeting_id": "m", "category": "NOTE", "text": "Private aside", "created_at": "2026-11-02T10:02:00Z"},
            {"id": "n2", "meeting_id": "m", "category": "NOTE", "text": "Pilot on Monday", "created_at": "2026-11-02T10:03:00Z"}]}))
        self.archive.after.remove("m", "journal:n1", True)
        text = copy_meeting(self.archive, "m", str(self.folder)).read_text(encoding="utf-8")
        self.assertIn("Pilot on Monday", text)
        self.assertNotIn("Private aside", text)

    def test_a_file_that_appears_meanwhile_is_not_overwritten(self):
        stem = file_stem(self.archive.detail("m")["title"], "2026-11-02T10:00:00Z")
        theirs = self.folder / f"{stem}.md"
        real_pick = markdown_export.pick_path

        def pick(folder, stem_, meeting_id, previous):
            path = real_pick(folder, stem_, meeting_id, previous)
            if not theirs.exists():
                theirs.write_text("synced in just now", encoding="utf-8")  # between the choice and the write
            return path
        with patch.object(markdown_export, "pick_path", side_effect=pick):
            path = copy_meeting(self.archive, "m", str(self.folder))
        self.assertEqual(theirs.read_text(encoding="utf-8"), "synced in just now")
        self.assertEqual(path.name, f"{stem} (2).md")

    def test_the_earlier_meetings_stop_when_the_folder_changes(self):
        self.assertEqual(copy_all(self.archive, str(self.folder), lambda: ""), 0)
        self.assertEqual(list(self.folder.glob("*.md")), [])

    def test_a_made_report_triggers_the_copy_and_a_failed_copy_does_not_fail_it(self):
        seen = []
        self.archive.after_report = seen.append
        with patch.object(self.archive, "_generate_report", return_value={"meeting_id": "m"}):
            self.archive.generate_report("m", deliver=False)
            self.assertEqual(seen, ["m"])
            self.archive.after_report = lambda meeting_id: (_ for _ in ()).throw(OSError("disk gone"))
            with patch("traceback.print_exc"):
                self.assertEqual(self.archive.generate_report("m", deliver=False), {})


if __name__ == "__main__":
    unittest.main()
