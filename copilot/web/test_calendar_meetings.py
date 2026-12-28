"""MEETONTRACK-183: the calendar is read through the app's own Google sign-in when it is connected."""
import json
import subprocess
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from calendar_meetings import CalendarMeetings, CalendarUnavailable

EVENT = {
    "id": "evt-1", "summary": "Пилот с Анной Петровой",
    "start": {"dateTime": "2026-11-26T10:00:00+01:00"}, "end": {"dateTime": "2026-11-26T10:30:00+01:00"},
    "hangoutLink": "https://meet.google.com/abc-defg-hij",
    "attendees": [{"email": "anna@example.com", "displayName": "Анна Петрова"}],
}


class FakeOAuth:
    def __init__(self, state="connected", answer=None, error=None, account="me@example.com"):
        self.state, self.answer, self.error, self.calls, self.account = state, answer, error, [], account

    def status(self):
        return {"state": self.state, "client_configured": True, "account": self.account,
                "permissions": ["context"], "login_pending": False}

    def request(self, permission, method, url, *, params=None, timeout=20, **_):
        self.calls.append((permission, method, url, params))
        if self.error:
            raise ValueError(self.error)
        return self.answer


class OAuthCalendarTests(unittest.TestCase):
    def test_cached_calls_never_refresh_or_cross_accounts(self):
        oauth = FakeOAuth(answer={"items": [EVENT]})
        calendar = CalendarMeetings(oauth=lambda: oauth)
        day = date(2026, 11, 26)
        self.assertEqual(calendar.cached_calls(day), [])
        self.assertFalse(oauth.calls)
        events = calendar.for_day(day)
        with mock.patch("calendar_meetings.time.monotonic", return_value=time.monotonic() + 3600):
            self.assertEqual(calendar.cached_calls(day), events)
            oauth.account = "other@example.com"
            self.assertEqual(calendar.cached_calls(day), [])
        self.assertEqual(len(oauth.calls), 1)

    def test_connected_sign_in_reads_events_without_gws(self):
        oauth = FakeOAuth(answer={"items": [EVENT]})
        with mock.patch("calendar_meetings.shutil.which", return_value=None), \
                mock.patch("calendar_meetings.run_gws") as run:
            calendar = CalendarMeetings(oauth=lambda: oauth)
            events = calendar.for_day(date(2026, 11, 26))
        run.assert_not_called()
        self.assertEqual([e["title"] for e in events], ["Пилот с Анной Петровой"])
        self.assertEqual(events[0]["link"], "https://meet.google.com/abc-defg-hij")
        self.assertEqual(events[0]["attendees"][0]["email"], "anna@example.com")
        permission, method, url, params = oauth.calls[0]
        self.assertEqual((permission, method), ("context", "GET"))
        self.assertTrue(url.endswith("/calendars/primary/events"))
        self.assertEqual(params["singleEvents"], "true")
        self.assertTrue(calendar.available())

    def test_sign_in_read_error_is_calendar_unavailable_not_an_empty_day(self):
        oauth = FakeOAuth(error="authorization_expired")
        calendar = CalendarMeetings(executable="", oauth=lambda: oauth)
        with self.assertRaises(CalendarUnavailable):
            calendar.for_day(date(2026, 11, 26))
        # The failure is remembered briefly: no second request during a poll.
        with self.assertRaises(CalendarUnavailable):
            calendar.for_day(date(2026, 11, 26))
        self.assertEqual(len(oauth.calls), 1)

    def test_slow_sign_in_read_is_bounded_like_gws(self):
        # A token refresh may take 20 s; the live-state poll gives up after 8 s (Codex review P1).
        release = threading.Event()
        self.addCleanup(release.set)
        oauth = FakeOAuth(answer={"items": [EVENT]})
        oauth.request = lambda *args, **kwargs: release.wait(10) and {"items": []}
        calendar = CalendarMeetings(executable="", oauth=lambda: oauth)
        started = time.monotonic()
        with mock.patch.object(CalendarMeetings, "READ_SECONDS", 0.2), self.assertRaises(CalendarUnavailable):
            calendar.for_day(date(2026, 11, 26))
        self.assertLess(time.monotonic() - started, 2)

    def test_refresh_holding_the_sign_in_does_not_stall_the_read(self):
        # Another request refreshing the token holds GoogleOAuth.lock; status() would wait for it (review P1).
        oauth = FakeOAuth(answer={"items": [EVENT]})
        oauth.lock = threading.RLock()
        held, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def refresh():
            with oauth.lock:
                held.set()
                release.wait(10)
        threading.Thread(target=refresh, daemon=True).start()
        held.wait(2)
        calendar = CalendarMeetings(executable="/bin/gws", oauth=lambda: oauth)
        started = time.monotonic()
        with mock.patch.object(CalendarMeetings, "READ_SECONDS", 0.2), \
                mock.patch("calendar_meetings.run_gws") as run:
            with self.assertRaises(CalendarUnavailable):
                calendar.for_day(date(2026, 11, 26))
            self.assertEqual(calendar.state(), "connected")
        self.assertLess(time.monotonic() - started, 2)
        run.assert_not_called()
        self.assertEqual(oauth.calls, [])

    def test_nonsense_answer_from_sign_in_is_calendar_unavailable(self):
        calendar = CalendarMeetings(executable="", oauth=lambda: FakeOAuth(answer=["not", "a", "dict"]))
        with self.assertRaises(CalendarUnavailable):
            calendar.for_day(date(2026, 11, 26))

    def test_without_sign_in_gws_still_reads(self):
        done = subprocess.CompletedProcess([], 0, stdout=json.dumps({"items": [EVENT]}), stderr="")
        with mock.patch("calendar_meetings.run_gws", return_value=done) as run:
            events = CalendarMeetings(executable="/bin/gws", oauth=lambda: None).for_day(date(2026, 11, 26))
        self.assertEqual(run.call_args[0][0][:4], ["/bin/gws", "calendar", "events", "list"])
        self.assertEqual(len(events), 1)

    def test_expired_sign_in_never_falls_back_to_another_account_in_gws(self):
        oauth = FakeOAuth(state="authorization_expired")
        with mock.patch("calendar_meetings.run_gws") as run:
            calendar = CalendarMeetings(executable="/bin/gws", oauth=lambda: oauth)
            self.assertEqual(calendar.for_day(date(2026, 11, 26)), [])
            self.assertEqual(calendar.state(), "not_connected")  # Home offers to reconnect
            self.assertFalse(calendar.available())
        run.assert_not_called()
        self.assertEqual(oauth.calls, [])

    def test_cached_day_belongs_to_the_account_that_read_it(self):
        first = FakeOAuth(answer={"items": [EVENT]})
        second = FakeOAuth(answer={"items": []}, account="other@example.com")
        current = [first]
        calendar = CalendarMeetings(executable="", oauth=lambda: current[0])
        self.assertEqual(len(calendar.for_day(date(2026, 11, 26))), 1)
        current[0] = second
        self.assertEqual(calendar.for_day(date(2026, 11, 26)), [])
        self.assertEqual(len(second.calls), 1)

    def test_state_values(self):
        connected, signed_out = FakeOAuth(), FakeOAuth(state="authorization_required")
        self.assertEqual(CalendarMeetings(executable="", oauth=lambda: connected).state(), "connected")
        self.assertEqual(CalendarMeetings(executable="", enabled=lambda: True, oauth=lambda: connected).state(), "connected")
        self.assertEqual(CalendarMeetings(executable="", enabled=lambda: False, oauth=lambda: connected).state(), "not_connected")
        self.assertEqual(CalendarMeetings(executable="", oauth=lambda: signed_out).state(), "not_connected")
        self.assertEqual(CalendarMeetings(executable="", oauth=lambda: None).state(), "tool_missing")
        self.assertEqual(CalendarMeetings(executable="/bin/gws", oauth=lambda: None).state(), "connected")
        self.assertFalse(CalendarMeetings(executable="", oauth=lambda: signed_out).available())
        mail_only = FakeOAuth()
        mail_only.status = lambda: {"state": "connected", "account": "me@example.com", "permissions": ["mail"]}
        self.assertEqual(CalendarMeetings(executable="/bin/gws", oauth=lambda: mail_only).state(), "not_connected")


