"""Read near-term Google Calendar events for cautious preparation matching."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
from concurrent.futures import Future
from datetime import date, datetime, time as clock_time, timedelta
from urllib.parse import urlsplit

from google_context import json_payload, run_gws
from journal_links import call_link


URL_IN_TEXT_RE = re.compile(r"https://[^\s<>\"']+", re.IGNORECASE)


def join_link(text: str) -> str:
    """The first call join URL in free text; call_link decides what is a call (journal_links, tested there)."""
    for raw in URL_IN_TEXT_RE.findall(text):
        url = raw.rstrip("/.,;:!?)]}>")
        try:
            parts = urlsplit(url)
        except ValueError:
            continue
        # A bare provider home page (https://zoom.us/) is not a join link: a call needs its own path.
        if parts.hostname and parts.path.strip("/") and call_link(parts.hostname, parts.path):
            return url
    return ""


def _call_key(url) -> str:
    """Host and path of a join link: ?pwd=, ?authuser= and a Zoom vanity subdomain do not make another call."""
    try:
        parts = urlsplit(str(url or "").strip())
    except ValueError:
        return ""
    host = (parts.hostname or "").removeprefix("www.")
    if host.endswith(".zoom.us"):
        host = "zoom.us"  # ponytail: other providers' regional subdomains still differ
    return f"{host}{parts.path.rstrip('/')}" if host and parts.path.strip("/") else ""


def _guests(event: dict) -> list[dict]:
    """The invitees other than you and rooms."""
    return [person for person in event.get("attendees") or [] if isinstance(person, dict)
            and not person.get("self") and not person.get("resource") and (person.get("name") or person.get("email"))]


def _with_organizer(attendees: list[dict], organizer: dict, mine: set) -> list[dict]:
    """Google leaves the organizer out of the attendee list when they only send the invite: someone who booked
    a call with you is still the person on it (MEETONTRACK-262)."""
    email = str(organizer.get("email") or "").strip().lower()
    if (not email or organizer.get("self") or email in mine or email.endswith(("calendar.google.com",))
            or any(str(person.get("email") or "").strip().lower() == email for person in attendees)):
        return attendees
    return attendees + [{"email": email[:200], "name": str(organizer.get("displayName") or "")[:200],
                         "self": False, "resource": False}]


def is_call(raw: dict, *, has_link: bool) -> bool:
    """Out-of-office, focus time and working-location blocks are never calls, and neither is an event marked
    "free" with no call link, such as a visit at home (MEETONTRACK-212). A free event with a call link stays a call;
    recurrence alone says nothing."""
    if (raw.get("eventType") or "default") != "default":
        return False
    return raw.get("transparency") != "transparent" or has_link


class CalendarUnavailable(Exception):
    """The calendar could not be read (sign-in or gws failed, timed out or answered nonsense): not an empty day."""


class CalendarPending(Exception):
    """Do not bind a tentative plan before the first calendar answer."""


class CalendarMeetings:
    """Cached, read-only calendar lookup; event descriptions stay in memory (an invite memo quotes one line)."""

    READ_SECONDS = 5

    def __init__(self, executable=None, enabled=None, oauth=None, read_owner=False, on_owner=None) -> None:
        self.read_owner = read_owner  # the app reads the owner's send-as addresses in the background
        self.on_owner = on_owner  # called with the names after a successful read
        # oauth: returns the app's own Google sign-in (GoogleOAuth) when it is the chosen Google profile, else None.
        # Then the calendar is read only through it, never through gws, which may hold another account (MEETONTRACK-183).
        # executable: a gws path, or a callable giving the chosen profile's gws wrapper (None when there is none);
        # the server passes Google context's own (MEETONTRACK-186), so the default gws is never read in its place.
        self.oauth = oauth
        self._reader = executable if callable(executable) else None
        self.executable = None if self._reader else executable if executable is not None else shutil.which("gws")
        self._look_up = executable is None  # found on PATH: looked up again until it is there
        self.enabled = enabled
        self._cache: dict[str, tuple[float, list[dict] | None]] = {}  # None: the read failed
        self._lock = threading.Lock()
        self._reading = {}

    def _native(self, deadline: float | None = None):
        """The chosen app sign-in and its status, or (None, {}) when gws is the reader. A token refresh holds the
        sign-in's lock for up to 20 s; status() waits on it only until the deadline, then reports "busy"."""
        oauth = self.oauth() if self.oauth else None
        if oauth is None:
            return None, {}
        lock = getattr(oauth, "lock", None)
        wait = self.READ_SECONDS if deadline is None else max(0.0, deadline - time.monotonic())
        if lock is not None and not lock.acquire(timeout=wait):
            return oauth, {"busy": True, "ready": True}  # signed in and refreshing: this read fails, not the sign-in
        try:
            status = oauth.status()
        except (OSError, ValueError):  # credential store unreadable: not connected
            return oauth, {}
        finally:
            if lock is not None:
                lock.release()
        # Connected for the calendar only with the read-only context grant (as GoogleContext.status checks).
        ready = status.get("state") == "connected" and "context" in (status.get("permissions") or [])
        return oauth, {**status, "ready": ready}

    def _gws(self) -> str | None:
        if self._reader is not None:
            return self._reader()
        if not self.executable and self._look_up:
            self.executable = shutil.which("gws")  # installed after start (Home's Check again)
        return self.executable

    def available(self) -> bool:
        oauth, status = self._native()
        reader = status.get("ready") is True if oauth is not None else bool(self._gws())
        return reader and (self.enabled is None or bool(self.enabled()))

    def state(self) -> str:
        oauth, status = self._native()
        if oauth is not None:  # expired or not finished: Home offers to (re)connect
            if not status.get("ready"):
                return "not_connected"
            return "not_connected" if self.enabled is not None and not self.enabled() else "connected"
        if self.enabled is not None and not self.enabled():
            return "not_connected"  # first: with no Google profile chosen, Home offers Connect, not installing gws
        return "connected" if self._gws() else "tool_missing"

    def _read_signed_in(self, oauth, params: dict, deadline: float):
        """google_api.read bounded by the deadline: a token refresh alone may take 20 s. A late answer is dropped
        (a refreshed token is still saved by the sign-in)."""
        from google_api import read
        answer: dict = {}

        def work() -> None:
            try:
                answer["payload"] = read(oauth, ("calendar", "events", "list"), params)
            except Exception as error:  # handed to the caller below
                answer["error"] = error

        worker = threading.Thread(target=work, name="calendar-read", daemon=True)
        worker.start()
        worker.join(max(0.0, deadline - time.monotonic()))
        if worker.is_alive():
            raise ValueError("calendar_read_timeout")
        if "error" in answer:
            raise answer["error"]
        return answer.get("payload")

    def events_at(self, started_at: str, link: str = "", event_id: str = "") -> list[dict]:
        """The calendar events this recording may belong to; one item means it is known (MEETONTRACK-197, 204).

        The event its memo is bound to; else the event with the same call link, else the calls running at the
        start (from 15 min before it). Of several, an event with no other guest is not a call with someone
        (a 15:00-19:00 block); two calls with guests stay two: never a guess.
        Raises CalendarUnavailable like for_day.
        """
        try:
            started = datetime.fromisoformat(str(started_at).replace("Z", "+00:00"))
        except ValueError:
            return []
        if started.tzinfo is None:
            return []
        events = self.for_day(started.astimezone().date())
        if event_id and (bound := [event for event in events if event.get("id") == event_id]):
            return bound[:1]
        running = []
        for event in events:
            try:
                if datetime.fromisoformat(event["start"]) - timedelta(minutes=15) <= started <= datetime.fromisoformat(event["end"]):
                    running.append(event)
            except (KeyError, TypeError, ValueError):
                continue
        link = _call_key(link)
        if link:  # a known call link picks its own event; a call under another link is not this one
            same = [event for event in running if _call_key(event.get("link")) == link]
            running = same or [event for event in running if not event.get("link")]
        if len(running) > 1:
            running = [event for event in running if _guests(event)] or running
        return running

    def attendees_at(self, started_at: str, link: str = "", event_id: str = "") -> list[str]:
        """The other invitees of the calendar call this recording belongs to: names, or the e-mail when the
        invite has no name; never you or a room. Nothing unless exactly one event is known."""
        running = self.events_at(started_at, link, event_id)
        if len(running) != 1:
            return []
        return [person.get("name") or person.get("email") for person in _guests(running[0])]

    def for_day(self, day: date) -> list[dict]:
        return [event for event in self._day(day) if not event.get("note")]

    def notes_at(self, started_at: str) -> list[dict]:
        """Non-call events (an internal "[внутр.]" note with CRM links, a memo) around the recording's start."""
        try:
            started = datetime.fromisoformat(str(started_at).replace("Z", "+00:00"))
        except ValueError:
            return []
        if started.tzinfo is None:
            return []
        return [event for event in self._day(started.astimezone().date()) if event.get("note")
                and datetime.fromisoformat(event["start"]) - timedelta(minutes=15) <= started
                <= datetime.fromisoformat(event["end"])]

    def owner(self, oauth=None, gws=None) -> dict:
        """The account owner's own addresses and names from Gmail send-as (MEETONTRACK-262): an invite to
        your other address is not a guest, and your Meet tile ("Michael S") is not the person you talk to.
        Read at most every 6 h; a failed read gives nothing for 10 minutes."""
        with self._lock:
            cached = self._cache.get("owner")
            if cached and time.monotonic() - cached[0] < (21600 if cached[1]["emails"] else 600):
                return cached[1]
        if oauth is None and gws is None:
            oauth, status = self._native()
            oauth = oauth if status.get("ready") else None
            gws = None if oauth is not None else self._gws()
        found = {"emails": set(), "names": []}
        params = {"userId": "me"}
        try:
            if oauth is not None:
                from google_api import read
                payload = read(oauth, ("gmail", "users", "settings", "sendAs", "list"), params)
            elif gws:
                result = run_gws([gws, "gmail", "users", "settings", "sendAs", "list", "--params", json.dumps(params)],
                                 timeout=self.READ_SECONDS)
                payload = json_payload(result.stdout) if result.returncode == 0 else None
            else:
                payload = None
            for alias in (payload or {}).get("sendAs") or []:
                if isinstance(alias, dict) and alias.get("sendAsEmail"):
                    found["emails"].add(str(alias["sendAsEmail"]).strip().lower())
                    name = str(alias.get("displayName") or "").strip()
                    if name:
                        found["names"].append(name)  # repeats kept: the name used most is the owner's
        except Exception:  # no Gmail grant or no answer: invites are read as before
            found = {"emails": set(), "names": []}
        with self._lock:
            self._cache["owner"] = (time.monotonic(), found)
        if found["names"] and self.on_owner:
            try:
                self.on_owner(found["names"])
            except (OSError, ValueError):
                pass  # Settings unreadable: the name is offered again on the next read
        return found

    def known_owner(self) -> dict:
        """The owner as last read, never waiting on Gmail: the live-state poll gives up after 8 s.
        Not read yet: read in the background for the next lookup."""
        with self._lock:
            cached = self._cache.get("owner")
            reading = self._cache.get("owner-reading")
            if self.read_owner and (not reading or time.monotonic() - reading[0] > 60):
                self._cache["owner-reading"] = (time.monotonic(), None)
                threading.Thread(target=self.owner, name="calendar-owner", daemon=True).start()
        return cached[1] if cached else {"emails": set(), "names": []}

    def known_day(self, day: date) -> list[dict]:
        """for_day for the live poll: never waits. CalendarPending while the first read runs, CalendarUnavailable
        once it failed (the caller then keeps its plan by other means, as for_day's callers do)."""
        return [event for event in self._day(day, background=True) if not event.get("note")]

    def cached_calls(self, day: date) -> list[dict]:
        """Last snapshot for the selected account, without scheduling a refresh."""
        try:
            return [event for event in self._day(day, background=True, cache_only=True) if not event.get("note")]
        except (CalendarPending, CalendarUnavailable):
            return []

    def _day(self, day: date, background=False, cache_only=False) -> list[dict]:
        if self.enabled is not None and not self.enabled():
            return []
        busy_key = "busy|" + day.isoformat()
        with self._lock:
            busy = self._cache.get(busy_key)
            # A refresh is still holding the sign-in: later checks (one per matching memo) fail at once.
            if busy and time.monotonic() - busy[0] < 15:
                raise CalendarUnavailable()
        deadline = time.monotonic() + self.READ_SECONDS  # the sign-in's lock and the read share one bound
        oauth, status = self._native(time.monotonic() if background else deadline)
        if status.get("busy"):
            if background:
                raise CalendarPending()
            with self._lock:
                self._cache[busy_key] = (time.monotonic(), None)
            raise CalendarUnavailable()
        if oauth is not None and not status.get("ready"):
            return []  # the chosen sign-in needs reconnecting (state() says so); never another account's gws
        gws = None if oauth is not None else self._gws()
        if oauth is None and not gws:
            return []
        # Scoped to the reading account: a switch never shows the previous account's events.
        key = ("google:" + str(status.get("account") or "") if oauth is not None else "gws:" + gws) + "|" + day.isoformat()
        with self._lock:
            cached = self._cache.get(key)
            if cache_only:
                return list(cached[1]) if cached and cached[1] else []
            # A failed read is kept briefly so a poll during a call does not start gws every few seconds.
            if cached and cached[1] is None and time.monotonic() - cached[0] < 15:
                raise CalendarUnavailable()
            if cached and cached[1] is not None and time.monotonic() - cached[0] < 120:
                return list(cached[1])
            reading = self._reading.get(key)
            leader = reading is None
            if leader:
                reading = self._reading[key] = Future()

        def refresh():
            events = failure = None
            try:
                events = self._read_day(day, oauth, gws, deadline)
            except Exception as error:
                failure = error
            with self._lock:
                self._cache[key] = (time.monotonic(), events)
                del self._reading[key]
            if failure is not None:
                reading.set_exception(failure)
            else:
                reading.set_result(events)

        if background:
            if leader:
                threading.Thread(target=refresh, daemon=True).start()
            raise CalendarPending()
        if leader:
            refresh()
        return list(reading.result())

    def _read_day(self, day, oauth, gws, deadline):
        start = datetime.combine(day, clock_time.min).astimezone()
        end = datetime.combine(day + timedelta(days=1), clock_time.min).astimezone()
        params = {
            "calendarId": "primary", "timeMin": start.isoformat(),
            "timeMax": end.isoformat(), "singleEvents": True,
            "maxResults": 100,
            "fields": "items(id,status,summary,start,end,location,description,hangoutLink,transparency,eventType,"
                      "conferenceData(entryPoints(uri,entryPointType)),organizer(email,displayName,self),"
                      "attendees(email,displayName,self,resource,responseStatus))",
        }
        events: list[dict] = []
        mine = self.known_owner()["emails"]

        def is_owner(person: dict) -> bool:
            return bool(person.get("self")) or str(person.get("email") or "").strip().lower() in mine

        try:
            if oauth is not None:
                payload = self._read_signed_in(oauth, params, deadline)
            else:
                result = run_gws(
                    [gws, "calendar", "events", "list", "--params", json.dumps(params)],
                    timeout=self.READ_SECONDS,
                )
                payload = json_payload(result.stdout) if result.returncode == 0 else None  # keyring line first
            if not isinstance(payload, dict):
                raise ValueError("no calendar answer")
            raw_items = payload.get("items", [])
            if not isinstance(raw_items, list):
                raw_items = []
            for raw in raw_items[:100]:
                if not isinstance(raw, dict) or raw.get("status") == "cancelled":
                    continue
                try:
                    event_start = datetime.fromisoformat(raw["start"]["dateTime"])
                    event_end = datetime.fromisoformat(raw["end"]["dateTime"])
                except (KeyError, TypeError, ValueError):
                    continue
                if event_start.tzinfo is None or event_end.tzinfo is None:
                    continue
                people = raw.get("attendees") if isinstance(raw.get("attendees"), list) else []
                if any(person.get("responseStatus") == "declined" and is_owner(person)
                       for person in people if isinstance(person, dict)):
                    continue
                conference = raw.get("conferenceData") if isinstance(raw.get("conferenceData"), dict) else {}
                points = conference.get("entryPoints") if isinstance(conference.get("entryPoints"), list) else []
                # The calendar's own video entry point is the join action Home offers; then any call link in the event.
                video = " ".join(str(point.get("uri") or "") for point in points
                                 if isinstance(point, dict) and point.get("entryPointType") == "video")
                link = join_link(video) or next((uri for uri in URL_IN_TEXT_RE.findall(video)), "") \
                    or join_link(" ".join(str(raw.get(k) or "") for k in ("hangoutLink", "location", "description")))
                if (raw.get("eventType") or "default") != "default":
                    continue  # out of office, focus time, working location: neither a call nor a note about one
                organizer = raw.get("organizer") if isinstance(raw.get("organizer"), dict) else {}
                events.append({
                    "id": str(raw.get("id") or "")[:1024],
                    "title": str(raw.get("summary") or "")[:250],
                    "start": event_start.isoformat(), "end": event_end.isoformat(),
                    "link": link,
                    # Not a call: a "free" event with no call link, such as an internal note next to a call
                    # (MEETONTRACK-204). Kept only for notes_at; for_day never returns it.
                    "note": not is_call(raw, has_link=bool(link)),
                    # In memory only: the memo of a call nobody's sources know is written from the invite (MEETONTRACK-213).
                    "description": str(raw.get("description") or "")[:2000],
                    "organizer": {"email": str(organizer.get("email") or "")[:200],
                                  "name": str(organizer.get("displayName") or "")[:200],
                                  "self": bool(organizer.get("self"))},
                    # Attendees as the calendar gives them (no response status or comments).
                    "attendees": _with_organizer([
                        {"email": str(person.get("email") or "")[:200],
                         "name": str(person.get("displayName") or "")[:200],
                         "self": is_owner(person),
                         "resource": bool(person.get("resource"))}
                        for person in people[:50] if isinstance(person, dict)
                    ], organizer, mine),
                })
        except (OSError, subprocess.TimeoutExpired, ValueError) as error:
            raise CalendarUnavailable() from error
        return events
