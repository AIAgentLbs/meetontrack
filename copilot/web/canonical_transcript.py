"""Read the recorder's completed transcript without rewriting its evidence."""

import json
import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from meeting_boundaries import epoch


def guard_lost_audio(segments, warnings):
    """MEETONTRACK-245: no voice or inferred identity can bridge missing system audio."""
    gaps = [(epoch(w.get("started_at")), epoch(w.get("ended_at"))) for w in warnings or []
            if w.get("reason") == "system-audio-lost"]
    if not gaps:
        return segments
    result = list(segments)
    for i, line in enumerate(segments):
        if line.get("source") != "system" or line.get("speaker_identity") == "manual":
            continue
        at, until = epoch(line.get("timestamp")), epoch(line.get("end_timestamp"))
        if at is None or any((end is None or at < end) and
                             (start is None or at >= start or (until is not None and until > start))
                             for start, end in gaps):
            clean = dict(line)
            for key in ("speaker", "speaker_label", "speaker_id", "voice_id"):
                clean.pop(key, None)
            clean.update(speaker_identity="unverified", speaker_confidence="capture-channel-loss")
            result[i] = clean
    return result


def _date(value):
    date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if date.tzinfo is None:
        raise ValueError("Recording time must have a timezone")
    return date


def _retain_live_voices(segments, live):
    """Carry only unambiguous acoustic evidence, never invent a named speaker."""
    remote = sorted((s for s in live if s.get("source") == "system"),
                    key=lambda s: s.get("timestamp", ""))
    windows = []
    for item in remote:
        voice = item.get("voice_id", "")
        if not re.fullmatch(r"remote-[1-9][0-9]*", voice):
            continue
        try:
            start = _date(item["timestamp"])
            # A first callback is not proof of coverage for later speech.
            # New exporters supply the last actual decoded observation.
            if not item.get("end_timestamp"):
                continue
            end = _date(item["end_timestamp"])
            windows.append((start, end, voice))
        except (ValueError, KeyError, TypeError):
            continue
    for segment in segments:
        if segment["source"] != "system" or segment.get("voice_id"):
            continue
        start, end = _date(segment["timestamp"]), _date(segment["end_timestamp"])
        overlap = {}
        for first, last, voice in windows:
            seconds = max(0, (min(end, last) - max(start, first)).total_seconds())
            if seconds:
                overlap[voice] = overlap.get(voice, 0) + seconds
        # A final sentence spanning two live voices cannot safely be assigned
        # to either one; keep it unlabelled instead of collapsing the speakers.
        if len(overlap) == 1 and sum(overlap.values()) >= (end - start).total_seconds() * 0.7:
            segment["voice_id"] = next(iter(overlap))
            segment.setdefault("speaker_confidence", "acoustic-diarization")


def recorder_names(directory):
    if directory:
        path = Path(directory) / "speakers.json"
        try:
            stat = path.stat()
            return _recorder_names(path, stat.st_ino, stat.st_size, stat.st_mtime_ns)
        except (OSError, ValueError, AttributeError):
            pass
    return "", {}


@lru_cache(maxsize=32)
def _recorder_names(path, inode, size, mtime):
    """Far-end names the recorder's naming pass wrote to speakers.json (MEETONTRACK-197).

    Only what the recorder itself applies: manual names, per-line window names
    and high-confidence model names. The microphone is the local user by channel.
    """
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    speakers = data.get("speakers") or {}
    me = str((speakers.get("me") or {}).get("name") or "").strip()
    names = {}
    # One far-end channel may carry several people. Keep these names scoped
    # to the exact final utterance, including after a manual correction.
    lines = data.get("callWindowLines")
    if isinstance(lines, dict):
        for key, name in lines.items():
            label = key.partition(":")[0]
            entry = speakers.get(label)
            if isinstance(entry, dict) and entry.get("source") == "manual":
                continue
            if (re.fullmatch(r"them(?: [A-Z]+)?:\d+:\d+", key) and isinstance(name, str)
                    and 0 < len(name.strip()) <= 60 and name.isprintable()):
                names[key] = (name.strip(), "call-window")
    for label, entry in speakers.items():
        if not (isinstance(entry, dict) and str(label).startswith("them")):
            continue
        name = str(entry.get("name") or "").strip()
        if name and len(name) <= 80 and (entry.get("source") == "manual" or
                                         (entry.get("source") == "model" and entry.get("confidence") == "high")):
            names[label] = (name, entry["source"])
    return me, names