class OwnerAndOrganizerTests(unittest.TestCase):
    """MEETONTRACK-262: a booked call's organizer is the guest; the owner's other address is not."""

    def test_organizer_is_a_guest_and_an_owner_alias_is_self(self):
        booked = {**EVENT, "organizer": {"email": "pavel@example.org"},
                  "attendees": [{"email": "me@alias.example"}, {"email": "me@example.com", "self": True}]}

        class Gmail(FakeOAuth):
            def request(self, permission, method, url, **kwargs):
                if url.endswith("/settings/sendAs"):
                    return {"sendAs": [{"sendAsEmail": "me@example.com"},
                                       {"sendAsEmail": "Me@Alias.example", "displayName": "Michael S"}]}
                return super().request(permission, method, url, **kwargs)

        oauth = Gmail(answer={"items": [booked]})
        calendar = CalendarMeetings(oauth=lambda: oauth)
        self.assertEqual(calendar.owner()["names"], ["Michael S"])
        self.assertEqual(calendar.attendees_at("2026-11-26T10:01:00+01:00"), ["pavel@example.org"])


class NotACallTests(unittest.TestCase):
    """MEETONTRACK-212: free events and non-default event types are not calls."""

    def titles(self, *items):
        oauth = FakeOAuth(answer={"items": list(items)})
        return [e["title"] for e in CalendarMeetings(oauth=lambda: oauth).for_day(date(2026, 11, 26))]

    def event(self, summary, **extra):
        return {"id": summary, "summary": summary, "start": EVENT["start"], "end": EVENT["end"],
                "attendees": [{"email": "visitor@example.com", "displayName": "Visitor"}], **extra}

    def test_free_event_without_link_is_dropped(self):
        # A recurring home visit booked by someone else: free, no call link. Recurrence alone is no reason.
        self.assertEqual(self.titles(self.event("Home visit", transparency="transparent",
                                                recurringEventId="series-1", location="Home")), [])

    def test_free_event_with_meet_link_stays(self):
        self.assertEqual(self.titles(self.event("Free call", transparency="transparent",
                                                hangoutLink="https://meet.google.com/abc-defg-hij")), ["Free call"])
        conference = {"entryPoints": [{"uri": "tel:+1-555-0100", "entryPointType": "phone"},
                                      {"uri": "https://zoom.us/j/123", "entryPointType": "video"}]}
        events = CalendarMeetings(oauth=lambda: FakeOAuth(answer={"items": [
            self.event("Zoom", transparency="transparent", conferenceData=conference)]})).for_day(date(2026, 11, 26))
        self.assertEqual(events[0]["link"], "https://zoom.us/j/123")

    def test_free_event_with_regional_zoom_link_stays(self):
        # The Mac recorder already treats us05web.zoom.com/j/... as a call link.
        self.assertEqual(self.titles(self.event("Regional", transparency="transparent",
                                                description="Join https://us05web.zoom.com/j/8812")), ["Regional"])
        self.assertEqual(self.titles(self.event("Pricing page", transparency="transparent",
                                                description="https://zoom.com/pricing")), [])

    def test_call_links_follow_journal_links(self):
        # call_link decides: a vendor's product page is no call, a regional join link is.
        self.assertEqual(self.titles(self.event("Pricing", transparency="transparent",
                                                description="https://www.webex.com/pricing/index.html")), [])
        self.assertEqual(self.titles(self.event("Telemost", transparency="transparent",
                                                location="https://telemost.360.yandex.ru/j/5512")), ["Telemost"])

    def test_provider_home_page_is_no_join_link_but_webinars_are(self):
        self.assertEqual(self.titles(self.event("Home page", transparency="transparent",
                                                description="Download the app at https://zoom.us/")), [])
        for url in ("https://zoom.us/w/9812", "https://us06web.zoom.us/w/9812", "https://us06web.zoom.com/w/9812",
                    "https://zoom.com/w/9812"):
            with self.subTest(url=url):
                self.assertEqual(self.titles(self.event("Webinar", transparency="transparent", location=url)),
                                 ["Webinar"])

    def test_video_entry_point_is_the_join_link(self):
        conference = {"entryPoints": [{"uri": "https://meet.google.com/abc-defg-hij", "entryPointType": "video"}]}
        oauth = FakeOAuth(answer={"items": [self.event("Sync", conferenceData=conference,
                                                       description="Notes: https://zoom.us/j/999")]})
        events = CalendarMeetings(oauth=lambda: oauth).for_day(date(2026, 11, 26))
        self.assertEqual(events[0]["link"], "https://meet.google.com/abc-defg-hij")

    def test_out_of_office_is_dropped(self):
        self.assertEqual(self.titles(self.event("Away", eventType="outOfOffice"),
                                     self.event("Focus", eventType="focusTime")), [])

    def test_all_day_cancelled_and_owner_declined_events_do_not_count(self):
        declined = {"email": "me@example.com", "self": True, "responseStatus": "declined"}
        self.assertEqual(self.titles(
            self.event("All day", start={"date": "2026-11-26"}, end={"date": "2026-11-27"}),
            self.event("Cancelled", status="cancelled"),
            self.event("Declined", attendees=[declined, *EVENT["attendees"]]),
            self.event("Still on", attendees=[{**declined, "self": False}, *EVENT["attendees"]]),
        ), ["Still on"])

    def test_normal_event_stays(self):
        self.assertEqual(self.titles(self.event("Review", eventType="default"), self.event("Sync")), ["Review", "Sync"])

    def test_fields_ask_for_what_the_rule_reads(self):
        oauth = FakeOAuth(answer={"items": []})
        CalendarMeetings(oauth=lambda: oauth).for_day(date(2026, 11, 26))
        fields = oauth.calls[0][3]["fields"]
        for name in ("status", "responseStatus", "transparency", "eventType", "conferenceData(entryPoints(uri,entryPointType))"):
            self.assertIn(name, fields)


