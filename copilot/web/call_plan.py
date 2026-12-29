"""Private, meeting-scoped preparation and live checklist state."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from calendar_meetings import CalendarMeetings, CalendarPending, CalendarUnavailable, _call_key, join_link
from archive import _atomic_json, _json
from memo_writer import is_external
from repo_preparations import RepositoryPreparations
from private_dirs import private_dir


KINDS = {"question", "risk", "objection"}
STATUSES = {"open", "resolved", "clarify"}
MEMO_LIMIT = 60_000
PROTOCOL_LINE = re.compile(
    r"(?im)^[ \t>*#•`_+-]*(?:\d+[.)][ \t]*)?[*_`]*(PLAN_UPDATE|SIGNAL_UPDATE|QUESTION_CAPTURE|SITE_CAPTURE)\b(.*)$"
)


def updates(answer: str, kind: str):
    """Allow Markdown wrappers and alternate separators. Never log meeting text."""
    for match in PROTOCOL_LINE.finditer(answer):
        if match[1].upper() != kind:
            continue
        raw = match[2]
        try:
            data = json.loads(re.sub(r",\s*}$", "}", raw[raw.index("{"):raw.rindex("}") + 1]))
            yield {k.strip().lower(): v.strip() for k, v in data.items() if isinstance(v, str)}
        except ValueError:
            logging.warning("Dropped %s: invalid JSON", kind)


def _normal(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold()))


def _safe_link(value: str) -> bool:
    parsed = urlsplit(value)
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username


def _links(plan: dict) -> list[dict]:
    return [
        {"label": str(link.get("label") or "Материал")[:100], "url": link["url"]}
        for link in plan.get("links", []) if isinstance(link, dict)
        and isinstance(link.get("url"), str) and _safe_link(link["url"])
    ][:30]


def _memo(plan: dict) -> dict:
    """The memo the person reads: full Markdown text and the memo document link."""
    memo_url = str(plan.get("memo_url") or "")
    memo_url = memo_url if _safe_link(memo_url) else ""
    memo_markdown = str(plan.get("memo_markdown") or "")[:MEMO_LIMIT]
    return {
        "memo_markdown": memo_markdown, "memo_url": memo_url,
        "talk_track_markdown": str(plan.get("talk_track_markdown") or "")[:MEMO_LIMIT],
        "has_memo": bool(memo_markdown or memo_url),
        "script": _script(plan),
    }


# MEETONTRACK-265: the call script and its live check against the owner's own microphone lines, without AI.
LABEL_RE = re.compile(r"^([^:«»\"]{2,40}):\s+(.+)$")
QUOTE_RE = re.compile(r"«([^»]{12,})»|\"([^\"]{12,})\"")
STOP = set("""этот этого этой этом чтобы когда тоже только если потом сейчас очень может можно будет было были есть
также здесь которые который которая просто нужно хотим хочу давайте спасибо about that this with your have from what
will would could there their they them just like into than then when where which also really""".split())


def _script_from_markdown(markdown: str) -> list[dict]:
    """The owner's own script from a preparation file: one step per list line or paragraph, 'Label: text'."""
    steps = []
    for raw in markdown.splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", raw).replace("**", "").strip()
        if not line or line.startswith("#") or line == "---":
            continue
        label = LABEL_RE.match(line)
        title, say = (label[1].strip(), label[2].strip()) if label else ("", line)
        steps.append({"id": f"s{len(steps) + 1}", "title": title[:60], "say": say[:600]})
    return steps[:20]


def _script(plan: dict) -> dict:
    """The meeting's script: the memo writer's spoken steps, else the owner's talk track from the file."""
    written = plan.get("script") if isinstance(plan.get("script"), dict) else {}
    steps = [{"id": str(step.get("id") or f"s{n}"), "title": str(step.get("title") or "")[:60],
              "say": str(step.get("say") or "")[:600]}
             for n, step in enumerate(written.get("steps") or [], 1) if isinstance(step, dict) and step.get("say")]
    if steps:
        return {"kind": str(written.get("kind") or "other"), "from": "memo", "steps": steps}
    steps = _script_from_markdown(str(plan.get("talk_track_markdown") or ""))
    return {"kind": "", "from": "file", "steps": steps} if steps else {}


