import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server
from frame_relevance import call_window, frame_relevance


CHROME = {"id": 1, "owner": "Google Chrome", "title": "Meet - abc-defg-hij 🔊", "layer": 0}
ZOOM = {"id": 2, "owner": "zoom.us", "title": "Zoom Meeting"}
CHAT = [{"text": "Guest to Everyone 05:20 PM", "x": .84, "y": .7},
        {"text": "Private https://example.com", "x": .85, "y": .66}]


class FrameRelevanceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.root / "screenshots"
        self.folder.mkdir()
        helper = self.root / "helper"
        helper.touch()
        self.window = CHROME
        self.observations = []
        self.frames = server.MeetingFrames(self.root / "frames.json")
        self.enterContext(patch.object(self.frames, "_active_recording_dir", return_value=self.root))
        self.enterContext(patch.multiple(server, WINDOW_FINDER=helper, FRAME_INSPECTOR=helper))
        self.chat = self.enterContext(patch.object(server, "MEETING_CHAT"))
        self.ai = self.enterContext(patch.object(server, "AI"))
        self.ai.resolve.return_value.state = "ready"
        self.ai.run.return_value.text = '{"kind":"shared","reason":"shared diagram"}'
        self.run_helper = self.enterContext(patch.object(server.subprocess, "run", side_effect=self.helper))
        self.log = self.enterContext(patch("builtins.print"))

    def helper(self, command, **kwargs):
        if command[0] == "/usr/sbin/screencapture":
            if Path(command[-1]).name.startswith("."):  # As macOS 26 does: the picture is lost.
                Path(command[-1]).unlink(missing_ok=True)
                return subprocess.CompletedProcess(command, 0, "")
            Path(command[-1]).write_bytes(b"x" * 11000)
        data = self.window if len(command) == 1 else self.observations
        return subprocess.CompletedProcess(command, 0, json.dumps(data))

    def capture(self, meeting_id="fixture", **kwargs):
        return self.frames.capture({"meeting_id": meeting_id, **kwargs})

    def assert_dropped(self, reason, *, chat=False):
        self.assertEqual(self.frames.items, [])
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertFalse(self.frames.index_path.exists())
        self.assertEqual(self.chat.add_many.called, chat)
        self.assertEqual(self.frames.status_snapshot()["last_discard_reason"], reason)
        self.assertNotIn("Private", str(self.frames.status_snapshot()) + str(self.log.call_args_list))

    def test_relevance_results_and_failures(self):
        def classify(answer):
            return frame_relevance(Path("frame.jpg"), {}, {}, None, lambda prompt: answer)
        self.assertEqual(classify('{"kind":"shared","reason":"diagram"}'), ("shared", "diagram"))
        self.assertEqual(classify('{"kind":"participants","reason":"names"}'), ("participants", "names"))
        self.assertEqual(classify('{"kind":"discard","reason":"Private"}'), ("discard", "model-discard"))
        self.assertIsNone(classify('{"kind":"unknown"}')[0])
        self.assertIsNone(classify('{"keep":"false"}')[0])
        self.assertIsNone(classify("not JSON")[0])
        same = {"image_digest": "same"}
        self.assertEqual(frame_relevance(None, same, {}, same, None), ("discard", "duplicate"))

    def test_kind_survives_capture_and_archive_reload(self):
        self.ai.run.return_value.text = '{"kind":"participants","reason":"names"}'
        self.capture()
        item, = server.MeetingFrames(self.frames.index_path).archive_items()
        self.assertEqual((item["kind"], item["relevance"]), ("participants", "names"))
        self.assertNotIn("unchecked", item)

    def test_topic_alone_cannot_disprove_a_browser_call(self):
        self.window = dict(CHROME, title="Product walkthrough 🔊")
        transcript = {"meeting": "Weekly demo"}
        self.assertIsNone(call_window(self.window, transcript))
        self.observations = [{"text": "app.zoom.us/wc/123/join", "y": .9}]
        self.assertIn("id", self.capture(**transcript))
        self.ai.run.assert_called_once()

    def test_other_tab_drops_before_ai_and_counts_only_safe_reasons(self):
        self.window = dict(CHROME, title="Private meeting notes - Google Docs 🔊")
        self.observations = [*CHAT, {"text": "docs.google.com", "y": .85}]
        for meeting in ("one", "one", "two"):
            self.assertTrue(self.capture(meeting)["discarded"])
        self.ai.run.assert_not_called()
        self.assert_dropped("other-tab")
        self.assertEqual(self.frames.status_snapshot()["discard_counts"],
                         {"one": {"other-tab": 2}, "two": {"other-tab": 1}})
        self.assertIn("other-tab", str(self.log.call_args_list))

    def test_calendar_mismatches_go_to_ai(self):
        calendar = {"meeting_link": "https://meet.google.com/xyz-abcd-efg"}
        teams = {"owner": "Microsoft Teams", "title": "Meeting | Microsoft Teams"}
        for window in (ZOOM, teams, CHROME):
            with self.subTest(window=window):
                self.assertIsNone(call_window(window, calendar))
        other_room = [{"text": "meet.google.com/abc-defg-hij", "y": .93}]
        self.assertIsNone(call_window(CHROME, calendar, other_room))
        self.assertIn("id", self.capture(**calendar))
        self.ai.run.assert_called_once()

    def test_presenters_address_bar_does_not_make_the_call_another_tab(self):
        demo = {"text": "crm.example.com/deals", "y": .87}
        self.assertIsNone(call_window(CHROME, {}, [demo]))
        custom = dict(CHROME, title="Weekly review")
        self.assertIsNone(call_window(custom, {}, [{"text": "app.zoom.us/wc/123/join", "y": .95}, demo]))
        self.assertIs(call_window(custom, {}, [demo]), False)

    def test_a_non_call_address_drops_the_frame(self):
        self.assertIsNone(call_window(CHROME, {}, [{"text": "app.zoom.us/wc/123/join", "y": .93}]))
        self.window = dict(CHROME, title="Inbox")
        self.observations = [*CHAT, {"text": "mail.google.com", "y": .92}]
        self.capture()
        self.ai.run.assert_not_called()
        self.assert_dropped("other-tab")

    def test_audio_glyph_and_unread_counter_are_not_tab_switches(self):
        def update(command, **kwargs):
            if command[0] == "/usr/sbin/screencapture":
                self.window = dict(CHROME, title="(12) Meet - abc-defg-hij")
            return self.helper(command, **kwargs)
        self.run_helper.side_effect = update
        self.assertIn("id", self.capture())

    def test_switch_during_capture_drops_before_ocr(self):
        def switch(command, **kwargs):
            if command[0] == "/usr/sbin/screencapture":
                self.window = dict(CHROME, title="Private inbox")
            return self.helper(command, **kwargs)
        self.run_helper.side_effect = switch
        self.capture()
        self.assertEqual(self.run_helper.call_count, 3)
        self.ai.run.assert_not_called()
        self.assert_dropped("window-changed")

    def test_positive_call_survives_ai_timeout_and_is_marked_on_disk(self):
        self.ai.run.side_effect = subprocess.TimeoutExpired("check", 45)
        frame = self.capture()
        self.assertTrue(frame["unchecked"])
        self.assertEqual(frame["relevance"], "relevance-timeout")
        self.assertEqual(self.ai.run.call_args.kwargs["timeout"], 45)
        self.assertEqual(list(self.folder.iterdir()), [Path(frame["path"])])
        self.assertEqual(json.loads(self.frames.index_path.read_text())["items"], [frame])
        self.assertEqual(self.capture()["reason"], "duplicate")
        self.assertTrue(Path(frame["path"]).is_file())
        self.ai.run.assert_called_once()

    def test_native_call_survives_provider_error(self):
        self.window = ZOOM
        self.ai.run.side_effect = RuntimeError("AI_UNAVAILABLE: timed out")
        self.assertTrue(self.capture()["unchecked"])

    def test_zoom_web_client_and_native_titles(self):
        web = dict(CHROME, title="Zoom Webinar - Pilot 🔊")
        zoom_url = [{"text": "app.zoom.us/wc/123/join", "y": .94}]
        self.assertIsNone(call_window(web, {}))
        self.assertIs(call_window(web, {}, zoom_url), True)
        self.assertIsNone(call_window(web, {"meeting_link": "https://zoom.us/j/234"}, zoom_url))
        self.assertIsNone(call_window(web, {}, [dict(zoom_url[0], y=.4)]))
        self.assertIs(call_window(ZOOM, {}), True)
        self.assertIsNone(call_window(dict(ZOOM, title="Settings"), {}))
        self.assertIs(call_window({"owner": "Microsoft Teams", "title": "Meeting | Microsoft Teams"}, {}), True)
        self.assertIsNone(call_window({"owner": "Microsoft Teams", "title": "Microsoft Teams"}, {}))

    def test_chat_is_saved_before_model_discards_the_picture(self):
        self.window = ZOOM
        self.observations = CHAT
        self.ai.run.return_value.text = '{"kind":"discard","reason":"Private inbox"}'
        def check_chat(*args, **kwargs):
            self.chat.add_many.assert_called_once()
            return self.ai.run.return_value
        self.ai.run.side_effect = check_chat
        self.capture()
        self.assert_dropped("model-discard", chat=True)

    def test_chat_uses_participant_strip_to_repair_sender(self):
        self.window = ZOOM
        self.observations = [{"text": "Lina Mossvale", "x": .26, "y": .71},
                             dict(CHAT[0], text="Lina MossvaIe to Everyone 05:20 PM"), CHAT[1]]
        self.capture()
        self.assertEqual(self.chat.add_many.call_args.args[0][0]["sender"], "Lina Mossvale")

    def test_unknown_tab_needs_a_positive_verdict(self):
        self.window = dict(CHROME, title="🔊")
        self.observations = CHAT
        self.ai.run.side_effect = RuntimeError("Private")
        self.capture()
        self.assert_dropped("relevance-check-failed", chat=True)
        self.chat.reset_mock()
        self.ai.run.side_effect = None
        frame = self.capture()
        self.assertNotIn("unchecked", frame)
        self.assertTrue(frame["chat_messages"])
        self.chat.add_many.assert_called_once()

    def test_missing_image_libraries_are_shown_not_silent(self):
        with patch.dict(sys.modules, {"numpy": None}):
            self.ai.run.return_value.text = '{"keep":false}'
            self.capture()
        self.assertIn("Переустановите MeetOnTrack", self.frames.status_snapshot()["last_error"])

    def test_timeout_removes_own_partial_and_identifies_the_step(self):
        for stage, limit in (("window-finder", 5), ("screencapture", 12), ("inspector", 20)):
            def timeout(command, **kwargs):
                result = self.helper(command, **kwargs)
                if kwargs["timeout"] == limit:
                    raise subprocess.TimeoutExpired(command, limit)
                return result
            self.run_helper.side_effect = timeout
            with self.assertRaises(subprocess.TimeoutExpired):
                self.capture()
            self.assert_dropped(stage + "-timeout")

    def test_interruption_and_failed_index_write_leave_chat_only(self):
        self.observations = CHAT
        self.ai.run.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.capture()
        self.assertEqual(list(self.folder.iterdir()), [])
        self.ai.run.side_effect = None
        with patch.object(server, "_atomic_json", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.capture()
        self.assert_dropped("index-failed", chat=True)
        self.assertEqual(self.chat.add_many.call_count, 2)

    def test_same_second_restart_does_not_replace_a_fresh_partial(self):
        now = server.datetime.now().astimezone()
        partial = self.folder / now.strftime(".%Y-%m-%dT%H-%M-%S%z.jpg")
        partial.write_bytes(b"previous")
        with patch.object(server, "datetime") as clock:
            clock.now.return_value = now
            self.assertEqual(self.capture()["reason"], "filename-in-use")
        self.assertEqual(partial.read_bytes(), b"previous")
        self.ai.run.assert_not_called()

    def test_failed_inspection_only_allows_a_confirmed_native_call(self):
        def fail(command, **kwargs):
            if kwargs["timeout"] == 20:
                return subprocess.CompletedProcess(command, 1, "")
            return self.helper(command, **kwargs)
        self.run_helper.side_effect = fail
        self.capture()
        self.assert_dropped("inspector-failed")
        self.ai.run.assert_not_called()
        self.window = ZOOM
        frame = self.capture()
        self.assertEqual(frame["visual_text"], "")
        self.ai.run.assert_called_once()

    def test_native_inspection_timeout_can_still_reach_ai(self):
        self.window = ZOOM
        def timeout(command, **kwargs):
            if kwargs["timeout"] == 20:
                raise subprocess.TimeoutExpired(command, 20)
            return self.helper(command, **kwargs)
        self.run_helper.side_effect = timeout
        self.assertEqual(self.capture()["visual_text"], "")
        self.ai.run.assert_called_once()

    def test_shared_slide_and_chat_do_not_supply_speakers_or_participants(self):
        self.window = ZOOM
        self.observations = [
            {"text": "View Options", "y": .91}, {"text": "Mute", "y": .02}, {"text": "Chat", "y": .02},
            {"text": "Alex Learner", "x": .05, "y": .7, "width": .1},
            {"text": "Taylor Student", "x": .4, "y": .7, "width": .1}, *CHAT,
        ]
        with patch.object(self.frames, "_speaker_from_frame", return_value=("Alex Learner", "visual-active-speaker")):
            item = self.capture()
        self.assertEqual(item["kind"], "shared")
        self.assertEqual((item["speaker"], item["speaker_confidence"], item["participant_labels"]), ("", "", []))
        self.assertIn("Alex Learner", item["visual_text"])
        self.assertEqual(item["chat_messages"][0]["sender"], "Guest")

    def test_share_detected_without_a_banner_keeps_the_image_only(self):
        self.window = ZOOM
        self.observations = [{"text": "Mute", "y": .02}, {"text": "Chat", "y": .02},
                             {"text": "Launch Outline", "x": .05, "y": .11, "width": .1}]
        self.ai.run.return_value.text = '{"kind":"shared","shared_screen":true,"reason":"diagram"}'
        with patch.object(self.frames, "_speaker_from_frame", return_value=("", "")):
            item = self.capture()
        self.assertIn("shared_screen", self.ai.run.call_args.args[1])
        self.assertTrue(item["shared_screen"])
        self.assertEqual((item["speaker"], item["participant_labels"]), ("", []))
        self.assertIn("Launch Outline", item["visual_text"])

    def test_a_shared_screen_remembers_the_highlighted_tile_until_it_recurs(self):
        self.window = ZOOM
        self.observations = [{"text": "You are viewing a screen", "y": .9}, {"text": "Vera Orlova", "x": .05, "y": .7}]
        self.ai.run.return_value.text = '{"kind":"shared","shared_screen":true,"reason":"diagram"}'
        with patch.object(self.frames, "_speaker_from_frame", return_value=("Vera Orlova", "visual-active-speaker")):
            item = self.capture()
            self.assertEqual((item["speaker"], item["speaker_candidate"]), ("", "Vera Orlova"))
            with patch.object(server, "_zoom_chat_panel", return_value=(.6, [], [])):
                self.observations.append({"text": "Looks Good", "x": .7, "y": .7})
                self.capture()
            self.assertNotIn("Looks Good", [r["text"] for r in self.frames._speaker_from_frame.call_args.args[1]])
            self.window = CHROME
            self.observations.append({"text": "meet.google.com/abc", "y": .92})
            self.assertNotIn("speaker_candidate", self.capture())

    def test_shared_meet_outline_is_not_evidence_of_a_person(self):
        from PIL import Image, ImageDraw

        caption = "Project Timeline"
        self.observations = [{"text": name, "x": x, "y": .17, "width": .1}
                             for x, name in [(.2, "Project Plan"), (.53, caption)]]
        image = Image.new("RGB", (1000, 600), "white")
        ImageDraw.Draw(image).rectangle((500, 100, 900, 500), outline=(168, 191, 227), width=4)
        path = self.root / "diagram.png"
        image.save(path)
        self.assertEqual(server.meet_active_speaker(path, self.observations), caption)
        self.ai.run.return_value.text = '{"kind":"shared","shared_screen":true,"reason":"diagram"}'
        with patch.object(server, "meet_active_speaker", return_value=caption):
            item = self.capture()
        self.assertFalse(item["speaker"])
        legacy = dict(item, speaker=caption, speaker_confidence="meet-active-tile")
        self.assertFalse(server.MeetingArchive._front_participants({"frames": [legacy]})[0])

    def test_negative_share_verdict_keeps_tiles_despite_caption(self):
        self.window = dict(CHROME, title="Microsoft Teams")
        self.observations = [{"text": "teams.live.com/light-meetings/launch", "y": .92},
                             {"text": "This is presenting a challenge", "y": .43},
                             {"text": "Lina Mossvale", "x": .05, "y": .1, "width": .1}]
        self.ai.run.return_value.text = '{"kind":"participants","shared_screen":false,"reason":"participants"}'
        self.assertEqual(self.capture()["participant_labels"], ["Lina Mossvale"])

    def test_shared_meet_guest_needs_independent_evidence(self):
        guest = "Lina Mossvale"
        self.observations = [{"text": name, "x": x, "y": .12, "width": .1}
                             for x, name in [(.05, "Tavi Quill"), (.5, guest)]]
        self.ai.run.return_value.text = '{"kind":"shared","shared_screen":true,"reason":"diagram"}'
        with patch.object(server, "meet_active_speaker", return_value=guest):
            first = self.capture(remote_attendees=[guest])
            self.observations.append({"text": "Guest is presenting", "y": .92})
            second = self.frames._people_from_frame(self.root / "image", CHROME, self.observations,
                                                    {"speaker_names": {"remote-1": guest}})
        self.assertEqual((first["speaker"], first["speaker_confidence"], first["participant_labels"]),
                         (guest, "meet-active-tile", []))
        self.assertEqual(second, (guest, "meet-active-tile", [], "meet"))
        people, _ = server.MeetingArchive._front_participants({"frames": [first], "remote_attendees": [guest]})
        self.assertEqual([p["name"] for p in people], [guest])

    def test_missing_share_flag_never_turns_a_diagram_into_a_speaker(self):
        self.window = ZOOM
        self.observations = [{"text": "Mute", "y": .02}, {"text": "Leave", "y": .02},
                             {"text": "Project Timeline", "x": .04, "y": .10, "width": .1}]
        self.ai.run.return_value.text = '{"kind":"shared","reason":"diagram"}'
        item = self.capture()
        self.assertIs(item.get("shared_screen"), True)
        self.assertEqual((item["speaker"], item["participant_labels"]), ("", []))
        legacy = {"kind": "shared", "participant_platform": "zoom", "participant_labels": ["Project Timeline"]}
        self.assertFalse(server.zoom_segments([{"source": "system", "text": "Hi"}], [legacy] * 2)[0].get("speaker"))

    def test_explicit_false_overrides_negative_reason_for_teams(self):
        guest = "Lina Mossvale"
        self.window = dict(CHROME, title="Microsoft Teams")
        self.observations = [{"text": "teams.live.com/light-meetings/launch", "y": .92},
                             {"text": guest, "x": .05, "y": .1, "width": .1}]
        self.ai.run.return_value.text = '{"kind":"participants","shared_screen":false,"reason":"No shared slides"}'
        self.capture()
        item, = server.MeetingFrames(self.frames.index_path).archive_items()
        self.assertIs(item.get("shared_screen"), False)
        self.frames.items.append(dict(item, id="second"))
        result = self.frames.annotate({"meeting_id": "fixture", "segments": [{"source": "system", "text": "Hi"}]})
        self.assertEqual(result["segments"][0].get("speaker"), guest)

    def test_legacy_share_never_completes_an_active_label(self):
        frames = [{"speaker": "Lin Mossval", "speaker_confidence": "visual-active-speaker"},
                  {"visual_text": "View Options\nLina Mossvale"}]
        self.assertEqual(server.snap_zoom_speakers(frames)[0]["speaker"], "Lin Mossval")

    def test_sharing_keeps_highlighted_attendee_without_making_a_slide_roster(self):
        self.window = ZOOM
        self.observations = [{"text": "View Options", "y": .91}, {"text": "Mute", "y": .02},
                             {"text": "Chat", "y": .02}]
        with patch.object(self.frames, "_speaker_from_frame", return_value=("Lina Mossvale (Guest)", "visual-active-speaker")):
            frame = self.capture(remote_attendees=["Lina Mossvale"])
        self.assertEqual((frame["speaker"], frame["speaker_confidence"], frame["participant_labels"]),
                         ("Lina Mossvale", "visual-active-speaker", []))

    def test_hidden_zoom_toolbar_keeps_a_known_highlighted_speaker(self):
        self.window = ZOOM
        for name, expected in (("Lina Mossvale", "Lina Mossvale"), ("Slide Name", "")):
            with patch.object(self.frames, "_speaker_from_frame", return_value=(name, "visual-active-speaker")):
                people = self.frames._people_from_frame(self.root / "image", ZOOM, [], {"remote_attendees": ["Lina Mossvale"]})
            self.assertEqual(people[0], expected)

    def test_shared_highlight_never_expands_to_a_neighbouring_tile(self):
        self.window = ZOOM
        short, full = "Rin Ashbell", "Orin Ashbell"
        self.observations = [{"text": "Mute", "y": .02}, {"text": "Chat", "y": .02},
                             {"text": short, "x": .04, "y": .11, "width": .1},
                             {"text": full, "x": .52, "y": .11, "width": .1}]
        with patch.object(self.frames, "_speaker_from_frame", return_value=(short, "visual-active-speaker")):
            self.assertFalse(self.capture(remote_attendees=[full])["speaker"])
            self.observations.append({"text": "You are viewing a shared screen", "y": .9})
            for guests, expected in [([full], ""), ([short, full], short)]:
                people = self.frames._people_from_frame(self.root / "image", ZOOM, self.observations,
                                                        {"remote_attendees": guests})
                self.assertEqual(people[0], expected)

    def test_first_name_beside_a_full_name_is_another_person(self):
        self.window = ZOOM
        short, full = "Lina", "Lina Mossvale"
        rows = [{"text": n, "x": x, "y": .11, "width": .1} for n, x in ((short, .04), (full, .52))]
        rows.append({"text": "You are viewing a shared screen", "y": .9})
        with patch.object(self.frames, "_speaker_from_frame", return_value=(short, "visual-active-speaker")):
            for seen, expected in [(rows, ""), (rows[::2], full)]:
                people = self.frames._people_from_frame(self.root / "image", ZOOM, seen, {"remote_attendees": [full]})
                self.assertEqual(people[0], expected)

    def test_sharing_only_uses_earlier_labels_from_this_meeting(self):
        self.window = ZOOM
        self.observations = [{"text": "You are viewing a shared screen", "y": .9}]
        self.frames.items = [{"meeting_id": "other", "participant_labels": ["Lin Mossval"]},
                             {"meeting_id": "fixture", "participant_labels": ["Lina Mossvale"]}]
        with patch.object(self.frames, "_speaker_from_frame", return_value=("Lin Mossval", "visual-active-speaker")):
            self.assertEqual(self.capture()["speaker"], "Lina Mossvale")

    def test_presenting_in_body_text_does_not_hide_meet_or_teams_tiles(self):
        text = {"text": "Tips for presenting confidently", "y": .43}
        guest = {"text": "Lina Mossvale", "x": .05, "y": .1, "width": .1}
        other = dict(guest, text="Real Guest", x=.46)
        with patch.object(server, "meet_active_speaker", return_value="Real Guest"):
            people = self.frames._people_from_frame(self.root / "image", CHROME, [text, guest, other])
        self.assertEqual(people, ("Real Guest", "meet-active-tile", ["Lina Mossvale", "Real Guest"], "meet"))
        rows = [text, guest, {"text": "teams.live.com/light-meetings/launch", "y": .92}]
        people = self.frames._people_from_frame(self.root / "image", dict(CHROME, title="Microsoft Teams"), rows)
        self.assertEqual(people, ("", "", ["Lina Mossvale"], "teams"))

    def test_only_a_tile_can_name_the_highlighted_zoom_speaker(self):
        self.window = ZOOM
        self.ai.run.return_value.text = '{"kind":"participants","shared_screen":false}'
        self.observations = [{"text": "Mute", "y": .02}, {"text": "Chat", "y": .02},
                             {"text": "Real Guest", "x": .04, "y": .11, "width": .1},
                             {"text": "Slide Name", "x": .25, "y": .7, "width": .1}]
        with patch.object(self.frames, "_speaker_from_frame", return_value=("Slide Name", "visual-active-speaker")):
            item = self.capture()
        self.assertEqual((item["speaker"], item["participant_labels"]), ("", ["Real Guest"]))
        self.frames.items.append(dict(item, visual_text="Sli Nam", speaker="Sli Nam", participant_labels=[],
                                      speaker_confidence="visual-active-speaker"))
        self.assertEqual(self.frames.snapshot("fixture")[0]["speaker"], "Sli Nam")

    def test_meet_and_teams_cannot_read_a_roster_from_a_share(self):
        slide = [{"text": "Guest is presenting"},
                 {"text": "Alex Learner", "x": .05, "y": .1, "width": .1},
                 {"text": "Taylor Student", "x": .4, "y": .1, "width": .1}]
        teams = {"text": "teams.live.com/light-meetings/launch", "y": .92}
        for window, rows in [(CHROME, slide), (dict(CHROME, title="Microsoft Teams"), [teams, *slide])]:
            self.assertEqual(self.frames._people_from_frame(self.root / "image", window, rows), ("", "", [], ""))

    def test_chat_column_is_not_a_tile_but_highlighted_participants_still_count(self):
        rows = [*CHAT, {"text": "Mute", "y": .02}, {"text": "Chat", "y": .02},
                {"text": "Real Guest", "x": .05, "y": .7, "width": .1},
                {"text": "Other Guest", "x": .4, "y": .7, "width": .1},
                {"text": "Chat Author", "x": .84, "y": .7, "width": .1}]
        with patch.object(self.frames, "_speaker_from_frame", return_value=("Real Guest", "visual-active-speaker")):
            people = self.frames._people_from_frame(self.root / "image", ZOOM, rows)
        self.assertEqual(people, ("Real Guest", "visual-active-speaker", ["Real Guest", "Other Guest"], "zoom"))

    def picture(self, second, hidden=False, folder=None):
        path = (folder or self.folder) / (("." if hidden else "") + f"2026-12-22T17-20-{second:02d}+0100.jpg")
        path.touch()
        os.utime(path, (1, 1))
        return path

    def test_restart_reaps_only_old_unreferenced_own_pictures_then_sweeps_at_stop(self):
        orphan, partial = self.picture(0), self.picture(1, hidden=True)
        indexed, memo, report, notes = [self.picture(i) for i in range(2, 6)]
        self.frames.index_path.write_text(json.dumps({"items": [{"path": str(indexed)}]}))
        (self.root / "notes.md").write_text(notes.name)
        reports = self.root / "reports" / "fixture"
        reports.mkdir(parents=True)
        (reports / "index.html").write_text(report.as_uri())
        memos = self.root / "memos.json"
        memos.write_text(json.dumps([str(memo)]))
        fresh = self.picture(6)
        fresh.touch()
        unrelated = self.folder / "photo.jpg"
        unrelated.touch()
        os.utime(unrelated, (1, 1))
        older = self.root / "older" / "screenshots"
        older.mkdir(parents=True)
        old = self.picture(7, folder=older)
        link = self.folder / old.name
        link.symlink_to(old)
        self.window = dict(CHROME, title="Private")
        self.observations = [{"text": "mail.google.com", "y": .9}]
        with patch.multiple(server, REPORTS_ROOT=reports.parent, MEMOS_FILE=memos):
            self.capture()
            self.assertFalse(orphan.exists() or partial.exists())
            late = self.picture(8)
            self.frames.finish_recording()
            self.assertFalse(late.exists())
        self.assertEqual(set(self.folder.iterdir()), {indexed, fresh, memo, report, notes, unrelated, link})
        self.assertTrue(old.exists())

    def test_referenced_picture_does_not_rescan_records_next_sweep(self):
        picture = self.picture(0)
        self.frames.index_path.write_text('{"items":[]}')
        (self.root / "notes.md").write_text(picture.name)
        self.frames._cleanup(self.root)
        with patch.object(Path, "read_bytes", side_effect=AssertionError("records reread")):
            self.frames._cleanup(self.root)
        self.assertTrue(picture.exists())
        other = self.root / "another"
        (other / "screenshots").mkdir(parents=True)
        orphan = self.picture(0, folder=other / "screenshots")
        self.frames._cleanup(other)
        self.assertFalse(orphan.exists())

    def test_missing_or_unreadable_index_protects_every_picture_even_with_a_cached_index(self):
        self.frames.index_path.write_text('{"items":[]}')
        frames = server.MeetingFrames(self.frames.index_path)
        orphan, partial = self.picture(0), self.picture(1, hidden=True)
        self.frames.index_path.unlink()
        for data in (None, "{", "[]", "{}", '{"items":[null]}', '{"items":[{}]}'):
            if data is not None:
                self.frames.index_path.write_text(data)
            frames._cleanup(self.root)
            self.assertEqual(set(self.folder.iterdir()), {orphan, partial})

    def test_index_replaced_during_cleanup_prevents_deletion(self):
        picture = self.picture(0)
        index = self.frames.index_path
        index.write_text('{"items":[]}')
        (self.root / "notes.md").touch()
        def finish_capture(record):
            replacement = index.with_suffix(".tmp")
            replacement.write_text(json.dumps({"items": [{"path": str(picture)}]}))
            replacement.replace(index)
            return b""
        with patch.object(Path, "read_bytes", finish_capture):
            self.frames._cleanup(self.root)
        self.assertTrue(picture.exists())
        self.assertEqual(json.loads(index.read_text())["items"][0]["path"], str(picture))

    def test_symlinked_screenshots_folder_is_untouched(self):
        other = self.root / "other"
        other.mkdir()
        picture = self.picture(1, folder=other)
        self.folder.rmdir()
        self.folder.symlink_to(other, target_is_directory=True)
        self.frames.index_path.write_text('{"items":[]}')
        self.capture()
        self.assertEqual(list(other.iterdir()), [picture])
        self.ai.run.assert_not_called()

    def test_capture_merges_another_writers_index_and_preserves_a_broken_one(self):
        prior = {"path": str(self.picture(0))}
        self.frames.index_path.write_text(json.dumps({"items": [prior]}))
        kept = self.capture()
        self.assertEqual(json.loads(self.frames.index_path.read_text())["items"], [prior, kept])
        self.frames.index_path.write_text("{")
        with self.assertRaises(ValueError):
            self.frames._persist({"path": "another.jpg"})
        self.assertEqual(self.frames.index_path.read_text(), "{")

    def test_locked_merge_detects_a_replacement_with_the_same_timestamp(self):
        index = self.frames.index_path
        self.frames._persist({"path": "one.jpg"})
        replacement = index.with_suffix(".tmp")
        replacement.write_bytes(index.read_bytes().replace(b"one.jpg", b"two.jpg"))
        stamp = index.stat().st_mtime_ns
        os.utime(replacement, ns=(stamp, stamp))
        replacement.replace(index)
        self.frames._persist({"path": "new.jpg"})
        self.assertEqual([item["path"] for item in json.loads(index.read_text())["items"]], ["two.jpg", "new.jpg"])


if __name__ == "__main__":
    unittest.main()
