"""Executive report opening must be useful and source-grounded."""

import tempfile
from datetime import datetime
import unittest
from pathlib import Path

from archive import MeetingArchive


class ReportBriefTests(unittest.TestCase):
    def test_microphone_wins_by_speech_including_unlabelled_lines(self):
        detail = {"transcript": [{"source": "microphone", "text": "a" * 80},
                                 {"source": "system", "speaker": "Tavi Quill", "text": "b" * 20}]}
        self.assertEqual(MeetingArchive._front_participants(detail)[1], "Я")
        detail["speaker_names"] = {"self": "Lina Mossvale"}
        self.assertEqual(MeetingArchive._front_participants(detail)[1], "Lina Mossvale")
        detail["transcript"][0].update(speaker="Orin Ashbell", speaker_identity="manual")
        self.assertEqual(MeetingArchive._front_participants(detail)[1], "Orin Ashbell")

    def test_unnamed_shared_and_inferred_remote_speech_cannot_name_the_leader(self):
        voice = {"source": "system", "voice_id": "remote-1", "text": "a" * 80}
        guest = {"source": "system", "speaker": "Tavi Quill", "text": "b" * 20}
        for line in (voice, dict(voice, speaker="Собеседник 1"), dict(voice, speaker="Lina Mossvale / Orin Ashbell"),
                     dict(voice, speaker="Lina Mossvale", speaker_identity="unverified"),
                     dict(voice, speaker="Lina Mossvale", speaker_confidence="calendar-one-on-one"),
                     dict(voice, speaker="Lina Mossvale", speaker_confidence="zoom-room-host")):
            with self.subTest(line=line):
                detail = {"transcript": [line, guest], "frames": [{"participant_platform": "zoom",
                          "participant_labels": ["Lina Mossvale", "Orin Ashbell"]}] * 2}
                self.assertEqual(MeetingArchive._front_participants(detail)[1], "Не определен по записи")
        lines = [dict(voice, speaker="Lina Mossvale"), dict(guest, voice_id="remote-1")]
        self.assertEqual(MeetingArchive._front_participants({"transcript": lines})[1], "Не определен по записи")
        lines[1]["voice_id"] = "remote-2"
        self.assertEqual(MeetingArchive._front_participants({"transcript": lines})[1], "Lina Mossvale")
        lines[1]["text"] = "b" * 80
        self.assertEqual(MeetingArchive._front_participants({"transcript": lines})[1], "Не определен по записи")

    def test_report_discloses_crossing_and_unassigned_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", root / "config")
            page = archive._report_html({"meeting_id": "sample", "title": "Example", "started_at": "2026-01-01T10:00:00Z", "duration_seconds": 300, "transcript": [
                {"timestamp": "2026-01-01T10:02:00Z", "text": "crossing", "spans_boundary": True},
                {"text": "unknown", "boundary_unassigned": True}], "journal": [], "meeting_chat": []}, [])
        self.assertIn("Реплика пересекает границу встреч", page)
        self.assertIn("Время неизвестно", page)
    def test_transcript_times_match_the_local_header(self):
        # MEETONTRACK-102: header said 12:59 (local), utterances 11:59 (UTC).
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", root / "config")
            page = archive._report_html({"meeting_id": "sample", "title": "Example", "started_at": "2026-01-01T10:00:00Z", "duration_seconds": 300, "transcript": [
                {"timestamp": "2026-01-01T10:02:00Z", "text": "hello"}], "journal": [], "meeting_chat": []}, [])
        local = datetime.fromisoformat("2026-01-01T10:02:00+00:00").astimezone().strftime("%H:%M:%S")
        self.assertIn(f"<time>{local}</time>", page)

    def test_people_summary_topics_and_actions_precede_toc(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", root / "config")
            detail = {
                "meeting_id": "sample", "title": "Prima product review",
                "started_at": "2026-09-25T10:00:00+02:00", "duration_seconds": 1800,
                "participants": [{"name": "Ana Silva", "identities": [
                    {"kind": "email", "value": "ana@example.com"}
                ], "public_facts": [{"text": "Founder of Prima", "url": "https://example.com/ana"}]}],
                "transcript": [
                    {"speaker": "Ana Silva", "text": "We should ship the pilot next week.",
                     "timestamp": "2026-09-25T10:01:00+02:00"},
                    {"speaker": "Спикер 1", "text": "Okay", "timestamp": "2026-09-25T10:02:00+02:00"},
                ],
                "meeting_chat": [{"sender": "Ana Silva", "text": "Telegram: @ana_silva",
                                  "displayed_at": "10:03"}],
                "journal": [
                    {"category": "DECISION", "text": "Запустить пилот.", "created_at": "2026-09-25T10:04:00+02:00"},
                    {"category": "COMMITMENT", "text": "Анна пришлёт план до 30.09.",
                     "created_at": "2026-09-25T10:05:00+02:00"},
                ],
            }
            page = archive._report_html(detail, [])
        self.assertLess(page.index('id="overview"'), page.index('class="toc"'))
        self.assertLess(page.index('id="followups"'), page.index('class="toc"'))
        self.assertIn("Основной спикер по объему распознанной речи: <strong>Ana Silva</strong>", page)
        self.assertIn("ana@example.com", page)
        self.assertIn("@ana_silva", page)
        self.assertIn("Публично: Founder of Prima", page)
        self.assertIn("https://example.com/ana", page)
        self.assertIn("Анна пришлёт план до 30.09.", page)
        self.assertIn("Запустить пилот.", page)

    def test_unknown_names_are_not_invented(self):
        people, main = MeetingArchive._front_participants({
            "participants": [], "meeting_chat": [],
            "transcript": [{"speaker": "Спикер 1", "text": "Привет"}],
        })
        self.assertEqual(people, [])
        self.assertEqual(main, "Не определен по записи")

    def test_calendar_invitees_are_listed_as_invited(self):
        people, main = MeetingArchive._front_participants({
            "remote_attendees": ["Ana Silva", "ana@example.com"], "transcript": [],
        })
        self.assertEqual([(p["name"], p["seen"]) for p in people], [("Ana Silva", {"приглашение в календаре"})])
        self.assertEqual(main, "Не определен по записи")

    def test_audio_loss_preserves_roster_but_does_not_claim_main_speaker(self):
        people, main = MeetingArchive._front_participants({
            "capture_warnings": [{"reason": "system-audio-lost"}],
            "transcript": [{"speaker": "Ana Silva", "text": "A long recognised introduction."}],
        })
        self.assertEqual(people[0]["name"], "Ana Silva")
        self.assertEqual(main, "Не определен по записи")

    def test_named_speaker_is_not_declared_main_when_unknown_voice_dominates(self):
        people, main = MeetingArchive._front_participants({
            "participants": [], "meeting_chat": [],
            "transcript": [
                {"speaker": "Ana Silva", "text": "Hello"},
                {"speaker": "Спикер 1", "text": "This is a much longer speech from another voice."},
            ],
        })
        self.assertEqual(people[0]["name"], "Ana Silva")
        self.assertEqual(main, "Не определен по записи")

    def test_meet_account_labels_are_listed_without_claiming_voice_identity(self):
        people, main = MeetingArchive._front_participants({
            "participants": [], "meeting_chat": [], "transcript": [],
            "frames": [
                {"participant_labels": ["Dmitry Brich", "performance sports", "mf"],
                 "speaker": "mf", "speaker_confidence": "meet-active-tile"},
                {"participant_labels": ["Dmitry Brich", "performance sports", "mf"],
                 "speaker": "", "speaker_confidence": ""},
            ],
        })
        self.assertEqual({item["name"] for item in people}, {"Dmitry Brich", "performance sports", "mf"})
        self.assertEqual(main, "Не определен по записи")

    def test_spoken_address_corroborates_account_but_not_speaker(self):
        people, main = MeetingArchive._front_participants({
            "participants": [], "meeting_chat": [],
            "frames": [{"participant_labels": ["Emerson Moraes", "Michael S"]}] * 2,
            "transcript": [{"speaker": "Спикер 1", "text": "Emerson, давай обсудим."}],
        })
        emerson = next(item for item in people if item["name"] == "Emerson Moraes")
        self.assertIn("имя звучит в разговоре", emerson["seen"])
        self.assertEqual(main, "Не определен по записи")

    def test_ordinary_word_does_not_attest_a_name(self):
        people, _main = MeetingArchive._front_participants({
            "participants": [], "meeting_chat": [],
            "frames": [{"participant_labels": ["Mark Stone"]}] * 2,
            "transcript": [{"speaker": "Спикер 1", "text": "I'm sure the market is fine."}],
        })
        self.assertNotIn("имя звучит в разговоре", people[0]["seen"])

    def test_followup_requires_actual_action(self):
        self.assertEqual(
            MeetingArchive._followup_sentence("Майк уточнил: аутрич по Бразилии будет на португальском."),
            "",
        )
        self.assertEqual(
            MeetingArchive._followup_sentence("Участник ещё не договорился с Sobral по трансляции."),
            "",
        )
        self.assertEqual(
            MeetingArchive._followup_sentence(
                "Статус неясен. Запрошен отдельный звонок с Дмитрием, дата не названа.\\nИсточник: встреча"
            ),
            "Запрошен отдельный звонок с Дмитрием, дата не названа.",
        )


if __name__ == "__main__":
    unittest.main()