def _stems(text: str) -> set[str]:
    # ponytail: a crude suffix cut instead of a stemmer; enough to tell a said line from an unsaid one
    return {word[:min(6, max(4, len(word) - 2))] for word in re.findall(r"\w+", text.casefold())
            if len(word) >= 4 and word not in STOP}


def script_progress(steps: list[dict], segments: list[dict]) -> tuple[list[dict], str]:
    """Each step said / partly / skipped / open against the owner's microphone lines, and the next step's id."""
    lines = [_stems(str(s.get("text") or "")) for s in segments
             if s.get("source") == "microphone" and not s.get("provisional")]
    statuses = []
    for step in steps:
        quoted = QUOTE_RE.search(step["say"])  # a file step quotes the exact words inside its instruction
        want = _stems(quoted[1] or quoted[2] if quoted else step["say"])
        size = max(3, len(want) // 4)  # a long pitch step spans several recognised lines
        best = max((len(want & set().union(*lines[i:i + size])) for i in range(len(lines))), default=0)
        share = best / len(want) if want else 0
        statuses.append("said" if best >= 2 and share >= 0.5 else "partly" if best >= 2 and share >= 0.25 else "open")
    last = max((n for n, status in enumerate(statuses) if status == "said"), default=-1)
    statuses = ["skipped" if status == "open" and n < last else status for n, status in enumerate(statuses)]
    following = next((steps[n]["id"] for n in range(last + 1, len(steps)) if statuses[n] != "said"), "")
    return [{**step, "status": status} for step, status in zip(steps, statuses)], following


class CallPlans:
    def __init__(
        self, config_path: Path, state_path: Path,
        repositories_path: Path | None = None,
        calendar: CalendarMeetings | None = None,
        app_plans: Callable[[], list[dict]] | None = None,
        bound_dir: Path | None = None,
        labels_path: Path | None = None,
    ) -> None:
        self.config_path = config_path
        self.state_path = state_path
        self.lock = threading.RLock()
        self.repositories = RepositoryPreparations(repositories_path, labels_path) if repositories_path else None
        self.calendar = calendar
        self.app_plans = app_plans  # plans the memo writer wrote, matched to their calendar event by id
        # ponytail: one copy per bound recording, never pruned (the archive neither deletes nor expires a meeting)
        self.bound_dir = bound_dir  # app data directory: the app memo revision each recording was bound to

    def _plans(self, transcript: dict) -> list[dict]:
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        configured = raw.get("plans", []) if isinstance(raw, dict) and raw.get("version") == 1 else []
        if not isinstance(configured, list):
            configured = []
        plans = []
        used_sources = set()
        for original in configured:
            if not isinstance(original, dict):
                continue
            plan = dict(original)
            source = plan.get("source_file")
            if isinstance(source, str) and self.repositories:
                prepared = self.repositories.from_active_file(source)
                if prepared:
                    used_sources.add(prepared["source_path"])
                    plan["title"] = prepared["title"]
                    plan["intro"] = " ".join(part for part in (
                        str(plan.get("intro") or ""), prepared["intro"]
                    ) if part)
                    plan["source_label"] = prepared["source_label"]
                    plan["meeting_link"] = prepared.get("meeting_link", "")
                    for field in ("memo_markdown", "talk_track_markdown", "memo_url"):
                        plan[field] = plan.get(field) or prepared.get(field, "")
                    explicit_items = plan.get("items", [])
                    plan["items"] = prepared["items"] + (
                        [item for item in explicit_items if isinstance(item, dict)]
                        if isinstance(explicit_items, list) else []
                    )
                    links = plan.get("links", [])
                    merged = (links if isinstance(links, list) else []) + prepared["links"]
                    plan["links"] = list({link.get("url"): link for link in merged if isinstance(link, dict) and isinstance(link.get("url"), str)}.values())
            plans.append(plan)
        if self.repositories and transcript.get("started_at"):
            try:
                local_date = datetime.fromisoformat(
                    str(transcript["started_at"]).replace("Z", "+00:00")
                ).astimezone().date().isoformat()
            except ValueError:
                local_date = ""
            if local_date:
                plans.extend(
                    found for found in self.repositories.for_date(local_date)
                    if found["source_path"] not in used_sources
                )
        if self.app_plans:
            plans.extend(self.app_plans())  # last: a confirmed match picks a file plan first
        return plans

    def _state(self) -> dict:
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"version": 1, "meetings": {}}
        meetings = raw.get("meetings") if isinstance(raw, dict) else None
        return {"version": 1, "meetings": meetings if isinstance(meetings, dict) else {}}

    def _save(self, state: dict) -> None:
        private_dir(self.state_path.parent)
        temporary = self.state_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.chmod(0o600)
        temporary.replace(self.state_path)

    @staticmethod
    def _valid(plan: dict) -> bool:
        if not isinstance(plan.get("id"), str) or not plan["id"]:
            return False
        if plan.get("starts_at"):
            try:
                datetime.fromisoformat(str(plan["starts_at"]))
            except ValueError:
                return False
        else:
            try:
                datetime.fromisoformat(str(plan["call_date"]))
            except (KeyError, ValueError):
                return False
        items = plan.get("items")
        if not isinstance(items, list) or len(items) > 60:
            return False
        ids = [item.get("id") for item in items if isinstance(item, dict)]
        if len(ids) != len(items) or not all(isinstance(item_id, str) for item_id in ids):
            return False
        return len(set(ids)) == len(ids) and all(
            isinstance(item.get("id"), str)
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", item["id"])
            and item.get("kind") in KINDS
            and isinstance(item.get("text"), str)
            and 0 < len(item["text"]) <= 500
            for item in items
        )

    @staticmethod
    def _matches(plan: dict, transcript: dict) -> bool:
        try:
            started = datetime.fromisoformat(str(transcript.get("started_at") or "").replace("Z", "+00:00"))
            if started.tzinfo is None:
                return False
            if plan.get("starts_at"):
                expected = datetime.fromisoformat(str(plan["starts_at"]))
                if expected.tzinfo is None or abs((started - expected).total_seconds()) > 2 * 3600:
                    return False
            elif started.astimezone().date().isoformat() != plan.get("call_date"):
                return False
        except (ValueError, TypeError, KeyError):
            return False
        return any(CallPlans._hits(plan, transcript))

    @staticmethod
    def _hits(plan: dict, transcript: dict) -> tuple[bool, bool, bool]:
        """How a plan matches the call, strongest first: exact meeting link, title alias, attendee alias."""
        def hit(field: str, text: str) -> bool:
            aliases = plan.get(field) if isinstance(plan.get(field), list) else []
            return any((alias := _normal(str(value))) and alias in text for value in aliases)

        names = _normal(" ".join(str(name) for name in transcript.get("remote_attendees", [])))
        return (CallPlans._same_link(plan, transcript), hit("title_aliases", _normal(str(transcript.get("meeting") or ""))),
                hit("attendee_aliases", names))

    @staticmethod
    def _distance(plan: dict, transcript: dict) -> float:
        """Seconds between the plan's start and the call's; a plan with only a date counts as 12 h away."""
        try:
            started = datetime.fromisoformat(str(transcript["started_at"]).replace("Z", "+00:00"))
            return abs((started - datetime.fromisoformat(str(plan["starts_at"]))).total_seconds())
        except (KeyError, TypeError, ValueError):
            return 12 * 3600

    @staticmethod
    def _same_link(plan: dict, transcript: dict) -> bool:
        meeting_link = str(transcript.get("meeting_link") or "").rstrip("/")
        return bool(meeting_link) and meeting_link == str(plan.get("meeting_link") or "").rstrip("/")

    @staticmethod
    def _generic_capture(transcript: dict) -> bool:
        if transcript.get("meeting_link"):  # invitees may come from the calendar itself (MEETONTRACK-197)
            return False
        title = _normal(str(transcript.get("meeting") or ""))
        return not title or any(generic in title for generic in ("chrome helper", "meeting", "telemost", "zoom"))

    def _known_day(self, day):
        return getattr(self.calendar, "known_day", self.calendar.for_day)(day)

    def _fallback_plan(self, plans: list[dict], transcript: dict) -> dict | None:
        """MEETONTRACK-195: count overlapping external events before looking for their memos."""
        generic = self._generic_capture(transcript)
        if not plans or (not generic and transcript.get("status") == "finished"):
            return None
        try:
            started = datetime.fromisoformat(str(transcript["started_at"]).replace("Z", "+00:00"))
            if started.tzinfo is None:
                return None
        except (KeyError, TypeError, ValueError):
            return None
        day = started.astimezone().date()
        try:
            events = self._known_day(day) if self.calendar else []
        except CalendarUnavailable:
            events = []  # a generic capture can still use a scheduled file
        nearby = []
        for event in events:
            try:
                event_start = datetime.fromisoformat(event["start"])
                event_end = datetime.fromisoformat(event["end"])
                if event_start - timedelta(minutes=15) <= started <= event_end + timedelta(minutes=20):
                    nearby.append((event, event_start, event_end))
            except (KeyError, TypeError, ValueError):
                continue
        external = [row for row in nearby if is_external(row[0].get("attendees") or [])]
        # A previous call's grace period must not hide the next call.
        external = [row for row in external if row[2] >= started] or external
        # Joining the 10:00 call at 9:58 while the 9:30 one is still in the calendar is not ambiguous.
        starting = [row for row in external if abs(row[1] - started) <= timedelta(minutes=10)]
        if len(starting) == 1:
            external = starting
        if len(external) > 1:
            return None
        if external:
            link = join_link(transcript.get("meeting_link") or "")
            event, _, _ = external[0]
            scheduled = event.get("link")
            if link and scheduled and _call_key(link) != _call_key(scheduled):
                return None
        elif not generic:
            return None
        matches = []
        for event, event_start, _ in external or nearby:
            event_plans = [plan for plan in plans if self._event_matches(plan, event, day)
                           and (plan.get("event_id") or self._near_scheduled_time(plan, event_start))]
            matches += [plan for plan in self._files_first(event_plans) if plan not in matches]
        if len(matches) > 1:
            return None
        if matches:
            return self._file_over_app({**matches[0], "_match": "calendar"}, plans, transcript)
        # A file with just a scheduled time has no event id. Never borrow another event's app memo.
        tentative = self._files_first([plan for plan in plans if self._distance(plan, transcript) <= 10 * 60
                                       and (not external or not plan.get("event_id"))])
        if len(tentative) == 1:
            return self._file_over_app({**tentative[0], "_match": "time-only"}, plans, transcript)
        return None

    def _file_over_app(self, plan: dict | None, plans: list[dict], transcript: dict) -> dict | None:
        """What a new recording may bind for a candidate plan. A file plan that the agenda shows for an app
        plan's event replaces the app plan (found through the event, so its match is "calendar"). An app plan
        is offered only while its event is in the calendar and external: not when it was cancelled, became
        internal, or the calendar is off or failing."""
        if not plan or plan.get("written_by") != "app" or not plan.get("event_id"):
            return plan
        if not self.calendar:
            return None
        try:
            day = datetime.fromisoformat(str(transcript["started_at"]).replace("Z", "+00:00")).astimezone().date()
        except (KeyError, TypeError, ValueError):
            return plan
        try:
            events = self._known_day(day)
        except CalendarUnavailable:
            return None  # failing calendar: the event cannot be confirmed
        for event in events:
            if event.get("id") != plan["event_id"]:
                continue
            try:
                event_start = datetime.fromisoformat(event["start"])
            except (KeyError, TypeError, ValueError):
                return None
            file_plan = next((other for other in plans if other.get("written_by") != "app"
                              and self._event_matches(other, event, day)
                              and self._near_scheduled_time(other, event_start)), None)
            if file_plan:
                return {**file_plan, "_match": "calendar"}
            return plan if is_external(list(event.get("attendees") or [])) else None  # internal or solo now
        return None

    @staticmethod
    def _files_first(plans: list[dict]) -> list[dict]:
        """A plan the person wrote (a file) hides the one the app wrote for the same meeting."""
        files = [plan for plan in plans if plan.get("written_by") != "app"]
        return files or plans

    @staticmethod
    def _event_matches(plan: dict, event: dict, day: date) -> bool:
        """A plan for this day whose alias is in the event title or attendee names, or whose link is the event's.
        An app-written plan belongs to its own event only, whatever day the event moved to."""
        if plan.get("event_id"):
            return plan["event_id"] == event.get("id")
        if CallPlans._scheduled_day(plan) != day:
            return False
        event_title = _normal(" ".join([str(event.get("title") or ""), *(
            str(person.get("name") or "") for person in event.get("attendees") or [] if isinstance(person, dict)
        )]))
        event_link = str(event.get("link") or "").rstrip("/")
        aliases = [
            alias for field in ("title_aliases", "attendee_aliases")
            for alias in (plan.get(field) if isinstance(plan.get(field), list) else [])
        ]
        name_hit = any(
            len(alias_normal := _normal(str(alias))) >= 4 and alias_normal in event_title
            for alias in aliases
        )
        planned_link = str(plan.get("meeting_link") or "").rstrip("/")
        return name_hit or bool(event_link and planned_link and event_link == planned_link)

    def agenda(self, now: datetime | None = None,
               memo: Callable[[dict, list[dict]], dict] | None = None) -> dict:
        """Today's and tomorrow's calendar meetings, each with its matched plans (none = no memo)
        and, when `memo` is given, its `memo` object from the meeting and its matched plans.

        Works with no live call; calendar reads and repository scans are cached by their owners.
        """
        now = now or datetime.now().astimezone()
        meetings, unscheduled, seen, failed = [], [], set(), []
        for day in (now.date(), now.date() + timedelta(days=1)):
            noon = datetime.combine(day, time(12)).astimezone().isoformat()
            plans = [plan for plan in self._plans({"started_at": noon}) if self._valid(plan)]
            matched: set[str] = set()
            try:
                events = self.calendar.for_day(day) if self.calendar else []
            except CalendarUnavailable:
                events = []
                failed.append(day.isoformat())  # the day that loaded keeps its rows; Home offers Retry for this one
            for event in events:
                try:
                    started, ended = datetime.fromisoformat(event["start"]), datetime.fromisoformat(event["end"])
                except (KeyError, TypeError, ValueError):
                    continue
                key = event.get("id") or (event["start"], event.get("title"))
                if key in seen:
                    continue  # An event spanning midnight comes back for both days.
                seen.add(key)
                attendees = list(event.get("attendees") or [])
                external = is_external(attendees)
                hits = self._files_first([
                    plan for plan in plans if self._event_matches(plan, event, day)
                    and (plan.get("event_id") or self._near_scheduled_time(plan, started))
                    and (external or plan.get("written_by") != "app")])  # internal or solo now: no app memo
                matched.update(plan["id"] for plan in hits)  # An ended event still owns its plan.
                if ended < now:
                    continue
                item = {
                    "event_id": str(event.get("id") or ""),
                    "start": event["start"], "end": event["end"],
                    "title": str(event.get("title") or ""), "link": str(event.get("link") or ""),
                    "attendees": attendees, "external": external,
                    "description": str(event.get("description") or ""), "organizer": event.get("organizer") or {},
                }
                if memo:
                    item["memo"] = memo(dict(item), hits)
                meetings.append({**item, "_sort": started, "plans": [self._summary(plan) for plan in hits]})
            if day.isoformat() in failed:
                continue  # its dated memos may belong to an event: unknown until the day loads
            unscheduled += [self._summary(plan) for plan in plans  # an app plan is never unscheduled
                            if plan["id"] not in matched and not plan.get("event_id")
                            and self._scheduled_day(plan) == day]
        return {"calendar": bool(self.calendar and self.calendar.available()),
                "meetings": [{k: v for k, v in item.items() if k != "_sort"}
                             for item in sorted(meetings, key=lambda item: item["_sort"])],
                "unscheduled_plans": unscheduled, "failed_days": failed}

    @staticmethod
    def _near_scheduled_time(plan: dict, event_start: datetime) -> bool:
        """A plan with an explicit start time belongs only to an event within 2 h of it."""
        if not plan.get("starts_at"):
            return True
        try:
            expected = datetime.fromisoformat(str(plan["starts_at"]))
            return expected.tzinfo is not None and abs((event_start - expected).total_seconds()) <= 2 * 3600
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _scheduled_day(plan: dict) -> date | None:
        try:
            scheduled_at = datetime.fromisoformat(str(plan.get("starts_at") or plan.get("call_date")))
        except (TypeError, ValueError):
            return None
        return scheduled_at.astimezone().date() if scheduled_at.tzinfo else scheduled_at.date()

    @staticmethod
    def _summary(plan: dict) -> dict:
        return {"id": plan["id"], "title": str(plan.get("title") or "")[:200],
                "source_label": str(plan.get("source_label") or "")[:200],
                "written_by": "app" if plan.get("written_by") == "app" else "file",
                "links": _links(plan), **_memo(plan)}

    def _plan_for(self, transcript: dict, state: dict) -> dict | None:
        meeting_id = str(transcript.get("meeting_id") or "")
        if not meeting_id:
            return None
        binding = state["meetings"].get(meeting_id, {})
        bound_id = binding.get("plan_id")
        bound = None
        plans = [plan for plan in self._plans(transcript) if self._valid(plan)]
        if bound_id:  # the revision the recording was bound to, so its checklist ids keep their questions
            stored = _json(self._bound_path(meeting_id), None) if self.bound_dir else None
            if isinstance(stored, dict) and stored.get("id") == bound_id and self._valid(stored):
                bound = stored
            else:
                bound = next((plan for plan in plans if plan["id"] == bound_id), None)
            if (binding.get("match") not in {"calendar", "time-only"} or transcript.get("status") == "finished"
                    or any(item.get("source") == "manual" for item in binding.get("items", {}).values())):
                return bound
        if transcript.get("explicit_boundary") and transcript.get("physical_meeting_id") != meeting_id:
            return bound
        # One ranked choice: link > title > attendee alias, then the nearest scheduled start.
        ranked: dict[str, tuple[tuple, dict]] = {}
        for plan in plans:
            if not self._matches(plan, transcript):
                continue
            hits = self._hits(plan, transcript)
            if bound_id and not any(hits[:2]):  # Calendar invitees alone cannot correct a time match.
                continue
            try:
                offered = self._file_over_app(plan, plans, transcript)
            except CalendarPending:
                return bound
            if offered:
                key = (*hits, -self._distance(plan, transcript))
                if offered["id"] not in ranked or key > ranked[offered["id"]][0]:
                    ranked[offered["id"]] = (key, offered)
        if ranked:
            best = max(key for key, _ in ranked.values())
            tied = self._files_first([plan for key, plan in ranked.values() if key == best])
            # A file plan wins a tie (the first one, as before); a tie between app memos stays unbound.
            if len(tied) > 1 and tied[0].get("written_by") == "app":
                return bound
            if tied[0]["id"] == bound_id:
                return bound
            # The call-start calendar lookup can supply attendee aliases before the first poll.
            if not any(best[:2]) and self.calendar and transcript.get("status") == "recording":
                return {**tied[0], "_match": "calendar"}
            return tied[0]
        return bound if bound_id else self._fallback_plan(plans, transcript)

    def _bound_path(self, meeting_id: str) -> Path:
        return self.bound_dir / f"{hashlib.sha256(meeting_id.encode()).hexdigest()[:32]}.json"

    def snapshot(self, transcript: dict) -> dict | None:
        meeting_id = str(transcript.get("meeting_id") or "")
        if not meeting_id:
            return None
        with self.lock:
            state = self._state()
            try:
                plan = self._plan_for(transcript, state)
                if plan is None:
                    return None
            except CalendarPending:
                return None
            if state["meetings"].get(meeting_id, {}).get("plan_id") != plan["id"]:
                state["meetings"][meeting_id] = {
                    "plan_id": plan["id"], "items": {}, "match": plan.get("_match", "confirmed"),
                }
                if plan.get("written_by") == "app" and self.bound_dir:
                    _atomic_json(self._bound_path(meeting_id), plan)
                self._save(state)
            meeting = state["meetings"][meeting_id]
            items = []
            for source in plan["items"]:
                item_state = meeting.get("items", {}).get(source["id"], {})
                items.append({
                    "id": source["id"], "kind": source["kind"], "text": source["text"],
                    "status": item_state.get("status", "open"),
                    "evidence": item_state.get("evidence", ""),
                    "updated_at": item_state.get("updated_at", ""),
                    "source": item_state.get("source", ""),
                })
            links = _links(plan)
            by_kind = {
                kind: {
                    "resolved": sum(item["kind"] == kind and item["status"] == "resolved" for item in items),
                    "clarify": sum(item["kind"] == kind and item["status"] == "clarify" for item in items),
                    "total": sum(item["kind"] == kind for item in items),
                }
                for kind in ("question", "risk", "objection")
            }
            return {
                "id": plan["id"], "meeting_id": meeting_id,
                "match": meeting.get("match", "confirmed"),
                "title": str(plan.get("title") or "Подготовка")[:200],
                "intro": str(plan.get("intro") or "")[:1500],
                "source_label": str(plan.get("source_label") or "")[:200],
                "links": links, "items": items, **_memo(plan),
                "script": self._live_script(plan, transcript),
                "score": {
                    "resolved": sum(item["status"] == "resolved" for item in items),
                    "clarify": sum(item["status"] == "clarify" for item in items),
                    "total": len(items),
                    "percent": round(100 * sum(item["status"] == "resolved" for item in items) / len(items)) if items else 0,
                    "by_kind": by_kind,
                },
            }

    @staticmethod
    def _live_script(plan: dict, transcript: dict) -> dict:
        script = _script(plan)
        if not script:
            return {}
        steps, following = script_progress(script["steps"], transcript.get("segments") or [])
        return {**script, "steps": steps, "next": following,
                "said": sum(step["status"] == "said" for step in steps), "total": len(steps)}

    def source_context(self, transcript: dict) -> str:
        if not self.repositories:
            return ""
        with self.lock:
            try:
                plan = self._plan_for(transcript, self._state())
            except CalendarPending:
                return ""
            source = plan.get("source_path") if plan else None
            if not source and plan:
                source = plan.get("source_file")
            return self.repositories.context_from_active_file(source) if isinstance(source, str) else ""

    def manual_status(self, transcript: dict, item_id: str, status: str) -> dict:
        if status not in STATUSES:
            raise ValueError("Некорректный статус")
        with self.lock:
            plan = self.snapshot(transcript)
            if plan is None or item_id not in {item["id"] for item in plan["items"]}:
                raise ValueError("Пункт не найден в текущей встрече")
            state = self._state()
            state["meetings"][plan["meeting_id"]]["items"][item_id] = {
                "status": status, "evidence": "",
                "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "source": "manual",
            }
            self._save(state)
            return self.snapshot(transcript)

    def apply_analysis(self, transcript: dict, answer: str) -> int:
        """Accept only explicitly quoted evidence from this meeting's captured speech."""
        with self.lock:
            plan = self.snapshot(transcript)
            if plan is None or transcript.get("analysis_plan_id", plan["id"]) != plan["id"]:
                for _ in updates(answer, "PLAN_UPDATE"):
                    logging.warning("Dropped PLAN_UPDATE: missing or changed plan")
                return 0
            valid_items = {item["id"]: item for item in plan["items"]}
            speech = _normal(" ".join(
                str(segment.get("text") or "") for segment in transcript.get("segments", [])
                if not segment.get("provisional")
            ))
            state = self._state()
            meeting_items = state["meetings"][plan["meeting_id"]]["items"]
            updated = 0
            for update in updates(answer, "PLAN_UPDATE"):
                item_id = update.get("id", "")
                status = update.get("status", "").lower()
                evidence = str(update.get("evidence") or "").strip()
                quote = _normal(evidence)
                if (
                    item_id not in valid_items or status not in {"resolved", "clarify"}
                    or len(quote) < 12 or quote not in speech
                    or meeting_items.get(item_id, {}).get("source") == "manual"
                ):
                    logging.warning("Dropped PLAN_UPDATE: invalid target, status, evidence or manual override")
                    continue
                meeting_items[item_id] = {
                    "status": status, "evidence": evidence[:400],
                    "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "source": "analysis",
                }
                updated += 1
            if updated:
                self._save(state)
            return updated
