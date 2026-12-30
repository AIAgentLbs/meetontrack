"""Synthetic Zoom frames for MEETONTRACK-197."""

import json
import subprocess
import tempfile
import unittest

import zoom_participants
from pathlib import Path
from unittest.mock import patch

import server
from archive import MeetingArchive
from zoom_participants import _single_account, zoom_label_counts, zoom_tiles


def chip(text, x=.025, y=.11, width=.10):
    return {"text": text, "x": x, "y": y, "width": width, "height": .018}


TOOLBAR = [chip("Mute", .02, .02), chip("Participants", .4, .02), chip("Share Screen", .55, .02)]
OWNER = "Tavi Quill"
GUEST = "Lina Mossvale"
OTHER = "Orin Ashbell"


def frame(*labels):
    return {"meeting_id": "pilot", "participant_platform": "zoom", "participant_labels": list(labels)}


class ZoomParticipantTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.frames = server.MeetingFrames(self.root / "frames.json")

    def test_misread_owner_tile_and_marked_speaker_of_a_shared_screen(self):
        frames = [{"participant_platform": "zoom", "participant_labels": ["Oleg Petrcw", "Anna Smirnova"]}] * 2
        self.assertEqual(dict(zoom_participants.zoom_label_counts(frames, ["Oleg Petrov"])), {"Anna Smirnova": 2})
        shared = {"shared_screen": True, "speaker": "Vera Orlova", "participant_labels": ["Quarterly Plan"]}
        names = lambda how: zoom_participants.tile_names([{**shared, "speaker_confidence": how}])
        self.assertEqual(names("meet-active-tile"), {"Vera Orlova": "", "Quarterly Plan": ""})
        self.assertEqual(names("visual-active-speaker")["Vera Orlova"], "")

    def test_a_tile_highlighted_again_and_again_beside_a_shared_screen_is_a_person(self):
        """MEETONTRACK-320: the only place a name shows during a shared screen is its highlighted tile."""
        def shared(name, how="visual-active-speaker"):
            return {"shared_screen": True, "speaker": name, "speaker_confidence": how, "participant_labels": []}
        frames = [shared("Vera Orlova")] * 3 + [shared("Quarterly Plan")] * 2 + [shared("REC")] * 9 + [shared("all in git")] * 4
        self.assertEqual(zoom_participants.tile_names(frames),
                         {"Vera Orlova": "Vera Orlova", "Quarterly Plan": "", "REC": "", "all in git": ""})
        misread = [shared("Vera Orlova")] * 15 + [shared("Vera Orlov")] * 3 + [shared("Vera Orlove")]
        self.assertEqual(set(zoom_participants.tile_names(misread).values()), {"Vera Orlova"})
        two = [shared("Ivan Petrov")] * 6 + [shared("Ivan Petrova")] * 5
        self.assertEqual(set(zoom_participants.tile_names(two).values()), {"Ivan Petrov", "Ivan Petrova"})
        self.assertEqual(zoom_participants.tile_names([shared("Project Plan", "meet-active-tile")] * 5), {"Project Plan": ""})
        lines = [{"source": "system", "voice_id": "remote-1", "speaker": "Vera Orlova", "speaker_confidence": "visual-voice-map"},
                 {"source": "system", "speaker": "Vera Orlova", "speaker_confidence": "spoken-nearest-voice"}]
        self.assertEqual({s["speaker"] for s in zoom_participants.zoom_segments(lines, frames)}, {"Vera Orlova"})

        near = [shared("Alex Brown")] * 15 + [shared("Alex Browne")] * 3
        heard = [{"source": "system", "speaker": n, "voice_id": v, "speaker_confidence": "visual-voice-map"}
                 for n, v in (("Alex Brown", "remote-1"), ("Alex Browne", "remote-2"))]
        self.assertEqual(set(zoom_participants.tile_names(near, segments=heard).values()), {"Alex Brown", "Alex Browne"})
        slide = [shared("Project Plan", "meet-active-tile")] * 5 + [shared("Project Plana")]
        self.assertEqual(set(zoom_participants.tile_names(slide).values()), {""})
        old = [{k: v for k, v in shared("Vera Orlova").items() if k != "participant_labels"} for _ in range(3)]
        self.assertEqual(zoom_participants.tile_names(old), {"Vera Orlova": "Vera Orlova"})

    def test_a_new_recording_learns_a_name_from_its_recurring_tile(self):
        candidate = {"shared_screen": True, "speaker": "", "speaker_confidence": "", "speaker_candidate": "Vera Orlova"}
        learn = lambda n: zoom_participants.shared_screen_speaker("Vera Orlova", {}, [candidate] * n)
        self.assertEqual((learn(2), learn(3)), ("", "Vera Orlova"))
        frames = [dict(candidate) for _ in range(3)] + [dict(candidate, speaker_candidate="Quarterly Plan")]
        zoom_participants.label_frames(frames, zoom_participants.tile_names(frames))
        self.assertEqual([f["speaker"] for f in frames], ["Vera Orlova"] * 3 + [""])

    def test_desktop_gallery(self):
        observations = TOOLBAR + [chip(OWNER, .04, .51), chip("🔇 " + GUEST, .52, .514),
                                  chip("Share Screen"), chip("Room 12"), chip("Talking: " + OTHER),
                                  chip("Quarterly Goals", .31, .37), chip("Project Overview", .03, .12, .42)]
        self.assertEqual(zoom_tiles(observations)[0], [OWNER, GUEST])

    def test_tile_edges_and_distinct_initials(self):
        labels = ["/ " + GUEST + ".", "% " + OTHER + " —", "Ivan P.", "Ivan K."]
        rows = [chip(name, .03 + i * .22, .45) for i, name in enumerate(labels)]
        self.assertEqual(zoom_tiles(TOOLBAR + rows)[0], [GUEST, OTHER, "Ivan P.", "Ivan K."])

    def test_frequent_spelling_across_chips_highlights_and_voice_map(self):
        for name in (GUEST, "Лира Светолес"):
            variants = [name + "x", name[:-1] + "z", "/ " + name, name + ".", "% " + name + "-"]
            frames = [dict(frame(variant, OTHER), speaker=variant, speaker_confidence="visual-active-speaker")
                      for variant in variants]
            lines = [{"source": "system", "speaker": variant, "speaker_confidence": "visual-voice-map",
                      "text": "words"} for variant in variants]
            people, main = MeetingArchive._front_participants({"frames": frames, "transcript": lines})
            self.assertEqual([(p["name"], p["speech"]) for p in people], [(name, 25), (OTHER, 0)])
            self.assertEqual(main, name)
            self.assertEqual(zoom_label_counts(frames), {name: 5, OTHER: 5})
            self.assertEqual(lines[0]["speaker"], variants[0])

    def test_authoritative_spelling_wins_even_for_a_silent_guest_and_reaches_crm(self):
        typo = GUEST[:-1] + "a"
        detail = {"meeting_id": "pilot", "remote_attendees": [GUEST],
                  "frames": [frame(typo, OTHER + "."), frame(typo, OTHER + "-")]}
        people, _ = MeetingArchive._front_participants(detail)
        self.assertEqual({p["name"] for p in people}, {GUEST, OTHER})
        archive = MeetingArchive(*(self.root / name for name in ("recordings", "archive", "reports", "config")))
        with patch.object(archive.delivery_settings, "twenty_client"), patch("twenty_crm.deliver") as deliver:
            archive._deliver_twenty(detail, {}, None, lambda: None)
        self.assertCountEqual(deliver.call_args.kwargs["attendees"], [GUEST, OTHER])

    def test_near_names_and_co_visible_last_letters_are_separate(self):
        near = GUEST[:-1] + "a"
        labels = ["Anna", "Anya", "Anne", "Annal", "Ivan P.", "Ivan K.", "Ира", "Иря", "Иван К.", "Иван П."]
        frames = [frame(name) for name in labels] * 2 + [frame(GUEST, near)] * 2 + [frame(GUEST)]
        self.assertEqual(set(zoom_label_counts(frames)), {*labels, GUEST, near})
        ambiguous = {"remote_attendees": [GUEST, near], "frames": [frame(GUEST[:-1] + "z")] * 2}
        people, _ = MeetingArchive._front_participants(ambiguous)
        self.assertEqual(len(people), 3)

    def test_conflicting_names_on_a_shared_voice_are_not_a_person(self):
        lines = [{"source": "system", "voice_id": "remote-1", "speaker": name, "text": text,
                  "speaker_confidence": "visual-active-speaker"} for name, text in [(GUEST, "a" * 80), (OTHER, "b" * 20)]]
        detail = {"frames": [frame(GUEST, OTHER)] * 2, "transcript": lines}
        people, main = MeetingArchive._front_participants(detail)
        self.assertEqual({p["name"] for p in people}, {GUEST, OTHER})
        self.assertEqual(main, "Не определен по записи")

    def test_a_window_title_is_not_a_tile_or_a_speaker(self):
        title = "Sample Window"
        detail = {"frames": [dict(frame(GUEST), window_title=title, speaker=title)] * 2}
        people, _ = MeetingArchive._front_participants(detail)
        self.assertEqual([p["name"] for p in people], [GUEST])

    def test_title_speaker_cannot_cancel_an_independent_tile(self):
        frames = [dict(frame(OWNER, GUEST), window_title=GUEST, speaker=GUEST)] * 2
        line, = self.annotate(frames, {})
        self.assertEqual(line.get("speaker"), GUEST)
        self.assertEqual(zoom_label_counts(frames, [OWNER]), {GUEST: 2})

    def test_owner_misread_in_separate_frames_is_not_a_guest(self):
        rows = [frame(OWNER), frame("Tavi Qull"), frame("Tavi Qull")]
        line, = self.annotate(rows, {"speaker": GUEST, "speaker_confidence": "calendar-one-on-one"})
        self.assertEqual(line.get("speaker"), GUEST)

    def test_only_the_exact_owner_leaves_a_group_of_similar_names(self):
        near = OWNER + "e"
        for platform in ("zoom", "meet"):
            with self.subTest(platform=platform):
                frames = [dict(frame(OWNER, near, OTHER), participant_platform=platform)] * 2
                self.assertFalse(self.annotate(frames, {})[0].get("speaker"))

    def test_teams_guest_is_not_respelled_as_the_owner(self):
        near = OWNER + "e"
        frames = [dict(frame(near), participant_platform="teams")] * 2
        self.assertEqual(self.annotate(frames, {})[0].get("speaker"), near)
        mic, guest = self.annotate(frames, {"source": "microphone", "speaker": OWNER,
                                            "speaker_identity": "manual"}, {})
        self.assertEqual((mic["speaker"], guest.get("speaker")), (OWNER, near))

    def test_archive_gets_raw_legacy_labels_even_after_a_live_poll(self):
        self.frames.items = [{"meeting_id": "pilot", "speaker": GUEST + ".",
                              "speaker_confidence": "zoom-floating-speaker"}]
        self.assertEqual(self.frames.snapshot("pilot")[0]["speaker"], GUEST)
        self.assertEqual(self.frames.archive_items()[0]["speaker"], GUEST + ".")

    def test_similar_recurring_guests_do_not_name_a_turn(self):
        for platform in ("meet", "teams", "zoom"):
            with self.subTest(platform=platform):
                frames = [dict(frame(name), participant_platform=platform)
                          for name in ("Rin Ashbell", "Orin Ashbell")] * 2
                self.assertFalse(self.annotate(frames, {})[0].get("speaker"))

    def test_recorder_manual_name_survives_live_annotation_and_final_import(self):
        start = "2026-12-19T10:00:00Z"
        near = OWNER + "e"
        for platform in ("zoom", "meet", "teams"):
            with self.subTest(platform=platform):
                directory = self.root / "recordings" / platform
                directory.mkdir(parents=True)
                (directory / "meta.json").write_text(json.dumps({"started": start}))
                (directory / "speakers.json").write_text(json.dumps({"speakers": {
                    "me": {"name": OWNER}, "them": {"name": near, "source": "manual"}}}))
                (directory / "transcript.json").write_text(json.dumps({"engine": "fixture", "segments": [
                    {"speaker": "them", "text": "Hi", "start_ms": 0, "end_ms": 1000}]}))
                call = {"version": 1, "source": "fixture", "meeting_id": platform, "recording_dir": str(directory), "status": "finished",
                        "started_at": start, "segments": []}
                live = directory / "live.json"
                live.write_text(json.dumps(call))
                state = server.TranscriptState(live)
                archive = MeetingArchive(self.root / "recordings", self.root / "archive", self.root / "reports",
                                         self.root, transcript_annotator=self.frames.annotate)
                self.frames.items = [dict(frame(OTHER), participant_platform=platform, meeting_id=platform)] * 2
                archive.frames_provider = self.frames.archive_items
                with patch.object(server, "ARCHIVE", archive), patch.object(server, "capture_mentions"):
                    state.refresh()
                    self.assertTrue(archive.import_final_transcript(call))
                    saved = json.loads((archive.archive_root / platform / "meeting.json").read_text())
                    self.assertEqual(saved["segments"][0]["speaker"], near)
                    self.assertEqual(self.frames.annotate(state.snapshot())["segments"][0]["speaker"], near)
                    self.assertEqual(archive.detail(platform)["transcript"][0]["speaker"], near)
                    (directory / "speakers.json").write_text(json.dumps({"speakers": {
                        "me": {"name": OWNER}, "them": {"name": GUEST, "source": "manual"}}}))
                    state.refresh()
                    updated = archive.annotate_speakers(self.frames.annotate(state.snapshot()))
                    self.assertEqual(updated["segments"][0]["speaker"], GUEST)
                    self.assertTrue(archive.import_final_transcript(saved))
                    self.assertEqual(archive.detail(platform)["transcript"][0]["speaker"], GUEST)

    def test_zoom_report_uses_the_same_recorder_owner_as_the_transcript(self):
        archive = MeetingArchive(self.root / "recordings", self.root / "archive", self.root / "reports", self.root)
        (self.root / "speakers.json").write_text(json.dumps({"speakers": {"me": {"name": OWNER}}}))
        near = OWNER + "e"
        archive.frames_provider = lambda: [dict(frame(OWNER), id=str(i)) for i in range(2)]
        server._atomic_json(archive.archive_root / "pilot/meeting.json", {
            "meeting_id": "pilot", "recording_dir": str(self.root),
            "segments": [{"source": "system", "text": "Hi", "speaker": near, "speaker_confidence": "recorder-naming"}]})
        detail = archive.report_detail("pilot")
        self.assertEqual(detail["transcript"][0]["speaker"], near)
        self.assertRegex(archive._report_html(detail, []), f'class="main-speaker">[^<]*<strong>{near}</strong>')

    def test_saved_self_and_guest_tile_matching_the_window_title(self):
        archive = MeetingArchive(*(self.root / name for name in ("recordings", "archive", "reports", "config")))
        frames = [dict(frame(OWNER, GUEST), id=str(i), window_title=GUEST) for i in range(2)]
        archive.frames_provider = lambda: frames
        call = {"meeting_id": "pilot", "speaker_names": {"self": OWNER},
                "segments": [{"source": "system", "text": "Hi"}]}
        folder = archive.archive_root / "pilot"
        folder.mkdir()
        (folder / "meeting.json").write_text(json.dumps(call))
        detail = archive.detail("pilot")
        self.assertEqual(detail["transcript"][0].get("speaker"), GUEST)
        people, _ = archive._front_participants(detail)
        self.assertEqual({p["name"]: p["speech"] for p in people}, {OWNER: 0, GUEST: 2})
        self.frames.items = frames
        with patch.object(server, "ARCHIVE", archive), patch.object(server.PLANS, "calendar", None):
            live = self.frames.annotate({"meeting_id": "pilot", "segments": call["segments"]})
            self.assertEqual(live["segments"][0].get("speaker"), GUEST)

    def test_legacy_highlights_keep_distinct_voices(self):
        times = [f"2026-12-19T10:0{i}:00Z" for i in range(3)]
        near = GUEST[:-1] + "r"
        tiles = [dict(meeting_id="pilot", captured_at=at, speaker=name, visual_text=name,
                      speaker_confidence="visual-active-speaker") for name, at in zip([GUEST, GUEST, near], times)]
        result = self.annotate(tiles, {"timestamp": times[1]}, {"timestamp": times[2], "voice_id": "remote-2"})
        self.assertEqual([s.get("speaker") for s in result], [GUEST, near])

    def test_distinct_voices_veto_spelling_merges(self):
        near = GUEST + "e"
        frames = [frame(GUEST), frame(GUEST), frame(near)]
        lines = [{"source": "system", "voice_id": voice, "speaker": name, "text": text,
                  "speaker_confidence": "visual-voice-map"}
                 for voice, name, text in [("remote-1", GUEST, "hello"), ("remote-2", near, "hi")]]
        people, _ = MeetingArchive._front_participants({"frames": frames, "transcript": lines,
                                                       "remote_attendees": [GUEST]})
        self.assertEqual([(p["name"], p["speech"]) for p in people], [(GUEST, 5), (near, 2)])
        # Live, the highlighted names have not been mapped to voices yet.
        times = [f"2026-12-19T10:0{i}:00Z" for i in range(3)]
        tiles = [dict(row, captured_at=at, speaker=row["participant_labels"][0],
                      speaker_confidence="visual-active-speaker") for row, at in zip(frames, times)]
        result = self.annotate(tiles, {"timestamp": times[1]}, {"timestamp": times[2], "voice_id": "remote-2"})
        self.assertEqual([s.get("speaker") for s in result], [GUEST, near])

    def test_co_visible_lowercase_first_names_are_not_noise(self):
        chips = [GUEST, "il " + GUEST]
        for platform, names in [("meet", ["tavi Birch", "orin Birch"]), ("meet", [GUEST, GUEST.lower()]),
                                ("teams", [GUEST, GUEST + "e"]), ("zoom", chips)]:
            rows = [dict(frame(*names), participant_platform=platform)] * 2
            self.assertFalse(self.annotate(rows, {})[0].get("speaker"))
            people, _ = MeetingArchive._front_participants({"frames": rows})
            self.assertCountEqual([p["name"] for p in people], names)
        self.assertCountEqual(zoom_tiles(TOOLBAR + [chip(GUEST), chip("il " + GUEST, .5)])[0], chips)

    def test_old_shares_cannot_vote_for_an_account_or_a_voice(self):
        for platform in ("zoom", "teams", "meet"):
            share = dict(frame("Launch Outline", "Sample Window"), participant_platform=platform,
                         visual_text="View Options\nLaunch Outline", speaker="Launch Outline",
                         speaker_confidence="visual-active-speaker")
            lines = [{"source": "system", "speaker": "Launch Outline", "speaker_confidence": "visual-voice-map",
                      "text": "speech"}]
            detail = {"frames": [share] * 2, "transcript": lines}
            self.assertEqual(MeetingArchive._front_participants(detail), ([], "Не определен по записи"))
            self.assertFalse(zoom_label_counts(detail["frames"]))
        legacy = {"meeting_id": "pilot", "visual_text": "View Options\nLaunch Outline"}
        self.assertFalse(self.annotate([legacy], lines[0])[0].get("speaker"))

    def test_calendar_spelling_reaches_archived_frames_and_speech_without_editing_the_index(self):
        typo = GUEST[:-1] + "a"
        frames = [frame(typo, OTHER)] * 2
        line = {"source": "system", "text": "words", "speaker": typo, "speaker_confidence": "visual-voice-map"}
        archive = MeetingArchive(*(self.root / name for name in ("recordings", "archive", "reports", "config")))
        result = archive.annotate_speakers({"meeting_id": "pilot", "remote_attendees": [GUEST],
                                            "frames": frames, "segments": [line]})
        self.assertEqual(result["segments"][0]["speaker_label"], GUEST)
        self.assertEqual(result["frames"][0]["participant_labels"], [GUEST, OTHER])
        self.assertEqual(frames[0]["participant_labels"], [typo, OTHER])

    def test_panel_controls_cropped_prefixes_and_roles(self):
        controls = ["Invite", "Mute All", "Unmute All", "Ask All to Unmute", "Rename", "More",
                    "Пригласить", "Выключить звук для всех", "Включить звук для всех",
                    "Попросить всех включить звук", "Переименовать", "Ещё"]
        self.assertEqual(zoom_tiles(TOOLBAR + list(map(chip, controls)))[0], [])
        for prefix in ("il", "ail", "al", "all"):
            self.assertEqual(zoom_tiles(TOOLBAR + [chip(prefix + " " + GUEST)])[0], [GUEST])
        for suffix in ("(Guest)", " (Host)", "(Co-host)", " (me)", "(Гость)", " (Организатор)", "(Соорганизатор)", " (я)"):
            self.assertEqual(zoom_tiles(TOOLBAR + [chip(GUEST + suffix)])[0], [GUEST])

    def test_archived_panel_and_floating_speaker_are_one_guest(self):
        # MEETONTRACK-296: the same voice occurs with a recorder name, an acoustic slot and a tile name.
        frames = [frame("Invite", "Mute All", prefix + " " + GUEST) for prefix in ("il", "ail", "al", "all")]
        frames += [{"speaker": name, "speaker_confidence": "zoom-floating-speaker"}
                   for name in (OWNER, GUEST + "(Guest)")]
        lines = [{"source": "microphone", "text": "Hi"},
                 {"source": "system", "speaker": "Лина", "speaker_confidence": "recorder-naming", "text": "Hello"},
                 {"source": "system", "speaker": "Лина", "speaker_confidence": "acoustic-diarization",
                  "voice_id": "remote-1", "text": "Here"},
                 {"source": "system", "speaker": GUEST + "(Guest)", "speaker_confidence": "zoom-floating-speaker",
                  "text": "Yes"}]
        people, main = MeetingArchive._front_participants({"frames": frames, "transcript": lines})
        self.assertEqual([p["name"] for p in people], [GUEST, OWNER])
        self.assertEqual(main, GUEST)
        self.assertEqual(people[0]["seen"], {"стенограмма", "кадр встречи", "аккаунт Zoom"})
        archive = MeetingArchive(*(self.root / name for name in ("recordings", "archive", "reports", "config")))
        result = archive.annotate_speakers({"meeting_id": "pilot", "frames": frames, "segments": lines})
        self.assertEqual([(p["name"], p["count"]) for p in result["speakers"]], [("Я", 1), (GUEST, 3)])
        self.assertEqual({s["speaker"] for s in result["segments"][1:]}, {GUEST})
        self.assertEqual(lines[1]["speaker"], "Лина")

    def test_two_remote_people_keep_their_own_names(self):
        frames = [frame(OWNER + " (Host)", "ail " + GUEST, OTHER + "(Guest)")] * 2
        lines = [{"source": "system", "speaker": GUEST + "(Guest)", "speaker_confidence": "zoom-floating-speaker"},
                 {"source": "system", "speaker": OTHER, "speaker_confidence": "recorder-naming"}]
        people, _ = MeetingArchive._front_participants({"frames": frames, "transcript": lines})
        self.assertEqual({p["name"] for p in people}, {OWNER, GUEST, OTHER})
        self.assertEqual([s["speaker"] for s in self.annotate(frames, *lines)], [GUEST, OTHER])

    def test_speaker_view_requires_meeting_evidence(self):
        main = [chip(GUEST), chip("Talking: " + OTHER, .5, .76)]
        self.assertEqual(zoom_tiles(main + TOOLBAR)[0], [GUEST])
        self.assertEqual(zoom_tiles(main + [chip("https://app.zoom.us/wc/123/join", .2, .94)])[0], [GUEST])
        self.assertEqual(zoom_tiles(main + [chip("app.zoom.us/wc/123", .2, .4)])[0], [])
        self.assertEqual(zoom_tiles(main + [chip("Mute", .2, .6), chip("Chat", .3, .7)])[0], [])

    def test_missing_coordinates_do_not_count_as_toolbar_or_chips(self):
        self.assertEqual(zoom_tiles([chip(GUEST), {"text": "Chat"}, {"text": "Mute"}])[0], [])
        self.assertEqual(zoom_tiles(TOOLBAR + [{"text": GUEST, "y": .1, "width": .1}])[0], [])

    def test_shared_slide_is_not_a_gallery(self):
        slide = [chip("Product Plan"), chip("Customer Goals", .5, .11)]
        self.assertEqual(zoom_tiles(TOOLBAR + [chip("View Options", .45, .91)] + slide)[0], [])

    def test_capture_preserves_platform_and_labels(self):
        helper = self.root / "helper"
        helper.touch()

        def run(command, **kwargs):
            if command[0] == "/usr/sbin/screencapture":
                Path(command[-1]).write_bytes(b"x" * 11000)
            output = {"id": 1, "title": "Pilot"} if len(command) == 1 else TOOLBAR + [chip(GUEST)]
            return subprocess.CompletedProcess(command, 0, json.dumps(output))

        with patch.object(self.frames, "_active_recording_dir", return_value=self.root), \
                patch.object(self.frames, "_speaker_from_frame", return_value=("", "")), \
                patch.object(server, "WINDOW_FINDER", helper), patch.object(server, "FRAME_INSPECTOR", helper), \
                patch.object(server.subprocess, "run", side_effect=run), patch.object(server.AI, "resolve") as resolve, \
                patch.object(server, "frame_relevance", return_value=("participants", "meeting")), patch.object(server, "MEETING_CHAT"):
            resolve.return_value.state = "ready"
            self.frames.capture({"meeting_id": "pilot"})
        saved = self.frames.snapshot("pilot")[0]
        self.assertEqual((saved["participant_platform"], saved["participant_labels"]), ("zoom", [GUEST]))

    def test_snap_across_frames_only_and_require_two_distinct_frames(self):
        short = "Lin Mossval"
        self.assertEqual(_single_account(zoom_label_counts([frame(short), frame(GUEST)], [])), GUEST)
        self.assertEqual(_single_account(zoom_label_counts([frame(short, GUEST), frame(GUEST)], [])), "")
        self.assertEqual(_single_account(zoom_label_counts([frame(GUEST, GUEST)], [])), "")
        self.assertEqual(_single_account(zoom_label_counts([frame(OWNER)] * 2, [OWNER])), "")

    def annotate(self, frames, *segments):
        self.frames.items = frames
        with patch.object(server.PLANS.calendar, "known_owner", return_value={"names": [OWNER]}):
            return self.frames.annotate({"meeting_id": "pilot", "segments": [
                {"timestamp": "2026-12-19T10:00:00Z", "source": "system", "voice_id": "remote-1",
                 "text": "Hi", **segment} for segment in segments]})["segments"]

    def test_one_remote_preserves_manual_and_microphone(self):
        manual, remote, mic = self.annotate([frame(OWNER, GUEST)] * 2,
            {"speaker_identity": "manual", "speaker": OTHER},
            {"speaker": "Remote", "speaker_confidence": "acoustic-diarization"},
            {"source": "microphone", "voice_id": "me"})
        self.assertEqual(manual["speaker"], OTHER)
        self.assertEqual((remote["speaker"], remote["speaker_confidence"]), (GUEST, "zoom-one-on-one"))
        self.assertNotIn("speaker", mic)

    def test_undiarized_guest_is_not_replaced_by_the_highlighted_owner(self):
        tile = dict(frame(OWNER, GUEST), speaker=OWNER, speaker_confidence="visual-active-speaker",
                    captured_at="2026-12-19T10:00:00Z")
        remote, = self.annotate([tile, frame(GUEST)], {"voice_id": ""})
        self.assertEqual((remote["speaker"], remote["speaker_confidence"]), (GUEST, "zoom-one-on-one"))

    def test_no_one_to_one_with_another_guest_or_voice(self):
        frames = [frame(GUEST)] * 2
        self.assertNotIn("speaker", self.annotate(frames + [frame(OTHER)], {})[0])
        self.assertFalse(any(s.get("speaker") for s in self.annotate(frames, {}, {"voice_id": "remote-2"})))

    def test_roster_and_twenty_use_repeated_chips_without_speech(self):
        detail = {"meeting_id": "pilot", "frames": [frame(OWNER, GUEST, OTHER), frame(OWNER, "Lin Mossval")]}
        people, _ = MeetingArchive._front_participants(detail)
        self.assertEqual({p["name"]: p["seen"] for p in people}, {OWNER: {"аккаунт Zoom"}, GUEST: {"аккаунт Zoom"}})
        archive = MeetingArchive(*(self.root / name for name in ("recordings", "archive", "reports", "config")))
        archive.owner_names = lambda: [OWNER]
        with patch.object(archive.delivery_settings, "twenty_client"), patch("twenty_crm.deliver") as deliver:
            archive._deliver_twenty(detail, {}, None, lambda: None)
        self.assertEqual(deliver.call_args.kwargs["attendees"], [GUEST])