def _invited_name(payload, segments):
    """One other person on the calendar invite and one far-end voice: name that voice (MEETONTRACK-197).

    The person can still be someone else who joined instead; the report shows where
    the name came from, and a name the recorder gives wins.
    """
    invited = [str(name).strip() for name in payload.get("remote_attendees") or [] if str(name).strip()]
    far = {str(item.get("speaker")) for item in segments if str(item.get("speaker", "")).startswith("them")}
    if len(invited) != 1 or "@" in invited[0] or len(invited[0]) > 80 or len(far) != 1:
        return {}
    return {far.pop(): (invited[0], "calendar-one-on-one")}


def canonical_segments(payload):
    """None means use live/recovery, not an empty replacement on read failure."""
    if payload.get("status") != "finished" or not payload.get("recording_dir"):
        return None
    try:
        root = Path(payload["recording_dir"])
        # The Windows recorder (.NET Encoding.UTF8) starts its files with a byte order mark.
        meta = json.loads((root / "meta.json").read_text(encoding="utf-8-sig"))
        started = _date(meta["started"])
        if started != _date(payload["started_at"]):
            return None  # Never attach a different physical recording.
        path = root / "transcript.json"
        if path.stat().st_size > 32 * 1024 * 1024:
            return None
        final = json.loads(path.read_text(encoding="utf-8-sig"))
        if not final.get("engine") or not final.get("segments"):
            return None
        segments = []
        voices = {}
        _, names = recorder_names(root)
        invited = {} if names else _invited_name(payload, final["segments"])
        skipped, kept = 0, []  # (recorder item, segment) of every line used
        for item in final["segments"]:
            speaker, start, end = item.get("speaker"), item.get("start_ms"), item.get("end_ms")
            # One line with an unknown speaker or no usable timing is skipped, not the whole transcript.
            if not (isinstance(speaker, str) and re.fullmatch(r"(?:me|them)(?: [A-Z]+)?", speaker)
                    and isinstance(start, int) and isinstance(end, int) and 0 <= start <= end
                    and isinstance(item.get("text"), str)):
                skipped += 1
                continue
            text = item["text"].strip()
            if not text:
                continue

            def timestamp(milliseconds):
                at = started + timedelta(milliseconds=milliseconds)
                return at.isoformat(timespec="milliseconds" if at.microsecond else "seconds")

            segment = {"source": "microphone" if speaker.startswith("me") else "system",
                       "timestamp": timestamp(start), "end_timestamp": timestamp(end),
                       "text": text, "provisional": False}
            if speaker.startswith("them "):
                voices.setdefault(speaker, f"remote-{len(voices) + 1}")
                segment["voice_id"] = voices[speaker]
                segment["speaker_confidence"] = "acoustic-diarization"
            named = names.get(f"{speaker}:{start}:{end}") or names.get(speaker)
            if named:
                segment["speaker"], source = named
                segment["speaker_confidence"] = "call-window" if source == "call-window" else "recorder-naming"
                if source == "manual":
                    segment["speaker_identity"] = "manual"
            segments.append(segment)
            kept.append((item, segment))
        if skipped > max(50, len(final["segments"]) // 20):
            return None  # more than 5 % malformed: not a transcript this app reads
        if segments:
            _retain_live_voices(segments, payload.get("segments", []))
        # Two live voices on one far-end track are two people: no invitee name then.
        if invited and len({s.get("voice_id") for s in segments if s["source"] == "system"} - {None}) <= 1:
            label, (name, confidence) = next(iter(invited.items()))
            for item, segment in kept:
                if item["speaker"] == label:
                    segment["speaker"], segment["speaker_confidence"] = name, confidence
        return sorted(guard_lost_audio(segments, payload.get("capture_warnings")), key=lambda s: s["timestamp"]) or None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
