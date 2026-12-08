"""MEETONTRACK-197 (d): the Zoom web tab title names the far voice of a one-to-one call."""
import json
import tempfile
import unittest
from pathlib import Path

from archive import MeetingArchive

TITLE = "Анна Петрова's Personal Meeting Room 🔊"


def detail(recording: Path, voices=("remote-1",), title=TITLE):
    return {"recording_dir": str(recording), "frames": [{"window_title": title}],
            "transcript": [{"source": "microphone", "text": "Привет"},
                           *({"source": "system", "voice_id": voice, "text": "Добрый день"} for voice in voices)]}


class ZoomHostTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.recording = Path(temporary.name)

    def far(self, item):
        MeetingArchive._name_zoom_host(item)
        return [line.get("speaker") for line in item["transcript"] if line["source"] == "system"]

    def test_host_names_the_one_far_voice(self):
        item = detail(self.recording)
        self.assertEqual(self.far(item), ["Анна Петрова"])
        people, main = MeetingArchive._front_participants(item)
        self.assertIn("хозяин комнаты Zoom по заголовку окна", people[0]["seen"])

    def test_the_users_own_room_names_nobody(self):
        (self.recording / "speakers.json").write_text(json.dumps({"speakers": {"me": {"name": "Анна"}}}))
        self.assertEqual(self.far(detail(self.recording)), [None])

    def test_two_far_voices_are_left_alone(self):
        self.assertEqual(self.far(detail(self.recording, voices=("remote-1", "remote-2"))), [None, None])


if __name__ == "__main__":
    unittest.main()
