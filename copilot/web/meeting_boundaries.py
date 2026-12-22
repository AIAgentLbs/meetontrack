"""Logical meeting intervals over unchanged physical recordings; no speech stored."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from private_dirs import private_dir


class BoundaryConflict(ValueError):
    pass


class BoundaryUnavailable(ValueError):
    pass


def epoch(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.timestamp() if parsed.tzinfo else None
    except (ValueError, TypeError):
        return None


def interval_contains(interval, value):
    stamp, start, end = epoch(value), epoch(interval.get("start")), epoch(interval.get("end"))
    return stamp is not None and start is not None and stamp >= start and (end is None or stamp < end)


# A call app that keeps the microphone between two calls keeps one recording
# running across both (MEETONTRACK-103). The far end of a finished call goes
# digitally silent ("system-audio-lost" gap). Mid-call gaps in real recordings
# lasted 45-69 s (remote side muted); the observed call change lasted 86 s.
CALL_CHANGE_GAP_SECONDS = 75
CALENDAR_GAP_SECONDS = 30
CALENDAR_WINDOW_SECONDS = 180
# The goodbyes must have been said this close before the far end went silent.
FAREWELL_WINDOW_SECONDS = 60
# Minimal RU/EN goodbyes for gaps without calendar evidence. "пока" also
# means "while/for now", so it counts only when it ends the phrase;
# "take care of ..." is not a goodbye.
FAREWELL = re.compile(
    r"(?iu)(?<!\w)(?:до свидания|счастливо|всего доброго|всего хорошего"
    r"|до встречи|до связи|bye|goodbye|take care(?!\s+of\b)"
    r"|see you(?=\s+(?:later|soon|then|tomorrow|next)\b|[\s.!?…]*$)"
    r"|пока(?=[\s.!?…,-]*(?:пока)?[\s.!?…]*$))(?!\w)"
)


def calendar_change(events, after, start, end, already_split):
    """MEETONTRACK-283: require a distinct call, including when the first one overruns."""
    if not events or after is None:
        return False
    current = set()
    upcoming = set()
    early = set()
    for event in events:
        identity = event.get("id")
        begins, finishes = epoch(event.get("start")), epoch(event.get("end"))
        if not identity or begins is None or finishes is None:
            continue
        if begins <= after < finishes:
            current.add(identity)
        # A logical split can precede its scheduled event by up to three minutes.
        if after < begins <= after + CALENDAR_WINDOW_SECONDS:
            early.add(identity)
        if begins > after and start - CALENDAR_WINDOW_SECONDS <= begins <= end + CALENDAR_WINDOW_SECONDS:
            upcoming.add(identity)
    if already_split or not current:
        current.update(early)
    return bool(current and upcoming - current)


def call_change_gap(physical: dict, after: float | None = None, events=()) -> dict | None:
    """A closed, speech-free far-end gap followed by speech, with a calendar change or goodbye."""
    origin = epoch(physical.get("started_at"))
    if after is None:
        after = origin
    stamped = [(epoch(s.get("timestamp")), s) for s in physical.get("segments", [])]
    stamped = [(t, s) for t, s in stamped if t is not None]
    for warning in physical.get("capture_warnings") or []:
        start, end = epoch(warning.get("started_at")), epoch(warning.get("ended_at"))
        if (warning.get("reason") != "system-audio-lost" or start is None or end is None
                or end - start < CALENDAR_GAP_SECONDS or (after is not None and start < after)):
            continue  # A gap the current meeting did not fully contain is not ours to split.
        changed = calendar_change(events, after, start, end, after != origin)
        if not changed and end - start < CALL_CHANGE_GAP_SECONDS:
            continue
        # Any transcribed speech inside the gap (either side) means it was not silence.
        if any(t < end and (epoch(s.get("end_timestamp")) > start if epoch(s.get("end_timestamp")) is not None
                            else t >= start) for t, s in stamped):
            continue
        if not any(t >= end for t, _ in stamped):
            continue
        # Said in this logical meeting, ending within the window before the gap.
        if changed or any((after is None or t >= after) and t < start
               and (epoch(s.get("end_timestamp")) or t) >= start - FAREWELL_WINDOW_SECONDS
               and FAREWELL.search(str(s.get("text") or "")) for t, s in stamped):
            return warning
    return None


class MeetingBoundaries:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()
        self.revision = 0
        self.data = {"version": 1, "sessions": {}, "requests": {}}
        if path.exists():
            self.data = json.loads(path.read_text())
            self._validate(self.data)

    @staticmethod
    def _validate(data):
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("sessions"), dict) or not isinstance(data.get("requests"), dict):
            raise ValueError("Invalid meeting boundary store; restore its backup before splitting")
        ids = set()
        for physical_id, parts in data["sessions"].items():
            if not isinstance(parts, list) or not parts or parts[0].get("meeting_id") != physical_id:
                raise ValueError("Invalid meeting intervals")
            for index, part in enumerate(parts):
                if not isinstance(part, dict) or not part.get("meeting_id") or part["meeting_id"] in ids or epoch(part.get("start")) is None:
                    raise ValueError("Invalid meeting interval identity/time")
                ids.add(part["meeting_id"])
                if index and parts[index - 1].get("end") != part["start"]:
                    raise ValueError("Noncontiguous meeting intervals")
                if part.get("end") is not None and (epoch(part["end"]) is None or epoch(part["end"]) <= epoch(part["start"])):
                    raise ValueError("Invalid interval end")
                if index < len(parts) - 1 and part.get("end") is None:
                    raise ValueError("Unclosed meeting interval")
        for token, request in data["requests"].items():
            if not isinstance(token, str) or not isinstance(request, dict) or not isinstance(request.get("result"), dict):
                raise ValueError("Invalid boundary request")

    def _commit(self, data):
        self._validate(data)
        private_dir(self.path.parent)
        descriptor, temporary = tempfile.mkstemp(prefix=".boundaries-", dir=self.path.parent)
        try:
            with os.fdopen(descriptor, "w") as stream:
                json.dump(data, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        self.data = data
        self.revision += 1

    def split(self, physical: dict, expected_id: str, token: str, title: str, boundary_at: str) -> dict:
        title = str(title).strip()
        if not token or len(token) > 128 or len(title) > 200 or any(ord(c) < 32 for c in title):
            raise ValueError("Invalid title or request token")
        physical_id = str(physical.get("meeting_id") or "")
        request_key = {"physical_id": physical_id, "expected_id": expected_id, "title": title}
        with self.lock:
            prior = self.data["requests"].get(token)
            if prior:
                if prior["input"] != request_key:
                    raise BoundaryConflict("Request token already used for a different meeting")
                return dict(prior["result"])
            start, boundary = epoch(physical.get("started_at")), epoch(boundary_at)
            if physical.get("status") != "recording" or not physical_id or start is None:
                raise BoundaryUnavailable("Audio recording is not active or its identity is unknown")
            data = copy.deepcopy(self.data)
            parts = data["sessions"].setdefault(physical_id, [{"meeting_id": physical_id, "title": physical.get("meeting", ""), "start": physical["started_at"], "end": None}])
            last = parts[-1]
            if last["meeting_id"] != expected_id or last["end"] is not None or boundary is None or boundary <= epoch(last["start"]):
                raise BoundaryConflict("Meeting changed; refresh and confirm again")
            last["end"] = boundary_at
            logical_id = str(uuid.uuid4())
            title = title or "Meeting " + datetime.fromtimestamp(boundary, timezone.utc).astimezone().strftime("%H:%M")
            parts.append({"meeting_id": logical_id, "title": title, "start": boundary_at, "end": None})
            result = {"meeting_id": logical_id, "physical_meeting_id": physical_id, "title": title, "started_at": boundary_at}
            data["requests"][token] = {"input": request_key, "result": result}
            self._commit(data)
            return dict(result)

    def split_at_call_change(self, physical: dict, events=()) -> dict | None:
        """Start a new logical meeting where the call changed (MEETONTRACK-103)."""
        physical_id = str(physical.get("meeting_id") or "")
        with self.lock:
            parts = self.data["sessions"].get(physical_id)
            last_id, last_start = (parts[-1]["meeting_id"], parts[-1]["start"]) if parts else (physical_id, physical.get("started_at"))
            gap = call_change_gap(physical, epoch(last_start), events)
            if not gap or not physical_id:
                return None
            try:
                return self.split(physical, last_id, f"call-change:{physical_id}:{gap['started_at']}", "", gap["ended_at"])
            except (BoundaryConflict, BoundaryUnavailable):
                return None

    def retry_result(self, physical_id: str, expected_id: str, token: str, title: str):
        with self.lock:
            prior = self.data["requests"].get(token)
            if not prior:
                return None
            if prior["input"] != {"physical_id": physical_id, "expected_id": expected_id, "title": str(title).strip()}:
                raise BoundaryConflict("Request token already used for a different meeting")
            return dict(prior["result"])

    def project(self, physical: dict) -> list[dict]:
        with self.lock:
            parts = copy.deepcopy(self.data["sessions"].get(physical.get("meeting_id")))
            if not parts:
                return [{**physical, "physical_meeting_id": physical.get("meeting_id", "")}]
            if physical.get("status") == "finished" and parts[-1]["end"] is None:
                end = physical.get("ended_at") or physical.get("updated_at") or physical.get("latest_at")
                if epoch(end) is not None and epoch(end) > epoch(parts[-1]["start"]):
                    data = copy.deepcopy(self.data)
                    data["sessions"][physical["meeting_id"]][-1]["end"] = end
                    self._commit(data)
                    parts[-1]["end"] = end
        result = []
        origin = epoch(physical["started_at"])
        for index, part in enumerate(parts):
            interval = {"start": part["start"], "end": part["end"]}
            segments = []
            for source in physical.get("segments", []):
                unknown = epoch(source.get("timestamp")) is None
                if not interval_contains(interval, source.get("timestamp")) and not (unknown and index == 0):
                    continue
                segment = dict(source)
                segment["original_segment_id"] = hashlib.sha256(f"{source.get('source', '')}\n{source.get('timestamp', '')}".encode()).hexdigest()[:24]
                if unknown:
                    segment["boundary_unassigned"] = True
                if part["end"] and epoch(source.get("end_timestamp")) is not None and epoch(source["end_timestamp"]) > epoch(part["end"]):
                    segment["spans_boundary"] = True
                segments.append(segment)
            result.append({**physical, "meeting_id": part["meeting_id"], "meeting": part["title"],
                           "physical_meeting_id": physical["meeting_id"], "physical_started_at": physical["started_at"],
                           "explicit_boundary": True, "logical_interval": interval,
                           "audio_range": {"start_seconds": epoch(part["start"]) - origin,
                                           "end_seconds": epoch(part["end"]) - origin if part["end"] else None},
                           "started_at": part["start"], "ended_at": part["end"] or "",
                           "status": "finished" if part["end"] else physical.get("status"),
                           "latest_at": segments[-1].get("timestamp", "") if segments else "",
                           "segments": segments, "boundary_revision": self.revision,
                           # Invitees belong to the call the recording started with (MEETONTRACK-197).
                           "remote_attendees": physical.get("remote_attendees", []) if index == 0 else []})
        return result

    def physical_id(self, logical_id):
        with self.lock:
            for physical_id, parts in self.data["sessions"].items():
                if any(part["meeting_id"] == logical_id for part in parts):
                    return physical_id
        return logical_id

    def open_sessions(self):
        with self.lock:
            return {identity: [part["meeting_id"] for part in parts]
                    for identity, parts in self.data["sessions"].items() if parts[-1]["end"] is None}

    def closed_ids(self):
        with self.lock:
            return [part["meeting_id"] for parts in self.data["sessions"].values()
                    for part in parts if part["end"] is not None]

    def route_event(self, item: dict) -> dict:
        """Route timestamped physical events without mutating persisted originals."""
        if item.get("logical_event"):
            return dict(item)
        with self.lock:
            physical_id = self.physical_id(item.get("physical_meeting_id") or item.get("meeting_id"))
            parts = self.data["sessions"].get(physical_id)
            if not parts:
                return dict(item)
            if item.get("boundary_unassigned"):
                return {**item, "meeting_id": parts[0]["meeting_id"], "physical_meeting_id": physical_id}
            stamp = next((item[k] for k in ("anchor_at", "captured_at", "timestamp", "created_at") if epoch(item.get(k)) is not None), None)
            if stamp is None:
                return {**item, "meeting_id": parts[0]["meeting_id"], "physical_meeting_id": physical_id, "boundary_unassigned": True}
            for part in parts:
                if interval_contains(part, stamp):
                    return {**item, "physical_meeting_id": physical_id, "meeting_id": part["meeting_id"]}
            return {**item, "meeting_id": parts[0]["meeting_id"], "physical_meeting_id": physical_id, "boundary_unassigned": True}
