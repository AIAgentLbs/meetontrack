import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import MeetingFrames, PLANS, snap_zoom_speakers, spoken_name
from speaker_edits import SpeakerEdits, carry_corrections


def frame(at, speaker):
    return {"meeting_id": "m", "captured_at": f"2026-10-22T10:{at}Z",
            "speaker": speaker, "speaker_confidence": "visual-active-speaker"}


def phrase(at, voice="remote-1", until=None, text="x", source="system"):
    segment = {"source": source, "timestamp": f"2026-10-22T10:{at}Z", "text": text}
    if voice and source == "system":
        segment["voice_id"] = voice
    if until:
        segment["end_timestamp"] = f"2026-10-22T10:{until}Z"
    return segment


class VisualSpeakerTests(unittest.TestCase):
    def test_loss_rejects_guesses_and_voice_backfill_only_on_affected_lines(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        frames = MeetingFrames(root / "frames.json")
        tile = dict(frame("00:20", "Ana"), participant_platform="zoom", participant_labels=["Ana"])
        gap = {"reason": "system-audio-lost", "started_at": phrase("00:10")["timestamp"],
               "ended_at": phrase("00:40")["timestamp"]}
        for evidence, lines in [
            ("single account", [phrase("00:20")]),
            ("calendar", [dict(phrase("00:20"), speaker="Ana", speaker_confidence="calendar-one-on-one")]),
            ("visual vote", [phrase("00:20"), phrase("00:32")]),
            ("nearby voice", [dict(phrase("00:05"), speaker="Ana", speaker_confidence="recorder-naming"),
                              phrase("00:15", voice="")]),
            ("mic overlap", [phrase("00:20", source="microphone"), phrase("00:20", voice="")]),
            ("crossing", [dict(phrase("00:08", until="00:12"), speaker="Ana")]),
        ]:
            with self.subTest(evidence):
                frames.items = [tile, tile] if evidence == "single account" else [frame("00:20", "Ana")]
                result = frames.annotate({"meeting_id": "m", "capture_warnings": [gap], "segments": lines})
                self.assertFalse(result["segments"][-1].get("speaker"))
                labelled = SpeakerEdits(root / "archive").annotate(result)["segments"]
                self.assertEqual(labelled[-1]["speaker_id"], "unassigned")
                self.assertEqual(labelled[-1]["speaker_label"], "Собеседник")
                if evidence == "mic overlap":
                    self.assertEqual(labelled[0]["speaker_id"], "self")
        frames.items = [tile, tile]
        result = frames.annotate({"meeting_id": "m", "capture_warnings": [gap], "segments": [
            dict(phrase("00:22"), speaker_identity="manual", speaker="Edited"),
            phrase("00:40"), phrase("00:04")]})
        self.assertEqual([s.get("speaker") for s in result["segments"]], ["Edited", "Ana", "Ana"])

    def test_one_corrected_gap_line_does_not_name_the_other_missing_voice(self):
        final = [dict(phrase(at, voice=""), speaker_identity="unverified") for at in ("00:00", "01:00")]
        corrected = dict(phrase("00:00"), speaker_identity="manual", speaker="Edited", speaker_id="manual-1")
        lines, _, _ = carry_corrections([corrected], {}, final)
        self.assertEqual([s.get("speaker") for s in lines], ["Edited", None])

    def test_zoom_main_tile_only_names_its_own_turn(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        frames = MeetingFrames(root / "frames.json")
        rows = [{"text": "Chat", "y": .03}, {"text": "Mute", "y": .03},
                {"text": "Ana Ruiz", "x": .03, "y": .10, "width": .12}]
        with patch.object(frames, "_speaker_from_frame", return_value=("", "")):
            name, confidence, labels, platform = frames._people_from_frame(root / "frame", {}, rows)
            self.assertEqual((name, confidence, labels, platform), ("Ana Ruiz", "zoom-main-tile", ["Ana Ruiz"], "zoom"))
            for extra in ({"text": "Other Guest", "x": .42, "y": .1, "width": .12},
                          {"text": "View Options", "y": .92}):
                self.assertFalse(frames._people_from_frame(root / "frame", {}, rows + [extra])[0])
        frames.items = [dict(frame(at, name), speaker_confidence=confidence, participant_labels=labels,
                             participant_platform=platform) for at in ("00:12", "00:14")]
        only = frames.annotate({"meeting_id": "m", "segments": [phrase("00:30")]})["segments"][0]
        self.assertEqual(only.get("speaker"), name)  # One account in the whole call is a one-to-one call.
        frames.items.append(dict(frames.items[0], captured_at=frame("00:40", "")["captured_at"],
                                 speaker="Other Guest", participant_labels=["Other Guest"]))
        def annotate(*lines):
            return frames.annotate({"meeting_id": "m", "segments": list(lines)})["segments"]
        first, later = annotate(phrase("00:00", until="00:15"), phrase("00:18", until="00:30"))
        self.assertEqual((first.get("speaker"), first.get("speaker_confidence")), (name, confidence))
        self.assertFalse(later.get("speaker"))
        known, = annotate(dict(phrase("00:12"), speaker="Diarized", speaker_confidence="recorder-naming"))
        self.assertEqual(known["speaker"], "Diarized")
        with patch.object(PLANS.calendar, "known_owner", return_value={"names": [name]}):
            self.assertFalse(annotate(phrase("00:12"))[0].get("speaker"))

    def annotate(self, items, segments, field="speaker"):
        with tempfile.TemporaryDirectory() as directory:
            frames = MeetingFrames(Path(directory) / "frames.json")
            frames.items = items
            annotated = frames.annotate({"meeting_id": "m", "segments": segments})
            # Same path as the live UI: speaker labels are grouped after annotation.
            labelled = SpeakerEdits(Path(directory) / "archive").annotate(annotated)
            return [s.get(field) for s in labelled["segments"] if s.get("source") == "system"]

    def test_single_undiarized_voice_is_named_per_phrase(self):
        items = [frame("00:00", "Alice"), frame("01:00", "Bob")]
        segments = [phrase("00:00", until="00:04"), phrase("00:58", until="01:03"), phrase("00:05")]
        self.assertEqual(self.annotate(items, segments), ["Alice", "Bob", "Alice"])
        self.assertEqual(self.annotate(items, segments, "speaker_label"), ["Alice", "Bob", "Alice"])

    def test_own_highlighted_tile_is_not_a_second_remote_speaker(self):
        names = self.annotate(
            [frame("00:00", "Bob"), frame("00:55", "Mike")],
            [phrase("00:00", until="00:04"),
             phrase("00:10", until="01:00", source="microphone"),  # long own turn
             phrase("01:05"), phrase("03:00")])
        self.assertEqual(names, ["Bob", "Bob", "Bob"])

    def test_own_tile_in_pause_before_remote_speech_is_not_remote(self):
        names = self.annotate(
            [frame("00:00", "Bob"), frame("00:10", "Mike")],
            [phrase("00:00", until="00:04"),
             phrase("00:05", until="00:09", source="microphone"),
             phrase("00:11", until="00:15"), phrase("03:00")])
        self.assertEqual(names, ["Bob", "Bob", "Bob"])

    def test_live_blocks_without_end_time_last_until_next_phrase(self):
        # Live call 2026-10-22: Katya's tile was captured 4 s into her block.
        names = self.annotate(
            [frame("04:08", "Katya"), frame("09:00", "Andrew"), frame("10:31", "Andrew")],
            [phrase("04:12", until="04:42"), phrase("08:58"), phrase("10:31")])
        self.assertEqual(names, ["Katya", "Andrew", "Andrew"])

    def test_self_introduction_names_only_its_phrase_on_shared_channel(self):
        names = self.annotate(
            [frame("00:00", "Alice"), frame("01:00", "Bob")],
            [phrase("00:00", until="00:04"), phrase("00:58", until="01:03"),
             phrase("01:05", text="My name is Carol")])
        self.assertEqual(names, ["Alice", "Bob", "Carol"])

    def test_later_speaker_does_not_rename_earlier_lines_of_a_shared_voice(self):
        # MEETONTRACK-206: diarization put Alice and Bob on one voice. When a second
        # voice appeared, the self-introduction Carl made on the first voice renamed
        # every earlier line of that voice, Alice's and Bob's included.
        items = [frame("00:01", "Alice"), frame("00:11", "Alice"), frame("00:21", "Alice"),
                 frame("01:01", "Bob"), frame("01:11", "Bob"), frame("01:21", "Bob"),
                 frame("02:01", "Carl Novak"), frame("02:11", "Carl Novak"), frame("02:21", "Carl Novak")]
        segments = [phrase("00:00", until="00:05"), phrase("00:10", until="00:15"),
                    phrase("00:20", until="00:25"), phrase("01:00", until="01:05"),
                    phrase("01:10", until="01:15"), phrase("01:20", until="01:25"),
                    phrase("02:00", until="02:05", text="Меня зовут Карл"),
                    phrase("02:10", voice="remote-2", until="02:15"),
                    phrase("02:20", voice="remote-2", until="02:25")]
        names = self.annotate(items, segments)
        self.assertEqual(names[:6], ["Alice"] * 3 + ["Bob"] * 3)
        self.assertEqual(names[7:], ["Carl Novak"] * 2)
        self.assertEqual(self.annotate(items, segments, "speaker_label")[:6], ["Alice"] * 3 + ["Bob"] * 3)
        # Later turns of Alice alone do not turn Bob's earlier lines back into a voice-wide name.
        later = [(f"0{3 + i // 6}:{i % 6}0", f"0{3 + i // 6}:{i % 6}5") for i in range(12)]
        longer = self.annotate(items + [frame(start[:-1] + "1", "Alice") for start, _ in later],
                               segments + [phrase(start, until=until) for start, until in later])
        self.assertEqual(longer[3:6], ["Bob"] * 3)

    def test_common_words_after_im_are_not_names(self):
        # MEETONTRACK-104: "I'm sure" named the whole remote voice "Sure".
        texts = ["Ah, okay, so", "Yeah.", "I'm sure that's a good one.",
                 "I am okay with that", "Sure, okay."]
        names = self.annotate([], [phrase(f"00:0{i}", text=t) for i, t in enumerate(texts)])
        self.assertEqual(names, [None] * len(texts))
        self.assertEqual(spoken_name("I'm sure that's a good one."), "")
        self.assertEqual(spoken_name("I'm Carol, I lead product"), "Carol")
        self.assertEqual(spoken_name("my name is carol"), "Carol")

    def test_diarized_voices_keep_one_name_per_voice(self):
        names = self.annotate(
            [frame("00:00", "Alice"), frame("01:00", "Bob")],
            [phrase("00:02", "remote-1"), phrase("01:03", "remote-2"),
             phrase("05:00", "remote-1"), phrase("06:00", "remote-2")])
        self.assertEqual(names, ["Alice", "Bob", "Alice", "Bob"])

    def blank_frame(self, directory):
        from PIL import Image
        path = Path(directory) / "frame.jpg"
        Image.new("RGB", (400, 300), (40, 40, 40)).save(path)
        return path

    def test_floating_zoom_window_names_active_speaker(self):
        with tempfile.TemporaryDirectory() as directory:
            result = MeetingFrames._speaker_from_frame(self.blank_frame(directory), [
                {"text": "°. app.zoom.us", "y": 0.866, "x": 0.084},
                {"text": "Lina Mossvale(Guest)", "x": 0.066, "y": 0.113, "width": 0.18},
            ])
        self.assertEqual(result, ("Lina Mossvale", "zoom-floating-speaker"))

    def test_floating_window_toolbar_caption_is_not_the_speaker(self):
        with tempfile.TemporaryDirectory() as directory:
            result = MeetingFrames._speaker_from_frame(self.blank_frame(directory), [
                {"text": "°. app.zoom.us", "y": 0.866, "x": 0.084},
                {"text": "Mike Shishkin", "x": 0.066, "y": 0.113, "width": 0.18},
                {"text": "Unmute", "x": 0.02, "y": 0.03, "width": 0.05},
            ])
        self.assertEqual(result[0], "Mike Shishkin")

    def test_full_zoom_window_toolbar_is_not_a_speaker(self):
        with tempfile.TemporaryDirectory() as directory:
            result = MeetingFrames._speaker_from_frame(self.blank_frame(directory), [
                {"text": "app.zoom.us/wc/81234567890/start", "y": 0.95, "x": 0.1},
                {"text": "Unmute", "x": 0.02, "y": 0.03, "width": 0.05},
                {"text": "Video", "x": 0.08, "y": 0.03, "width": 0.05},
            ])
        self.assertEqual(result, ("", ""))

    # MEETONTRACK-91: live call 2026-10-22, the highlighted tile was read garbled.
    def snapped(self, speaker, other_lines, same_frame_lines=()):
        items = [{**frame("00:00", speaker), "visual_text": "\n".join([speaker, *same_frame_lines])},
                 {**frame("01:00", ""), "visual_text": "\n".join(other_lines)}]
        return snap_zoom_speakers(items)[0]["speaker"]

    def test_garbled_mixed_script_label_snaps_to_full_tile_label(self):
        self.assertEqual(self.snapped("ат umar&Sol", ["Катя из Kumar&Solo", "Mike Shishkin"]),
                         "Катя из Kumar&Solo")
        names = self.annotate(
            [{**frame("00:00", "ат umar&Sol"), "visual_text": "ат umar&Sol\nMike Shishkin"},
             {**frame("05:00", "Mike Shishkin"), "visual_text": "Катя из Kumar&Solo\nMike Shishkin"}],
            [phrase("00:01")])
        self.assertEqual(names, ["Катя из Kumar&Solo"])

    def test_near_miss_labels_are_not_merged(self):
        # A whole first name may be a different person than the longer label.
        self.assertEqual(self.snapped("Anna", ["Anna Smith"]), "Anna")
        self.assertEqual(self.snapped("Ivan", ["Ivan Petrov"]), "Ivan")
        # Too little survives to tell who it is.
        self.assertEqual(self.snapped("Kum", ["Катя из Kumar&Solo"]), "Kum")
        self.assertEqual(self.snapped("umar", ["Катя из Kumar&Solo"]), "umar")
        # Two full labels fit: abstain instead of guessing.
        self.assertEqual(self.snapped("ат umar&Sol", ["Катя из Kumar&Solo", "Натали из Kumar&Solo"]),
                         "ат umar&Sol")
        # Both labels on screen together are two tiles, two people.
        self.assertEqual(self.snapped("Mari Ivan", ["Maria Ivanova"], ["Maria Ivanova"]), "Mari Ivan")
        self.assertEqual(self.snapped("Mari Ivan", ["Maria Ivanova"]), "Maria Ivanova")
        # Unrelated text never becomes a name.
        self.assertEqual(self.snapped("ат umar&Sol", ["Kickoff agenda 2026", "Share Screen"]), "ат umar&Sol")

    # MEETONTRACK-160: /api/state snapped every frame of every meeting against every
    # label on each 2.5 s poll (~30 s with 6.8k stored frames). Work must scale with
    # distinct labels of the current meeting, not with frames squared.
    def test_state_poll_snaps_only_current_meeting_once_per_label(self):
        from unittest import mock
        import server
        import zoom_participants
        garbled = {**frame("00:00", "ость ompany&C"), "visual_text": "ость ompany&C\nGuest One"}
        full = {**frame("01:00", ""), "visual_text": "Гость из Company&Co\nGuest One"}
        other = {**frame("02:00", "ость ompany&C"), "meeting_id": "old", "visual_text": "Гость из Company&Co"}
        frames = MeetingFrames(Path(tempfile.mkdtemp()) / "frames.json")
        frames.items = [dict(full) for _ in range(300)] + [dict(garbled) for _ in range(300)] \
            + [dict(other) for _ in range(300)]
        with mock.patch("zoom_participants._label_fragment_of", wraps=zoom_participants._label_fragment_of) as compare, \
                mock.patch("server.snap_zoom_speakers", wraps=server.snap_zoom_speakers) as snap:
            shown = frames.snapshot("m")
        self.assertEqual(len(snap.call_args.args[0]), 600)
        self.assertLessEqual(compare.call_count, 3)
        self.assertEqual({item["speaker"] for item in shown}, {"Гость из Company&Co"})


if __name__ == "__main__":
    unittest.main()
