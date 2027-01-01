#!/usr/bin/env python3
"""Durable local meeting archive and illustrated report generation."""

from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import smtplib
from email.message import EmailMessage
from email.utils import getaddresses, make_msgid
import threading
import traceback
import time
from collections import Counter
from functools import lru_cache, wraps
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse
from speaker_edits import SpeakerEdits, carry_corrections, segment_id, _seconds
from fact_check import with_speakers
from memo_check import NOT_CHECKED, current as memo_current
from delivery_health import DeliveryHealth, drive_links_ready
from recording_health import RecordingLocations, live_markers, stuck_markers
from question_quality import register_question
from journal_links import collapse_links
from delivery_settings import DeliverySettings, enabled as delivery_enabled
from private_dirs import private_dir
from canonical_transcript import canonical_segments, guard_lost_audio, recorder_names
from meeting_boundaries import interval_contains
from meeting_titles import default_app
from live_translation import echoes
from after_state import AfterState, UPDATE_STATUS, retry_destination
from calendar_meetings import CalendarUnavailable, _guests
from interface_preferences import interface_preferences
from respell import original_segments, respell_segments
from zoom_participants import (ZOOM_OCR_SPEAKERS, label_frames, shared_frame, tile_names,
                               zoom_label_counts, zoom_segments)

try:
    from PIL import Image, ImageChops, ImageFilter, ImageStat
except ImportError:
    Image = None


ZOOM_ROOM = re.compile(r"^(.{2,80}?)['’]s Personal Meeting Room\b")


def _digest(material) -> str:
    return hashlib.sha256(json.dumps(material, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _report_journal(items):
    return [{k: v for k, v in row.items() if k != "site_checked"} if "site_checked" in row else row
            for row in items]


def _json(path: Path, fallback: Any) -> Any:
    try:  # utf-8-sig: recorder files written on Windows may start with a byte order mark.
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return fallback


def _date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def recording_event(calendar, started_at, ended_at) -> dict | None:
    """Backfill only: a unique longest overlap covering at least half the recording identifies its guests."""
    start, end = _date(started_at), _date(ended_at)
    if not start or not end or not start.tzinfo or not end.tzinfo or end <= start:
        return None
    day, last = start.astimezone().date(), end.astimezone().date()
    seen = set()
    best, winner = timedelta(), None
    while day <= last:
        for event in calendar.for_day(day):
            if event.get("id") in seen or not _guests(event):
                continue
            if event.get("id"):
                seen.add(event["id"])
            a, b = _date(event.get("start")), _date(event.get("end"))
            if not a or not b or not a.tzinfo or not b.tzinfo:
                continue
            overlap = min(b, end) - max(a, start)
            if overlap >= max((end - start) / 2, timedelta(seconds=2), best):
                winner = event if overlap > best else None
                best = overlap
        day += timedelta(days=1)
    return winner


def auto_send_allowed(settings: dict, channel: str, started_at: str | None) -> bool:
    """A channel turned on after the meeting began never sends it on its own (only on request)."""
    boundary = _date(settings.get(channel + "_enabled_at"))
    started = _date(started_at)
    return not boundary or bool(started and started >= boundary)


# What the recorder found wrong with its own capture (meta.json "capture_problems",
# MEETONTRACK-189 P1-10), said plainly at the top of the report and the memo.
CAPTURE_PROBLEM_TEXT = {
    "far_end_not_recorded": "Собеседник не записан: звук звонка не поступал всю встречу. "
                            "Отчет составлен только по вашему микрофону.",
    "mic_not_recorded": "Ваш микрофон не записан: он не включился. "
                        "Отчет составлен только по звуку собеседника.",
}


def capture_problem_lines(detail: dict) -> list[str]:
    codes = detail.get("whole_call_capture_problems", detail.get("capture_problems"))
    return [CAPTURE_PROBLEM_TEXT[code] for code in codes or [] if code in CAPTURE_PROBLEM_TEXT]


def _went(report: dict) -> bool:
    """At least one channel confirmed the report."""
    return any(report.get(key) in {"sent", "uploaded"}
               for key in ("mail_status", "telegram_status", "twenty_status", "drive_status"))


def _empty_final(folder: Path, meeting_id: str) -> bool:
    """Only the recorder's explicit, successful two-track result, never an empty live export."""
    final = _json(folder / "transcript.json", None)
    return bool(isinstance(final, dict) and final.get("engine") and final.get("segments") == []
                and meeting_id and final.get("empty_tracks_for") == meeting_id)


def _trash_recording(folder: Path) -> None:
    # Foundation chooses the volume's Trash. Pass the path as data, never as script source.
    script = """function run(args) {
        ObjC.import('Foundation');
        const url = $.NSURL.fileURLWithPath(args[0]);
        if (!$.NSFileManager.defaultManager.trashItemAtURLResultingItemURLError(url, null, null)) throw Error();
    }"""
    subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", script, str(folder)],
                   check=True, timeout=30, capture_output=True)


def _atomic_json(path: Path, payload: Any) -> None:
    private_dir(path.parent)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.chmod(0o600)
    # Windows: the search indexer or a virus scanner can hold the target for an instant (WinError 5);
    # a short bounded retry keeps that from losing an analysis pass (user report 2026-12-10).
    for attempt in range(20):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.05 * (attempt + 1))


def _safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-.") or "meeting"


