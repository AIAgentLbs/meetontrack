"""MEETONTRACK-204: a call with no link in the window still finds its event, its guest and the CRM record."""
import unittest
from unittest.mock import patch

import twenty_crm
from calendar_meetings import CalendarMeetings

CRM = "https://crm.example.com"
DEAL = "aea934c3-9c4f-4918-b99b-ad21e6ebf142"
PERSON = "96be9e1b-d130-4984-8578-cfb3e3609627"
DAY = [
    {"id": "block", "title": "Работа", "start": "2026-12-08T15:00:00+01:00", "end": "2026-12-08T19:00:00+01:00",
     "link": "", "note": False, "attendees": [{"email": "me@example.com", "self": True}]},
    {"id": "call", "title": "Олег / Михаил: SaaS", "start": "2026-12-08T15:00:00+01:00",
     "end": "2026-12-08T16:00:00+01:00", "link": "https://us06web.zoom.us/j/1", "note": False,
     "attendees": [{"email": "oleg@example.com", "name": "", "self": False}, {"email": "me@example.com", "self": True}]},
    {"id": "internal", "title": "[внутр.] Олег", "start": "2026-12-08T15:00:00+01:00",
     "end": "2026-12-08T16:00:00+01:00", "link": "", "note": True, "attendees": [],
     "description": f"CRM человек: {CRM}/object/person/{PERSON}\nCRM сделка: {CRM}/object/opportunity/{DEAL}"},
]


class CrmFromCalendarTests(unittest.TestCase):
    def setUp(self):
        self.calendar = CalendarMeetings(executable="gws")
        patcher = patch.object(CalendarMeetings, "_day", return_value=DAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_call_with_a_guest_wins_over_a_block_and_a_note(self):
        started = "2026-12-08T14:03:42Z"
        self.assertEqual(self.calendar.attendees_at(started), ["oleg@example.com"])
        self.assertEqual([e["id"] for e in self.calendar.events_at(started, event_id="internal")], ["call"])
        self.assertEqual([e["id"] for e in self.calendar.events_at(started, event_id="block")], ["block"])
        self.assertEqual([e["id"] for e in self.calendar.notes_at(started)], ["internal"])

    def test_a_link_in_the_note_chooses_the_deal(self):
        text = DAY[2]["description"]
        self.assertEqual(twenty_crm.linked_record(text, CRM), {"object": "opportunity", "id": DEAL, "name": ""})
        self.assertEqual(twenty_crm.linked_record(text.replace(f"{CRM}/object/opportunity/{DEAL}", ""), CRM)["object"],
                         "person")
        self.assertIsNone(twenty_crm.linked_record(text, "https://other.example.com"), "another workspace's links")
        two = f"{CRM}/object/opportunity/{DEAL} {CRM}/object/opportunity/{PERSON}"
        self.assertIsNone(twenty_crm.linked_record(two, CRM), "two deals: ask")


    def test_delivery_uses_the_guest_email_and_the_note_link(self):
        import tempfile
        from pathlib import Path
        from archive import MeetingArchive
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", root / "config")
            calls = [e for e in DAY if e["id"] == "call"] + [e for e in DAY if e["note"]]
            archive.call_events = lambda detail: calls
            archive.memo_plan = lambda detail: {"title": "Олег / Михаил: SaaS"}
            seen = {}
            with patch.object(archive.delivery_settings, "twenty_client", return_value=object()), \
                    patch.object(twenty_crm, "deliver", side_effect=lambda client, **kw: seen.update(kw) or {}):
                archive._deliver_twenty({"meeting_id": "m", "title": "Google Chrome", "journal": [], "transcript": [],
                                         "started_at": "2026-12-08T14:03:42Z"}, {"twenty_url": CRM}, None, lambda: None)
            self.assertIn("oleg@example.com", seen["attendees"])
            self.assertEqual(seen["choice"], {"object": "opportunity", "id": DEAL, "name": ""})
            archive.call_events = lambda detail: 1 / 0  # an unreadable calendar never blocks the note
            with patch.object(archive.delivery_settings, "twenty_client", return_value=object()), \
                    patch.object(twenty_crm, "deliver", side_effect=lambda client, **kw: seen.update(kw) or {}):
                archive._deliver_twenty({"meeting_id": "m", "title": "t", "journal": [], "transcript": []},
                                        {"twenty_url": CRM}, None, lambda: None)
            self.assertIsNone(seen["choice"])


if __name__ == "__main__":
    unittest.main()