class NamedProfileCalendarTests(unittest.TestCase):
    """MEETONTRACK-186: a chosen gws profile is read through its own wrapper, as Google context is."""

    def setUp(self):
        import os
        import tempfile
        from pathlib import Path
        from delivery_settings import DeliverySettings
        from google_context import GoogleContext
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = mock.patch.dict(os.environ, {"HOME": home.name, "USERPROFILE": home.name})
        env.start()
        self.addCleanup(env.stop)
        root = Path(home.name) / ".config/meeting-copilot"
        root.mkdir(parents=True)
        (root / "delivery.json").write_text(json.dumps({"google_profile": "personal"}))
        self.wrapper = Path(home.name) / ".local/bin/gws-personal"
        self.wrapper.parent.mkdir(parents=True)
        self.wrapper.write_text("#!/bin/sh\n")
        self.wrapper.chmod(0o700)
        self.context = GoogleContext(root / "google-context.json")
        self.context.delivery_settings = DeliverySettings(root)
        # Only the default gws is on PATH: it holds another account and must never be read.
        which = mock.patch("shutil.which", side_effect=lambda name: "/opt/default/gws" if name == "gws" else None)
        which.start()
        self.addCleanup(which.stop)

    def calendar(self):  # wired as server.py wires it
        return CalendarMeetings(executable=lambda: self.context.executable, oauth=lambda: self.context.native_oauth())

    def test_reads_through_the_chosen_profile_never_the_default_gws(self):
        answer = "Using keyring backend: keyring\n" + json.dumps({"items": [EVENT]})
        done = subprocess.CompletedProcess([], 0, stdout=answer, stderr="")
        with mock.patch("calendar_meetings.run_gws", return_value=done) as run:
            calendar = self.calendar()
            self.assertEqual(calendar.state(), "connected")
            self.assertEqual(len(calendar.for_day(date(2026, 11, 26))), 1)
        self.assertEqual(run.call_args[0][0][:4], [str(self.wrapper), "calendar", "events", "list"])
        self.assertNotIn("/opt/default/gws", [call[0][0][0] for call in run.call_args_list])

    def test_missing_profile_wrapper_is_not_replaced_by_the_default_gws(self):
        self.wrapper.unlink()
        with mock.patch("calendar_meetings.run_gws") as run:
            calendar = self.calendar()
            self.assertEqual(calendar.state(), "tool_missing")
            self.assertEqual(calendar.for_day(date(2026, 11, 26)), [])
        run.assert_not_called()

    def test_no_profile_chosen_offers_connect(self):
        (Path(self.wrapper.parents[2]) / ".config/meeting-copilot/delivery.json").write_text("{}")
        calendar = CalendarMeetings(executable=lambda: self.context.executable,
                                    enabled=lambda: "calendar" in self.context.enabled_sources())
        self.assertEqual(calendar.state(), "not_connected")