def _mtime(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _line_key(segment: dict) -> tuple:
    return tuple(segment.get(key) for key in ("source", "timestamp", "end_timestamp", "text"))


def _dropped_corrections(previous: list[dict], segments: list[dict]) -> list[dict]:
    """Corrected lines the new text no longer has as they were.

    A line with the same start but other words or end (a merged final line) is not
    the corrected one: its correction carries by overlap at the import (MEETONTRACK-119).
    """
    kept = {_line_key(s) for s in segments}
    return [s for s in previous if s.get("speaker_identity") == "manual" and _line_key(s) not in kept]


def _overlaps(segment: dict, first, last) -> bool:
    """Whether a line shares time with a remembered span (start, end; end may be missing)."""
    start, end = _seconds(segment.get("timestamp")), _seconds(segment.get("end_timestamp"))
    span_start, span_end = _seconds(first), _seconds(last)
    if start is None or span_start is None:
        return False
    end = end if end is not None and end > start else start + 1.0
    span_end = span_end if span_end is not None and span_end > span_start else span_start + 1.0
    return min(end, span_end) - max(start, span_start) > 0


def _keep_translations(previous: list[dict], segments: list[dict]) -> None:
    """Live translations exist only in memory; meeting.json is their durable copy."""
    translated = {(s.get("source"), s.get("timestamp"), s.get("text")): s for s in previous
                  if s.get("translation_en") and not echoes(s.get("text"), s.get("translation_en"))}
    for segment in segments:
        old = translated.get((segment.get("source"), segment.get("timestamp"), segment.get("text")))
        if old and not segment.get("translation_en"):
            segment.update({key: old[key] for key in ("translation_en", "translation_partial", "language") if key in old})


def _lines(segments: list[dict]) -> list[tuple]:
    return [(item.get("source"), item.get("timestamp"), item.get("text")) for item in segments]


def _has_words(meeting: dict) -> bool:
    """The idle delivery scan has only a cached header, never the transcript."""
    return meeting.get("has_words", False) or any(
        str(item.get("text") or "").strip() for item in meeting.get("transcript") or meeting.get("segments") or [])


def _fmt_seconds(seconds: int | float | None) -> str:
    total = max(0, int(seconds or 0))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _shared_indexes(method):
    """Reuse large indexes only within one operation, never retain history globally."""
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        if getattr(self._index_state, "values", None) is not None:
            return method(self, *args, **kwargs)
        self._index_state.values = {}
        try:
            return method(self, *args, **kwargs)
        finally:
            del self._index_state.values
    return wrapped


PRINT_PROFILE_PREFIX = "meeting-copilot-report-"
REPORT_FAILURE = "report-failure.json"
# The report as one HTML file with its frames inside, sent when no PDF can be made.
STANDALONE_REPORT = "meeting-report.html"
# 18 JPEGs, also when inlined as base64, leave room for text under Gmail's 20 MiB limit.
REPORT_FRAME_BYTES = 700 * 1024
# A finished call whose final transcript is still missing this long after it
# ended needs attention (MEETONTRACK-94); its report keeps waiting, unsent.
FINAL_WAIT_ATTENTION_SECONDS = 3600
# MEETONTRACK-189 step 7: the app first fixes what it can. A missing final
# transcript is made again automatically, a failed delivery is sent again,
# each up to this many times; only then does the person see the problem.
AUTO_ATTEMPTS = 3
# Bumped when the CRM match learns new sources: old calls waiting for a pick are matched once more (MEETONTRACK-204).
TWENTY_REMATCH = "204"
# Minutes to wait after automatic attempt n (1-based) before the next one,
# and after the last before saying it failed.
FINAL_RETRY_BACKOFF_MINUTES = (15, 60, 60)
# MEETONTRACK-180: the one-minute retry is extra. Old counters still count only these three.
DELIVERY_RETRY_BACKOFF_MINUTES = (15, 30, 60)
DELIVERY_TIMING = ("delivery_started_at", "delivery_checked_at", "delivery_retry_at",
                   "delivery_attempts", "delivery_fast_retry")
FINAL_RETRIES = "final-retry.json"
DRIVE_TRANSCRIPT = "transcript.txt"
# What a send left in report.json; a refresh that sends nothing keeps all of it.
# MEETONTRACK-146: what the Twenty CRM channel leaves in report.json.
TWENTY_RECEIPT = ("twenty_status", "twenty_note_id", "twenty_note_updated_at", "twenty_note_workspace", "twenty_target")
TWENTY_OUTCOME = (*TWENTY_RECEIPT, "twenty_candidates", "twenty_choice",
                  "twenty_withheld", "twenty_error", "twenty_next_step")
DELIVERY_OUTCOME = ("drive_status", "drive_error", "drive_folder", "drive_folder_url", "drive_html_url", "drive_pdf_url",
                    "drive_links_status", "mail_status", "gmail_message_id", "mail_error", "mail_unread",
                    "telegram_status", "telegram_message_id",
                    *TWENTY_OUTCOME)


def _delivery_pending(meta: dict, settings: dict) -> bool:
    return (
        (delivery_enabled(settings, "drive") and (meta.get("drive_status") != "uploaded"
                                                 or (settings.get("drive_folder_id") and not drive_links_ready(meta))))
        or (delivery_enabled(settings, "email") and meta.get("mail_status") not in {"sent", "unknown"})
        or (delivery_enabled(settings, "telegram") and meta.get("telegram_status") not in {"sent", "unknown"})
        or (delivery_enabled(settings, "twenty") and not meta.get("twenty_note_id")
            and meta.get("twenty_status") not in {"sent", "unknown", "needs_choice", "skipped"})
    )


def _retry_due(meta: dict, now: datetime) -> bool:
    due = _date(meta.get("delivery_retry_at"))
    return int(meta.get("delivery_attempts") or 0) < AUTO_ATTEMPTS and (not due or due.astimezone() <= now)


def _schedule_retry(meta: dict, now: datetime) -> None:
    attempts = int(meta.get("delivery_attempts") or 0)
    if not any(meta.get(key) for key in DELIVERY_TIMING):
        meta["delivery_fast_retry"] = True
        delay = 1
    else:
        if not meta.pop("delivery_fast_retry", False):
            attempts += 1
        meta["delivery_attempts"] = attempts
        delay = DELIVERY_RETRY_BACKOFF_MINUTES[attempts] if attempts < AUTO_ATTEMPTS else None
    meta["delivery_checked_at"] = now.isoformat()
    if delay:
        meta["delivery_retry_at"] = (now + timedelta(minutes=delay)).isoformat()
    else:
        meta.pop("delivery_retry_at", None)


class ReportPdfError(RuntimeError):
    """Chrome could not print the report: the person sees it and can try again."""


class MeetingArchive:
    """Joins transcript, notes, Zoom chat, screenshots and recording metadata."""

    product_name = "MeetOnTrack by aiagentlbs.com"
    delivery_retry_days = 3
    generic_titles = {
        "", "Google Chrome", "Google Chrome Helper", "Google Chrome Helper (Renderer)",
        "Meeting Copilot", "Meeting Copilot Capture", "MeetOnTrack", "Zoom", "zoom.us",
    }

    def __init__(
        self,
        recordings_root: Path,
        archive_root: Path,
        reports_root: Path,
        config_root: Path,
        recording_locations: RecordingLocations | None = None,
        frames_provider: Callable[[], list[dict]] | None = None,
        event_router: Callable[[dict], dict] | None = None,
        transcript_annotator: Callable[[dict], dict] | None = None,
    ) -> None:
        self.recordings_root = recordings_root
        self.recording_locations = recording_locations
        self.frames_provider = frames_provider
        self.event_router = event_router or (lambda item: item)
        self.archive_root = archive_root
        self.reports_root = reports_root
        self.config_root = config_root
        self.lock = threading.RLock()
        # One report job per meeting: printing and sending run outside self.lock.
        self._report_gates: dict[str, threading.Lock] = {}
        self.delivery_settings = DeliverySettings(config_root, self.lock)
        self._index_state = threading.local()
        self._header_lock = threading.Lock()
        self._headers: dict[Path, tuple[tuple[int, int], dict]] = {}
        self._library_summaries: dict[str, tuple[tuple, list[str]]] = {}
        self.speaker_edits = SpeakerEdits(archive_root)
        # The person's hold, send now, edits and removals per report (MEETONTRACK-163).
        self.after = AfterState(reports_root)
        # Called with the meeting id once a report is made (the Markdown copy, MEETONTRACK-219).
        self.after_report: Callable[[str], None] | None = None
        self.report_failed: Callable[[], None] | None = None
        self.delivery_monitor = DeliveryHealth(
            reports_root, config_root / "delivery-health.json", self.delivery_retry_days, archive_root, self._meeting_header
        )
        self._cached_label = lru_cache(maxsize=256)(self._read_delivery_label)
        # Visual speaker names for a meeting that is no longer the live one.
        self.transcript_annotator = transcript_annotator or (lambda snapshot: snapshot)
        # A meeting whose lost live analysis is being rebuilt (MEETONTRACK-107) is
        # not sent until the rebuild ends; the server wires its rebuild state in.
        self.analysis_pending: Callable[[str], bool] = lambda meeting_id: False
        # The memo check (MEETONTRACK-163): the server wires the meeting's plan and the check on ai.choice.
        self.memo_plan: Callable[[dict], dict | None] = lambda detail: None
        # The calendar events a meeting may belong to (calendar_meetings.events_at); the server wires it (MEETONTRACK-204).
        self.owner_names: Callable[[], list[str]] = lambda: []
        self.call_events: Callable[[dict], list[dict]] = lambda detail: []
        self.memo_checker: Callable[[dict], dict | None] | None = None
        # meeting_id -> (meeting.json, report.json) versions already found up to date.
        self._history_checked: dict[str, tuple] = {}
        self._final_retry_settings = None
        self._final_refused_until: dict[str, float] = {}
        # Recorded at start, before any meeting is checked (MEETONTRACK-118): a lazy first use could
        # come after a meeting already waited past the window and misread it as history.
        self._final_wait_since = self.delivery_monitor.first_seen("final_wait_since")
        private_dir(self.archive_root, recover=True)
        private_dir(self.reports_root, recover=True)

    @property
    def glossary(self) -> list[dict]:
        values = getattr(self._index_state, "values", {})
        if "$glossary" not in values:
            values["$glossary"] = interface_preferences(self.config_root / "config.json").get("glossary", [])
        return values["$glossary"]

    @property
    def journal(self) -> list[dict]:
        values = getattr(self._index_state, "values", None)
        if values is not None and "$journal" in values:
            return values["$journal"]
        items = [item for item in self._index_items("journal.json") if register_question(item)]
        if values is not None:
            values["$journal"] = items
        return items

    def _meeting_items(self, field: str, meeting_id: str) -> list[dict]:
        """Group each index once per archive operation. A new poll reads the indexes again."""
        values = self._index_state.values
        key = "$by_id:" + field
        if key not in values:
            groups = {}
            for item in getattr(self, field):
                groups.setdefault(str(item.get("meeting_id")), []).append(item)
            values[key] = groups
        return values[key].get(meeting_id, [])

    def _index_items(self, filename: str) -> list[dict]:
        values = getattr(self._index_state, "values", None)
        if values is None:
            return [self.event_router(item) for item in _json(self.config_root / filename, {}).get("items", [])]
        if filename not in values:
            values[filename] = [self.event_router(item) for item in _json(self.config_root / filename, {}).get("items", [])]
        return values[filename]

    @staticmethod
    def _tile_names(detail, segments):
        names = list(detail.get("remote_attendees") or [])
        names.extend(name for key, name in (detail.get("speaker_names") or {}).items() if key != "self")
        return tile_names(detail.get("frames", []), names, segments)

    def annotate_speakers(self, snapshot: dict, *, canonical=None, not_by_id: frozenset[str] | set[str] = frozenset()) -> dict:
        if snapshot.get("capture_warnings") and not snapshot.get("report"):
            snapshot = {**snapshot, "segments": guard_lost_audio(snapshot["segments"], snapshot["capture_warnings"])}
        if snapshot.get("frames"):
            owners = self.meeting_owners(snapshot)
            aliases = self._tile_names(snapshot, snapshot["segments"])
            snapshot = {**snapshot, "segments": zoom_segments(snapshot["segments"], snapshot["frames"], owners, aliases)}
        annotated = self.speaker_edits.annotate(snapshot, canonical=canonical, not_by_id=not_by_id)
        if snapshot.get("frames"):
            label_frames(annotated["frames"], aliases)
        return annotated

    @property
    def frames(self) -> list[dict]:
        if self.frames_provider is not None:
            return self.frames_provider()
        return list(self._index_items("frames.json"))

    @property
    def meeting_chat(self) -> list[dict]:
        return list(self._index_items("meeting-chat.json"))

    @property
    def fact_checks(self) -> list[dict]:
        return list(self._index_items("fact-checks.json"))

    def silence_handled(self, meeting_id: str) -> bool:
        folder = self.archive_root / _safe(meeting_id)
        return ((folder / "trashed.json").is_file()
                or self._meeting_header(folder / "meeting.json").get("trash_state") == "kept")

    def sync_transcript(self, transcript: dict) -> None:
        meeting_id = str(transcript.get("meeting_id") or "").strip()
        if not meeting_id:
            return
        clean = {
            "version": 1,
            "meeting_id": meeting_id,
            "meeting": str(transcript.get("meeting") or "Без названия"),
            "status": str(transcript.get("status") or "idle"),
            "started_at": str(transcript.get("started_at") or ""),
            "updated_at": str(transcript.get("updated_at") or ""),
            "latest_at": str(transcript.get("latest_at") or ""),
            "segments": list(transcript.get("segments") or []),
            "capture_warnings": list(transcript.get("capture_warnings") or []),
        }
        # Calendar attendees (names or emails) let an optional CRM find the record (MEETONTRACK-146).
        attendees = [a for a in transcript.get("remote_attendees") or [] if isinstance(a, str)][:50]
        if attendees:
            clean["remote_attendees"] = attendees
        for field in ("physical_meeting_id", "physical_started_at", "logical_interval", "audio_range", "explicit_boundary",
                      "ended_at", "inferred_stop"):
            if field in transcript:
                clean[field] = transcript[field]
        target = self.archive_root / _safe(meeting_id) / "meeting.json"
        # Serialize capture refresh with manual corrections. The corrected
        # meeting.json is the original used by every downstream consumer.
        with self.speaker_edits.lock:
            previous = _json(target, {})
            if not previous and self.silence_handled(meeting_id):
                return  # The last live export can outlive its recording, even across a restart.
            if previous.get("trash_state") and not transcript.get("final_transcript"):
                clean["trash_state"] = previous["trash_state"]
            # Remember the trigger while the temporary recording still exists.
            # Native discards short automatic sessions before finishing its live
            # export; the remaining transcript must not re-create a meeting.
            directory = str(transcript.get("recording_dir") or previous.get("recording_dir") or "")
            roots = self.recording_locations.roots() if self.recording_locations else [self.recordings_root.resolve()]
            if directory and any(Path(directory).resolve().is_relative_to(root) for root in roots):
                clean["recording_dir"] = directory
                meta = _json(Path(directory) / "meta.json", {}) or _json(Path(directory) / ".recording.json", {})
                marker_start, session_start = _date(meta.get("started")), _date(clean["started_at"])
                if marker_start and session_start and abs((marker_start - session_start).total_seconds()) <= 2:
                    clean["recording_trigger"] = meta.get("trigger", "")
            if not clean.get("recording_trigger") and previous.get("recording_trigger"):
                clean["recording_trigger"] = previous["recording_trigger"]
            if not clean.get("remote_attendees") and previous.get("remote_attendees"):
                clean["remote_attendees"] = previous["remote_attendees"]
            if transcript.get("final_transcript"):
                if previous.get("speaker_revision"):
                    return  # Speakers were corrected by hand meanwhile: keep that text.
                clean["final_transcript"] = str(transcript["final_transcript"])
            elif previous.get("final_transcript") and (
                    not clean.get("explicit_boundary")
                    or previous.get("logical_interval") == clean.get("logical_interval")):
                # Replaying the last live export on startup must not republish a finished call.
                if (previous.get("status") == clean["status"] == "finished"
                        and previous.get("updated_at") == clean["updated_at"]
                        and previous.get("remote_attendees") == clean.get("remote_attendees")
                        and not any(s.get("translation_en") for s in clean["segments"])
                        and (self.reports_root / _safe(meeting_id) / "report.json").is_file()):
                    return
                # The recorder's final transcript wins: a later live export may
                # add names or translations to the same lines, never replace them.
                # A split meeting keeps it until its boundary moves; its part of
                # the final transcript is then imported again (MEETONTRACK-94).
                clean["final_transcript"] = previous["final_transcript"]
                clean["capture_warnings"] = list(previous.get("capture_warnings") or [])
                if previous.get("speaker_review"):
                    clean["speaker_review"] = previous["speaker_review"]
                if _lines(clean["segments"]) != _lines(previous.get("segments", [])):
                    clean["segments"] = previous.get("segments", [])
                    clean["latest_at"] = str(previous.get("latest_at") or "")
            else:
                # A live file now showing other text (the final transcript) must not drop
                # hand corrections: the final import carries them over (MEETONTRACK-117).
                dropped = (_dropped_corrections(previous.get("segments", []), clean["segments"])
                           if clean["status"] == "finished" else [])
                split = bool(clean.get("explicit_boundary"))
                if (not split or previous.get("logical_interval") == clean.get("logical_interval")) and (
                        dropped or not split and len(previous.get("segments", [])) > len(clean["segments"])):
                    clean["segments"] = previous["segments"]
                    dropped = []
                # A split meeting whose boundary moved shows its new part; the corrected
                # lines it dropped wait in the file for the final import (MEETONTRACK-119).
                interval = clean.get("logical_interval") or {}
                waiting = {_line_key(s): s for s in [*previous.get("corrected_live", []), *dropped]
                           if not interval or interval_contains(interval, str(s.get("timestamp") or ""))}
                if waiting:
                    clean["corrected_live"] = list(waiting.values())
            # A waiting correction must not land by its start on a changed line that starts
            # at the same moment: it carries by overlap at the import (MEETONTRACK-121).
            shown = {_line_key(s) for s in clean["segments"]}
            corrected = self.annotate_speakers(clean, canonical=previous, not_by_id={
                segment_id(s) for s in clean.get("corrected_live", []) if _line_key(s) not in shown})
            clean["segments"] = corrected["segments"]
            # A restart or an unavailable translation provider must not erase translations.
            _keep_translations(previous.get("segments", []), clean["segments"])
            for field in ("speaker_names", "speaker_revision", "speaker_corrected_at"):
                if field in previous:
                    clean[field] = previous[field]
            if previous != clean:
                _atomic_json(target, clean)
                if clean["status"] == "finished" and clean.get("remote_attendees"):
                    self._save_participants(target, clean["remote_attendees"], "recorder")

    def _save_participants(self, meeting: Path, guests: list, source="calendar") -> None:
        """MEETONTRACK-180: past_reports reads calendar guests independently of speaker attribution."""
        path = meeting.with_name("participants.json")
        people = {}
        for guest in guests:
            if isinstance(guest, str):
                guest = {"email" if "@" in guest else "name": guest}
            if not isinstance(guest, dict):
                continue
            person = {key: guest[key].strip() for key in ("name", "email")
                      if isinstance(guest.get(key), str) and guest[key].strip()}
            if person:
                people.setdefault((person.get("email") or person["name"]).casefold(), person)
        with self.speaker_edits.lock:
            if not people or not meeting.is_file():
                return
            if path.exists():
                saved = _json(path, {})
                if (source != "calendar" or not isinstance(saved, dict)
                        or saved.get("source") not in {"calendar_backfill", "recorder"}
                        or (self.reports_root / meeting.parent.name / "report.json").exists()):
                    return
            _atomic_json(path, {"source": source, "participants": list(people.values())})

    def backfill_participants(self, calendar) -> None:
        """One pass over recent calls, off the report and delivery threads."""
        done = self.archive_root / ".participants-backfilled"
        if done.exists():
            return
        now = datetime.now().astimezone()
        available = calendar and calendar.available()
        complete = available
        for path in self._meeting_paths():
            if path.with_name("participants.json").exists():
                continue
            header = self._meeting_header(path)
            start = _date(header.get("started_at"))
            if (header.get("status") != "finished" or not start or not start.tzinfo
                    or not now - timedelta(days=90) <= start <= now):
                continue
            guests = _json(path, {}).get("remote_attendees") if header["attendee_version"] else None
            if not guests and available:
                end = header["ended_at"] or header["latest_at"] or header["updated_at"]
                try:
                    event = recording_event(calendar, header["started_at"], end)
                except CalendarUnavailable:
                    complete = False
                    continue
                if event:
                    guests = _guests(event)
            if isinstance(guests, list) and guests:
                self._save_participants(path, guests, "calendar_backfill")
        if complete:
            done.touch()

    def reconcile_boundaries(self, boundaries) -> None:
        """Finalize sessions whose stop export was missed, using native metadata."""
        roots = self.recording_locations.roots() if self.recording_locations else [self.recordings_root.resolve()]
        for physical_id, logical_ids in boundaries.open_sessions().items():
            first = _json(self.archive_root / _safe(physical_id) / "meeting.json", {})
            directory = str(first.get("recording_dir") or "")
            if not directory or not any(Path(directory).resolve().is_relative_to(root) for root in roots):
                continue
            meta = _json(Path(directory) / "meta.json", {})
            ended = meta.get("ended")
            if not _date(ended):
                continue
            snapshots = [_json(self.archive_root / _safe(identity) / "meeting.json", {}) for identity in logical_ids]
            first.pop("final_transcript", None)  # One split's final mark is not every split's.
            physical = {**first, "meeting_id": physical_id, "status": "finished", "ended_at": ended,
                        "started_at": first.get("physical_started_at") or first.get("started_at"),
                        "updated_at": ended, "segments": [segment for snap in snapshots for segment in snap.get("segments", [])]}
            for part in boundaries.project(physical):
                self.sync_transcript(part)

    @staticmethod
    def _attendee_version(snapshot: dict) -> str:
        # The calendar may answer after the recorder wrote the transcript.
        if not snapshot.get("remote_attendees"):
            return ""
        return ":" + hashlib.sha256("\n".join(map(str, snapshot["remote_attendees"])).encode()).hexdigest()[:12]

    @staticmethod
    def _recorder_version(directory: str, attendee_version: str) -> str:
        try:
            stat = (Path(directory) / "transcript.json").stat()
        except OSError:
            return ""
        version = f"{stat.st_size}:{stat.st_mtime_ns}"
        try:  # The recorder names speakers after the transcript: re-read when it does (MEETONTRACK-197).
            version += f":{(Path(directory) / 'speakers.json').stat().st_mtime_ns}"
        except OSError:
            pass
        return version + attendee_version

    def import_final_transcript(self, snapshot: dict) -> bool:
        """Replace a finished meeting's live text with the recorder's final transcript.

        The live file belongs to whichever call is current, so a call followed
        right away by another never read its own final transcript there.
        """
        directory = str(snapshot.get("recording_dir") or "")
        interval = snapshot.get("logical_interval") or {}
        if snapshot.get("status") != "finished" or not directory or (
                snapshot.get("explicit_boundary") and not interval.get("end")):
            return False
        version = self._recorder_version(directory, self._attendee_version(snapshot))
        if not version or snapshot.get("final_transcript") == version:
            return False
        if snapshot.get("explicit_boundary"):
            # A split meeting is its own part of the physical recording's final transcript.
            final = canonical_segments({**snapshot, "started_at": snapshot.get("physical_started_at")})
            final = None if final is None else [item for item in final if interval_contains(interval, item["timestamp"])]
        else:
            final = canonical_segments(snapshot)
        if final is None or (not final and not snapshot.get("explicit_boundary")):
            return False
        # Establish the old delivery's baseline before replacing live or previously imported text.
        meeting_id = _safe(str(snapshot.get("meeting_id") or ""))
        if (self.reports_root / meeting_id / "report.json").is_file():
            self.report_detail(meeting_id)
        live = list(snapshot.get("segments") or [])
        if _lines(final) == _lines(live):
            # Recorder and window names follow the final transcript, including a cleared name.
            # A trusted recorder name also replaces a calendar guess.
            final = [named if (named.get("speaker_identity") == "manual"
                               or line.get("speaker_confidence") in {"call-window", "recorder-naming"}) else
                     {**line, "speaker": named["speaker"], "speaker_confidence": named["speaker_confidence"]}
                     if named.get("speaker") and (not line.get("speaker") or (
                         line.get("speaker_confidence") == "calendar-one-on-one"
                         and named.get("speaker_confidence") == "recorder-naming")) else line
                     for line, named in zip(live, final)]
            if final == live:
                final = live
        finish = _date(snapshot.get("ended_at") or snapshot.get("updated_at"))
        warnings = [narrowed for warning in snapshot.get("capture_warnings") or []
                    if (narrowed := self._narrow_warning(warning, final, finish))]
        if snapshot.get("speaker_revision"):
            # The final transcript is always imported; the person's speaker corrections
            # on the live text are carried over to it (MEETONTRACK-117).
            if final is live and not snapshot.get("corrected_live"):
                return self._mark_final(snapshot, version, live)
            with self.speaker_edits.lock:
                path = self.archive_root / _safe(str(snapshot.get("meeting_id") or "")) / "meeting.json"
                stored = _json(path, {})
                if not stored or _lines(stored.get("segments", [])) != _lines(live):
                    return False  # Corrected again meanwhile: the next pass reads the new edits.
                annotated = self.annotate_speakers(stored)
                final = self.transcript_annotator({**snapshot, "segments": final}).get("segments", final)
                # A waiting line that is also shown again counts once (MEETONTRACK-121).
                live_lines = {_line_key(s): s for s in stored.get("corrected_live", [])}
                for line in annotated.get("segments", []):  # a newer correction of the same line wins
                    if line.get("speaker_identity") == "manual" or _line_key(line) not in live_lines:
                        live_lines[_line_key(line)] = line
                segments, names, review = carry_corrections(
                    list(live_lines.values()), stored.get("speaker_names", {}), final)
                _keep_translations(stored.get("segments", []), segments)
                imported = {**stored, "segments": segments, "speaker_names": names, "capture_warnings": warnings,
                            "latest_at": segments[-1]["timestamp"] if segments else "", "final_transcript": version,
                            "speaker_revision": int(stored.get("speaker_revision") or 0) + 1}
                imported.pop("corrected_live", None)
                review = self._still_to_review(stored.get("speaker_review"), review, segments)
                imported.pop("speaker_review", None)
                if review:
                    imported["speaker_review"] = review
                _atomic_json(path, imported)
            return True
        self.sync_transcript(self.transcript_annotator({
            **snapshot, "segments": final, "capture_warnings": warnings,
            "latest_at": final[-1]["timestamp"] if final else "", "final_transcript": version}))
        return True

    @staticmethod
    def _still_to_review(earlier: dict | None, review: dict | None, segments: list[dict]) -> dict | None:
        """A revised final keeps what the person has not yet resolved (MEETONTRACK-119)."""
        earlier, review = earlier or {}, review or {}
        named = {s.get("speaker") for s in segments if s.get("speaker_identity") == "manual"}
        present = {segment_id(s): s for s in segments}
        open_lines = [s for s in segments if s.get("speaker_identity") != "manual"]
        ids = [key for key in review.get("segment_ids", []) + earlier.get("segment_ids", [])
               if key in present and present[key].get("speaker_identity") != "manual"]
        # A flagged line whose start moved or that was split in the revised final is found
        # again by its time span on the same channel (MEETONTRACK-121).
        spans = earlier.get("spans") if isinstance(earlier.get("spans"), dict) else {}
        for key in earlier.get("segment_ids", []):
            if not isinstance(spans.get(key), list) or len(spans[key]) != 3:
                continue
            source, first, last = spans[key]
            ids += [segment_id(s) for s in open_lines
                    if s.get("source") == source and _overlaps(s, first, last)]
        names = sorted({*review.get("names", []), *(name for name in earlier.get("names", []) if name not in named)})
        ids = list(dict.fromkeys(ids))
        if not ids and not names:
            return None
        result = {"segment_ids": ids, "names": names}
        if ids:
            result["spans"] = {key: [present[key].get("source"), present[key].get("timestamp"),
                                     present[key].get("end_timestamp")] for key in ids}
        return result

    def _mark_final(self, snapshot: dict, version: str, live: list[dict]) -> bool:
        """Corrections made on text that already was the final one: only mark it final."""
        with self.speaker_edits.lock:
            path = self.archive_root / _safe(str(snapshot.get("meeting_id") or "")) / "meeting.json"
            stored = _json(path, {})
            if not stored or _lines(stored.get("segments", [])) != _lines(live):
                return False
            _atomic_json(path, {**stored, "final_transcript": version})
        return True

    @staticmethod
    def _narrow_warning(warning: dict, segments: list[dict], finish) -> dict | None:
        """Start a reported dropout after the other side's last words the final transcript has in it.

        The warning comes from the live audio meter; words recognized from the
        saved recording prove that part was kept. What is left under the
        meter's own 45-second threshold is no dropout at all.
        """
        start, end = _date(warning.get("started_at")), _date(warning.get("ended_at"))
        if warning.get("reason") != "system-audio-lost" or not start:
            return warning
        heard = [_date(segment.get("end_timestamp")) or at for segment in segments
                 if segment.get("source") == "system" and (at := _date(segment.get("timestamp")))
                 and at > start and (not end or at < end)]
        if not heard:
            return warning
        start = max(heard)
        limit = end or finish
        if limit and (limit - start).total_seconds() < 45:
            return None
        return {**warning, "started_at": start.isoformat()}

    def create_due_report(self, meeting_id: str) -> bool:
        """Create a report the meeting still needs; send it only inside the delivery window."""
        detail = self._due_report_detail(meeting_id)
        if not detail:
            return False
        recent = self._in_delivery_window(detail)
        # A late calendar match also belongs to this meeting when CRM delivery is off.
        if recent and not detail.get("participants") and not detail.get("report", {}).get("delivery_started_at"):
            calls = [event for event in self._call_context(detail)[0] if not event.get("note")]
            if len(calls) == 1:
                self._save_participants(self.archive_root / _safe(meeting_id) / "meeting.json", _guests(calls[0]))
        self.generate_report(meeting_id, on_request=not recent)
        return True

    @_shared_indexes
    def _due_report_detail(self, meeting_id: str) -> dict | None:
        with self.lock:
            detail = self.report_detail(meeting_id)
        if not detail:
            return None
        identity = _safe(str(detail.get("meeting_id") or meeting_id))
        failure = self.reports_root / identity / REPORT_FAILURE
        if self._report_failed_recently(identity):
            return None
        if not self.needs_report(meeting_id, detail):
            if failure.exists() and self._report_current(identity, detail):
                failure.unlink(missing_ok=True)  # The report on disk is current: nothing failed is missing.
                return None
            if not failure.exists() or not self._report_retry_ready(meeting_id, detail):
                return None
        return detail

    def _in_delivery_window(self, detail: dict) -> bool:
        """The call is recent enough to be sent on its own (and memo-checked)."""
        ended = _date(str(detail.get("ended_at") or ""))
        report = detail.get("report") or {}
        if report.get("delivery_on_request"):
            return False
        if started := _date(report.get("delivery_started_at")):
            return datetime.now().astimezone() - started.astimezone() <= timedelta(days=self.delivery_retry_days)
        # A final transcript arriving after the window still sends a report that never went out,
        # as the waiting warning promised (MEETONTRACK-118); older history waits for the button.
        return bool(ended and ((datetime.now().astimezone() - ended).total_seconds()
                               <= self.delivery_retry_days * 86400 or (
            ended >= self._final_wait_from() and not report.get("delivery_started_at"))))

    def report_identity(self, meeting_id: str) -> str:
        """The folder a meeting's report lives in: the last chunk of a continuous call."""
        with self.lock:
            detail = self.report_detail(meeting_id)
        return _safe(str((detail or {}).get("meeting_id") or meeting_id))

    def _report_current(self, identity: str, detail: dict | None = None) -> bool:
        report = _json(self.reports_root / identity / "report.json", {})
        if detail is None:
            detail = self.report_detail(identity)
        return bool(isinstance(report, dict) and report.get("html") and report.get("pdf") and detail
                    and Path(str(report.get("pdf_path") or "")).is_file()
                    and self.report_matches(detail, report))

    def _report_retry_ready(self, meeting_id: str, detail: dict) -> bool:
        """A failed report is retried on its own only once the call is over, like any report."""
        header = self._meeting_header(self.archive_root / _safe(meeting_id) / "meeting.json")
        return bool((header.get("closed_interval") or not self._capture_active(_date(str(detail.get("ended_at") or ""))))
                    and self._ready_for_delivery(detail))

    def _report_failed_recently(self, meeting_id: str) -> bool:
        """Automatic attempts after a failure wait 30 minutes; the person's button never waits."""
        failure = _json(self.reports_root / _safe(str(meeting_id)) / REPORT_FAILURE, None)
        failed = _date(str(failure.get("failed_at") or "")) if isinstance(failure, dict) else None
        return bool(failed and (datetime.now().astimezone() - failed).total_seconds() < 1800)

    def _final_header(self, path: Path) -> dict:
        header = self._meeting_header(path)
        # Older Windows exports lost the default recording folder during archive sync.
        if (os.name == "nt" and header and not header["recording_dir"] and not header["final_transcript"]
                and (recording := self._meeting_recording(header, path.parent.name))
                and (header["status"] == "finished" or _date(recording["ended_at"]))):
            with self.speaker_edits.lock:
                saved = _json(path, {})
                if saved and self._meeting_header(path) == header:
                    saved["recording_dir"] = recording["dir"]
                    _atomic_json(path, saved)
            return self._meeting_header(path)
        return header

    @_shared_indexes
    def finalize_history(self) -> None:
        """Bring finished meetings up to date after they stopped being the current call."""
        imported = []
        # Every final transcript first: a merged report must never be sent
        # while a later chunk of the same call still holds live text.
        for path in sorted(self._meeting_paths()):
            try:
                header = self._final_header(path)
                if header.get("status") == "finished":
                    directory = header["recording_dir"]
                    if (header.get("trash_state") == "moving" and directory and Path(directory).parent.is_dir()
                            and not Path(directory).exists()):
                        # The server may have stopped after the move, before retiring the archive entry.
                        with self.speaker_edits.lock:
                            path.rename(path.with_name("trashed.json"))
                        continue
                    version = directory and self._recorder_version(directory, header["attendee_version"])
                    if not version or version == header["final_transcript"]:
                        if header["final_transcript"]:
                            imported.append((path, _date(header["updated_at"])))
                        continue
                snapshot = self._finish_stopped(path, _json(path, {}))
                if not isinstance(snapshot, dict) or snapshot.get("status") != "finished":
                    continue
                if self.import_final_transcript(snapshot) or snapshot.get("final_transcript"):
                    imported.append((path, _date(snapshot.get("updated_at"))))
                elif sys.platform == "darwin" and snapshot.get("recording_dir") and snapshot.get("trash_state") != "kept":
                    self._remove_silent(path)
            except Exception as exc:  # One broken meeting must not stop the others.
                print(f"meeting history import failed: {type(exc).__name__}", flush=True)
        # Reports of earlier calls go now; needs_report holds only one the live capture may continue.
        # A report held for that reason is looked at again once the capture stops (the cache key).
        capturing = self._capture_active()
        now = datetime.now().astimezone()
        known = {path for path, _ in imported}
        for marker in sorted(self.reports_root.glob(f"*/{REPORT_FAILURE}")):
            path = self.archive_root / marker.parent.name / "meeting.json"
            if path.is_file() and path not in known:
                imported.append((path, None))
        for path, ended in imported:
            meeting_id = path.parent.name
            try:
                # A finished analysis rebuild changes no file of the meeting, yet its report may go now.
                stat = path.stat()
                header = self._meeting_header(path)
                directory = header.get("recording_dir")
                version = (stat.st_mtime_ns, stat.st_size, _mtime(self.reports_root / meeting_id / "report.json"),
                           self.analysis_pending(meeting_id), _mtime(self.reports_root / meeting_id / "after.json"),
                           _mtime(Path(directory) / "speakers.json") if directory else None,
                           capturing, self._summary_wait(header))
                if self._history_checked.get(meeting_id) == version:
                    continue
                # Remember "nothing to do" only once the 2-minute settling time is long over.
                if (not self.create_due_report(meeting_id) and ended and (now - ended).total_seconds() > 600
                        and not (self.reports_root / meeting_id / REPORT_FAILURE).exists()):
                    self._history_checked[meeting_id] = version
            except Exception as exc:
                print(f"meeting history report failed for {meeting_id}: {type(exc).__name__}: {exc}", flush=True)

    def _silent_safe_to_remove(self, path: Path, snapshot: dict, folder: Path) -> bool:
        """MEETONTRACK-202. Require positive evidence from this clean stop and this final pass."""
        identity = path.parent.name
        roots = self.recording_locations.roots() if self.recording_locations else [self.recordings_root.resolve()]
        if (path.is_symlink() or path.parent.is_symlink() or snapshot.get("meeting_id") != identity or _safe(identity) != identity
                or snapshot.get("status") != "finished" or snapshot.get("inferred_stop") or snapshot.get("explicit_boundary")
                or snapshot.get("final_transcript") or snapshot.get("segments") != []
                or snapshot.get("capture_warnings") != [] or snapshot.get("trash_state") not in (None, "moving")
                or folder.parent not in roots or folder.resolve() != folder
                or any((folder / name).exists() for name in (".recording.json", ".transcribing.json"))
                or any((folder / name).is_symlink() for name in ("meta.json", "transcript.json"))
                or not _empty_final(folder, identity)):
            return False
        meta = _json(folder / "meta.json", None)
        if (not isinstance(meta, dict) or meta.get("meeting_id") != identity
                or meta.get("transcription_input") != "per-track"):
            return False
        started, ended = _date(meta.get("started")), _date(meta.get("ended"))
        if (not started or not ended or not started.tzinfo or not ended.tzinfo
                or started != _date(snapshot.get("started_at")) or not started <= ended <= datetime.now().astimezone()
                or any(key in meta for key in ("transcription_failed", "transcription_deferred", "mic_start",
                                               "far_end_cause", "no_audio_captured", "recovered"))
                or any(meta.get(key) for key in ("capture_problems", "capture_warnings", "stalled_tracks",
                                                 "system_recoveries", "mic_restarts"))
                or meta.get("files") != {"mic": "mic.caf", "system": "system.caf"}):
            return False
        for name in meta["files"].values():
            track = folder / name
            if track.is_symlink() or not track.is_file() or not track.stat().st_size:
                return False
        # A filtered or unreadable journal must never hide a note.
        for journal in (self.config_root / "journal.json", self.config_root / "journal-recovered.json"):
            if not journal.exists():
                continue
            data = _json(journal, None)
            if not isinstance(data, dict) or not isinstance(data.get("items"), list) or any(
                    not isinstance(item, dict) or item.get("meeting_id") == identity for item in data["items"]):
                return False
        reports = self.reports_root / identity
        if (reports.is_symlink() or (reports / "after.json").exists() or (reports / "cloud.json").exists()
                or (path.parent / "library.json").exists()):
            return False
        for name in ("report.json", "delivery-receipts.json"):
            record = reports / name
            if not record.exists():
                continue
            report = _json(record, None)
            if (not isinstance(report, dict)
                    or any(report.get(key) for key in ("gmail_message_id", "telegram_message_id", "twenty_note_id",
                                                       "drive_folder", "drive_folder_url", "drive_pdf_url", "drive_html_url",
                                                       "last_delivery_request", "last_delivery_result", "state_repaired_at"))
                    or any(report.get(key) not in (None, "pending", "not_configured", "waiting_for_end",
                                                  "needs_choice", "skipped", "failed", "auth_required")
                           for key in ("mail_status", "telegram_status", "drive_status", "twenty_status"))):
                return False
        return not any(other != path and self._meeting_header(other).get("recording_dir") == str(folder)
                       for other in self._meeting_paths())

    def _remove_silent(self, path: Path) -> None:
        identity = path.parent.name
        with self.report_gate(identity), self.lock, self.speaker_edits.lock:
            snapshot = _json(path, {})
            folder = Path(snapshot.get("recording_dir") or "")
            if not self._silent_safe_to_remove(path, snapshot, folder):
                return
            # All four delivery queues, CRM rematching and failure notices scan this report folder.
            reports = self.reports_root / identity
            if reports.exists():
                cancelled = path.parent / "cancelled-report"
                if cancelled.exists():  # New jobs appeared after an interrupted cancellation.
                    cancelled = path.parent / f"cancelled-report-{time.time_ns()}"
                reports.rename(cancelled)
                self.delivery_monitor.refresh(self.delivery_settings.read())
            self.after.cancel(identity)
            # A crash while moving resumes only if the original still exists and passes every check again.
            _atomic_json(path, {**snapshot, "trash_state": "moving"})
            try:
                _trash_recording(folder)
            except (OSError, subprocess.SubprocessError) as error:
                print(f"recording Trash unavailable: {type(error).__name__}", flush=True)
            if folder.exists():
                _atomic_json(path, {**snapshot, "trash_state": "kept"})
            elif folder.parent.is_dir():
                path.rename(path.with_name("trashed.json"))

    def _finish_stopped(self, path: Path, snapshot):
        """A meeting the recorder has stopped is finished, whatever its last live export said.

        The live file belongs to the current call: paused, then stopped, with the next call
        recording seconds later, the "finished" export never reached the archive and the call
        stayed "paused" with no final transcript and no report (MEETONTRACK-224, 2026-12-03). The recorder's
        meta.json "ended" is written only at stop. Split calls are closed by reconcile_boundaries.
        """
        if not isinstance(snapshot, dict) or snapshot.get("status") == "finished" or snapshot.get("explicit_boundary"):
            return snapshot
        directory = str(snapshot.get("recording_dir") or "")
        roots = self.recording_locations.roots() if self.recording_locations else [self.recordings_root.resolve()]
        if not directory or not any(Path(directory).resolve().is_relative_to(root) for root in roots):
            return snapshot
        meta = _json(Path(directory) / "meta.json", {})
        ended = meta.get("ended") if isinstance(meta, dict) else None
        if not _date(ended):
            return snapshot
        print(f"meeting {snapshot.get('meeting_id')} was left {snapshot.get('status')!r} after its recording ended: finished",
              flush=True)
        self.sync_transcript({**snapshot, "status": "finished", "ended_at": ended, "inferred_stop": True,
                              "updated_at": max(str(snapshot.get("updated_at") or ""), str(ended))})
        return _json(path, {})

    def _recordings(self) -> list[dict]:
        operation = getattr(self._index_state, "values", None)
        if operation is not None and "$recordings" in operation:
            return operation["$recordings"]
        result: list[dict] = []
        roots = self.recording_locations.roots() if self.recording_locations else [self.recordings_root]
        paths = list(dict.fromkeys(path for root in roots for path in root.glob("*/meta.json")))
        for meta_path in sorted(paths, reverse=True):
            if recording := self._recording(meta_path):
                result.append(recording)
        if operation is not None:
            operation["$recordings"] = result
        return result

    @staticmethod
    def _recording(meta_path: Path) -> dict | None:
        meta = _json(meta_path, None)
        if not isinstance(meta, dict):
            return None
        return {
            "dir": str(meta_path.parent),
            "folder": meta_path.parent.name,
            "started_at": str(meta.get("started") or ""),
            "ended_at": str(meta.get("ended") or ""),
            "duration_seconds": int(meta.get("duration_seconds") or 0),
            "app": str(meta.get("app") or ""),
            "meta": meta,
        }

    @staticmethod
    def _item_time(item: dict) -> datetime | None:
        for key in ("captured_at", "created_at", "anchor_at", "timestamp"):
            parsed = _date(str(item.get(key) or ""))
            if parsed:
                return parsed
        return None

    def _match_recording(self, times: list[datetime], started_at: str = "") -> dict | None:
        if started := _date(started_at):
            times = [started, *times]
        recordings = self._recordings()
        best: tuple[float, dict] | None = None
        for recording in recordings:
            start = _date(recording["started_at"])
            end = _date(recording["ended_at"])
            if not start:
                continue
            for point in times:
                distance = abs((point - start).total_seconds())
                inside = point >= start and (end is None or point <= end)
                score = distance if inside else distance + 86400
                if best is None or score < best[0]:
                    best = (score, recording)
        return best[1] if best and best[0] < 90000 else None

    @classmethod
    def _is_generic_title(cls, value: str) -> bool:
        # A same-minute folder collision appends "-2"; it names nothing.
        clean = re.sub(r"-\d+$", "", value.strip())
        # Any browser helper process ("Google Chrome Helper (Ap", "Microsoft
        # Edge Helper"), full or cut mid-word (MEETONTRACK-145).
        return clean in cls.generic_titles or bool(default_app(clean)) or bool(re.fullmatch(r".+ Helper(?: \(.*)?", clean))

    @classmethod
    def _speaker_title(cls, snapshot: dict) -> str:
        names: list[str] = []
        ignored = {"я", "me", "собеседник", "собеседники", "speaker", "speakers"}
        for segment in snapshot.get("segments") or []:
            for candidate in str(segment.get("speaker") or "").split(" / "):
                name = candidate.strip()
                folded = name.casefold()
                if (
                    not name
                    or folded in ignored
                    or re.fullmatch(r"(?:спикер|speaker|remote)[ -]?\d+", folded)
                    or any(existing.casefold() == folded for existing in names)
                ):
                    continue
                names.append(name)
        if names:
            return "Встреча: " + ", ".join(names[:4])
        started = _date(str(snapshot.get("started_at") or ""))
        return (
            "Встреча " + started.astimezone().strftime("%d.%m.%Y %H:%M")
            if started else "Встреча без названия"
        )

    @classmethod
    def _recording_title(cls, recording: dict) -> str:
        title = str(recording.get("folder") or "").split(" ", 1)[-1].strip()
        if default_app(title) or not cls._is_generic_title(title):
            return title
        started = _date(str(recording.get("started_at") or ""))
        return (
            "Запись " + started.astimezone().strftime("%d.%m.%Y %H:%M")
            if started else "Запись без названия"
        )

    @classmethod
    def _best_title(cls, snapshot: dict, frames: list[dict], recording: dict | None) -> str:
        title = str(snapshot.get("meeting") or "").strip()
        visible = [
            str(item.get("window_title") or "").replace(" 🔊", "").strip()
            for item in frames
        ]
        visible = [value for value in visible if value and "Meeting Copilot" not in value and "MeetOnTrack" not in value]
        candidates = [title]
        if visible:
            candidates.append(Counter(visible).most_common(1)[0][0])
        if recording:
            candidates.append(recording["folder"].split(" ", 1)[-1])
        for candidate in candidates:
            if not cls._is_generic_title(candidate):
                return candidate
        # Keep the original app title for chunk matching, source signatures and CRM memory.
        return (next((value for value in candidates if default_app(value)), "")
                or snapshot.get("speaker_title") or cls._speaker_title(snapshot))

    def display_title(self, snapshot: dict, frames: list[dict] | None = None) -> str:
        """Human meeting title for live UI; never expose a browser helper process."""
        meeting_id = str(snapshot.get("meeting_id") or "")
        if frames is None:
            frames = [item for item in self.frames if str(item.get("meeting_id") or "") == meeting_id]
        title = self._best_title(snapshot, frames, None)
        if app := default_app(title):
            return self._app_title(app, {**snapshot, "title": title, "frames": frames, "transcript": snapshot.get("segments", [])})
        return title

    def _meeting_paths(self) -> set[Path]:
        paths = set(self.archive_root.glob("*/meeting.json"))
        with self._header_lock:
            for removed in self._headers.keys() - paths:
                del self._headers[removed]
        return paths

    def _meeting_header(self, path: Path) -> dict:
        """MEETONTRACK-290: idle scans need only scalar fields, never a cached transcript."""
        with self._header_lock:
            try:
                stat = path.stat()
            except OSError:
                self._headers.pop(path, None)
                return {}
            version = (stat.st_mtime_ns, stat.st_size)
            cached = self._headers.get(path)
            if cached and cached[0] == version:
                return cached[1].copy()
            snapshot = _json(path, None)
            if not isinstance(snapshot, dict):
                return {}
            header = {key: str(snapshot.get(key) or "") for key in
                      ("started_at", "physical_started_at", "ended_at", "latest_at", "updated_at", "status", "recording_dir",
                       "recording_trigger", "stop_reason", "meeting")}
            if self._is_generic_title(header["meeting"]) and not default_app(header["meeting"]):
                header["speaker_title"] = self._speaker_title(snapshot)
            if snapshot.get("explicit_boundary"):
                interval = snapshot.get("logical_interval") or {}
                header.update(explicit_boundary=True, interval_start=interval.get("start"), interval_end=interval.get("end"))
            header["final_transcript"] = str(snapshot.get("final_transcript") or "")
            header["self_name"] = (snapshot.get("speaker_names") or {}).get("self")
            header["has_words"] = _has_words(snapshot)
            header["trash_state"] = snapshot.get("trash_state")
            header["attendee_version"] = self._attendee_version(snapshot)
            header["closed_interval"] = bool(snapshot.get("explicit_boundary")
                                             and (snapshot.get("logical_interval") or {}).get("end"))
            self._headers[path] = (version, header)
            return header.copy()

    def _known_ids(self) -> set[str]:
        ids = {path.parent.name for path in self._meeting_paths() if path.parent.name}
        for item in [*self.journal, *self.frames, *self.meeting_chat]:
            if item.get("meeting_id"):
                ids.add(str(item["meeting_id"]))
        return ids

    def _meeting_recording(self, snapshot: dict, meeting_id: str) -> dict | None:
        # An explicit directory is authoritative, even before meta.json exists.
        if directory := snapshot.get("recording_dir"):
            folder = Path(directory)
            values = self._index_state.values
            if "$roots" not in values:
                values["$roots"] = self.recording_locations.roots() if self.recording_locations else [self.recordings_root]
            if folder.name == ".." or folder.parent not in values["$roots"]:
                return None
            if folder not in values:
                values[folder] = self._recording(folder / "meta.json")
            return values[folder]
        if os.name == "nt" and snapshot:
            # Never import or retry a neighbouring recording based on the display heuristic.
            def exact_start(value):
                # datetime truncates the seventh fractional digit written by DateTimeOffset.
                if moment := _date(value):
                    tick = re.search(r"\.\d{6}(\d)", str(value))
                    return moment, tick[1] if tick else "0"

            started = exact_start(snapshot.get("physical_started_at") or snapshot.get("started_at"))
            if not started:
                return None
            matches = [item for item in self._recordings() if exact_start(item["started_at"]) == started
                       and Path(item["dir"]).resolve() == Path(item["dir"])]
            return matches[0] if len(matches) == 1 else None
        if not self._recordings():
            return None
        times = [stamp for field in ("journal", "frames", "meeting_chat")
                 for item in self._meeting_items(field, meeting_id) if (stamp := self._item_time(item))]
        return self._match_recording(times, str(snapshot.get("started_at") or ""))

    @staticmethod
    def _capture_fields(snapshot: dict, recording: dict | None) -> dict:
        started = str(snapshot.get("started_at") or (recording or {}).get("started_at") or "")
        ended = str(
            (recording or {}).get("ended_at")
            or snapshot.get("latest_at")
            or snapshot.get("updated_at")
            or ""
        )
        duration = int((recording or {}).get("duration_seconds") or 0)
        if snapshot.get("explicit_boundary"):
            interval = snapshot.get("logical_interval") or {}
            started = interval.get("start") or snapshot.get("interval_start") or started
            ended = (interval.get("end") or snapshot.get("interval_end")
                     or snapshot.get("latest_at") or snapshot.get("updated_at") or started)
            duration = 0
        if not duration and (start_time := _date(started)) and (end_time := _date(ended)):
            duration = max(0, int((end_time - start_time).total_seconds()))
        return {
            "started_at": started,
            "ended_at": ended,
            "duration_seconds": duration,
            "recording_trigger": (recording or {}).get("meta", {}).get("trigger") or snapshot.get("recording_trigger", ""),
            "stop_reason": (recording or {}).get("meta", {}).get("stop_reason", ""),
            "countdown_elapsed_seconds": (recording or {}).get("meta", {}).get("countdown_elapsed_seconds"),
            "capture_problems": list((recording or {}).get("meta", {}).get("capture_problems") or []),
            "recording_dir": (recording or {}).get("dir") or str(snapshot.get("recording_dir") or ""),
            "recording_discarded": bool(snapshot.get("recording_dir") and not Path(snapshot["recording_dir"]).exists()),
        }

    @_shared_indexes
    def detail(self, meeting_id: str) -> dict | None:
        meeting_id = _safe(meeting_id)
        snapshot = _json(self.archive_root / meeting_id / "meeting.json", {})
        if not snapshot and self.silence_handled(meeting_id):
            return None
        participant_context = _json(
            self.archive_root / meeting_id / "participants.json", {}
        )
        participants = (
            list(participant_context.get("participants") or [])
            if isinstance(participant_context, dict)
            else []
        )
        backfill = []
        if participants and participant_context.get("source") in {"calendar_backfill", "recorder"}:
            backfill, participants = participants, []
        journal = self._meeting_items("journal", meeting_id)
        frames = self._meeting_items("frames", meeting_id)
        chat = self._meeting_items("meeting_chat", meeting_id)
        if not snapshot and not journal and not frames and not chat:
            for candidate in self._recordings():
                candidate_id = "recording-" + hashlib.sha1(
                    candidate["folder"].encode("utf-8")
                ).hexdigest()[:16]
                if candidate_id != meeting_id:
                    continue
                return self._library_detail({
                    "meeting_id": meeting_id,
                    "title": self._recording_title(candidate),
                    "status": "recording_only",
                    "started_at": candidate["started_at"],
                    "ended_at": candidate["ended_at"],
                    "duration_seconds": candidate["duration_seconds"],
                    "recording_trigger": candidate["meta"].get("trigger", ""),
                    "stop_reason": candidate["meta"].get("stop_reason", ""),
                    "countdown_elapsed_seconds": candidate["meta"].get("countdown_elapsed_seconds"),
                    "capture_problems": list(candidate["meta"].get("capture_problems") or []),
                    "recording_dir": candidate["dir"],
                    "audio_file": self._audio_file(candidate),
                    "transcript": [], "journal": [], "frames": [], "meeting_chat": [],
                    "participants": participants,
                    "report": {},
                })
            return None
        recording = self._meeting_recording(snapshot, meeting_id)
        title = self._best_title(snapshot, frames, recording)
        # A stored "translation" repeating its own source is dropped on read (MEETONTRACK-64).
        segments = [{key: value for key, value in segment.items() if key != "translation_en"}
                    if echoes(segment.get("text"), segment.get("translation_en")) else segment
                    for segment in snapshot.get("segments") or []]
        if snapshot.get("explicit_boundary"):
            title = snapshot.get("meeting") or title
        report_dir = self.reports_root / meeting_id
        report_meta = _json(report_dir / "report.json", {})
        result = {
            "meeting_id": meeting_id,
            "title": title,
            "status": str(snapshot.get("status") or "finished"),
            **self._capture_fields(snapshot, recording),
            "audio_file": self._audio_file(recording),
            "transcript": segments,
            "speaker_names": snapshot.get("speaker_names", {}),
            "capture_warnings": list(snapshot.get("capture_warnings") or []),
            # MEETONTRACK-321: filter before deduplication, but sign the original journal below.
            "journal": collapse_links(sorted(journal, key=lambda i: str(i.get("created_at") or "")), merge_names=False,
                                      final_segments=segments if snapshot.get("final_transcript") else None),
            "frames": sorted(frames, key=lambda i: str(i.get("captured_at") or "")),
            "meeting_chat": sorted(chat, key=lambda i: str(i.get("captured_at") or "")),
            "fact_checks": sorted((i for i in self.fact_checks if str(i.get("meeting_id")) == meeting_id),
                                  key=lambda i: str(i.get("created_at") or "")),
            "participants": participants,
            "report": report_meta,
        }
        for field in ("physical_meeting_id", "physical_started_at", "logical_interval", "audio_range", "explicit_boundary",
                      "final_transcript", "speaker_review", "remote_attendees"):
            if field in snapshot:
                result[field] = snapshot[field]
        # Sign saved inputs before inference, spelling cleanup or library titles.
        saved = {key: snapshot.get(key) for key in ("meeting", "segments", "speaker_names", "speaker_revision",
                                                    "capture_warnings", "remote_attendees", "logical_interval")}
        if me := recorder_names(result["recording_dir"])[0]:
            saved["me"] = me
        result["raw_signature"] = _digest([
            saved, frames, _report_journal(journal), chat, participants,
            [item for item in result["fact_checks"] if item.get("status") != "checking"],
        ])
        result["final_wait"] = self._final_wait(
            result if snapshot else {}, result["ended_at"], report_meta, (recording or {}).get("meta"),
            _json(self.archive_root / meeting_id / FINAL_RETRIES, {}))
        annotated = self.annotate_speakers({**result, "segments": segments}, canonical=snapshot)
        annotated["fact_checks"] = with_speakers(annotated["fact_checks"], annotated["segments"])  # corrections reach rows
        # Names spelled as the meeting knows them (MEETONTRACK-218); each line keeps original_text.
        annotated["transcript"] = respell_segments(annotated, annotated.pop("segments"), self.glossary)
        detail = self._library_detail(annotated)
        if backfill:
            detail["display_participants"] = backfill
        return detail

    def _final_wait_from(self) -> datetime:
        """Meetings that ended before this are history the final-transcript warning stays quiet
        about past the delivery window: those still inside it when MEETONTRACK-118 first ran."""
        return self._final_wait_since - timedelta(days=self.delivery_retry_days)

    def _final_wait(self, snapshot: dict, ended: str, report: dict | None = None,
                    recording_meta: dict | None = None, retries: dict | None = None) -> dict | None:
        """A finished meeting whose report waits for the recorder's final transcript (MEETONTRACK-94).

        Past the delivery window only while its report never went out (MEETONTRACK-118);
        history from before that change stays quiet. A recording the recorder found
        silent on every track never gets one: that is "no audio captured", a lost
        grant, not a wait (MEETONTRACK-189 P1-8).
        """
        finished = _date(ended)
        if not snapshot or snapshot.get("final_transcript") or snapshot.get("status") != "finished" or not finished:
            return None
        waited = (datetime.now().astimezone() - finished).total_seconds()
        if waited > self.delivery_retry_days * 86400 and (
                finished < self._final_wait_from() or (report or {}).get("delivery_started_at")):
            return None
        if snapshot.get("recording_discarded"):
            # There is no input for a retry. Only live words can be awaiting a final transcript.
            if not _has_words(snapshot) or _went(report or {}):
                return None
            return {"state": "missing", "reason": "final_transcript"}
        meta = recording_meta if isinstance(recording_meta, dict) else {}
        failure = str(meta.get("transcription_failed") or "")
        # No speech, or nothing captured for a reason nobody can fix: not an
        # undelivered report, so nothing to show (MEETONTRACK-189 step 7).
        if failure.startswith("No speech"):
            return None
        if failure.startswith("no_audio_captured"):
            permission = self._capture_permission(meta)
            return {"state": "missing", "reason": "capture_permission", "permission": permission} if permission else None
        if (not failure and meta.get("meeting_id") and snapshot.get("recording_dir")
                and _empty_final(Path(snapshot["recording_dir"]), meta["meeting_id"])):
            return None
        if (os.name == "nt" and snapshot.get("recording_dir")
                and (Path(snapshot["recording_dir"]) / "transcribe.off").is_file()):
            return None
        if waited < FINAL_WAIT_ATTENTION_SECONDS:
            return {"state": "waiting", "reason": "final_transcript"}
        if os.name == "nt":
            folder = Path(snapshot.get("recording_dir") or "")
            root = self.recording_locations.roots()[0] if self.recording_locations else self.recordings_root
            if (not meta or folder.parent != root or folder.resolve() != folder or folder.name.startswith((".", "-"))
                    or (folder / "transcript.json").exists()):
                return {"state": "missing", "reason": "final_transcript"}
        spent = self._final_retries_spent(retries, datetime.now().astimezone())
        deferred = meta.get("transcription_deferred")
        if (os.name == "nt" or spent) and isinstance(deferred, dict) and deferred.get("kind") == "needs_choice":
            return {"state": "missing", "reason": "needs_choice"}
        if not spent:
            return {"state": "retrying", "reason": "final_transcript"}
        return {"state": "missing", "reason": "final_transcript"}

    @staticmethod
    def _capture_permission(meta: dict) -> str | None:
        """Which grant a silent recording lacked, when the recorder knows it."""
        if meta.get("far_end_cause") == "system_audio_permission":
            return "call_audio"
        if meta.get("mic_start") == "denied":
            return "microphone"
        return None

    @staticmethod
    def _final_retry_due(retries: dict | None, now: datetime) -> bool:
        attempts = int((retries or {}).get("attempts") or 0)
        if attempts >= AUTO_ATTEMPTS:
            return False
        last = _date(str((retries or {}).get("last_at") or ""))
        return not attempts or not last or now >= last + timedelta(minutes=FINAL_RETRY_BACKOFF_MINUTES[attempts - 1])

    @staticmethod
    def _final_retries_spent(retries: dict | None, now: datetime) -> bool:
        attempts = int((retries or {}).get("attempts") or 0)
        last = _date(str((retries or {}).get("last_at") or ""))
        return attempts >= AUTO_ATTEMPTS and (
            not last or now >= last + timedelta(minutes=FINAL_RETRY_BACKOFF_MINUTES[AUTO_ATTEMPTS - 1]))

    @_shared_indexes
    def final_retries_due(self) -> list[tuple[str, Path]]:
        """(meeting id, recording folder) whose final transcript should be made again now.

        The caller records whether the recorder accepted the request.
        Never during a recording: the transcription would compete with it.
        """
        if self._capture_active():
            return []
        if os.name == "nt":
            config = _json(self.config_root / "config.json", {})
            if isinstance(config, dict):
                stt = config.get("stt")
                settings = _digest([stt.get("choice") if isinstance(stt, dict) else None,
                                    config.get("transcription"), config.get("cloud_account")])
                if settings != self._final_retry_settings:
                    self._final_refused_until.clear()
                    self._final_retry_settings = settings
            clock = time.monotonic()
            self._final_refused_until = {mid: until for mid, until in self._final_refused_until.items() if until > clock}
        now = datetime.now().astimezone()
        due = []
        for path in sorted(self._meeting_paths()):
            if path.parent.name in self._final_refused_until:
                continue
            try:
                snapshot = self._final_header(path)
            except Exception as exc:
                print(f"recording folder recovery failed for {path.parent.name}: {type(exc).__name__}", flush=True)
                continue
            if (snapshot.get("final_transcript")
                    or snapshot.get("status") != "finished" or not snapshot.get("recording_dir")):
                continue  # Cheap checks first: the full detail reads every index.
            retries_path = path.parent / FINAL_RETRIES
            retries = _json(retries_path, {})
            if not self._final_retry_due(retries, now):
                continue
            folder = Path(str(snapshot["recording_dir"]))
            # A transcript the recorder wrote but the archive has not imported
            # yet must never be cleared by `--again`.
            if (folder / "transcript.json").exists() or not (folder / "meta.json").is_file():
                continue
            wait = (self.detail(path.parent.name) or {}).get("final_wait") or {}
            # Windows rechecks the plan without charging an attempt until it is usable.
            if wait.get("state") == "retrying" or (os.name == "nt" and wait.get("reason") == "needs_choice"):
                due.append((path.parent.name, folder))
        return due

    def note_final_retry(self, meeting_id: str, *, accepted: bool = True) -> None:
        """Only a started transcription spends an attempt."""
        if not accepted:
            self._final_refused_until[meeting_id] = time.monotonic() + 30 * 60
            return
        path = self.archive_root / _safe(meeting_id) / FINAL_RETRIES
        retries = _json(path, {})
        _atomic_json(path, {"attempts": int((retries if isinstance(retries, dict) else {}).get("attempts") or 0) + 1,
                            "last_at": datetime.now().astimezone().isoformat(timespec="seconds")})

    def _library_detail(self, detail: dict) -> dict:
        detail["source_title"] = detail["title"]
        preferences = _json(self.archive_root / _safe(detail["meeting_id"]) / "library.json", {})
        if isinstance(preferences, dict) and preferences.get("title"):
            detail["title"] = str(preferences["title"])[:200]
        elif app := default_app(detail["source_title"]):
            detail["title"] = self._app_title(app, detail)
        journal = detail.get("journal", [])
        points = [self._brief_line(item.get("text")) for item in journal
                  if item.get("category") in {"FACT", "DECISION", "COMMITMENT"}]
        questions = [self._brief_line(item.get("text")) for item in journal
                     if item.get("category") in {"ASK", "OPEN_QUESTION", "INCOMING_QUESTION"}
                     and item.get("status") not in {"resolved", "closed"}]
        transcript = detail.get("transcript", [])
        report = detail.get("report") or {}
        active = detail.get("status") in {"recording", "loading", "overloaded"}
        detail["audio_gap"] = None if active else self._audio_gap(detail)
        # Drive copies recorded by delivery (Google Drive API uploads only; rclone/local copies have none).
        detail["drive_links"] = {
            key.removeprefix("drive_"): report[key] for key in ("drive_folder_url", "drive_pdf_url", "drive_html_url")
            if isinstance(report.get(key), str) and urlparse(report[key]).scheme == "https"
            and urlparse(report[key]).netloc in {"drive.google.com", "docs.google.com"}
        }
        failure = _json(self.reports_root / _safe(detail["meeting_id"]) / REPORT_FAILURE, None)
        detail["report_failure"] = failure if isinstance(failure, dict) else None
        detail["library_status"] = ("recording" if active
                                    else "report_ready" if report.get("html")
                                    else "analysis_ready" if points else "transcript_ready" if transcript
                                    else "no_speech")
        detail["overview"] = {"points": list(dict.fromkeys(filter(None, points)))[:5],
                              "questions": list(dict.fromkeys(filter(None, questions)))[:8],
                              "insufficient": len(transcript) < 3 or detail.get("duration_seconds", 0) < 60}
        rewrite = preferences.get("rewrite") if isinstance(preferences, dict) else None
        if isinstance(rewrite, dict) and rewrite.get("source_signature") == self.source_signature(detail):
            detail["overview"].update({key: rewrite[key] for key in ("points", "questions", "model", "generated_at") if key in rewrite})
        # MEETONTRACK-324: use this row's data, never rebuild the report chain on each library poll.
        identity = detail["meeting_id"]
        after = self.after.read(identity)
        if after["summary"]:
            detail["overview"]["points"] = self.report_summary({**detail, "after_edits": after})
        elif not detail["overview"]["points"] and "raw_signature" in detail:
            directory = detail["recording_dir"]
            version = (detail["raw_signature"], directory, _mtime(Path(directory) / "summary.md") if directory else None)
            cached = self._library_summaries.get(identity)
            if not cached or cached[0] != version:
                cached = self._library_summaries[identity] = (version, self.report_summary(detail))
            detail["overview"]["points"] = cached[1].copy()
        return detail

    @staticmethod
    def _audio_gap(detail: dict) -> dict | None:
        """What part of a finished call lost the other side's audio, for a plain sentence."""
        begin, finish = _date(detail.get("started_at")), _date(detail.get("ended_at"))
        gaps = []  # A split call shares its recording's warnings: keep this part's own.
        for item in detail.get("capture_warnings") or []:
            start, end = _date(item.get("started_at")), _date(item.get("ended_at"))
            if not start or (finish and start >= finish) or (begin and end and end <= begin):
                continue
            returned = bool(end and (not finish or end < finish))
            start, end = max(start, begin) if begin else start, end if returned else finish
            gaps.append((start, end, returned))
        if not gaps:
            return None
        start, end, returned = gaps[-1]
        return {"started_at": gaps[0][0].isoformat(), "count": len(gaps),
                # Empty when the audio never came back before this meeting ended.
                "ended_at": end.isoformat() if returned else "",
                "seconds": sum(max(0, int((end - start).total_seconds())) for start, end, _ in gaps if end)}

    def rename_meeting(self, meeting_id: str, title: str) -> dict:
        title = str(title).strip()
        if not title or len(title) > 200 or str(meeting_id) != _safe(str(meeting_id)):
            raise ValueError("Use a meeting title between 1 and 200 characters")
        with self.lock:
            if self.detail(meeting_id) is None:
                raise ValueError("Meeting not found")
            path = self.archive_root / meeting_id / "library.json"
            preferences = _json(path, {})
            _atomic_json(path, {**preferences, "title": title})
            return self.detail(meeting_id)

    @staticmethod
    def _library_matches(detail: dict, query: str) -> bool:
        if not query:
            return True
        values = [detail.get("title", ""), detail.get("started_at", "")]
        for item in [*detail.get("transcript", []), *detail.get("journal", []),
                     *detail.get("meeting_chat", []), *detail.get("participants", []), *detail.get("display_participants", [])]:
            values.extend(str(item.get(key) or "") for key in ("text", "speaker", "sender", "name"))
        return any(query in str(value).casefold() for value in values)

    def local_target(self, meeting_id: str, kind: str) -> Path:
        if kind not in {"audio", "folder"} or meeting_id != _safe(meeting_id):
            raise ValueError("Invalid local action")
        detail = self.detail(meeting_id)
        if detail is None:
            raise ValueError("Meeting not found")
        value = detail.get("audio_file") if kind == "audio" else detail.get("recording_dir") or str(self.archive_root / meeting_id)
        if not value: raise ValueError("Local file is unavailable")
        target = Path(value).resolve()
        roots = self.recording_locations.roots() if self.recording_locations else [self.recordings_root]
        roots = [*roots, self.archive_root, self.reports_root]
        if not target.exists() or not any(target.is_relative_to(Path(root).resolve()) for root in roots):
            raise ValueError("Local file is outside meeting storage or unavailable")
        if kind == "audio" and (not target.is_file() or target.suffix.lower() not in {".wav", ".m4a", ".mp3", ".caf", ".flac", ".ogg"}):
            raise ValueError("Only audio recordings can be opened")
        if kind == "folder" and (not target.is_dir() or target.suffix.lower() == ".app"):
            raise ValueError("Only meeting folders can be opened")
        return target

    @staticmethod
    def _dedupe_items(items: list[dict], time_key: str) -> list[dict]:
        result: list[dict] = []
        seen: set[str] = set()
        for item in sorted(items, key=lambda value: str(value.get(time_key) or "")):
            identity = str(item.get("id") or "")
            if not identity:
                identity = hashlib.sha1(
                    json.dumps(item, ensure_ascii=False, sort_keys=True).encode("utf-8")
                ).hexdigest()
            if identity in seen:
                continue
            seen.add(identity)
            result.append(item)
        return result

    @_shared_indexes
    def _continuous_chain(self, target: dict, max_gap_seconds: int = 90) -> list[dict]:
        """Match chunk headers first. Only the selected chunks need full transcripts."""
        if target.get("explicit_boundary"):
            return [target]
        candidates: list[dict] = []
        target_title = str(target.get("source_title", target.get("title")) or "").strip().casefold()
        around = _date(str(target.get("started_at") or ""))
        for meeting_id in self._known_ids():
            # Building every meeting to compare its start took 17 s per check on 146 calls and
            # held reports back for most of an hour (MEETONTRACK-287).
            # ponytail: chunks of one call start within a day of each other.
            header = self._meeting_header(self.archive_root / _safe(meeting_id) / "meeting.json")
            if header.get("explicit_boundary"):
                continue
            started = _date(header.get("started_at"))
            if (around and started and around.tzinfo and started.tzinfo
                    and abs((started - around).total_seconds()) > 86400):
                continue
            recording = self._meeting_recording(header, meeting_id)
            if not recording and not header.get("recording_dir"):
                continue
            title = self._best_title(header, self._meeting_items("frames", meeting_id), recording)
            if title.strip().casefold() != target_title:
                continue
            capture = self._capture_fields(header, recording)
            if _date(capture["started_at"]):
                candidates.append({"meeting_id": meeting_id, **capture, "final_transcript": header.get("final_transcript")})
        candidates.sort(key=lambda value: str(value.get("started_at") or ""))
        index = next(
            (
                position for position, item in enumerate(candidates)
                if item.get("meeting_id") == target.get("meeting_id")
            ),
            None,
        )
        if index is None:
            return [target]
        first = index
        while first > 0:
            previous = candidates[first - 1]
            current = candidates[first]
            previous_end = _date(str(previous.get("ended_at") or ""))
            current_start = _date(str(current.get("started_at") or ""))
            if not previous_end or not current_start:
                break
            gap = (current_start - previous_end).total_seconds()
            if gap < 0 or gap > max_gap_seconds:
                break
            first -= 1
        last = index
        while last + 1 < len(candidates):
            current = candidates[last]
            following = candidates[last + 1]
            current_end = _date(str(current.get("ended_at") or ""))
            following_start = _date(str(following.get("started_at") or ""))
            if not current_end or not following_start:
                break
            gap = (following_start - current_end).total_seconds()
            if gap < 0 or gap > max_gap_seconds:
                break
            last += 1
        return candidates[first:last + 1]

    @_shared_indexes
    def after_detail(self, meeting_id: str):
        detail = self.report_detail(meeting_id)
        return detail, self._ready_for_delivery(detail) if detail else False

    @_shared_indexes
    def report_detail(self, meeting_id: str) -> dict | None:
        """Build one report payload from all contiguous recorder chunks."""
        target = self.detail(meeting_id)
        if not target:
            return None
        chain = [target if item["meeting_id"] == meeting_id else self.detail(item["meeting_id"])
                 for item in self._continuous_chain(target)]
        if not all(chain):
            return None
        canonical = dict(chain[-1])
        canonical.pop("display_participants", None)
        canonical["started_at"] = chain[0].get("started_at", "")
        canonical["ended_at"] = chain[-1].get("ended_at", "")
        start = _date(str(canonical["started_at"] or ""))
        end = _date(str(canonical["ended_at"] or ""))
        canonical["duration_seconds"] = (
            max(0, int((end - start).total_seconds()))
            if start and end else sum(int(item.get("duration_seconds") or 0) for item in chain)
        )
        canonical["transcript"] = self._dedupe_items(
            [entry for item in chain for entry in item.get("transcript", [])],
            "timestamp",
        )
        canonical["journal"] = collapse_links(self._dedupe_items(
            [entry for item in chain for entry in item.get("journal", [])],
            "created_at",
        ), merge_names=False)
        canonical["frames"] = self._dedupe_items(
            [entry for item in chain for entry in item.get("frames", [])],
            "captured_at",
        )
        canonical["meeting_chat"] = self._dedupe_items(
            [entry for item in chain for entry in item.get("meeting_chat", [])],
            "captured_at",
        )
        canonical["fact_checks"] = self._dedupe_items(
            [entry for item in chain for entry in item.get("fact_checks", [])],
            "created_at",
        )
        participants: list[dict] = []
        participant_names: set[str] = set()
        for item in chain:
            for participant in item.get("participants", []):
                name = str(participant.get("name") or "").strip().casefold()
                if name and name not in participant_names:
                    participant_names.add(name)
                    participants.append(participant)
        canonical["participants"] = participants
        if len(chain) > 1:
            canonical["remote_attendees"] = list(dict.fromkeys(
                name for item in chain for name in item.get("remote_attendees") or []))
            canonical["capture_warnings"] = [w for item in chain for w in item.get("capture_warnings") or []]
            canonical["capture_problems"] = list(dict.fromkeys(
                code for item in chain for code in item.get("capture_problems") or [] if isinstance(code, str)))
            # The existing warnings say a track was absent for the entire call.
            canonical["whole_call_capture_problems"] = [
                code for code in canonical["capture_problems"]
                if all(code in (item.get("capture_problems") or []) for item in chain)]
            canonical["recording_dirs"] = [item.get("recording_dir") for item in chain]
        canonical["source_meeting_ids"] = [item["meeting_id"] for item in chain]
        # Read with the very text above: a final import racing this read cannot
        # pair a final mark with live text (MEETONTRACK-94).
        canonical["all_final"] = all(item.get("final_transcript") for item in chain)
        if canonical.get("explicit_boundary"):
            canonical["audio_file"] = ""
            canonical["audio_note"] = "Original continuous recording is local only; this meeting uses the indicated audio range."
        # The person's edits after the call: what the screen shows is what is sent (MEETONTRACK-163).
        after = self.after.read(canonical["meeting_id"])
        removed = set(after["removed"])
        canonical["removed_journal"] = [item for item in canonical["journal"]
                                        if f"journal:{item.get('id')}" in removed]
        canonical["journal"] = [item for item in canonical["journal"] if f"journal:{item.get('id')}" not in removed]
        canonical["fact_checks"] = [item for item in canonical["fact_checks"] if f"fact:{item.get('id')}" not in removed]
        canonical["after_edits"] = {key: after[key] for key in ("summary", "next_steps", "removed") if after[key]}
        canonical["raw_signature"] = _digest([[item.get("raw_signature") for item in chain], canonical["after_edits"]])
        path = self.reports_root / canonical["meeting_id"] / "report.json"
        with self.lock:
            report = canonical["report"] = _json(path, {})
            if report and not _went(report):
                receipts = _json(path.with_name("delivery-receipts.json"), {})
                if isinstance(receipts, dict) and _went(receipts):
                    report.update(receipts)
            if _went(report) and not report.get("raw_signature"):
                # Adopt only inputs already present at print time.
                printed = _mtime(path.with_name("index.html")) or _mtime(path) or 0
                # The journal and fact files are shared by all meetings: their time says nothing about this one.
                inputs = []
                for item in chain:
                    inputs.append(self.archive_root / item["meeting_id"] / "meeting.json")
                    if directory := item.get("recording_dir"):
                        inputs.extend([Path(directory) / "transcript.json", Path(directory) / "speakers.json"])
                saved = [_mtime(source) or 0 for source in inputs] + [(after["changed_at"] or 0) * 1e9]
                saved += [at.timestamp() * 1e9 for item in canonical["fact_checks"]
                          if (at := _date(str(item.get("checked_at") or "")))]
                if max(saved) <= printed:
                    report["raw_signature"] = canonical["raw_signature"]
                    _atomic_json(path, report)
        self._name_zoom_host(canonical)
        canonical["_speech"] = self._speech(canonical["transcript"])
        if len(chain) > 1 and (app := default_app(canonical["source_title"])):
            # Use all chunks for the generated title, preserving an explicit rename.
            for chunk in reversed(chain):
                preferences = _json(self.archive_root / chunk["meeting_id"] / "library.json", {})
                if isinstance(preferences, dict) and preferences.get("title"):
                    canonical["title"] = chunk["title"]
                    break
            else:
                canonical["title"] = self._app_title(app, canonical)
        return canonical

    @staticmethod
    def _name_zoom_host(detail: dict) -> None:
        """Zoom on the web titles its tab "<host>'s Personal Meeting Room". With one unnamed far voice and a
        host who is not the user (the recorder's "me" name), that host names the voice (MEETONTRACK-197 d).

        The host may have sent someone else; the report says where the name came from."""
        hosts = {match.group(1).strip() for frame in detail.get("frames", [])
                 if (match := ZOOM_ROOM.match(str(frame.get("window_title") or "").replace("🔊", "").strip()))}
        far = [item for item in detail.get("transcript", []) if item.get("source") == "system"]
        if not detail.get("report"):
            far = guard_lost_audio(far, detail.get("capture_warnings"))
        if (len(hosts) != 1 or not far
                or any(item.get("speaker") or item.get("speaker_identity") == "unverified" for item in far)
                or len({item.get("voice_id") for item in far if item.get("voice_id")}) > 1):
            return
        host = hosts.pop()
        me, _ = recorder_names(detail.get("recording_dir"))
        mine = {me, (detail.get("speaker_names") or {}).get("self"),
                *(str(item.get("speaker") or "") for item in detail.get("transcript", [])
                      if item.get("source") == "microphone")}
        if any(name and name.split()[0].casefold() == host.split()[0].casefold() for name in mine):
            return
        detail["transcript"] = [{**item, "speaker": host, "speaker_confidence": "zoom-room-host"}
                                if item.get("source") == "system" else item for item in detail["transcript"]]

    @staticmethod
    def _audio_file(recording: dict | None) -> str:
        if not recording:
            return ""
        files = recording.get("meta", {}).get("files", {})
        candidates = list(dict.fromkeys(files.values())) if isinstance(files, dict) else []
        for candidate in candidates:
            path = Path(recording["dir"]) / str(candidate)
            if path.exists():
                return str(path)
        return ""

    @_shared_indexes
    def list_meetings(self, query: str = "") -> list[dict]:
        query = str(query).strip().casefold()[:200]
        # Process one transcript at a time, rather than retaining the entire library.
        ids = self._known_ids()
        for removed in self._library_summaries.keys() - ids:
            self._library_summaries.pop(removed, None)
        details = (self.detail(meeting_id) for meeting_id in ids)
        meetings = []
        matched_dirs = set()
        for detail in details:
            if not detail or self._short_automatic(detail):
                continue
            matched_dirs.add(detail.get("recording_dir"))
            if self._library_matches(detail, query):
                summary = self._summary(detail)
                cloud = _json(self.reports_root / detail["meeting_id"] / "cloud.json", {})
                if cloud:
                    summary["cloud_status"] = cloud.get("status")
                meetings.append(summary)
        # Keep raw recording-only sessions visible even when no transcript was captured.
        for recording in self._recordings():
            if self._short_automatic({**recording, "recording_trigger": recording["meta"].get("trigger", ""),
                                     "countdown_elapsed_seconds": recording["meta"].get("countdown_elapsed_seconds"),
                                     "stop_reason": recording["meta"].get("stop_reason", "")}):
                continue
            if recording["dir"] in matched_dirs:
                continue
            meeting_id = "recording-" + hashlib.sha1(
                recording["folder"].encode("utf-8")
            ).hexdigest()[:16]
            summary = {
                "meeting_id": meeting_id,
                "title": self._recording_title(recording),
                "status": "recording_only",
                "started_at": recording["started_at"],
                "ended_at": recording["ended_at"],
                "duration_seconds": recording["duration_seconds"],
                "transcript_count": 0,
                "journal_count": 0,
                "frame_count": len(list(Path(recording["dir"]).glob("screenshots/*.jpg"))),
                "chat_count": 0,
                "has_audio": bool(self._audio_file(recording)),
                "has_report": False,
                "drive_status": "",
                "mail_status": "",
                "telegram_status": "",
            }
            raw_detail = self.detail(meeting_id) if query else None
            summary = self._library_detail({**summary, "transcript": [], "journal": []})
            if self._library_matches(raw_detail or summary, query):
                summary.pop("transcript", None)
                summary.pop("journal", None)
                meetings.append(summary)
        return sorted(meetings, key=lambda item: item.get("started_at", ""), reverse=True)

    @staticmethod
    def _summary(detail: dict) -> dict:
        report = detail.get("report") or {}
        return {
            "meeting_id": detail["meeting_id"],
            "title": detail["title"],
            "library_status": detail.get("library_status", "transcript_ready"),
            "audio_gap": detail.get("audio_gap"),
            "report_failure": detail.get("report_failure"),
            "final_wait": detail.get("final_wait"),
            "speaker_review": detail.get("speaker_review"),
            "preview": (detail.get("overview", {}).get("points") or [""])[0],
            "status": detail["status"],
            "started_at": detail["started_at"],
            "ended_at": detail["ended_at"],
            "duration_seconds": detail["duration_seconds"],
            "transcript_count": len(detail["transcript"]),
            "journal_count": len(detail["journal"]),
            "frame_count": len(detail["frames"]),
            "chat_count": len(detail["meeting_chat"]),
            "has_audio": bool(detail["audio_file"]),
            "has_report": bool(report.get("html")),
            "drive_status": str(report.get("drive_status") or ""),
            "mail_status": str(report.get("mail_status") or ""),
            "telegram_status": str(report.get("telegram_status") or ""),
            **({"twenty_status": str(report["twenty_status"])} if report.get("twenty_status") else {}),
        }

    @staticmethod
    def _choose_frames(frames: list[dict], limit: int = 18) -> list[dict]:
        """MEETONTRACK-198: select illustrations only. All frames still supply names."""
        def captured(item):
            at = _date(item.get("captured_at"))
            return at.timestamp() if at else 0

        def spread(items, count):
            items.sort(key=captured)
            if count <= 0:
                return []
            if len(items) <= count:
                return items
            if count == 1:
                return items[-1:]
            times = [captured(item) for item in items]
            if not times[0] or times[-1] == times[0]:
                times = range(len(items))
            indexes = [0]
            for slot in range(1, count - 1):
                target = times[0] + (times[-1] - times[0]) * slot / (count - 1)
                available = range(indexes[-1] + 1, len(items) - count + slot + 1)
                indexes.append(min(available, key=lambda i: abs(times[i] - target)))
            return [items[i] for i in indexes] + items[-1:]

        slides, portraits, legacy = [], {}, []
        for item in sorted(frames, key=captured):
            kind = item.get("kind")
            path = Path(str(item.get("path") or ""))
            if kind == "discard" or not path.is_file():
                continue
            if kind not in ("shared", "participants"):
                legacy.append(item)
                continue

            preview, sharpness = None, 0
            if Image is not None:
                try:
                    with Image.open(path) as image:
                        image.draft("RGB", (480, 270))
                        sample = image.resize((480, 270)).convert("RGB")
                except (OSError, ValueError, Image.DecompressionBombError):
                    continue
                edges = sample.convert("L").filter(ImageFilter.FIND_EDGES)
                sharpness = ImageStat.Stat(edges.crop((1, 1, 479, 269))).var[0]
                if kind == "shared":
                    preview = sample.resize((64, 36))

            labels = item.get("participant_labels") or [item.get("speaker") or ""]
            names = frozenset(" ".join(label.casefold().split()) for label in labels if isinstance(label, str) and label.strip())
            if kind == "participants":
                if names not in portraits or sharpness >= portraits[names][0]:
                    portraits[names] = sharpness, item
                continue

            # A changed value matters even on visually identical slides. Ignore tile names and timers.
            lines = (" ".join(line.split()) for line in (item.get("visual_text") or "").splitlines())
            text = " ".join(line for line in lines if line and line.casefold() not in names
                            and not re.fullmatch(r"\d{1,2}:\d\d(?::\d\d)?", line))
            for i, (prior, picture, peak, _) in enumerate(slides):
                lost_focus = sharpness < peak / 2
                if preview is None or (text != prior and not (lost_focus and not text)):
                    continue
                # The last view of a drawing stays. A local threshold would repeat a slide for every camera tile.
                if max(ImageStat.Stat(ImageChops.difference(preview, picture)).mean) > 3:
                    continue
                # Prefer the last view unless it lost focus. Compare against the sharpest, not a gradual blur.
                if not lost_focus:
                    slides[i] = text, picture, max(peak, sharpness), item
                break
            else:
                slides.append((text, preview, sharpness, item))

        shared = spread([item for _, _, _, item in slides], limit)
        if len(shared) < len(slides):
            print(f"report frame cap {limit}: omitted {len(slides) - len(shared)} of {len(slides)} distinct shared frames",
                  flush=True)
        if not slides and not portraits and len(legacy) > limit:
            # The rule reports were printed with before frames had a kind: their files are numbered by it.
            return [legacy[i] for i in sorted({round(n * (len(legacy) - 1) / (limit - 1)) for n in range(limit)})]
        others = legacy + [item for _, item in portraits.values()]
        return sorted(shared + spread(others, limit - len(shared)), key=captured)

    def report_gate(self, meeting_id: str) -> threading.Lock:
        with self.lock:
            return self._report_gates.setdefault(_safe(str(meeting_id)), threading.Lock())

    def generate_report(self, meeting_id: str, *, deliver: bool = True, on_request: bool = False) -> dict:
        """Create (and send) a report; Chrome printing never holds the archive lock.

        One job per report folder: chunks of one call share the last chunk's folder.
        """
        identity = self.report_identity(meeting_id)
        with self.report_gate(identity):
            try:
                meta = self._generate_report(meeting_id, deliver=deliver, on_request=on_request)
            except ValueError:
                raise
            except Exception as exc:
                self._record_report_failure(identity, exc)
                raise
            if self.after_report:
                try:
                    self.after_report(_safe(str(meta.get("meeting_id") or identity)))
                except Exception:  # a copy elsewhere never fails the report
                    traceback.print_exc()
            if meta.get("pdf_error"):
                # Saved (and sent) as HTML: the PDF is still missing, shown and retried.
                error = ReportPdfError(meta["pdf_error"])
                self._record_report_failure(identity, error, fallback="html")
                raise error
            for folder in {identity, _safe(str(meta.get("meeting_id") or identity))}:
                (self.reports_root / folder / REPORT_FAILURE).unlink(missing_ok=True)
            meta.pop("meeting_id", None)
            return meta

    def _record_report_failure(self, meeting_id: str, exc: Exception, fallback: str = "") -> None:
        path = self.reports_root / _safe(str(meeting_id)) / REPORT_FAILURE
        if self.report_failed and not fallback:  # HTML ready without a PDF still counts as a report.
            self.report_failed()
        try:
            previous = _json(path, {})
            attempts = int(previous.get("attempts") or 0) if isinstance(previous, dict) else 0
            private_dir(path.parent)
            _atomic_json(path, {"reason": "pdf" if isinstance(exc, ReportPdfError) else "other",
                                "message": str(exc)[:300], "attempts": attempts + 1,
                                **({"fallback": fallback} if fallback else {}),
                                "failed_at": datetime.now().astimezone().isoformat(timespec="seconds")})
        except Exception as error:  # The original failure is what the caller reports.
            print(f"report failure marker not saved: {type(error).__name__}", flush=True)

    def _memo_check(self, meeting_id: str, on_request: bool) -> dict | None:
        """Run the memo check once per meeting, when its final transcript is ready (MEETONTRACK-163).

        Only inside the delivery window: an old meeting or a report made on request is stored as
        NOT_CHECKED, with no AI run and no plan read (the report button, a recreate or a speaker
        rename on a meeting delivered before this release included).
        Any stored outcome, failed included, is final. A report.json on disk gets the result at
        once; with none yet, the caller hands it to the first full meta (never a half report).
        """
        if self.memo_checker is None:
            return None
        with self.lock:
            detail = self.report_detail(meeting_id)
            report = (detail or {}).get("report") or {}
            if not detail or "memo_check" in report:
                return None
            on_request = on_request or bool(report.get("delivery_on_request"))
            if not on_request and not self._ready_for_delivery(detail):
                return None  # a live or unfinished call is never marked: it may still be checked
            recent = not on_request and self._in_delivery_window(detail)
        if not recent:
            result = dict(NOT_CHECKED)
        else:
            try:
                result = self.memo_checker(detail)  # the AI call runs outside the archive lock
            except Exception as exc:  # noqa: BLE001 - the check never holds the report back
                print(f"memo check {detail['meeting_id']}: {type(exc).__name__}", flush=True)
                return None
        if result is None:
            return None
        with self.lock:
            if result.get("incoming") or result.get("general"):
                # The final check wrote the journal during this history pass (MEETONTRACK-194).
                indexes = getattr(self._index_state, "values", {})
                for key in ("journal.json", "$journal", "$by_id:journal"):
                    indexes.pop(key, None)
            path = self.reports_root / detail["meeting_id"] / "report.json"
            stored = _json(path, None)
            if isinstance(stored, dict):
                result = stored.setdefault("memo_check", result)
                _atomic_json(path, stored)
        return result

    def _generate_report(self, meeting_id: str, *, deliver: bool, on_request: bool) -> dict:
        memo_check = self._memo_check(meeting_id, on_request)
        for attempt in range(3):
            with self.lock:
                detail = self.report_detail(meeting_id)
                if detail is None:
                    raise ValueError("Встреча не найдена")
                if memo_check is not None and isinstance(detail.get("report"), dict):
                    detail["report"].setdefault("memo_check", memo_check)  # _report_meta keeps it
                if not detail["transcript"] and not detail["journal"] and not detail["frames"]:
                    raise ValueError("Для этой записи пока нет стенограммы, заметок или кадров")
                source_signature = self.source_signature(detail)

            report_dir = self.reports_root / detail["meeting_id"]
            assets = report_dir / "assets"
            private_dir(assets)
            for old in assets.glob("*.jpg"):
                old.unlink()
            selected_frames = self._choose_frames(detail["frames"])
            rendered_frames: list[dict] = []
            for index, frame in enumerate(selected_frames, start=1):
                source = Path(str(frame.get("path") or ""))
                target = assets / f"frame-{index:02d}.jpg"
                image = None
                if Image is not None:
                    try:
                        image = Image.open(source)
                    except (OSError, ValueError, Image.DecompressionBombError):
                        pass  # Older archives can contain images Pillow cannot open.
                if image is None:
                    shutil.copy2(source, target)
                else:
                    with image:
                        if max(image.size) <= 1600 and source.stat().st_size <= REPORT_FRAME_BYTES:
                            shutil.copy2(source, target)
                        else:
                            image.thumbnail((1600, 1600))
                            image.save(target, quality=85)
                            while target.stat().st_size > REPORT_FRAME_BYTES:
                                image.thumbnail((image.width * 4 // 5, image.height * 4 // 5))
                                image.save(target, quality=85)
                target.chmod(0o600)
                rendered_frames.append({**frame, "asset": f"assets/{target.name}"})
            document = self._report_html(detail, rendered_frames)
            html_path = report_dir / "index.html"
            html_path.write_text(document, encoding="utf-8")
            html_path.chmod(0o600)
            pdf_path = report_dir / "meeting-report.pdf"
            printed = report_dir / "meeting-report.next.pdf"
            standalone = report_dir / STANDALONE_REPORT
            pdf_error: ReportPdfError | None = None
            try:
                self._print_pdf(html_path, printed)
            except ReportPdfError as exc:
                # MEETONTRACK-120: no PDF (no Chrome/Edge, or it failed) must not lose
                # the report. A current PDF already on disk stays as it is; otherwise
                # the report is kept and sent as one self-contained HTML file.
                if self._report_current(detail["meeting_id"]):
                    raise
                pdf_error = exc

            with self.lock:
                fresh = self.report_detail(meeting_id)
                current = not fresh or (fresh.get("raw_signature") == detail.get("raw_signature")
                                        and self.source_signature(fresh) == source_signature)
                if not current and attempt < 2:
                    printed.unlink(missing_ok=True)
                    continue  # The meeting changed while Chrome printed: print the new text.
                if pdf_error:
                    pdf_path.unlink(missing_ok=True)  # It shows older text: never send it.
                    self._write_standalone_html(html_path, standalone)
                else:
                    printed.replace(pdf_path)
                    pdf_path.chmod(0o600)
                    standalone.unlink(missing_ok=True)
                meta, previous_report, previous_delivery = self._report_meta(detail, report_dir, html_path,
                                                            None if pdf_error else pdf_path,
                                                            selected_frames, source_signature,
                                                            deliver=deliver, on_request=on_request,
                                                            pdf_error=str(pdf_error or ""))
                ready = self._ready_for_delivery(detail)
                identity = detail["meeting_id"]
                if ready and not meta.get("ready_at"):
                    # One time source with the gate: AfterState's clock (MEETONTRACK-163).
                    meta["ready_at"] = datetime.fromtimestamp(self.after.clock()).astimezone().isoformat()
                ready_at = _date(str(meta.get("ready_at") or ""))
                ready_epoch = ready_at.timestamp() if ready_at else None
                # Reprinting while a channel is backing off must not send early or reset its counter.
                drive_only = False
                if deliver and not previous_report.get("delivery_on_request") and previous_report:
                    settings = _json(self.config_root / "delivery.json", {})
                    if _delivery_pending(previous_report, settings):
                        if not _retry_due(meta, datetime.now().astimezone()):
                            # Drive could not attempt an upload until the first PDF became available.
                            drive_only = bool(previous_report.get("pdf_error") and not pdf_error
                                              and delivery_enabled(settings, "drive"))
                            deliver = drive_only
                    elif previous_report.get("drive_status") == "uploaded" and previous_delivery.get("drive_status") == "pending":
                        # A revised Drive copy starts its own retries after a completed delivery.
                        for key in DELIVERY_TIMING:
                            meta.pop(key, None)
                # Never send text older than what is on disk now (the last print attempt keeps it).
                # The gate check and the "sending" mark in one step: a Hold after it answers "sending".
                taken = (self.after.begin_send(identity, ready_epoch)
                         if deliver and not meta.get("delivery_on_request") and ready and current else None)
                sending = taken is not None
                if ready and not sending and not self.after.gate(identity, ready_epoch)["open"]:
                    self.after.blocked(identity, ready_epoch)
                # ponytail: sending holds the archive lock (settings and the Google
                # profile must not change mid-send); a slow Drive upload still blocks it.
                try:
                    if sending:
                        self.after.cancel(identity)
                        try:
                            delivery = self.deliver(detail, meta, previous=previous_delivery,
                                                    **({"channels": {"drive"}} if drive_only else {}))
                        except Exception as exc:
                            self._record_retry_error(report_dir / "report.json", datetime.now().astimezone(), exc)
                            raise
                    elif deliver and not meta.get("delivery_on_request"):
                        # "unknown" (a send whose outcome was lost) stays: only the person resends it.
                        delivery = {
                            "drive_status": (
                                "uploaded" if previous_report.get("drive_status") == "uploaded"
                                else "waiting_for_end"
                            ),
                            "mail_status": (
                                previous_report["mail_status"] if previous_report.get("mail_status") in {"sent", "unknown"}
                                else "waiting_for_end"
                            ),
                            "telegram_status": (
                                previous_report["telegram_status"]
                                if previous_report.get("telegram_status") in {"sent", "unknown"}
                                else "waiting_for_end"
                            ),
                            **{key: previous_report[key] for key in TWENTY_OUTCOME if key in previous_report},
                        }
                        if "twenty_status" not in delivery and delivery_enabled(
                                _json(self.config_root / "delivery.json", {}), "twenty"):
                            delivery["twenty_status"] = "waiting_for_end"  # a held report is never a CRM failure
                    else:
                        # Nothing is sent: the earlier outcome stays as it was, with
                        # its dates, so expiry and auto-close still apply (MEETONTRACK-99).
                        delivery = {key: previous_delivery[key] for key in DELIVERY_OUTCOME if key in previous_delivery}
                        if delivery.get("drive_status") in {None, "not_configured", "waiting_for_end"}:
                            delivery["drive_status"] = "pending"  # A finished call no longer waits for its end.
                        for key in ("mail_status", "telegram_status", "twenty_status"):
                            if delivery.get(key) == "waiting_for_end" and meta.get("delivery_on_request"):
                                delivery[key] = "pending"
                    meta.update(delivery)
                    checked_at = datetime.now().astimezone()
                    # The retry window runs from the first send; older reports have no
                    # such date, so a report that already had an outcome keeps its own.
                    started = previous_delivery.get("delivery_started_at") or (
                        previous_report.get("generated_at") if any(
                            previous_report.get(key) not in {None, "not_configured", "pending", "waiting_for_end"}
                            for key in ("drive_status", "mail_status", "telegram_status", "twenty_status")) else None)
                    # A send past the window is the person's own request ("Create the report
                    # again"): it starts a new window, so its failure is retried and shown.
                    if sending and (previous_report.get("delivery_on_request") or (
                            _date(str(started or "")) and (checked_at - _date(str(started))).total_seconds()
                            > self.delivery_retry_days * 86400)):
                        started = None
                        for key in DELIVERY_TIMING:
                            meta.pop(key, None)
                    if sending and not drive_only:
                        _schedule_retry(meta, checked_at)
                    if started or sending:
                        meta["delivery_started_at"] = started or checked_at.isoformat(timespec="seconds")
                    _atomic_json(report_dir / "report.json", meta)
                    if sending and _went(meta):
                        self.after.delivered(identity, taken)  # the text of this first delivery (E)
                finally:
                    if sending:
                        self.after.end_send(identity)
            return {**meta, "meeting_id": detail["meeting_id"]}
        raise AssertionError("unreachable")  # The last attempt always saves.

    def _report_meta(self, detail: dict, report_dir: Path, html_path: Path, pdf_path: Path | None, frames: list[dict],
                     source_signature: str, *, deliver: bool, on_request: bool,
                     pdf_error: str = "") -> tuple[dict, dict, dict]:
        receipts = self.delivery_receipts(report_dir)
        previous_report = {**(detail.get("report") or {}), **_json(report_dir / "report.json", {}), **receipts}
        previous_delivery = dict(previous_report)
        if (previous_report.get("source_signature") != source_signature
                and previous_report.get("drive_status") == "uploaded"):
            # A revised PDF must replace its Drive copy, but a previously
            # delivered email or Telegram message must never be resent.
            previous_delivery["drive_status"] = "pending"
            if receipts.pop("drive_status", None):
                _atomic_json(report_dir / "delivery-receipts.json", receipts)
        meta = {
            **{key: previous_report[key] for key in (*DELIVERY_TIMING, *TWENTY_RECEIPT, "twenty_choice",
                                                     "twenty_rematch", "update_attempted_at", *UPDATE_STATUS.values(),
                                                     "last_delivery_request", "last_delivery_result", "mail_error",
                                                     "drive_error", "ready_at", "memo_check", "mail_to", "telegram_to")
               if key in previous_report},
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "html": f"/api/archive/report/{detail['meeting_id']}/index.html",
            "pdf": f"/api/archive/report/{detail['meeting_id']}/meeting-report.pdf" if pdf_path else "",
            "html_path": str(html_path),
            "pdf_path": str(pdf_path or ""),
            **({"pdf_error": pdf_error} if pdf_error else {}),
            "included_frames": len(frames),
            "included_frame_ids": [frame.get("id") or frame.get("path") for frame in frames],
            "drive_status": "pending",
            # Keep sent markers durable even if the process exits during
            # a slow Drive refresh; a restart must not resend the memo.
            "mail_status": str(previous_report.get("mail_status") or "not_configured"),
            "telegram_status": str(previous_report.get("telegram_status") or "not_configured"),
            "gmail_message_id": previous_report.get("gmail_message_id"),
            "source_signature": source_signature,
            "raw_signature": detail.get("raw_signature"),
            "generated_while_recording": not self._ready_for_delivery(detail),
        }
        # A new edit goes to every original recipient. An uncertain message still needs explicit Retry.
        if previous_report.get("source_signature") != source_signature and any(k in meta for k in UPDATE_STATUS.values()):
            after = self.after.read(detail["meeting_id"])
            attempted = meta.get("update_attempted_at") or after["resent_at"]
            if (attempted and after["changed_at"] and after["changed_at"] > attempted
                    and "unknown" not in (meta.get("mail_update_status"), meta.get("telegram_update_status"))):
                for key in UPDATE_STATUS.values():
                    meta.pop(key, None)
        # Past the delivery window nothing is sent on its own, also after a
        # later refresh that sends nothing; the person's button sends it.
        if on_request or (not deliver and previous_report.get("delivery_on_request")):
            meta["delivery_on_request"] = True
        _atomic_json(report_dir / "report.json", meta)
        return meta, previous_report, previous_delivery

    def retry_pending_deliveries(
        self, *, max_reports: int = 5, meeting_ids: set[str] | None = None
    ) -> int:
        """Retry incomplete delivery without regenerating PDFs or resending successes."""
        settings = _json(self.config_root / "delivery.json", {})
        if not isinstance(settings, dict):
            return 0
        now = datetime.now().astimezone()
        reports = sorted(
            self.reports_root.glob("*/report.json"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        retried = 0
        for path in reports:
            if meeting_ids is not None and path.parent.name not in meeting_ids:
                continue
            if retried >= max_reports:
                break
            try:
                if self._retry_report(path, settings, now):
                    retried += 1
            except Exception as exc:  # noqa: BLE001 - one report must not block the rest (MEETONTRACK-189 P1-12)
                self._record_retry_error(path, now, exc)
        return retried

    def _retry_report(self, path: Path, settings: dict, now: datetime) -> bool:
        """Retry one report's delivery; True when a delivery was attempted."""
        meta = _json(path, {})
        if not isinstance(meta, dict) or meta.get("report_missing"):
            return False
        generated = _date(str(meta.get("delivery_started_at") or meta.get("generated_at") or ""))
        if not generated:
            return False
        on_request = meta.get("delivery_on_request") or now - generated.astimezone() > timedelta(days=self.delivery_retry_days)
        if on_request and not self.after.requested(path.parent.name):
            return False
        if not _delivery_pending(meta, settings):
            if on_request:
                self.after.cancel(path.parent.name)
            return False
        ready_at = _date(str(meta.get("ready_at") or ""))
        ready_epoch = ready_at.timestamp() if ready_at else None
        if not on_request and not _retry_due(meta, now):
            # A full scan just before the one-minute deadline would otherwise wait another minute.
            if meta.get("delivery_fast_retry") and (due := _date(meta.get("delivery_retry_at"))):
                self.after.blocked(path.parent.name, ready_epoch, retry_at=due.timestamp())
            return False
        if not self.after.gate(path.parent.name, ready_epoch)["open"]:
            self.after.blocked(path.parent.name, ready_epoch)  # The delivery loop wakes it when it opens.
            return False
        detail = self.report_detail(path.parent.name)
        if detail and not self.report_matches(detail, meta):
            # Made from older text (live text, or before a late fact check): the next
            # history pass makes it again, keeping what was already delivered.
            self._history_checked.pop(_safe(str(detail.get("meeting_id") or "")), None)
            return False
        if (not detail or not self._ready_for_delivery(detail)
                or not (Path(str(meta.get("pdf_path") or "")).is_file()
                        or (path.parent / STANDALONE_REPORT).is_file())):
            return False
        gate = self.report_gate(path.parent.name)
        if not gate.acquire(blocking=False):
            return False  # Its report is being created and sent right now.
        try:
            with self.lock:
                if _json(path, {}) != meta:
                    # Report generation may have completed while we prepared
                    # the retry. Re-check next scan instead of resending it.
                    return False
                # The person may have changed the report since the check above (a removal and Send now):
                # the attachment must still be made from the text on disk now (MEETONTRACK-94, -163).
                detail = self.report_detail(path.parent.name)
                if not detail or not self.report_matches(detail, meta) or not self._ready_for_delivery(detail):
                    return False
                taken = self.after.begin_send(path.parent.name, ready_epoch)
                if taken is None:
                    self.after.blocked(path.parent.name, ready_epoch)
                    return False  # A Hold pressed since the check above wins.
                try:
                    self.after.cancel(path.parent.name)
                    if on_request:
                        # MEETONTRACK-178: show this one outcome in delivery health without starting a new window.
                        meta["delivery_on_request"] = True
                        meta.setdefault("last_delivery_request", f"after-{taken}")
                        meta.pop("delivery_retry_at", None)
                    meta.update(self.deliver(detail, meta, previous=meta))
                    checked = max(now, datetime.now().astimezone())
                    if on_request:
                        meta["delivery_checked_at"] = checked.isoformat()
                    else:
                        _schedule_retry(meta, checked)
                    meta.setdefault("delivery_started_at", now.isoformat(timespec="seconds"))
                    _atomic_json(path, meta)
                    if _went(meta):
                        self.after.delivered(path.parent.name, taken)
                finally:
                    self.after.end_send(path.parent.name)
        finally:
            gate.release()
        return True

    def _record_retry_error(self, path: Path, now: datetime, exc: Exception) -> None:
        """A report whose retry threw: use the same backoff and say why in report.json.

        Before, the exception left the scan, so the same report threw first on every
        60-second pass and no older report was ever retried (MEETONTRACK-189 P1-12).
        """
        traceback.print_exc()
        try:
            with self.lock:
                meta = _json(path, {})
                if not isinstance(meta, dict):
                    return
                _schedule_retry(meta, max(now, datetime.now().astimezone()))
                meta["delivery_error"] = f"{type(exc).__name__}: {exc}"[:300]
                _atomic_json(path, meta)
        except Exception:  # noqa: BLE001 - recording the error must not raise either
            traceback.print_exc()

    @_shared_indexes
    def delivery_health(self) -> dict:
        """Expose all configured channels without sending or querying providers."""
        settings = _json(self.config_root / "delivery.json", {})
        health = self.delivery_monitor.snapshot(settings if isinstance(settings, dict) else {})
        # Reports that reached the person through no channel after retries
        # ended, named so the header can offer one "send again" per report.
        retry_names = {"gmail": "email", "drive": "drive", "telegram": "telegram", "twenty": "twenty"}
        undelivered: dict[str, list[str]] = {}
        uncertain: set[str] = set()
        missing: set[str] = set()
        for channel, item in health["channels"].items():
            # A sign-in or a CRM choice names its meeting, so the menu bar can say which (MEETONTRACK-211).
            item["issues"] = [{**issue, **self._delivery_label(issue["meeting_id"])}
                              if issue["reason"] in {"auth_required", "needs_choice"} else issue
                              for issue in item["issues"]]
            for issue in item["issues"]:
                if issue["reason"] in {"retry_expired", "outcome_unknown", "report_missing"}:
                    undelivered.setdefault(issue["meeting_id"], []).append(retry_names[channel])
                if issue["reason"] == "outcome_unknown":
                    uncertain.add(issue["meeting_id"])
                if issue["reason"] == "report_missing":
                    missing.add(issue["meeting_id"])
        # A missing report offers "create it again" instead of "send again".
        health["undelivered"] = [{"meeting_id": meeting_id, "channels": channels,
                                  "uncertain": meeting_id in uncertain,
                                  **({"missing": True} if meeting_id in missing else {}),
                                  **self._delivery_label(meeting_id)}
                                 for meeting_id, channels in undelivered.items()]
        # A report that could not be created: one "create it again" button each.
        listed = {item["meeting_id"] for item in health["undelivered"]}
        for path in sorted(self.reports_root.glob(f"*/{REPORT_FAILURE}")):
            failure = _json(path, None)
            if not isinstance(failure, dict) or path.parent.name in listed:
                continue
            health["undelivered"].append({"meeting_id": path.parent.name, "channels": [], "uncertain": False,
                                          "missing": True, "failed": failure, **self._delivery_label(path.parent.name)})
            health["issue_count"] = int(health.get("issue_count") or 0) + 1
        # A finished call still without its final transcript: its report waits, unsent (MEETONTRACK-94).
        listed = {item["meeting_id"] for item in health["undelivered"]}
        now = datetime.now().astimezone()
        for path in sorted(self._meeting_paths()):
            snapshot = self._meeting_header(path)
            ended = _date(snapshot.get("ended_at") or snapshot.get("updated_at"))
            if (path.parent.name in listed or not ended or snapshot.get("final_transcript")
                    or snapshot.get("status") != "finished"
                    or not self._final_wait_from() <= ended <= now):
                continue  # Cheap checks first: the full detail reads every index.
            identity = path.parent.name
            recording = self._meeting_recording(snapshot, identity)
            capture = self._capture_fields(snapshot, recording)
            report = _json(self.reports_root / identity / "report.json", {})
            snapshot.update(capture, meeting_id=identity, report=report)
            wait = self._final_wait(snapshot, capture["ended_at"], report, (recording or {}).get("meta"),
                                    _json(path.parent / FINAL_RETRIES, {}))
            if snapshot["recording_discarded"] and not snapshot["recording_trigger"]:
                snapshot["recording_trigger"] = "mic-activity"  # Only automatic recordings are thrown away as too short.
            if not wait or wait["state"] != "missing" or self._short_automatic(snapshot):
                continue
            health["undelivered"].append({"meeting_id": path.parent.name, "channels": [], "uncertain": False,
                                          "final_wait": wait, **self._delivery_label(path.parent.name)})
            health["issue_count"] = int(health.get("issue_count") or 0) + 1
        # Recording markers left behind by a kill: ignored by the report gate, named here.
        health["stuck_recordings"] = stuck_markers(self._markers())
        health["issue_count"] = int(health.get("issue_count") or 0) + len(health["stuck_recordings"])
        return health

    def repair_report_states(self) -> None:
        """Rebuild a report status file that cannot be read or has no date.

        Nobody can repair a JSON file by hand, so the folder itself is the
        source of truth: existing report files get their status back; a missing
        report is marked so the person can create it again with one button; a
        folder with neither a report nor its meeting has nothing to deliver.
        The damaged file is kept next to it, never deleted.
        """
        def healthy(value: Any) -> bool:
            return isinstance(value, dict) and bool(_date(str(value.get("generated_at") or "")))

        for path in sorted(self.reports_root.glob("*/report.json")):
            # Healthy files are skipped without the lock: a slow upload holds it.
            if healthy(_json(path, None)):
                continue
            try:
                self._repair_report_state(path, healthy)
            except Exception as exc:  # One bad folder must not stop the health check.
                print(f"report status repair failed: {type(exc).__name__}", flush=True)

    def _repair_report_state(self, path: Path, healthy: Callable[[Any], bool]) -> None:
        with self.lock:
            meta = _json(path, None)
            if healthy(meta) or not path.is_file():
                return
            folder = path.parent
            shutil.copy2(path, folder / "report.json.broken")
            if not isinstance(meta, dict):
                # Meeting details read this file too; never hand them a non-object.
                _atomic_json(path, {})
            html_path, pdf_path = folder / "index.html", folder / "meeting-report.pdf"
            readable = meta if isinstance(meta, dict) else {}
            now = datetime.now().astimezone()
            repaired: dict | None
            if pdf_path.is_file() and html_path.is_file():
                receipts = _json(folder / "delivery-receipts.json", {})
                receipts = receipts if isinstance(receipts, dict) else {}
                repaired = {
                    **readable,
                    "generated_at": datetime.fromtimestamp(pdf_path.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
                    "html": f"/api/archive/report/{folder.name}/index.html",
                    "pdf": f"/api/archive/report/{folder.name}/meeting-report.pdf",
                    "html_path": str(html_path),
                    "pdf_path": str(pdf_path),
                    # Whether email or Telegram went out before the file broke is
                    # unknown: never resend on our own, let the person decide.
                    "mail_status": str(readable.get("mail_status") or "unknown"),
                    "telegram_status": str(readable.get("telegram_status") or "unknown"),
                    "drive_status": str(readable.get("drive_status") or "pending"),
                    **{key: value for key, value in receipts.items()
                       if key in {"drive_status", "drive_error", "mail_status", "gmail_message_id",
                                  "telegram_status", "telegram_message_id", *TWENTY_RECEIPT}},
                    "state_repaired_at": now.isoformat(timespec="seconds"),
                }
                repaired.pop("report_missing", None)
            else:
                detail = self.report_detail(folder.name)
                if detail and any(detail.get(key) for key in ("transcript", "journal", "frames")):
                    # Without both files nothing is sent automatically; the
                    # person creates the report again with one button.
                    repaired = {key: value for key, value in readable.items()
                                if key not in {"html", "pdf", "html_path", "pdf_path"}}
                    repaired.update({"generated_at": now.isoformat(timespec="seconds"),
                                     "report_missing": True, "state_repaired_at": now.isoformat(timespec="seconds")})
                else:
                    repaired = None
            if repaired is None:
                path.unlink()
            else:
                _atomic_json(path, repaired)

    def _delivery_label(self, meeting_id: str) -> dict:
        folder = self.archive_root / _safe(meeting_id)
        directory = self._meeting_header(folder / "meeting.json").get("recording_dir")
        files = [folder / "meeting.json", folder / "library.json", folder / "participants.json",
                 self.config_root / "frames.json", self.config_root / "journal.json", self.config_root / "meeting-chat.json"]
        if directory:
            files.extend([Path(directory) / "speakers.json", Path(directory) / "meta.json"])
        title, started = self._cached_label(meeting_id, tuple(map(_mtime, files)), tuple(self.owner_names()))
        return {"title": title, "started_at": started}

    def _read_delivery_label(self, meeting_id, versions, owners):
        detail = self.detail(meeting_id) or {}
        return str(detail.get("title") or ""), str(detail.get("started_at") or "")

    def check_delivery_health(self) -> dict:
        self.repair_report_states()
        settings = _json(self.config_root / "delivery.json", {})
        return self.delivery_monitor.refresh(settings if isinstance(settings, dict) else {})

    @staticmethod
    def _pdf_browser_candidates() -> list[Path]:
        """Standard install places of Chrome, then Edge (every Windows 11 has it), then Chromium."""
        if os.name == "nt":
            roots = [os.environ.get(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
            found: list[Path] = []
            for exe, relative in (("chrome.exe", r"Google\Chrome\Application\chrome.exe"),
                                  ("msedge.exe", r"Microsoft\Edge\Application\msedge.exe")):
                found += [Path(root) / relative for root in roots if root]
                try:
                    import winreg
                    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                        try:
                            key = rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe}"
                            found.append(Path(winreg.QueryValue(hive, key).strip('"')))
                        except OSError:
                            pass
                except ImportError:
                    pass
            return found
        if sys.platform == "darwin":
            return [root / app for app in ("Google Chrome.app/Contents/MacOS/Google Chrome",
                                           "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                                           "Chromium.app/Contents/MacOS/Chromium")
                    for root in (Path("/Applications"), Path.home() / "Applications")]
        return [Path(path) for name in ("google-chrome", "microsoft-edge", "chromium", "chromium-browser")
                if (path := shutil.which(name))]

    @classmethod
    def pdf_browsers(cls) -> list[Path]:
        """Installed browsers in preference order, each install once."""
        seen: set[str] = set()
        found: list[Path] = []
        for path in cls._pdf_browser_candidates():
            key = os.path.normcase(os.path.abspath(path))
            if key not in seen and path.is_file():
                seen.add(key)
                found.append(path)
        return found

    @classmethod
    def _print_pdf(cls, html_path: Path, pdf_path: Path) -> None:
        """Print with Chrome, else Edge, else Chromium: a browser that fails hands over to the next (MEETONTRACK-123)."""
        browsers = cls.pdf_browsers()
        if not browsers:
            raise ReportPdfError("Не найден браузер Chrome или Edge для создания PDF")
        errors: list[str] = []
        for browser in browsers:
            try:
                cls._print_pdf_with(browser, html_path, pdf_path)
                return
            except ReportPdfError as exc:
                errors.append(str(exc))
        raise ReportPdfError("; ".join(errors))

    @staticmethod
    def _print_pdf_with(chrome: Path, html_path: Path, pdf_path: Path) -> None:
        """Print with one browser, then terminate its lingering headless helper."""
        profile = Path(tempfile.mkdtemp(prefix=PRINT_PROFILE_PREFIX))
        temporary = pdf_path.with_suffix(".tmp.pdf")
        temporary.unlink(missing_ok=True)
        command = [
            str(chrome), "--headless=new", "--disable-gpu",
            "--disable-background-networking", "--disable-component-update",
            "--disable-sync", "--no-first-run", "--no-default-browser-check",
            "--no-pdf-header-footer", f"--user-data-dir={profile}",
            f"--print-to-pdf={temporary}", html_path.resolve().as_uri(),
        ]
        try:
            process = subprocess.Popen(
                command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        except OSError as exc:
            # A browser that exists but cannot start still gets the HTML fallback.
            shutil.rmtree(profile, ignore_errors=True)
            raise ReportPdfError(f"{chrome.stem} не запустился: {type(exc).__name__}") from exc
        try:
            stable = 0
            prior = -1
            # A long call with many frames takes Chrome 20 s or more under load;
            # a fixed 20 s window failed every such report forever (MEETONTRACK-98).
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                time.sleep(0.25)
                if process.poll() is not None:
                    break  # Chrome has exited: the file is as complete as it gets.
                size = temporary.stat().st_size if temporary.exists() else 0
                if size > 4096 and size == prior:
                    stable += 1
                    if stable >= 3:
                        break
                else:
                    stable = 0
                prior = size
            if not temporary.is_file() or temporary.stat().st_size <= 4096:
                raise ReportPdfError(f"{chrome.stem} не создал PDF")
            if temporary.read_bytes()[:4] != b"%PDF":
                raise ReportPdfError(f"{chrome.stem} создал поврежденный PDF")
            temporary.replace(pdf_path)
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
            # Chrome's helpers may still write into the profile for a moment.
            for _ in range(20):
                shutil.rmtree(profile, ignore_errors=True)
                if not profile.exists():
                    break
                time.sleep(0.25)
            temporary.unlink(missing_ok=True)

    @staticmethod
    def _write_standalone_html(html_path: Path, target: Path) -> None:
        """index.html with its frames inlined, readable as a lone email/Telegram attachment."""
        import base64
        folder = html_path.parent

        def inline(match: re.Match) -> str:
            frame = folder / html.unescape(match.group(1))
            if frame.parent.name != "assets" or not frame.is_file():
                return match.group(0)
            return 'src="data:image/jpeg;base64,' + base64.b64encode(frame.read_bytes()).decode() + '"'
        target.write_text(re.sub(r'src="(assets/[^"]+)"', inline, html_path.read_text(encoding="utf-8")),
                          encoding="utf-8")
        target.chmod(0o600)

    @staticmethod
    def remove_print_leftovers() -> int:
        """On start, before any print: remove Chrome profiles an earlier run left behind (our prefix only)."""
        removed = 0
        for folder in Path(tempfile.gettempdir()).glob(f"{PRINT_PROFILE_PREFIX}*"):
            if folder.is_dir() and not folder.is_symlink():
                shutil.rmtree(folder, ignore_errors=True)
                removed += not folder.exists()
        return removed

    @staticmethod
    def source_signature(detail: dict) -> str:
        material = {
            "report_schema": 5,
            "product_name": MeetingArchive.product_name,
            # A library label is presentation, not newly captured source material.
            "title": detail.get("source_title", detail.get("title", "")),
            # As recorded: a spelling fix shown on screen is not new source material.
            "segments": original_segments(detail.get("transcript", [])),
            "speaker_revision": detail.get("speaker_revision", 0),
            "capture_warnings": detail.get("capture_warnings", []),
            "journal": _report_journal(detail.get("journal", [])),
            "frames": [
                {key: item.get(key) for key in ("id", "captured_at", "speaker", "participant_labels", "path")}
                | ({"kind": item["kind"], "visual_text": item.get("visual_text")} if item.get("kind") else {})
                for item in detail.get("frames", [])
            ],
            "chat": detail.get("meeting_chat", []),
            "participants": detail.get("participants", []),
        }
        settled = [item for item in detail.get("fact_checks", []) if item.get("status") != "checking"]
        if settled:  # absent when empty, so reports made before fact checks keep their signature
            material["fact_checks"] = settled
        if detail.get("after_edits"):  # likewise: unedited reports keep their signature
            material["after"] = detail["after_edits"]
        if detail.get("remote_attendees"):  # the roster shows invitees (MEETONTRACK-197); absent keeps old signatures
            material["remote_attendees"] = detail["remote_attendees"]

        return _digest(material)

    def _markers(self) -> list[Path]:
        return (self.recording_locations.markers() if self.recording_locations
                else list(self.recordings_root.glob("*/.recording.json")))

    def _capture_active(self, ended: datetime | None = None) -> bool:
        # A marker whose owner is dead, or that is older than any recording,
        # no longer holds every report back; the health check names it (MEETONTRACK-189 P1-11).
        # Given the call's end, only a capture that could be its next chunk holds it: one that began
        # within the chain gap (or at an unknown time). Back-to-back calls no longer wait for the
        # last one to end (MEETONTRACK-237).
        for path in live_markers(self._markers()):
            started = _date(str(_json(path, {}).get("started") or ""))
            if ended is None or started is None or (started - ended).total_seconds() <= 90:
                return True
        return False

    @_shared_indexes
    def needs_report(self, meeting_id: str, detail: dict | None = None) -> bool:
        # Archive sync still runs during recording. Only report generation is
        # deferred, as before; check the marker before scanning the full history.
        header = self._meeting_header(self.archive_root / _safe(meeting_id) / "meeting.json")
        if self._capture_active(_date(header.get("ended_at") or header.get("updated_at"))) \
                and not header.get("closed_interval"):
            return False
        if detail is None:
            detail = self.report_detail(meeting_id)
        if not detail or not self._ready_for_delivery(detail):
            return False
        if not detail["transcript"] and not detail["journal"] and not detail["frames"]:
            return False
        report = detail.get("report") or {}
        if not isinstance(report, dict) or report.get("report_missing"):
            # A lost report is created again only when the person asks: it is sent too.
            return False
        return bool(report.get("generated_while_recording")) or not self.report_matches(detail, report)

    def report_matches(self, detail: dict, meta: dict) -> bool:
        """The stored PDF was made from the meeting's current text (MEETONTRACK-94)."""
        if meta.get("raw_signature") and detail.get("raw_signature"):
            if meta["raw_signature"] != detail["raw_signature"]:
                return False
            if _went(meta):
                return True
        return meta.get("source_signature") == self.source_signature(detail)

    def _ready_for_delivery(self, detail: dict) -> bool:
        if self._short_automatic(detail):
            return False
        # Long calls may be split into chunks. An active capture marker means
        # no chunk is final even if its exporter says "finished".
        if self._capture_active(_date(str(detail.get("ended_at") or ""))) \
                and not (detail.get("explicit_boundary") and detail.get("logical_interval", {}).get("end")):
            return False
        if detail.get("status") not in {"finished", "complete", "completed", "stopped", "idle"}:
            return False
        if self._summary_wait(detail):
            return False
        chain = self._continuous_chain(detail)
        if chain and detail.get("meeting_id") != chain[-1].get("meeting_id"):
            return False
        ended = _date(str(detail.get("ended_at") or ""))
        if not ended or (datetime.now().astimezone() - ended).total_seconds() < 120:
            return False
        # MEETONTRACK-94: a report is sent only from the recorder's final transcript
        # of every chunk of the call, never from live text, and only after a rebuild
        # of its lost analysis. No timeout falls back to live text.
        return detail.get("all_final", True) and all(
            item.get("final_transcript") and not self.analysis_pending(str(item.get("meeting_id") or ""))
            for item in chain or [detail])

    def _short_automatic(self, detail: dict) -> bool:
        """A provisional/short auto capture is not a meeting or deliverable.

        The recorder can discard the folder before we learn its trigger.
        Evaluate merged reports on their whole duration.
        This hides records without deleting any historical source data.
        """
        if detail.get("explicit_boundary"):
            return False
        if detail.get("recording_discarded") and len(detail.get("source_meeting_ids") or []) <= 1:
            directory = detail.get("recording_dir")
            if not directory or not Path(directory).parent.is_dir():
                return False  # The recording disk may be disconnected.
            if detail.get("status") == "finished" and not _has_words(detail):
                identity = detail["meeting_id"]
                recovered = (item for item in self._index_items("journal-recovered.json")
                             if item.get("meeting_id") == identity)
                if detail.get("report") or any(item.get("category") == "NOTE" or item.get("source") == "user_note"
                                               for item in [*detail["journal"], *recovered]):
                    return False
                reports = self.reports_root / _safe(identity)
                return not any((reports / name).exists() for name in (
                    "report.json", "index.html", STANDALONE_REPORT, "meeting-report.pdf",
                    "delivery-receipts.json", "after.json", "cloud.json"))
        if detail.get("recording_trigger") not in {"mic-activity", "calendar"}:
            return False
        settings = _json(self.config_root / "config.json", {}).get("auto_record") or {}
        if not isinstance(settings, dict):
            settings = {}
        def number(key: str, default: float) -> float:
            value = settings.get(key, default)
            return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0 else default
        minimum = number("min_duration_seconds", 300)
        duration = float(detail.get("duration_seconds") or 0)
        if not duration:
            start = _date(detail.get("started_at"))
            end = _date(detail.get("ended_at"))
            if start and end:
                duration = max(0, (end - start).total_seconds())
        # Match native's exclusion of the stop-rule's trailing quiet period.
        elapsed = detail.get("countdown_elapsed_seconds")
        if type(elapsed) is not int or elapsed < 0:
            elapsed = 120  # Older window stops always waited out the countdown.
        quiet = {"call-ended": number("stop_delay_seconds", 15),
                 "call-window-closed": 8 + elapsed,
                 # Minutes: configs saved by 0.1.51 and earlier.
                 "silence": number("silence_stop_seconds", number("silence_stop_minutes", 5) * 60),
                 "calendar-event-ended": 60}.get(detail.get("stop_reason"), 0)
        return duration - quiet < minimum

    def _gws_call(self, *args: str, timeout: int = 60, diagnostics: dict | None = None) -> dict | None:
        """Use the already-authorized Workspace CLI without exposing tokens."""
        if diagnostics is not None:
            diagnostics.pop("exit_code", None)  # A timeout has no exit code, even after a successful lookup.
        if self.delivery_settings.profile() == "custom":
            from google_api import delivery
            try:
                return delivery(self.delivery_settings.oauth, args, timeout)
            except (ValueError, OSError, KeyError) as error:
                safe = {"permission_missing", "authorization_required", "authorization_expired", "rate_limited",
                        "google_api_failed", "timeout_outcome_unknown", "invalid_response", "attachment_too_large"}
                if diagnostics is not None:
                    diagnostics.update(provider="google_oauth", reason=str(error) if str(error) in safe else "client_unavailable")
                return None
        try:
            gws = self.delivery_settings.executable()
        except ValueError as error:
            if diagnostics is not None:
                diagnostics.update(provider="gws", reason=str(error) if str(error) in {
                    "google_not_connected", "google_connector_missing"} else "client_unavailable")
            return None
        try:
            # gws confines uploads/attachments to cwd. Keep it local to this
            # subprocess; os.chdir would race other requests and recordings.
            file_flag = next((flag for flag in ("--attach", "--upload") if flag in args), None)
            cwd = str(Path(args[args.index(file_flag) + 1]).resolve().parent) if file_flag else None
            result = subprocess.run(
                [gws, *args], capture_output=True, text=True, timeout=timeout,
                cwd=cwd,
            )
            if result.returncode != 0:
                if diagnostics is not None:
                    diagnostics.update(MeetingArchive._delivery_failure("gws", result))
                return None
            if diagnostics is not None and args[0] == "drive":
                diagnostics["exit_code"] = result.returncode  # Even a zero exit can have an invalid response.
            from google_context import json_payload
            payload = json_payload(result.stdout or "{}")
            return payload if isinstance(payload, dict) else None
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            if diagnostics is not None:
                diagnostics.update(provider="gws", reason=(
                    "timeout_outcome_unknown" if isinstance(exc, subprocess.TimeoutExpired)
                    else "invalid_response" if isinstance(exc, ValueError) else "client_unavailable"
                ))
            return None

    BOUNCE_WAITS = (5, 10, 15)  # seconds; Gmail's virus bounce came within the same minute

    def _gmail_bounced(self, thread_id: str | None) -> bool:
        """A Mail Delivery Subsystem reply in the sent mail's thread means it was not delivered (MEETONTRACK-225).

        Best effort: a thread that cannot be read counts as delivered."""
        # ponytail: ~30 s wait per mailed report; move to delivery_retry if it ever matters.
        for wait in self.BOUNCE_WAITS if thread_id else ():
            time.sleep(wait)
            thread = self._gws_call(
                "gmail", "users", "threads", "get",
                "--params", json.dumps({"userId": "me", "id": thread_id, "format": "metadata",
                                        "metadataHeaders": ["From"]}),
                timeout=30,
            )
            for message in (thread or {}).get("messages") or []:
                headers = (message.get("payload") or {}).get("headers") or []
                if any(h.get("name", "").lower() == "from" and "mailer-daemon@" in str(h.get("value", "")).lower()
                       for h in headers):
                    return True
        return False

    def _google_sender(self, settings: dict) -> str:
        custom = self.delivery_settings.profile() == "custom"
        sender = (self.delivery_settings.own_google_status().get("account", "") if custom
                  else settings.get("google_account", ""))
        return str(sender or "").strip().lower()

    def _mark_self_send_unread(self, settings: dict, recipient: str, message_id: str, meeting_id: str) -> dict | None:
        """Gmail files mail to its own account as read in SENT; put it back unread in INBOX (MEETONTRACK-188).

        Best effort: the mail is already sent, so a failure is recorded and logged, never resent."""
        sender = self._google_sender(settings)
        if not sender or sender not in {address.lower() for _, address in getaddresses([recipient])}:
            return None
        custom = self.delivery_settings.profile() == "custom"
        error: dict = {}
        done = self._gws_call(
            "gmail", "users", "messages", "modify",
            "--params", json.dumps({"userId": "me", "id": message_id}),
            "--json", json.dumps({"addLabelIds": ["UNREAD", "INBOX"]}),
            timeout=60, diagnostics=error,
        )
        if done:
            return {"status": "added"}
        error = {"provider": error.get("provider", "google_oauth" if custom else "gws"),
                 "reason": error.get("reason", "missing_acknowledgement")}
        print(f"memo {meeting_id} sent, but not marked unread in the inbox: {error['provider']} {error['reason']}",
              flush=True)
        return {"status": "failed", **error}

    @staticmethod
    def _delivery_failure(provider: str, result: subprocess.CompletedProcess) -> dict:
        """Persist only allowlisted diagnostics, never raw CLI output or mail content."""
        message = f"{result.stderr or ''}\n{result.stdout or ''}".lower()
        reason = "client_failed"
        for needles, code in (
            (("insufficient authentication scopes", "insufficientpermissions", "insufficient_scope"), "permission_missing"),
            (("invalid_grant", "token has been expired or revoked"), "authorization_expired"),
            (("no credentials", "credentials not found", "no token", "not authenticated"), "authorization_missing"),
            (("service_disabled", "accessnotconfigured"), "api_disabled"),
            (("ratelimitexceeded", "rate limit", "quota exceeded"), "rate_limited"),
            (("attachment too large", "message too large", "size limit"), "attachment_too_large"),
            (("outside the current directory",), "attachment_outside_working_directory"),
        ):
            if any(needle in message for needle in needles):
                reason = code
                break
        return {"provider": provider, "reason": reason, "exit_code": result.returncode}

    def _gws_items(self, parent_id: str, name: str, diagnostics: dict) -> list[dict] | None:
        escaped = name.replace("'", "\\'")
        params = json.dumps({
            "q": f"'{parent_id}' in parents and name = '{escaped}' and trashed = false",
            "fields": "files(id,name,mimeType,webViewLink)", "pageSize": 20,
        })
        diagnostics["step"] = "list"
        payload = self._gws_call("drive", "files", "list", "--params", params, diagnostics=diagnostics)
        items = (payload or {}).get("files")
        if not isinstance(items, list) or any(not isinstance(item, dict) or not item.get("id") for item in items):
            return None  # A failed lookup must never create a second folder or file.
        return items

    def _upload_drive_report_gws(
        self, reports_folder_id: str, folder_name: str, source: Path, diagnostics: dict
    ) -> tuple[str, dict[str, str]]:
        """Upload a private report tree with the user's existing Google token."""
        # MEETONTRACK-300: keep only the operation and report-owned names, never the folder title.
        diagnostics.update(provider="google_oauth" if self.delivery_settings.profile() == "custom" else "gws",
                           reason="invalid_response")

        def ensure_folder(parent: str, name: str) -> dict | None:
            items = self._gws_items(parent, name, diagnostics)
            if items is None:
                return None
            mime = "application/vnd.google-apps.folder"
            folder = next((item for item in items if item.get("mimeType") == mime), None)
            if folder:
                return folder
            diagnostics["step"] = "folder"
            return self._gws_call(
                "drive", "files", "create", "--json", json.dumps({
                    "name": name, "parents": [parent], "mimeType": mime,
                }), "--params", '{"fields":"id,name,mimeType,webViewLink"}', diagnostics=diagnostics,
            )

        folder = ensure_folder(reports_folder_id, folder_name)
        folder_id = str((folder or {}).get("id") or "")
        if not folder_id:
            return ("failed" if diagnostics["step"] == "list" else "auth_required"), {}
        files = [source / "index.html", source / "meeting-report.pdf"]
        files.extend(sorted((source / "assets").glob("*.jpg")))
        files.extend(path for path in [source / DRIVE_TRANSCRIPT] if path.is_file())
        uploaded: dict[str, dict] = {}
        for path in files:
            diagnostics.pop("file", None)
            diagnostics.pop("exit_code", None)
            if path.parent == source or re.fullmatch(r"frame-[0-9]+\.jpg", path.name):
                diagnostics["file"] = path.name
            if not path.is_file():
                diagnostics.update(step="upload", reason="client_failed")
                return "failed", {}
            parent = folder_id
            if path.parent == source / "assets":
                assets = ensure_folder(folder_id, "assets")
                parent = str((assets or {}).get("id") or "")
                if not parent:
                    return "failed", {}
            items = self._gws_items(parent, path.name, diagnostics)
            if items is None:
                return "failed", {}
            diagnostics["step"] = "upload"
            params = json.dumps({"fields": "id,name,webViewLink"})
            if items:
                params = json.dumps({"fileId": items[0]["id"], "fields": "id,name,webViewLink"})
                item = self._gws_call(
                    "drive", "files", "update", "--params", params,
                    "--upload", str(path), timeout=180, diagnostics=diagnostics,
                )
            else:
                item = self._gws_call(
                    "drive", "files", "create", "--json", json.dumps({
                        "name": path.name, "parents": [parent],
                    }), "--params", params, "--upload", str(path), timeout=180, diagnostics=diagnostics,
                )
            if not item or not item.get("id"):
                return "failed", {}
            uploaded[path.name] = item
        html_file = uploaded["index.html"]
        pdf_file = uploaded["meeting-report.pdf"]
        links = {
            "drive_folder_url": str(folder.get("webViewLink") or f"https://drive.google.com/drive/folders/{folder_id}"),
            "drive_html_url": str(html_file.get("webViewLink") or f"https://drive.google.com/file/d/{html_file['id']}/view"),
            "drive_pdf_url": str(pdf_file.get("webViewLink") or f"https://drive.google.com/file/d/{pdf_file['id']}/view"),
        }
        diagnostics.clear()
        return "uploaded", links

    @staticmethod
    def delivery_receipts(folder: Path) -> dict:
        path = folder / "delivery-receipts.json"
        receipts = _json(path, None)
        if isinstance(receipts, dict):
            return receipts
        # Unreadable receipts may hide a send, including a background CRM match.
        return {"mail_status": "unknown", "telegram_status": "unknown", "twenty_status": "unknown"} if path.exists() else {}

    def deliver(self, detail: dict, report: dict, *, previous: dict | None = None, channels: set[str] | None = None,
                manual: bool = False, settings: dict | None = None) -> dict:
        if settings is None:
            settings = _json(self.config_root / "delivery.json", {})
        previous = previous or {}
        def allowed(channel):
            if channels is not None and channel not in channels:
                return False
            if not delivery_enabled(settings, channel):
                return False
            return manual or auto_send_allowed(settings, channel, detail.get("started_at"))
        local_drive_setting = str(settings.get("drive_local_path") or "").strip()
        local_drive = Path(local_drive_setting).expanduser() if local_drive_setting else None
        remote = str(settings.get("drive_remote") or "").strip()
        meeting_started = _date(detail.get("started_at")) or datetime.now().astimezone()
        stamp = meeting_started.strftime("%Y-%m-%d")
        time_stamp = meeting_started.strftime("%H-%M")
        title = re.sub(r"[/\\:*?\"<>|]+", "-", detail["title"]).strip()[:80]
        folder_name = f"{stamp} {time_stamp} {title} [{detail['meeting_id'][-8:]}]"
        source = self.reports_root / detail["meeting_id"]
        # MEETONTRACK-120: without a PDF the report goes out as one HTML file;
        # Drive waits for the PDF (it stores both files), email and Telegram do not.
        attachment = Path(str(report.get("pdf_path") or ""))
        has_pdf = attachment.suffix == ".pdf" and attachment.is_file()
        if not has_pdf:
            attachment = source / STANDALONE_REPORT
        receipts = self.delivery_receipts(source)
        if not manual:
            previous = {**previous, **receipts}
        held: dict[str, dict] = {}

        # MEETONTRACK-122: each channel's outcome is on disk before the next send
        # starts. "unknown" goes down first, so a process that dies mid-send never
        # sends again on its own; a definite failure removes it so retries still run.
        def receipt(values: dict, *, before: bool = False) -> None:
            if not source.is_dir():
                return
            field = next(iter(values))
            if manual and field in UPDATE_STATUS and report.get(field) == "sent" and values[field] != "sent":
                return  # The job records the resend attempt separately from the original acknowledgement.
            if before:
                held[field] = {key: receipts.get(key) for key in values}
                receipts[field] = "unknown"
            elif values[field] in {"sent", "unknown", "uploaded"} or values.get("drive_error"):
                receipts.update({key: value for key, value in values.items() if value is not None})
                if manual and values[field] == "sent" and report.get("last_delivery_request"):
                    receipts[field + "_request"] = report["last_delivery_request"]
                    if field == "mail_status":
                        receipts["mail_to"] = recipient
                    elif field == "telegram_status":
                        receipts["telegram_to"] = retry_destination(settings, "telegram")[0]
            elif (held.get(field) or {}).get(field) == "sent":
                # A confirmed resend failed: the earlier delivery still stands.
                receipts.update({key: value for key, value in held[field].items() if value is not None})
            else:
                for key in values:
                    receipts.pop(key, None)
            _atomic_json(source / "delivery-receipts.json", receipts)
        drive_status = str(previous.get("drive_status") or "not_configured")
        drive_folder = str(previous.get("drive_folder") or "")
        drive_links: dict[str, str] = {
            key: str(previous[key]) for key in (
                "drive_folder_url", "drive_html_url", "drive_pdf_url"
            ) if previous.get(key)
        }
        if settings.get("drive_folder_id") and not drive_links_ready(previous):
            drive_links = {}

        # Never select a shared ambient account or fall back to another provider.
        recipient = str(settings.get("email_to") or "").strip() if allowed("email") else ""
        custom = self.delivery_settings.profile() == "custom"
        google_account = (self.delivery_settings.own_google_status().get("account", "") if custom
                          else str(settings.get("google_account") or recipient).strip())
        try:
            gws = custom or self.delivery_settings.executable()
        except ValueError as exc:
            gws = None
            connector_error = "google_not_connected" if str(exc) == "google_not_connected" else "google_connector_missing"
        reports_folder_id = str(settings.get("drive_folder_id") or "").strip()
        if not allowed("drive") or not has_pdf:
            reports_folder_id, local_drive, remote = "", None, ""
        elif detail.get("transcript") and source.is_dir():
            # The plain transcript goes to Drive next to the report (MEETONTRACK-257).
            import mcp_server
            try:
                (source / DRIVE_TRANSCRIPT).write_text(mcp_server.transcript_text(detail) + "\n", encoding="utf-8")
            except OSError:
                pass

        # The API upload is authoritative: delivery proceeds only after Google
        # returns private webViewLink values for both report files.
        drive_error = None
        if drive_status == "uploaded":
            if not drive_links and gws and reports_folder_id:
                drive_error = {}
                refreshed, links = self._upload_drive_report_gws(
                    reports_folder_id, folder_name, source, diagnostics=drive_error
                )
                if refreshed == "uploaded":
                    drive_links = links
                    drive_folder = links.get("drive_folder_url", drive_folder)
        elif gws and google_account and reports_folder_id:
            drive_error = {}
            drive_status, drive_links = self._upload_drive_report_gws(
                reports_folder_id, folder_name, source, diagnostics=drive_error
            )
            drive_folder = drive_links.get("drive_folder_url", "")
        elif local_drive is not None and local_drive.parent.exists():
            drive_error = {}

            def copy_file(src, dst):
                try:
                    return shutil.copy2(src, dst)
                except OSError:
                    # copytree combines failures, so capture the safe name before it does.
                    path = Path(src)
                    if path.parent == source or re.fullmatch(r"frame-[0-9]+\.jpg", path.name):
                        drive_error["file"] = path.name
                    raise

            step = "folder"
            try:
                destination_path = local_drive / folder_name
                private_dir(destination_path)
                step = "upload"
                for filename in ("index.html", "meeting-report.pdf", DRIVE_TRANSCRIPT):
                    if filename == DRIVE_TRANSCRIPT and not (source / filename).is_file():
                        continue
                    copy_file(source / filename, destination_path / filename)
                source_assets = source / "assets"
                if source_assets.is_dir():
                    shutil.copytree(
                        source_assets, destination_path / "assets", dirs_exist_ok=True, copy_function=copy_file
                    )
                drive_status = "uploaded"
                drive_folder = str(destination_path)
            except OSError:
                drive_status = "failed"
                drive_error.update(provider="local", step=step, reason="client_failed")
        elif remote:
            destination = f"{remote.rstrip('/')}/{folder_name}"
            command = [
                shutil.which("rclone") or "/opt/homebrew/bin/rclone", "copy", str(source), destination,
                "--include", "index.html", "--include", "meeting-report.pdf", "--include", DRIVE_TRANSCRIPT,
                "--include", "assets/**", "--create-empty-src-dirs",
            ]
            drive_error = {}
            try:
                result = subprocess.run(
                    command, capture_output=True, text=True, timeout=180,
                    env=os.environ | ({"PATH": "/opt/homebrew/bin:/usr/bin:/bin"} if os.name != "nt" else {}),
                )
                drive_status = "uploaded" if result.returncode == 0 else "auth_required"
                if result.returncode:
                    drive_error.update(self._delivery_failure("rclone", result), step="upload")
            except (OSError, subprocess.TimeoutExpired) as exc:
                drive_status = "failed"
                drive_error.update(provider="rclone", step="upload", reason=(
                    "timeout_outcome_unknown" if isinstance(exc, subprocess.TimeoutExpired) else "client_unavailable"))
        elif local_drive is not None:
            drive_status = "failed"
            drive_error = {"provider": "local", "step": "folder", "reason": "client_unavailable"}
        elif reports_folder_id:
            drive_status = "auth_required"
            drive_error = {"provider": "google_oauth" if custom else "gws", "step": "folder",
                           "reason": "authorization_required" if gws else connector_error}

        if drive_error is None:
            saved = previous.get("drive_error")
            drive_error = {key: saved[key] for key in ("provider", "reason", "step", "file", "exit_code")
                           if key in saved} if isinstance(saved, dict) else {}
        else:
            if drive_error:
                print(f"Drive upload failed: {drive_error}", flush=True)
            # A failed resend records the failure alongside the earlier successful upload.
            uploaded = manual and "uploaded" in (report.get("drive_status"), receipts.get("drive_status"))
            receipt({"drive_status": "uploaded" if uploaded else drive_status, "drive_error": drive_error})

        mail_status = str(previous.get("mail_status") or "not_configured")
        gmail_message_id = previous.get("gmail_message_id")
        mail_to = previous.get("mail_to")
        mail_error = {
            key: value for key, value in (previous.get("mail_error") or {}).items()
            if key in {"provider", "reason", "exit_code"}
        } if isinstance(previous.get("mail_error"), dict) else {}
        if mail_status == "sent":
            mail_error.clear()
        mail_unread = previous.get("mail_unread") if isinstance(previous.get("mail_unread"), dict) else None
        links_text = ""
        if drive_links:
            links_text = (
                "\n\nСсылки Google Drive:\n"
                f"Папка: {drive_links['drive_folder_url']}\n"
                f"HTML: {drive_links['drive_html_url']}\n"
                f"PDF: {drive_links['drive_pdf_url']}"
            )
        smtp = settings.get("email_provider") == "smtp"
        if mail_status not in {"sent", "unknown"} and recipient:
            mail_error.clear()
            mail_unread = None
            receipt({"mail_status": None, "gmail_message_id": None}, before=True)
            subject, header = self.mail_identity(detail)
            gist_lines = [f"- {line}" for line in self.report_summary(detail)]
            step_lines = [f"- {line}" for line in self.report_next_steps(detail)]
            body = (
                "\n".join(header) + "\n\n"
                + ("Суть звонка:\n" + "\n".join(gist_lines) + "\n\n" if gist_lines else "")
                + ("Следующие шаги:\n" + "\n".join(step_lines) + "\n\n" if step_lines else "")
                + f"Отчет сформирован {self.product_name}.\n"
                + (("HTML и PDF сохранены в Google Drive. " if drive_status == "uploaded"
                    else "Google Drive пока недоступен; PDF сохранен локально. ")
                   + "PDF приложен к письму." if has_pdf else
                   "PDF создать не удалось: на компьютере не найден браузер Chrome или Edge, "
                   "либо он не смог сохранить файл. Отчет приложен как HTML-файл, он открывается "
                   "в любом браузере. Приложение продолжит попытки создать PDF.")
                + links_text
            )
            if problems := capture_problem_lines(detail):
                body = "\n".join(problems) + "\n\n" + body
            if smtp:
                message = EmailMessage()
                message["From"] = settings.get("smtp", {}).get("from", "")
                message["To"] = recipient
                message["Subject"] = subject
                message["Message-ID"] = make_msgid(domain="meetontrack.com")
                message.set_content(body)
                accepted = False
                try:
                    if has_pdf:
                        message.add_attachment(attachment.read_bytes(), maintype="application", subtype="pdf", filename="meeting-report.pdf")
                    else:
                        message.add_attachment(attachment.read_bytes(), maintype="text", subtype="html", filename=STANDALONE_REPORT)
                    with self.delivery_settings.smtp_client() as client:
                        refused = client.send_message(message)
                        accepted = not refused
                        if refused:
                            mail_error.update(provider="smtp", reason="smtp_recipient_rejected")
                    mail_status = "sent" if accepted else "failed"
                except smtplib.SMTPAuthenticationError:
                    mail_status = "auth_required"
                    mail_error.update(provider="smtp", reason="smtp_auth_failed")
                except (OSError, smtplib.SMTPException, ValueError, KeyError):
                    mail_status = "sent" if accepted else "unknown"
                    if not accepted:
                        mail_error.update(provider="smtp", reason="smtp_outcome_unknown")
            if not smtp:
                mail_error.clear()
                sent = self._gws_call(
                    "gmail", "+send", "--to", recipient, "--subject", subject,
                    "--body", body, "--attach", str(attachment), timeout=180,
                    diagnostics=mail_error,
                )
                mail_status = "sent" if sent and sent.get("id") else "failed"
                if mail_status == "sent":
                    gmail_message_id = sent["id"]
                    mail_error.clear()
                elif not mail_error:
                    mail_error.update(provider="gws", reason="missing_send_acknowledgement")
                if mail_error.get("reason") in {"timeout_outcome_unknown", "invalid_response", "missing_send_acknowledgement"}:
                    mail_status = "unknown"
            receipt({"mail_status": mail_status,
                     "gmail_message_id": gmail_message_id if mail_status == "sent" else None})
            only_me = {a.lower() for _, a in getaddresses([recipient])} == {self._google_sender(settings)}
            if mail_status == "sent" and not smtp and has_pdf and not only_me and self._gmail_bounced(sent.get("threadId")):
                # MEETONTRACK-225: Gmail accepts the send, then bounces a PDF its scanner calls a virus
                # (a false positive on a clean Chrome print), and another recipient gets nothing. The
                # first send is already on disk as sent: a crash while checking never resends on its own.
                # Mail to the account itself is already in its mailbox with the Drive links: left alone.
                print(f"memo {detail['meeting_id']}: Gmail bounced the PDF, resending without it", flush=True)
                extra: list[str] = []
                if links_text:
                    note = "PDF и HTML лежат в Google Drive по ссылкам ниже."
                else:  # no Drive links: the report itself goes along, as one HTML file
                    standalone = source / STANDALONE_REPORT
                    if not standalone.is_file():
                        self._write_standalone_html(source / "index.html", standalone)
                    extra = ["--attach", str(standalone)]
                    note = "Отчет приложен как HTML-файл, он открывается в любом браузере."
                note = ("Gmail вернул письмо с PDF как недоставленное (обычно это ложное срабатывание "
                        "антивируса), поэтому PDF не приложен. " + note)
                receipt({"mail_status": None, "gmail_message_id": None}, before=True)
                sent = self._gws_call(
                    "gmail", "+send", "--to", recipient, "--subject", subject,
                    "--body", body.replace("PDF приложен к письму.", note), *extra, timeout=180,
                    diagnostics=mail_error,
                )
                mail_status = "sent" if sent and sent.get("id") else "failed"
                gmail_message_id = sent["id"] if mail_status == "sent" else None
                if mail_status == "sent":
                    mail_error.clear()
                else:
                    mail_error.setdefault("reason", "pdf_bounced_resend_failed")
                    mail_error.setdefault("provider", "gws")
                receipt({"mail_status": mail_status, "gmail_message_id": gmail_message_id})
            if mail_status == "sent":
                mail_to = recipient
                if not smtp:  # after the receipt: a crash while relabelling must not look like an unknown send
                    mail_unread = self._mark_self_send_unread(settings, recipient, gmail_message_id, detail["meeting_id"])

        telegram_status = str(previous.get("telegram_status") or "not_configured")
        telegram_message_id = previous.get("telegram_message_id")
        telegram_to = previous.get("telegram_to")
        telegram_config = Path(
            str(settings.get("telegram_config") or "")
        ).expanduser()
        telegram_account = str(settings.get("telegram_account") or "").strip()
        telegram_target = str(settings.get("telegram_target") or "me").strip()
        telegram_helper = Path(__file__).with_name("telegram_delivery.py")
        telegram_chat = settings.get("telegram_chat_id")
        if (allowed("telegram") and telegram_status not in {"sent", "unknown"} and settings.get("telegram_bot")
                and isinstance(telegram_chat, int)):
            # The user's own bot (MEETONTRACK-135): the Bot API, no Telegram session or extra library.
            from telegram_bot import TelegramError, send_document
            links = [(label, drive_links.get(key)) for label, key in
                     (("Папка", "drive_folder_url"), ("HTML", "drive_html_url"), ("PDF", "drive_pdf_url"))]
            caption = "\n".join(filter(None, [
                self.mail_identity(detail)[0], " ".join(capture_problem_lines(detail)),
                "" if has_pdf else "PDF создать не удалось; отчет приложен как HTML-файл.",
                *(f"{label}: {url}" for label, url in links if url)]))
            receipt({"telegram_status": None, "telegram_message_id": None}, before=True)
            try:
                telegram_message_id = send_document(self.delivery_settings.telegram_tokens.get(), telegram_chat,
                                                    attachment, caption)
                telegram_status = "sent"
            except TelegramError as error:
                telegram_status = {"unauthorized": "auth_required", "timeout": "unknown"}.get(str(error), "failed")
            except (ValueError, OSError):
                telegram_status = "failed"
            receipt({"telegram_status": telegram_status,
                     "telegram_message_id": telegram_message_id if telegram_status == "sent" else None})
            if telegram_status == "sent":
                telegram_to = receipts.get("telegram_to") if manual else "@" + str(settings["telegram_bot"])
        elif (allowed("telegram") and telegram_status not in {"sent", "unknown"} and telegram_account
                and telegram_config.is_file()):
            command = [
                sys.executable, str(telegram_helper),
                "--config", str(telegram_config),
                "--account", telegram_account,
                "--target", telegram_target,
                "--pdf", str(attachment),
                f"--title={detail['title']}",
                "--date", stamp,
            ]
            note = "" if has_pdf else "PDF создать не удалось; отчет приложен как HTML-файл."
            if problems := capture_problem_lines(detail):
                note = " ".join([*problems, note or "PDF приложен к сообщению."])
            if note:
                command.append(f"--note={note}")
            for key, flag in (
                ("drive_folder_url", "--drive-folder-url"),
                ("drive_html_url", "--drive-html-url"),
                ("drive_pdf_url", "--drive-pdf-url"),
            ):
                if drive_links.get(key):
                    command.extend([flag, drive_links[key]])
            receipt({"telegram_status": None, "telegram_message_id": None}, before=True)
            try:
                result = subprocess.run(
                    command, capture_output=True, text=True, timeout=180,
                )
                payload = json.loads(result.stdout or "{}")
                if payload.get("ok") and payload.get("status") == "sent" and isinstance(payload.get("message_id"), int):
                    telegram_status = "sent"
                    telegram_message_id = payload["message_id"]
                else:
                    telegram_status = payload.get("status") if payload.get("status") in {
                        "auth_required", "dependency_missing", "missing_pdf", "failed", "unknown"
                    } else "unknown"
            except (ValueError, subprocess.TimeoutExpired):
                # A lost acknowledgement is not evidence that Telegram rejected
                # the upload. Require an explicit retry to avoid duplicates.
                telegram_status = "unknown"
            except OSError:
                telegram_status = "failed"
            receipt({"telegram_status": telegram_status,
                     "telegram_message_id": telegram_message_id if telegram_status == "sent" else None})
            if telegram_status == "sent":
                telegram_to = telegram_target
        twenty = {key: previous[key] for key in TWENTY_OUTCOME if key in previous}
        if (allowed("twenty") and twenty.get("twenty_status") not in {"sent", "unknown", "skipped"}
                and (manual or not twenty.get("twenty_note_id") and twenty.get("twenty_status") != "needs_choice")):
            updating = bool(twenty.get("twenty_note_id"))
            twenty = {key: twenty[key] for key in (*TWENTY_RECEIPT, "twenty_choice") if key in twenty}
            result = self._deliver_twenty(detail, settings, previous,
                                          lambda: None if updating else receipt(dict.fromkeys(TWENTY_RECEIPT), before=True))
            twenty.update(result)
            if "twenty_status" in held or (updating and result["twenty_status"] == "sent"):
                receipt({key: twenty.get(key) for key in TWENTY_RECEIPT})
        outcome = {
            **twenty,
            "drive_status": drive_status,
            "drive_error": drive_error,
            "drive_folder": drive_folder,
            **drive_links,
            "drive_links_status": "ready" if drive_links else "unavailable",
            "mail_status": mail_status,
            "gmail_message_id": gmail_message_id,
            "mail_error": mail_error,
            "mail_unread": mail_unread,  # None also clears an earlier self-send's result on a resend
            "telegram_status": telegram_status,
            "telegram_message_id": telegram_message_id,
            # Where each confirmed delivery went: After names it even after the settings change.
            **({"mail_to": mail_to} if mail_to else {}),
            **({"telegram_to": telegram_to} if telegram_to else {}),
        }
        return outcome

    def choose_twenty_record(self, meeting_id: str, choice: dict) -> None:
        """The person's pick for a meeting the CRM could not match by itself (MEETONTRACK-146)."""
        identity = _safe(str(meeting_id))
        with self.report_gate(self.report_identity(identity)), self.lock:
            path = self.reports_root / identity / "report.json"
            report = _json(path, {})
            if not report:
                raise ValueError("report_not_ready")
            if report.get("twenty_status") in {"sent", "unknown"}:
                raise ValueError("twenty_already_sent")
            report["twenty_choice"] = choice
            report.pop("twenty_candidates", None)
            _atomic_json(path, report)
            detail = self.report_detail(identity) or {}
        import twenty_crm
        # The next meeting with these people, their company domain or this recurring title goes there too.
        twenty_crm.Memory(self.config_root / "twenty-records.json").remember(
            twenty_crm.memory_keys([str(a) for a in detail.get("remote_attendees") or []],
                                   str(detail.get("source_title") or detail.get("title") or "")), choice)

    def skip_twenty(self, meeting_id: str) -> dict:
        """The person's "No CRM" for this meeting (MEETONTRACK-291): no note, no reminder, no retry."""
        identity = _safe(str(meeting_id))
        with self.report_gate(self.report_identity(identity)), self.lock:
            path = self.reports_root / identity / "report.json"
            report = _json(path, {})
            if not report:
                raise ValueError("report_not_ready")
            if report.get("twenty_status") in {"sent", "unknown"}:
                raise ValueError("twenty_already_sent")
            report["twenty_status"] = "skipped"
            report.pop("twenty_candidates", None)
            report.pop("twenty_choice", None)
            _atomic_json(path, report)
        return {"twenty_status": "skipped"}

    def _call_context(self, detail: dict, *, own: bool = False) -> tuple[list[dict], str]:
        """The call's calendar events (and the internal notes beside it) and the text of those and its memo.
        own: only what the person wrote: events they organize and their memo files, never an invite's text
        (a memo the app wrote quotes it)."""
        def read(source, default):
            try:
                return source(detail) or default
            except Exception:  # an unreadable calendar or memo never blocks a delivery
                return default
        events = read(self.call_events, [])
        plan = read(self.memo_plan, {})
        if own:
            events = [event for event in events if (event.get("organizer") or {}).get("self")]
            plan = {} if str(plan.get("id") or "").startswith("app-") else plan
        text = "\n".join([*(str(event.get("description") or "") for event in events),
                          *(str(plan.get(key) or "") for key in ("memo_markdown", "intro", "title"))])
        return events, text

    def outcome_markdown(self, detail: dict) -> str:
        """The call's outcome for the client's hub (MEETONTRACK-242): the report's own lines, no new summary."""
        subject, header = self.mail_identity(detail)
        journal = [item for item in detail.get("journal") or []
                   if item.get("category") != "OPEN_QUESTION" or item.get("status") not in {"resolved", "closed"}]
        def lines(*categories):
            return list(dict.fromkeys(filter(None, (self._brief_line(item.get("text")) for item in journal
                                                    if item.get("category") in categories))))[:12]
        report = _json(self.reports_root / _safe(str(detail.get("meeting_id") or "")) / "report.json", {})
        parts = [f"# {subject.removesuffix(' · MeetOnTrack')}", "", *(f"- {line}" for line in header)]
        if report.get("drive_folder_url"):
            parts.append(f"- Отчет: {report['drive_folder_url']}")
        for heading, items in (("Суть", self.report_summary(detail)), ("Решения", lines("DECISION")),
                               ("Обязательства", lines("COMMITMENT")), ("Открытые вопросы", lines("OPEN_QUESTION")),
                               ("Следующие шаги", self.report_next_steps(detail))):
            if items:
                parts += ["", f"## {heading}", *(f"- {item}" for item in items)]
        return "\n".join(parts) + "\n\nЗаписано MeetOnTrack.\n"

    def sync_call_outcomes(self, roots: list[tuple[str, str]], *, limit: int = 3, days: int = 14,
                           push: bool = True) -> int:
        """Background pass (MEETONTRACK-204, -242): old calls waiting for a CRM pick are matched once more with
        the event, guest and note links, and a delivered call's outcome goes to the hub its memo names."""
        import knowledge_hub
        settings = self.delivery_settings.read()
        now = datetime.now().astimezone()
        done = 0
        for path in sorted(self.reports_root.glob("*/report.json"), key=lambda item: item.stat().st_mtime, reverse=True):
            if done >= limit:
                break
            meta = _json(path, {})
            rematch = (meta.get("twenty_status") == "needs_choice" and not meta.get("twenty_choice")
                       and not meta.get("twenty_note_id")
                       and meta.get("twenty_rematch") != TWENTY_REMATCH and delivery_enabled(settings, "twenty"))
            # "no_hub" is checked again hourly: the calendar may not have been ready (right after an update), or
            # the hub link is added to the event later; past the window it becomes too_old.
            outcome = not meta.get("kb_status") or (
                meta.get("kb_status") == "no_hub"
                and (now - (_date(meta.get("kb_checked_at")) or now - timedelta(hours=2))).total_seconds() >= 3600)
            if not (rematch or outcome):
                continue
            identity = path.parent.name
            ready_at = _date(str(meta.get("ready_at") or ""))
            ready_epoch = ready_at.timestamp() if ready_at else None
            if not self.after.gate(identity, ready_epoch)["open"]:
                continue  # held or still being edited: the next pass looks again
            gate = self.report_gate(identity)
            if not gate.acquire(blocking=False):
                continue
            try:
                if rematch:
                    receipts = self.delivery_receipts(path.parent)
                    rematch = (meta == _json(path, {}) and not receipts.get("twenty_note_id")
                               and receipts.get("twenty_status") not in {"sent", "unknown"})
                    if not rematch and not outcome:
                        continue
                detail = self.report_detail(identity) or {}
                started = _date(detail.get("started_at"))
                old = not started or (now - started).days > days
                if not detail or not self._ready_for_delivery(detail):
                    # An old call that never becomes deliverable was rebuilt every minute, forever: 29 such
                    # reports held a core 10-20 s of each minute with no call at all (MEETONTRACK-290).
                    if not (outcome and old):
                        continue
                    rematch = False
                found = (knowledge_hub.find_hub(self._call_context(detail, own=True)[1], roots)
                         if outcome and not old else None)
                if (rematch or found) and self.after.begin_send(identity, ready_epoch) is None:
                    continue  # Hold came while the report was read
                changes: dict = {}
                if rematch:
                    pdf = self.report_path(identity, "meeting-report.pdf")
                    delivery = self.deliver(detail, {**meta, "pdf_path": str(pdf or "")}, previous=dict(meta),
                                            channels={"twenty"}, manual=True)
                    changes.update({key: value for key, value in delivery.items() if key.startswith("twenty_")},
                                   twenty_rematch=TWENTY_REMATCH)
                if outcome and old:
                    changes["kb_status"] = "too_old"  # a call from before this feature: not written back now
                elif outcome:
                    if found:
                        title = re.sub(r"\s+", " ", str(detail.get("title") or ""))[:80]
                        changes.update(knowledge_hub.write(found[0], found[1], identity, started.strftime("%Y-%m-%d"),
                                                           title, self.outcome_markdown(detail), push=push))
                    else:
                        changes.update(kb_status="no_hub", kb_checked_at=now.isoformat(timespec="seconds"))
                with self.lock:
                    current = _json(path, {})
                    if current:
                        current.update(changes)
                        _atomic_json(path, current)
                done += 1
            except Exception as exc:  # one call must not stop the others
                print(f"call outcome sync failed: {type(exc).__name__}", flush=True)
            finally:
                self.after.end_send(identity)
                gate.release()
        return done

    def _deliver_twenty(self, detail: dict, settings: dict, previous: dict | None, before_write) -> dict:
        """One CRM note per meeting (MEETONTRACK-146); the full transcript stays here."""
        import twenty_crm
        try:
            client = self.delivery_settings.twenty_client()
        except ValueError:
            return {"twenty_status": "auth_required", "twenty_error": "twenty_settings_required"}
        journal = detail.get("journal") or []
        def lines(*categories, open_only=False):
            return list(dict.fromkeys(filter(None, (
                self._brief_line(item.get("text")) for item in journal if item.get("category") in categories
                and not (open_only and item.get("status") in {"resolved", "closed"})))))[:12]
        sections = {"decisions": lines("DECISION"), "commitments": self._edited_lines(detail, "next_steps") or lines("COMMITMENT"),
                    "questions": lines("OPEN_QUESTION", open_only=True)}
        if summary := self._edited_lines(detail, "summary"):
            sections["summary"] = summary
        elif not any(sections.values()):
            sections["summary"] = list((detail.get("overview") or {}).get("points") or [])[:5]
        attendees = [*map(str, detail.get("remote_attendees") or []),
                     *(str(p.get("email") or p.get("name") or "") for p in detail.get("participants") or []
                       if isinstance(p, dict))]
        names = [str(p.get("name") or "") for p in detail.get("participants") or [] if isinstance(p, dict)]
        # Names the recorder put to far-end voices also find the CRM record (MEETONTRACK-197).
        # A full name finds the person only when exactly one record has it (twenty_crm._people).
        heard = list(dict.fromkeys(str(item.get("speaker")) for item in detail.get("transcript") or []
                                   if item.get("speaker_confidence") == "recorder-naming" and item.get("speaker")))
        # Repeated remote Zoom chips also identify guests who never spoke (MEETONTRACK-197).
        zoom = [frame for frame in detail.get("frames") or [] if frame.get("participant_platform") == "zoom"]
        if zoom:
            owners = self.meeting_owners(detail)
            aliases = self._tile_names(detail, detail.get("transcript", []))
            heard += [name for name, count in zoom_label_counts(zoom, owners, aliases).items()
                      if count >= 2 and self._known_speaker(name) and name not in heard]
        attendees += [name for name in heard if name not in attendees]
        names += heard
        # MEETONTRACK-204: the call's own calendar event and memo, read again now, not only what the live
        # state caught: the invitees' e-mails, and CRM record links written in the memo or the event.
        events, linked = self._call_context(detail)
        calls = [event for event in events if not event.get("note")]  # notes: internal events next to the call
        if len(calls) == 1:
            for person in _guests(calls[0]):
                attendees += [value for value in (person.get("email"), person.get("name")) if value and value not in attendees]
            names.append(str(calls[0].get("title") or ""))
        choice = (previous or {}).get("twenty_choice")
        if not choice and not (previous or {}).get("twenty_note_id"):
            choice = twenty_crm.linked_record(linked, str(settings.get("twenty_url") or ""))
        return twenty_crm.deliver(
            client, meeting_id=detail["meeting_id"], title=str(detail.get("title") or ""),
            texts=[str(detail.get("source_title") or ""), *names],
            memory_title=str(detail.get("source_title") or detail.get("title") or ""),
            memory=twenty_crm.Memory(self.config_root / "twenty-records.json"),
            started=_date(detail.get("started_at")) or datetime.now().astimezone(), attendees=attendees,
            sections=sections, choice=choice, money_filter=False,  # the CRM is the owner's own: deal amounts belong there (owner 2026-12-08)
            before_write=before_write, previous=previous)

    def report_path(self, meeting_id: str, relative: str) -> Path | None:
        base = (self.reports_root / _safe(meeting_id)).resolve()
        target = (base / relative).resolve()
        if base not in target.parents and target != base:
            return None
        return target if target.is_file() else None

    def frame_path(self, frame_id: str) -> Path | None:
        for item in self.frames:
            if str(item.get("id")) == frame_id:
                path = Path(str(item.get("path") or ""))
                return path if path.is_file() else None
        return None

    @staticmethod
    def _brief_line(value: object, limit: int = 220) -> str:
        """Keep the executive page readable without manufacturing a summary."""
        line = re.sub(r"\s+", " ", str(value or "")).strip()
        line = re.split(r"\b(?:Источник|Основание|Provenance)\s*:", line, maxsplit=1, flags=re.IGNORECASE)[0].strip()
        line = re.sub(
            r"^(?:FACT|DECISION|COMMITMENT|ASK|RISK|ФАКТ|РЕШЕНИЕ)\s*[—:–-]\s*",
            "", line, flags=re.IGNORECASE,
        )
        if len(line) <= limit:
            return line
        sentence_end = [match.end() for match in re.finditer(r"[.!?](?=\s|$)", line[:limit])]
        if sentence_end and sentence_end[-1] >= 70:
            return line[:sentence_end[-1]]
        return line[:limit].rsplit(" ", 1)[0].rstrip(".,;: ") + "…"

    @staticmethod
    def _followup_sentence(value: object) -> str:
        """Require an explicit next action, not merely a future-sounding fact."""
        text = str(value or "").replace("\\n", " ")
        text = re.split(r"\b(?:Источник|Основание|Provenance)\s*:", text, maxsplit=1, flags=re.IGNORECASE)[0]
        action = re.compile(
            r"\b(?:(?:пришл|отправ|подготов|покаж|созвон|назнач|запланир|запрошен|"
            r"договорил|согласовал|предостав|передад)\w*|"
            r"will\s+(?:send|prepare|share|schedule|show|provide)|"
            r"agreed\s+to|follow[ -]?up)\b",
            re.IGNORECASE,
        )
        for sentence in re.split(r"(?<=[.!?;])\s+", text):
            if re.search(r"\bне\s+(?:договорил|согласовал|подготов|отправ|предостав)\w*", sentence, re.IGNORECASE):
                continue
            if action.search(sentence):
                line = sentence.strip().lstrip("; ")
                return line[:1].upper() + line[1:]
        return ""

    @staticmethod
    def _known_speaker(value: object) -> bool:
        name = str(value or "").strip()
        return bool(name) and not (
            name.casefold() in {"я", "me", "you", "собеседник", "собеседники", "participant", "участник", "голос не подтверждён", "голос не подтвержден", "распределить"}
            or " / " in name or name.casefold() in {"unknown", "them", "speaker", "remote"}
            or re.fullmatch(r"(?:спикер|speaker|remote|участник|собеседник|восстановленный голос)[ -]?\d+", name, re.IGNORECASE)
        )

    @classmethod
    def speech_leader(cls, segments: list[dict]) -> tuple[str, float]:
        return cls._speech(segments)[:2]

    @classmethod
    def _speech(cls, segments: list[dict]) -> tuple[str, float, bool]:
        """MEETONTRACK-247: leader name, share of speech and whether it is a talk. An unnamed voice can lead one."""
        speech = Counter()
        names = {}
        for item in segments:
            size = len(str(item.get("text") or "").strip())
            if not size:
                continue
            name = str(item.get("speaker") or "").strip()
            voice = item.get("voice_id")
            manual = item.get("speaker_identity") == "manual"
            key = f"voice:{voice}" if voice and item.get("speaker_identity") != "unverified" else ""
            if item.get("source") == "microphone" and not manual:
                key = "self"
                names[key] = name if cls._known_speaker(name) else "Я"
            elif (cls._known_speaker(name) and item.get("speaker_identity") != "unverified"
                  and (manual or not item.get("shared_voice"))
                  and item.get("speaker_confidence") not in {"calendar-one-on-one", "zoom-room-host", "spoken-mixed-block"}):
                if not key or manual:
                    key = "name:" + name.casefold()
                if names.setdefault(key, name).casefold() != name.casefold():
                    names[key] = ""  # Conflicting names on one channel cannot identify a speaker.
            speech[key] += size
        if not speech:
            return "", 0, False
        leader, size = speech.most_common(1)[0]
        if not leader or list(speech.values()).count(size) > 1 or names.get(leader) == "":
            return "", 0, False
        total = sum(speech.values())
        share = size / total
        # A long answer at the start of a conversation is not yet a talk.
        return names.get(leader, ""), share, total >= 3000 and share >= .7

    @classmethod
    def is_talk(cls, segments: list[dict]) -> bool:
        return cls._speech(segments)[2]

    @classmethod
    def _front_participants(cls, detail: dict, owners=()) -> tuple[list[dict], str]:
        """Only observed names and explicitly supplied contacts are shown."""
        people: dict[str, dict] = {}
        if saved := (detail.get("speaker_names") or {}).get("self"):
            owners = [*owners, saved]
        frames = detail.get("frames", [])
        segments = detail.get("transcript", [])
        aliases = cls._tile_names(detail, segments)
        spellings = Counter(n.casefold() for n in set(aliases.values()))

        def person(name: str) -> dict:
            key = name.strip().casefold()
            if spellings[key] > 1:
                key = name.strip()
            return people.setdefault(key, {"name": name.strip(), "speech": 0, "contacts": [], "seen": set(), "about": None})

        for item in detail.get("participants", []):
            name = str(item.get("name") or "").strip()
            if not cls._known_speaker(name):
                continue
            entry = person(name)
            entry["seen"].add("контекст встречи")
            for identity in item.get("identities", []):
                value = str(identity.get("value") or "").strip()
                if value and value not in entry["contacts"]:
                    entry["contacts"].append(value)
            for fact in item.get("public_facts", []):
                source_url = str(fact.get("url") or "").strip()
                fact_text = cls._brief_line(fact.get("text"), 140)
                if fact_text and source_url.startswith(("https://", "http://")):
                    entry["about"] = {"text": fact_text, "url": source_url}
                    break

        # Invited is not attested: the reason says so (MEETONTRACK-197).
        for name in detail.get("remote_attendees") or []:
            name = str(name or "").strip()
            if "@" not in name and len(name) <= 80 and cls._known_speaker(name):
                person(name)["seen"].add("приглашение в календаре")

        segments = zoom_segments(segments, frames, owners, aliases)
        for item in segments:
            name = str(item.get("speaker") or "").strip()
            if cls._known_speaker(name) and item.get("speaker_identity") != "unverified":
                entry = person(name)
                entry["speech"] += len(str(item.get("text") or ""))
                entry["seen"].add("хозяин комнаты Zoom по заголовку окна"
                                  if item.get("speaker_confidence") == "zoom-room-host" else "стенограмма")

        accounts = Counter()
        for item in frames:
            name = aliases.get(item.get("speaker"), "")
            if cls._known_speaker(name):
                person(name)["seen"].add("активная плитка Meet" if item.get("speaker_confidence") == "meet-active-tile" else "кадр встречи")
            if item.get("participant_platform") != "zoom" and not shared_frame(item):
                platform = "Teams" if item.get("participant_platform") == "teams" else "Meet"
                accounts.update({(platform, aliases[label]) for label in item.get("participant_labels") or []
                                 if isinstance(label, str) and aliases.get(label)})
        for label, count in zoom_label_counts(frames, aliases=aliases).items():
            accounts["Zoom", label] = count
        for (platform, label), count in accounts.items():
            if count >= 2 and cls._known_speaker(label):
                person(label)["seen"].add(f"аккаунт {platform}")

        for item in detail.get("meeting_chat", []):
            name = str(item.get("sender") or "").strip()
            if not cls._known_speaker(name):
                continue
            entry = person(name)
            entry["seen"].add("чат")
            message = str(item.get("text") or "")
            for match in re.findall(r"https?://t\.me/[A-Za-z0-9_]{5,}|(?:telegram|телеграм)\s*[:—-]\s*@[A-Za-z0-9_]{5,}", message, re.IGNORECASE):
                if match not in entry["contacts"]:
                    entry["contacts"].append(match)

        spoken_text = " ".join(str(item.get("text") or "") for item in detail.get("transcript", []))
        for entry in people.values():
            first_name = entry["name"].split()[0]
            # Case-sensitive: a name is written capitalised; "sure"/"mark(et)"
            # in ordinary speech does not attest a name (MEETONTRACK-104).
            if (len(first_name) >= 4 and first_name[:1].isupper()
                    and re.search(rf"(?<!\w){re.escape(first_name)}\w*", spoken_text)):
                entry["seen"].add("имя звучит в разговоре")

        ranked = sorted(people.values(), key=lambda item: (-item["speech"], item["name"].casefold()))
        main = (detail.get("_speech") or cls.speech_leader(segments))[0]
        if main == "Я":
            main = (detail.get("speaker_names") or {}).get("self") or main
        return ranked, main if main and not detail.get("capture_warnings") else "Не определен по записи"

    @staticmethod
    def _fact_checks_html(items: list[dict], esc) -> str:
        """Settled checks only; a link appears only for a source the app verified."""
        labels = {"confirmed": "Подтверждено", "refuted": "Опровергнуто",
                  "unclear": "Нет подтверждения или опровержения"}
        rows = []
        for item in items:
            if item.get("status") not in labels:
                continue
            segment = item.get("segment") or {}
            assigned = segment.get("speaker_identity") == "manual" or segment.get("speaker_id") == "unassigned"
            speaker = "Вы" if segment.get("source") == "microphone" and not assigned else (
                segment.get("speaker_label") or segment.get("speaker") or "Собеседник")
            links = []
            for source in item.get("sources", []) if item.get("status") != "unclear" else []:
                url = str(source.get("url") or source.get("location") or "")
                links.append(f'<a href="{esc(url)}">{esc(url)}</a>' if url.startswith(("https://", "http://"))
                             else esc(url))
            fact = f'<p>На самом деле: {esc(item.get("fact"))}</p>' if item.get("status") == "refuted" else ""
            source_html = f'<small class="provenance">Источник: {", ".join(links)}</small>' if links else ""
            citation = esc(speaker)
            if segment.get("source") == "meeting_chat":
                citation += ' · <a href="#chat">Чат встречи</a> ' + esc(segment.get("displayed_at", ""))
            rows.append(f'<article class="note"><div class="time">{esc(labels[item["status"]])} · {citation}</div>'
                        f'<p>{esc(item.get("claim"))}</p>{fact}{source_html}</article>')
        return "".join(rows)

    @staticmethod
    def _memo_check_html(memo_check: dict | None, removed, esc) -> str:
        """The memo check in the report: answered and open memo questions, statements that differ."""
        if not isinstance(memo_check, dict) or not memo_check.get("state") or memo_check == NOT_CHECKED:
            return ""  # never checked (an old call): the report says nothing about it
        if memo_check["state"] != "done":
            reasons = {"ai_needs_choice": "ИИ не выбран или не может выполнить сверку",
                       "ai_unavailable": "выбранный ИИ сейчас недоступен",
                       "timeout": "ИИ не ответил вовремя", "ai_no_answer": "ИИ не дал ответа",
                       "too_long": "расшифровка слишком длинная для сверки"}
            return (f'<section id="memo-check"><h2>Сверка с мемо</h2><p class="empty">Сверки с мемо нет: '
                    f'{esc(reasons.get(memo_check.get("reason"), "ошибка при сверке"))}.</p></section>')
        removed = set(removed or ())

        def said(item: dict) -> str:
            moment = _date(str(item.get("at") or ""))
            where = esc(item.get("speaker") or "")
            if item.get("source") == "meeting_chat":
                where += ' · <a href="#chat">Чат встречи</a> ' + esc(item.get("displayed_at", ""))
            elif moment:
                where = " · ".join(filter(None, [where, moment.astimezone().strftime("%H:%M:%S")]))
            return f'<p>«{esc(item.get("quote"))}»</p><small class="provenance">{where}</small>'

        questions = [item for item in memo_check.get("questions") or [] if f"memo:{item.get('id')}" not in removed]
        answered = "".join(f'<article class="note"><p><strong>{esc(item.get("text") or item.get("id"))}</strong></p>'
                           f'{said(item)}</article>' for item in questions if item.get("status") == "answered")
        open_items = "".join(f'<li>{esc(item.get("text") or item.get("id"))}</li>'
                             for item in questions if item.get("status") != "answered")
        differs = "".join(f'<article class="note"><p>В мемо: {esc(item.get("memo"))}</p>{said(item)}</article>'
                          for item in memo_check.get("differs") or [] if item.get("key") not in removed)
        body = (f'{"<h3>Отвечено на звонке</h3>" + answered if answered else ""}'
                f'{"<h3>Осталось без ответа</h3><ul>" + open_items + "</ul>" if open_items else ""}'
                f'{"<h3>Расходится с мемо</h3>" + differs if differs else ""}')
        return f'<section id="memo-check"><h2>Сверка с мемо</h2>{body}</section>' if body else ""

    @staticmethod
    def _edited_lines(detail: dict, field: str) -> list[str] | None:
        text = (detail.get("after_edits") or {}).get(field)
        return [line.strip() for line in str(text).splitlines() if line.strip()][:10] if text else None

    @staticmethod
    def _journal_groups(detail: dict) -> dict[str, list[dict]]:
        groups: dict[str, list[dict]] = {}
        for item in detail.get("journal", []):
            groups.setdefault(str(item.get("category") or "OTHER"), []).append(item)
        return groups

    @staticmethod
    def _recorder_note(detail: dict) -> list[list[str]]:
        """The recorder's summary.md as its sections in order: about, key points, decisions, action items,
        open questions (capture Summarizer.swift; headings are translated, so only the order is known).

        Used for talks and when the live journal holds nothing for the report's opening (MEETONTRACK-238)."""
        path = Path(str(detail.get("recording_dir") or "")) / "summary.md"
        try:
            text = path.read_text(encoding="utf-8") if detail.get("recording_dir") else ""
        except (OSError, UnicodeError):
            return []
        sections: list[list[str]] = []
        for line in text.splitlines():
            if line.startswith("## "):
                sections.append([])
            elif sections and line.strip():
                sections[-1].append(re.sub(r"\*\*(.+?)\*\*", r"\1", line.strip()))
        return sections

    def _summary_wait(self, detail: dict) -> bool:
        """The recorder is writing summary.md right now (its transcribe.log says "summarizing with" and
        nothing after): wait for it, at most 3 minutes. No summarizer, no wait."""
        log = Path(str(detail.get("recording_dir") or "")) / "transcribe.log"
        try:
            if not detail.get("recording_dir") or time.time() - log.stat().st_mtime >= 180:
                return False
            last = [line for line in log.read_text(encoding="utf-8", errors="replace").splitlines()[-20:]
                    if "summar" in line]
        except OSError:
            return False
        return bool(last) and "summarizing with" in last[-1]

    def report_summary(self, detail: dict) -> list[str]:
        """The report's "Суть звонка" lines; the After screen shows these same lines (MEETONTRACK-163)."""
        edited = self._edited_lines(detail, "summary")
        if edited is not None:
            return edited
        groups = self._journal_groups(detail)
        if (detail.get("_speech") or self._speech(detail.get("transcript", [])))[2]:
            # MEETONTRACK-247: a closing DECISION is never the fallback for a talk, an empty summary says so.
            points = []
            if not detail.get("explicit_boundary"):
                for directory in detail.get("recording_dirs") or [detail.get("recording_dir")]:
                    note = self._recorder_note({"recording_dir": directory})
                    if len(note) > 1:
                        points.extend(re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", line) for line in note[1])
            if not points:
                points = [item.get("text") for item in groups.get("FACT", []) if item.get("source") != "screen"
                          and not re.search(r"(?:На экране|Источник:\s*OCR)", str(item.get("text") or ""), re.I)]
                if len(points) == 1:  # One live note, often the handover to questions, is no summary of a talk.
                    points = []
            points = list(dict.fromkeys(filter(None, (self._brief_line(p, 240) for p in points))))
            if len(points) > 3:
                points = [points[0], points[(len(points) - 1) // 2], points[2 * len(points) // 3]]
            questions = {}
            for item in detail.get("journal", []):
                if item.get("category") in {"OPEN_QUESTION", "INCOMING_QUESTION"} and (
                        question := item.get("question") or item.get("text")):
                    questions[question] = item.get("answer") or item.get("answer_quote") or questions.get(question, "")
            brief = points
            for question, answer in list(questions.items())[:2]:
                question = self._brief_line(question, 120)
                brief.append(f"{question} {self._brief_line(answer, 239 - len(question))}".strip())
            return brief
        brief = []
        for category in ("DECISION", "FACT", "COMMITMENT"):
            for item in groups.get(category, [])[-2:]:
                if category == "FACT" and re.search(r"(?:На экране|Источник:\s*OCR)", str(item.get("text") or ""), re.IGNORECASE):
                    continue
                line = self._brief_line(item.get("text"), 240)
                if line and line not in brief:
                    brief.append(line)
        if not brief:
            note = self._recorder_note(detail)
            about = " ".join(note[0]) if note else ""
            decisions = [line[2:] for line in (note[2] if len(note) > 2 else []) if line.startswith("- ")]
            brief = [line for line in (self._brief_line(text, 240) for text in [about, *decisions]) if line]
        return brief[:3]

    def report_next_steps(self, detail: dict) -> list[str]:
        """The report's "Следующие шаги" lines; the After screen shows these same lines."""
        edited = self._edited_lines(detail, "next_steps")
        if edited is not None:
            return edited
        groups = self._journal_groups(detail)
        followups = []
        for item in [*groups.get("COMMITMENT", []), *groups.get("FACT", [])]:
            line = self._brief_line(self._followup_sentence(item.get("text")), 220)
            if line and line not in followups:
                followups.append(line)
        if not followups:
            note = self._recorder_note(detail)
            followups = [line for line in (self._brief_line(item[2:], 220)
                                           for item in (note[3] if len(note) > 3 else []) if item.startswith("- "))
                         if line]
        return followups[:5]

    def meeting_owners(self, detail: dict) -> list[str]:
        saved = (detail.get("speaker_names") or {}).get("self")
        # Live snapshots do not carry the edits saved in meeting.json.
        if "speaker_names" not in detail and detail.get("meeting_id"):
            saved = self._meeting_header(self.archive_root / _safe(detail["meeting_id"]) / "meeting.json").get("self_name")
        me, _ = recorder_names(detail.get("recording_dir"))
        owners = [saved, me, *self.owner_names()]
        owners.extend(s.get("speaker") for s in detail.get("segments", detail.get("transcript", []))
                      if s.get("source") == "microphone")
        return list(dict.fromkeys(name.strip() for name in owners if self._known_speaker(name)))

    def _meeting_people(self, detail: dict) -> tuple[list[str], str]:
        owners = self.meeting_owners(detail)
        ranked, _ = self._front_participants(detail, owners)
        # Old recordings may have no self label. Only use a Zoom host also seen off the far track.
        source = detail.get("source_title") or detail.get("title") or ""
        if not owners and (host := re.fullmatch(r"(.+)['’]s Zoom Meeting", source.removesuffix(" 🔊"), re.I)):
            if any(p["name"] == host[1] and not p["speech"] and p["seen"] & {"кадр встречи", "аккаунт Zoom"}
                   for p in ranked):
                owners.append(host[1])
        from twenty_crm import same_person_name
        # A first-name-only alias must not override a more specific owner name.
        full = [owner for owner in owners if len(owner.split()) > 1]
        # A panel or slide alone is not attendance. Repeated active tiles can confirm a silent guest.
        tiles = Counter(f.get("speaker") for f in detail.get("frames", []) if f.get("speaker"))
        confirmed = {s.get("speaker") for s in detail.get("transcript", [])
                     if s.get("speaker_confidence") not in ZOOM_OCR_SPEAKERS}
        people = {}
        for item in ranked:
            name = item["name"]
            if re.search(r",|\d[^\w\s]", name) or not any(c.isupper() for c in name):
                continue
            if any(same_person_name(name, owner) for owner in (full or owners)):
                continue
            if name not in confirmed and not item["seen"] & {"контекст встречи", "чат"}:
                if tiles[name] < 2 or (name.isupper() and len(name) <= 4):
                    continue  # Short OCR fragments can also label a few transcript lines.
                if not item["speech"] and "аккаунт Zoom" not in item["seen"]:
                    continue
            people.setdefault("".join(name.casefold().split()), name)
        return list(people.values())[:3], next(iter(owners), "")

    def _app_title(self, app: str, detail: dict) -> str:
        people, owner = self._meeting_people(detail)
        if people:
            return f"{app}: {', '.join(people)}" + (f" — {owner}" if owner else "")
        started = _date(str(detail.get("started_at") or ""))
        return f"{app}: {started.astimezone():%d.%m.%Y %H:%M}" if started else app

    def mail_identity(self, detail: dict) -> tuple[str, list[str]]:
        """Subject and body header of a report message: who, about what, when (MEETONTRACK-241).

        The window title ("Claude Code") says nothing about the call; names and the gist do."""
        people, _ = self._meeting_people(detail)
        note = self._recorder_note(detail)
        about = " ".join(note[0]) if note else ""
        gist = re.split(r"(?<=[.!?])\s", about.strip(), maxsplit=1)[0] or next(iter(self.report_summary(detail)), "")
        gist = re.sub(r"\s+", " ", gist).strip().rstrip(".")
        if len(gist) > 70:
            gist = gist[:70].rsplit(" ", 1)[0].rstrip(",;:—-") + "…"
        started, ended = (moment.astimezone() if moment else None  # the reader's clock, as the report header
                          for moment in (_date(detail.get("started_at")), _date(detail.get("ended_at"))))
        when = started.strftime("%d.%m.%Y %H:%M") if started else ""
        who = ", ".join(people) or "собеседник не определен"
        subject = " · ".join(filter(None, [who, gist, when])) + " · MeetOnTrack"
        minutes = round((detail.get("duration_seconds") or 0) / 60)
        header = [
            f"С кем: {who}",
            f"О чем: {gist or 'не определено'}",
            "Когда: " + " ".join(filter(None, [when, f"– {ended.strftime('%H:%M')}" if ended else "",
                                               started.strftime("(%Z)") if started and started.tzname() else ""])),
            f"Длительность: {minutes} мин" if minutes else "",
            f"Окно звонка: {detail.get('title') or 'неизвестно'}",
            f"ID встречи: {detail.get('meeting_id', '')}",
        ]
        return subject, [line for line in header if line]

    def _report_html(self, detail: dict, frames: list[dict]) -> str:
        esc = lambda value: html.escape(str(value or ""))
        def note_text(item):
            text = esc(item.get("text"))
            url = str(item.get("url") or "")
            if item.get("url_source") == "web" and url.startswith("https://"):
                return f'{text} — <a href="{esc(url)}">{esc(url)}</a>'
            return text

        def provenance(item):
            notes = []
            if item.get("speaker_confidence") == "zoom-main-tile":
                notes.append("кадр встречи")
            if item.get("spans_boundary"):
                notes.append("Реплика пересекает границу встреч; сохранена целиком в части, где началась.")
            if item.get("boundary_unassigned"):
                notes.append("Время неизвестно; принадлежность к части встречи не подтверждена.")
            if item.get("time_inferred"):
                notes.append("Дата сообщения восстановлена по времени в чате и дате записи.")
            return ''.join('<small class="provenance">' + esc(note) + '</small>' for note in notes)
        title = esc(detail["title"])
        started = _date(detail["started_at"])
        date_label = started.astimezone().strftime("%d.%m.%Y %H:%M") if started else "—"
        duration = _fmt_seconds(detail["duration_seconds"])
        groups = self._journal_groups({**detail, "journal": collapse_links(detail.get("journal", []))})

        labels = {
            "FACT": "Факты", "CONTRADICTION": "Противоречия", "HISTORY": "История",
            "RISK": "Риски", "COMMITMENT": "Обязательства", "DECISION": "Решения",
            "ASK": "Что спросить", "QUESTION": "Заданные вопросы", "NOTE": "Мои заметки",
            "URL": "Ссылки", "PRODUCT": "Продукты", "SERVICE": "Сервисы",
        }
        priority = ["DECISION", "COMMITMENT", "RISK", "ASK", "FACT", "HISTORY"]
        participants, main_speaker = self._front_participants(detail, self.meeting_owners(detail))
        active_tiles = Counter(
            str(item.get("speaker") or "").strip()
            for item in detail.get("frames", [])
            if item.get("speaker_confidence") == "meet-active-tile" and item.get("speaker")
        )
        top_tile, top_tile_count = active_tiles.most_common(1)[0] if active_tiles else ("", 0)
        active_tile_note = (
            f'<p class="uncertain">Чаще всего подсвечен в кадрах Meet: <strong>{esc(top_tile)}</strong> '
            f'({top_tile_count} из {sum(active_tiles.values())} кадров с видимой активной плиткой). '
            'Это не доказательство, что он говорил больше всех.</p>'
            if top_tile else ""
        )
        sources = Counter(str(item.get("source") or "") for item in detail.get("transcript", []))
        audio_identity_note = (
            '<p class="uncertain">Потеряна системная дорожка собеседника. '
            'На отмеченном участке голос не подтвержден; подпись «Я» не означает, '
            'что эту реплику произнесли вы. Пропавшее аудио восстановить из текста нельзя.</p>'
            if detail.get("capture_warnings") else
            f'<p class="uncertain">Фрагменты стенограммы: удаленный звук — {sources["system"]}, '
            f'локальный микрофон — {sources["microphone"]}. Удаленный канал не разделен '
            'надежно между участниками.</p>'
            if main_speaker == "Не определен по записи" and sources["system"] else ""
        )
        roster = "".join(
            f'<li><strong>{esc(person["name"])}</strong> · {esc(", ".join(sorted(person["seen"]))) or "участник"}'
            f'{" · " + esc(", ".join(person["contacts"])) if person["contacts"] else ""}'
            f'{"<br>Публично: " + esc(person["about"]["text"]) + " (<a href=\"" + esc(person["about"]["url"]) + "\">источник</a>)" if person["about"] else ""}</li>'
            for person in participants
        )
        if not roster and detail.get("transcript"):
            microphone_seen = any(item.get("source") == "microphone" for item in detail["transcript"])
            roster = (
                '<li>Вы — локальный микрофон.</li><li>Другие голоса — имена не подтверждены записью или чатом.</li>'
                if microphone_seen else '<li>Голоса есть, но имена участников не подтверждены записью или чатом.</li>'
            )
        summary_items = "".join(f"<li>{esc(line)}</li>" for line in self.report_summary(detail))
        followup_items = "".join(f"<li>{esc(line)}</li>" for line in self.report_next_steps(detail))
        topics = []
        if (not self._is_generic_title(detail["title"])
                and not re.match(r"^(?:Meet|Zoom)\s*[-—]\s*[a-z]{3}-[a-z]{4}-[a-z]{3}$", detail["title"], re.IGNORECASE)):
            topics.append(self._brief_line(detail["title"], 120))
        for category in ("QUESTION", "DECISION", "FACT"):
            for item in groups.get(category, [])[:2]:
                if category == "FACT" and re.search(r"(?:На экране|Источник:\s*OCR)", str(item.get("text") or ""), re.IGNORECASE):
                    continue
                line = self._brief_line(item.get("text"), 150)
                if line and line not in topics and not re.search(r"https?://(?:meet\.google\.com|zoom\.us)", line, re.IGNORECASE):
                    topics.append(line)
        topic_items = "".join(f"<li>{esc(line)}</li>" for line in topics[:4])

        portraits, slides, gallery = [], [], []
        for item in frames:
            at = _date(item.get("captured_at"))
            figure = (
                f'<figure><img src="{esc(item["asset"])}" alt="Кадр встречи">'
                f'<figcaption>{esc(item.get("speaker") or item.get("window_title") or "Кадр встречи")} · '
                f'{at.astimezone().strftime("%H:%M:%S") if at else "Время неизвестно"}</figcaption></figure>'
            )
            if item.get("kind") == "participants":
                portraits.append(figure)
            elif item.get("kind") == "shared" and at and detail["transcript"]:
                slides.append((at.timestamp(), figure))
            else:
                gallery.append(figure)

        toc = [
            '<li><a href="#overview">Участники и суть</a></li>',
            '<li><a href="#followups">Следующие шаги</a></li>',
            '<li><a href="#summary">Краткое резюме</a></li>',
        ]
        memo_html = self._memo_check_html(memo_current((detail.get("report") or {}).get("memo_check"),
                                                       detail.get("transcript") or []),
                                          (detail.get("after_edits") or {}).get("removed"), esc)
        if memo_html:
            toc.append('<li><a href="#memo-check">Сверка с мемо</a></li>')
        if detail.get("participants") or portraits:
            toc.append('<li><a href="#participants">Справка о собеседниках</a></li>')
        toc.append('<li><a href="#notes">Заметки и сигналы</a></li>')
        facts_html = self._fact_checks_html(detail.get("fact_checks", []), esc)
        if facts_html:
            toc.append('<li><a href="#fact-checks">Проверка фактов</a></li>')
        if detail["meeting_chat"]:
            toc.append('<li><a href="#chat">Чат встречи</a></li>')
        if gallery:
            toc.append('<li><a href="#frames">Ключевые кадры</a></li>')
        if detail["transcript"]:
            toc.append('<li><a href="#transcript">Стенограмма</a></li>')

        notes_sections = []
        answered = [item for item in groups.get("OPEN_QUESTION", [])
                    if item.get("status") == "resolved" and item.get("answer_quote") and item.get("answer_at")]
        if answered:
            speakers = {line.get("segment_id"): line.get("speaker") for line in detail["transcript"]}
            rows = []
            for item in answered:
                speaker = speakers.get(item.get("answer_segment_id")) or item.get("answer_speaker")
                moment = _date(item["answer_at"])
                clock = moment.astimezone().strftime("%H:%M:%S") if moment else ""
                rows.append(f'<article class="note"><p><strong>{esc(item.get("question") or item["text"])}</strong></p>'
                            f'<p>«{esc(item["answer_quote"])}»</p><small class="provenance">'
                            f'{esc(speaker)} · {clock}</small></article>')
            notes_sections.append("<h3>Отвечено на звонке</h3>" + "".join(rows))
        for category in [*priority, "CONTRADICTION", "QUESTION", "NOTE", "URL", "PRODUCT", "SERVICE"]:
            items = groups.get(category, [])
            if not items:
                continue
            rows = "".join(
                f'<article class="note"><div class="time">{esc(item.get("timecode") or "")}</div>'
                f'<p>{note_text(item)}</p>'
                # Read off the screen (OCR), not necessarily said: a dashboard's service list (MEETONTRACK-238).
                f'{"<small class=\"provenance\">Показано на экране</small>" if item.get("source") == "screen" else ""}'
                f'</article>' for item in items
            )
            notes_sections.append(f'<h3>{esc(labels.get(category, category))}</h3>{rows}')

        chat_html = "".join(
            f'<article class="chat"><strong>{esc(item.get("sender") or "Участник")}</strong>'
            f'<span>{esc(item.get("displayed_at") or "")}</span><p>{esc(item.get("text"))}</p>{provenance(item)}</article>'
            for item in detail["meeting_chat"]
        )
        transcript = []
        for item in detail["transcript"]:
            at = _date(item.get("timestamp"))
            transcript.append((at.timestamp() if at else math.inf,
                f'<article class="utterance"><div><strong>{esc(item.get("speaker") or ("Я" if item.get("source") == "microphone" else "Собеседник"))}</strong>'
                f'<time>{at.astimezone().strftime("%H:%M:%S") if at else "Время неизвестно"}</time></div>'
                f'<p>{esc(item.get("text"))}</p>'
                f'{provenance(item)}'
                f'{"<p class=\"translated\"><strong>EN:</strong> " + esc(item.get("translation_en")) + "</p>" if item.get("translation_en") else ""}'
                f'</article>'
            ))
        if slides:
            transcript.extend(slides)
            transcript.sort(key=lambda row: row[0])  # Capture and speech can have different UTC offsets.
        transcript_html = "".join(fragment for _, fragment in transcript)

        participant_cards = []
        for participant in detail.get("participants", []):
            identities = []
            for identity in participant.get("identities", []):
                label = f'{identity.get("kind", "контакт")}: {identity.get("value", "")}'
                url = str(identity.get("url") or "").strip()
                identities.append(
                    f'<a class="identity" href="{esc(url)}">{esc(label)}</a>'
                    if url.startswith(("https://", "http://"))
                    else f'<span class="identity">{esc(label)}</span>'
                )

            public_facts = []
            for fact in participant.get("public_facts", []):
                source = esc(fact.get("source") or "публичный источник")
                url = str(fact.get("url") or "").strip()
                source_html = (
                    f'<a href="{esc(url)}">{source}</a>'
                    if url.startswith(("https://", "http://")) else source
                )
                public_facts.append(
                    f'<li>{esc(fact.get("text"))}<div class="provenance">Публично · {source_html}</div></li>'
                )

            correspondence = []
            for item in participant.get("prior_correspondence", []):
                scope = str(item.get("scope") or "local")
                badge = "Не найдено" if scope == "none" else "Локальный архив"
                source = str(item.get("source") or "").strip()
                source_html = f'<div class="provenance">Источник: {esc(source)}</div>' if source else ""
                correspondence.append(
                    f'<article class="correspondence"><h4>{esc(item.get("channel") or "Канал")} '
                    f'<span>{esc(item.get("period") or "")}</span></h4>'
                    f'<div class="evidence {esc(scope)}">{badge}</div>'
                    f'<p>{esc(item.get("summary"))}</p>{source_html}</article>'
                )

            caveats = "".join(
                f'<li>{esc(value)}</li>' for value in participant.get("caveats", [])
            )
            participant_cards.append(
                f'<article class="participant"><h3>{esc(participant.get("name") or "Собеседник")}</h3>'
                f'<div class="identities">{"".join(identities)}</div>'
                f'<p>{esc(participant.get("public_summary") or "")}</p>'
                f'{"<h4>Подтвержденная публичная информация</h4><ul>" + "".join(public_facts) + "</ul>" if public_facts else ""}'
                f'{"<h4>Предыдущая коммуникация</h4>" + "".join(correspondence) if correspondence else ""}'
                f'{"<h4>Ограничения данных</h4><ul class=\"caveats\">" + caveats + "</ul>" if caveats else ""}'
                f'</article>'
            )
        participants_html = "".join(participant_cards)
        if portraits:
            participants_html = f'<div class="frames">{"".join(portraits)}</div>' + participants_html

        return f'''<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><title>{title}</title>
<style>
@page {{ size: A4; margin: 18mm 17mm 20mm; @bottom-center {{ content: "MeetOnTrack by aiagentlbs.com · " counter(page) " / " counter(pages); color:#66736d; font-size:9pt; }} }}
*{{box-sizing:border-box}} body{{font-family:"DejaVu Sans",Arial,sans-serif;color:#18211e;line-height:1.48;font-size:10.5pt;margin:0;letter-spacing:0}}
h1{{font-size:26pt;line-height:1.1;margin:0 0 8mm;color:#174c3e}} h2{{font-size:18pt;color:#174c3e;border-bottom:1px solid #cad7d2;padding-bottom:2mm;margin:11mm 0 4mm}} h3{{font-size:13pt;margin:7mm 0 2mm}}
.brand{{font-size:9pt;text-transform:uppercase;letter-spacing:.13em;color:#2c6958;font-weight:700;margin-bottom:5mm}} .meta{{display:flex;gap:10mm;color:#56615d;margin-bottom:8mm}}
.toc{{background:#eff5f2;border:1px solid #d7e3de;border-radius:8px;padding:5mm 7mm}} .toc h2{{border:0;margin:0 0 2mm;font-size:14pt}} a{{color:#205c4c;text-decoration:none}}
.summary{{background:#f7f4ea;border-left:4px solid #b98a2f;padding:4mm 6mm}} li{{margin:0 0 2mm}}
.opening h2{{margin:6mm 0 2mm;font-size:14pt;break-after:avoid-page}} .opening ul{{margin:2mm 0 3mm;padding-left:6mm}}
.opening .roster{{columns:2;column-gap:6mm}} .opening .roster li{{break-inside:avoid}}
.opening .main-speaker{{font-size:9pt;color:#56615d;margin:0 0 2mm}} .opening .main-speaker strong{{color:#174c3e}}
.opening .uncertain{{color:#6c7773;font-size:9pt;margin:1mm 0 3mm}}
.participant{{border:1px solid #d7e3de;border-radius:8px;padding:5mm 6mm;margin:0 0 6mm;background:#fbfdfc}} .participant h3{{color:#174c3e;margin:0 0 2mm}} .participant h4{{margin:5mm 0 1.5mm;font-size:11pt}} .participant p{{margin:2mm 0}}
.identities{{display:flex;flex-wrap:wrap;gap:2mm;margin-bottom:3mm}} .identity{{background:#e8f1ed;border-radius:999px;padding:1mm 3mm;font-size:8.5pt}} .provenance{{font-size:8pt;color:#66736d;margin-top:1mm;overflow-wrap:anywhere}}
.correspondence{{position:relative;border-left:3px solid #86aa9e;padding:1mm 0 2mm 4mm;margin:2mm 0 4mm;break-inside:avoid}} .correspondence h4{{margin:0 0 1mm}} .correspondence h4 span{{font-weight:400;color:#66736d;margin-left:2mm}} .evidence{{display:inline-block;font-size:7.5pt;text-transform:uppercase;letter-spacing:.05em;color:#215848;background:#e8f1ed;border-radius:3px;padding:.5mm 1.5mm}} .evidence.none{{color:#725825;background:#f5eddc}} .caveats{{color:#56615d}}
.note,.chat,.utterance{{break-inside:avoid;border-bottom:1px solid #e0e5e2;padding:2.5mm 0}} .note p,.chat p,.utterance p{{margin:1mm 0 0}} .time,time,.chat span{{font-size:8.5pt;color:#707b77;margin-left:3mm}}
.utterance .translated{{border-left:2px solid #2c6958;padding-left:3mm;background:#eff5f2}}
.frames{{display:grid;grid-template-columns:1fr 1fr;gap:5mm}} figure{{margin:0;break-inside:avoid}} img{{width:100%;height:auto;border:1px solid #d5ddd9;border-radius:5px}} figcaption{{font-size:8.5pt;color:#65706c;margin-top:1mm}}
#transcript figure{{margin:4mm 0}} @media print{{figure img{{max-height:230mm;object-fit:contain}}}}
.capture-problem{{background:#fbe9e7;border-left:4px solid #b3261e;color:#5f1410;padding:2mm 4mm;margin:2mm 0 4mm;font-weight:600}}
.empty{{color:#6c7773;font-style:italic}} .page-break{{break-before:page}}
</style></head><body>
<div class="brand">MeetOnTrack by aiagentlbs.com</div><h1>{title}</h1>
<div class="meta"><span>{esc(date_label)}</span><span>Длительность {esc(duration)}</span><span>{len(detail['transcript'])} реплик</span></div>
{''.join(f'<p class="capture-problem" role="alert">{esc(line)}</p>' for line in capture_problem_lines(detail))}
<section id="overview" class="opening"><h2>Участники</h2>
<p class="main-speaker">Основной спикер по объему распознанной речи: <strong>{esc(main_speaker)}</strong></p>
<ul class="roster">{roster or '<li>Имена участников не подтверждены записью или чатом.</li>'}</ul>
{active_tile_note}
{audio_identity_note}
<p class="uncertain">Имена и контакты показаны только там, где они есть в источниках; роль спикера может требовать ручной проверки.</p></section>
<section id="followups" class="opening"><h2>Следующие шаги</h2><ul>{followup_items or '<li>Автоматически выделенных следующих шагов нет; проверьте стенограмму.</li>'}</ul>
{'' if not followup_items else '<p class="uncertain">Если срок или ответственный не указаны в пункте, они не были подтверждены автоматически.</p>'}</section>
<section id="summary" class="opening"><h2>Суть звонка</h2><div class="summary"><ul>{summary_items or '<li>Проверенное краткое резюме пока не сформировано; см. заметки и стенограмму ниже.</li>'}</ul></div>
<h2>Повестка и темы</h2><ul>{topic_items or '<li>Повестка не зафиксирована; ключевые темы смотрите в резюме.</li>'}</ul></section>
{memo_html}
<nav class="toc"><h2>Оглавление</h2><ol>{''.join(toc)}</ol></nav>
{f'<section id="participants"><h2>Справка о собеседниках</h2>{participants_html}</section>' if participants_html else ''}
<section id="notes"><h2>Заметки и сигналы</h2>{''.join(notes_sections) or '<p class="empty">Заметок пока нет.</p>'}</section>
{f'<section id="fact-checks"><h2>Проверка фактов</h2>{facts_html}</section>' if facts_html else ''}
{f'<section id="chat"><h2>Чат встречи</h2>{chat_html}</section>' if chat_html else ''}
{f'<section id="frames" class="page-break"><h2>Ключевые кадры</h2><div class="frames">{"".join(gallery)}</div></section>' if gallery else ''}
{f'<section id="transcript" class="page-break"><h2>Стенограмма</h2>{transcript_html}</section>' if transcript_html else ''}
</body></html>'''