if __name__ == "__main__":
    unittest.main()


class AttendeesAtTests(unittest.TestCase):
    """The call a recording belongs to gives its other invitees (MEETONTRACK-197)."""

    def test_running_call_by_link_else_the_only_one(self):
        people = [{"name": "Owner", "email": "o@example.com", "self": True, "resource": False},
                  {"name": "", "email": "room@example.com", "self": False, "resource": True},
                  {"name": "Alice Example", "email": "a@example.com", "self": False, "resource": False},
                  {"name": "", "email": "bob@example.com", "self": False, "resource": False}]
        events = [{"start": "2026-10-16T09:00:00+00:00", "end": "2026-10-16T10:00:00+00:00",
                   "link": "https://meet.google.com/abc-defg-hij", "attendees": people},
                  {"start": "2026-10-16T09:30:00+00:00", "end": "2026-10-16T10:30:00+00:00",
                   "link": "https://zoom.us/j/1", "attendees": [people[3]]}]
        calendar = CalendarMeetings()
        with mock.patch.object(calendar, "for_day", return_value=events):
            self.assertEqual(calendar.attendees_at("2026-10-16T08:50:00Z"), ["Alice Example", "bob@example.com"])
            self.assertEqual(calendar.attendees_at("2026-10-16T09:40:00Z"), [])  # two calls, no link
            self.assertEqual(calendar.attendees_at("2026-10-16T09:40:00Z", "https://zoom.us/j/1/"), ["bob@example.com"])
            self.assertEqual(calendar.attendees_at("2026-10-16T11:00:00Z"), [])
            # Another call's link: the only call running is not this one.
            self.assertEqual(calendar.attendees_at("2026-10-16T08:50:00Z", "https://zoom.us/j/9"), [])
            self.assertEqual(calendar.attendees_at("2026-10-16T09:40:00Z", "https://us02web.zoom.us/j/1?pwd=x"),
                             ["bob@example.com"])
            self.assertEqual(calendar.attendees_at("not a time"), [])
