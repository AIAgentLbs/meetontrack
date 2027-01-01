"""Save corrected speaker attribution in the canonical meeting transcript."""

import copy
import hashlib
import json
import re
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from private_dirs import private_dir


def segment_id(segment: dict) -> str:
    # Text changes while streaming; channel + start time remain the identity.
    value = f"{segment.get('source', '')}\n{segment.get('timestamp', '')}"
    return hashlib.sha256(value.encode()).hexdigest()[:24]


def base_speaker(segment: dict) -> tuple[str, str]:
    if segment.get("speaker_identity") == "manual" and segment.get("speaker_id"):
        return str(segment["speaker_id"]), str(segment.get("speaker") or "Собеседник")
    # The microphone is the local user's own track, also while the far end is
    # lost: older meetings stored those lines as "unverified" (MEETONTRACK-207).
    if segment.get("source") == "microphone":
        return "self", "Я"
    if segment.get("speaker_identity") == "unverified":
        return "unassigned", "Собеседник" if segment.get("speaker_confidence") == "capture-channel-loss" else "Распределить"
    voice = str(segment.get("voice_id") or "")
    if segment.get("speaker_confidence") != "call-window" and re.fullmatch(r"remote-[1-9][0-9]*", voice):
        slot = int(voice.split("-")[-1])
        if slot > 100:
            return voice, str(segment.get("speaker") or f"Восстановленный голос {slot - 100}")
        return voice, str(segment.get("speaker") or f"Собеседник {voice.split('-')[-1]}")
    name = str(segment.get("speaker") or "")
    if name and not re.fullmatch(r"(?:Спикер|Собеседник)\s*\d*", name):
        return "named-" + hashlib.sha256(name.casefold().encode()).hexdigest()[:12], name
    return "remote-1", "Собеседник 1"


def _seconds(value) -> float | None:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.timestamp() if moment.tzinfo else None


# A final line takes a correction only when this share of its overlap with
# corrected live lines belongs to one person (MEETONTRACK-117).
CARRY_CONFIDENCE = 0.6
# A line not given a correction is still listed for review when at least this
# share of its overlap was corrected by hand (MEETONTRACK-119).
REVIEW_SHARE = 0.2


def carry_corrections(live: list[dict], names: dict, final: list[dict]) -> tuple[list[dict], dict, dict | None]:
    """Carry speaker corrections made on live text over to the final transcript (MEETONTRACK-117).

    `live` is the annotated live transcript (speaker_identity "manual" where the person
    corrected it), `names` its speaker_names. The microphone's own name carries as is.
    Other corrections carry by time overlap on the same channel, where uncorrected live
    lines also vote: a final line takes whoever holds most of its overlap; a line without
    such a clear match takes whoever holds most of the overlap of its whole final voice.
    Lines touched by corrections with neither keep the final's own label and are listed for
    review, as are corrected names that reached no final line.
    Returns (segments, speaker_names, review or None).
    """
    spans: list[tuple[str, float, float, str, str]] = []  # source, start, end, speaker_id, name
    by_source: dict[str, list[dict]] = {}
    for item in sorted(live, key=lambda s: str(s.get("timestamp") or "")):
        by_source.setdefault(str(item.get("source") or ""), []).append(item)
    for source, items in by_source.items():
        for index, item in enumerate(items):
            start = _seconds(item.get("timestamp"))
            if start is None:
                continue
            end = _seconds(item.get("end_timestamp"))
            if end is None or end <= start:
                following = _seconds(items[index + 1].get("timestamp")) if index + 1 < len(items) else None
                end = start + min(30.0, following - start if following and following > start else 5.0)
            # Uncorrected lines vote too, so one corrected line does not rename its whole voice.
            manual = (item.get("speaker_identity") == "manual" and item.get("speaker")
                      and item.get("speaker_confidence") != "recorder-naming")
            spans.append((source, start, end, str(item.get("speaker_id") or "") if manual else "", str(item.get("speaker") or "")))
    labels = {identity: name for _, _, _, identity, name in spans if identity}

    def winner(weights: Counter) -> str | None:
        if not weights:
            return None
        identity, weight = weights.most_common(1)[0]
        return identity if weight >= CARRY_CONFIDENCE * sum(weights.values()) else None

    lines = []  # (segment, its final voice, overlap weights)
    voices: dict[str, Counter] = {}
    for item in final:
        segment = dict(item)
        voice = base_speaker(segment)[0]
        start, end = _seconds(segment.get("timestamp")), _seconds(segment.get("end_timestamp"))
        weights: Counter = Counter()
        if start is not None:
            end = end if end is not None and end > start else start + 1.0
            for source, first, last, identity, _ in spans:
                overlap = min(end, last) - max(start, first)
                if source == segment.get("source") and overlap > 0:
                    weights[identity] += overlap
        if weights and voice != "unassigned":
            voices.setdefault(voice, Counter()).update(weights)
        lines.append((segment, voice, weights))
    by_voice = {voice: winner(weights) for voice, weights in voices.items()}  # Dominance only.

    carried = {"self": names["self"]} if names.get("self") else {}
    used: set[str] = set()
    review: list[str] = []
    for segment, voice, weights in lines:
        # A line's own overlap decides; only a line no live line overlaps follows its voice.
        identity = winner(weights) if weights else by_voice.get(voice)
        if not identity:  # Uncorrected here, or corrections the final cannot place with confidence.
            corrected = sum(weight for key, weight in weights.items() if key)
            # Also when uncorrected text outweighs a real corrected part: that name may be
            # placed on other lines, yet this one may still be theirs (MEETONTRACK-119).
            if corrected and (identity is None or corrected >= REVIEW_SHARE * sum(weights.values())):
                review.append(segment_id(segment))
            continue
        used.add(identity)
        if identity == "self" and segment.get("source") == "microphone":
            continue  # The microphone is "self" by channel: its name carries through speaker_names.
        name = labels[identity]
        target = "self" if identity == "self" else "manual-" + hashlib.sha256(name.casefold().encode()).hexdigest()[:12]
        segment.update(speaker_id=target, speaker=name, speaker_label=name,
                       speaker_identity="manual", speaker_confidence="manual")
        carried[target] = name
    lost = sorted({name for identity, name in labels.items() if identity not in used and identity != "self"})
    segments = [segment for segment, _, _ in lines]
    if not review and not lost:
        return segments, carried, None
    return segments, carried, {"segment_ids": review, "names": lost}


class SpeakerEdits:
    def __init__(self, archive_root: Path):
        self.root = archive_root
        self.lock = threading.RLock()

    def _path(self, meeting_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", meeting_id) or meeting_id in {".", ".."}:
            raise ValueError("Некорректная встреча")
        return self.root / meeting_id / "meeting.json"

    def _read(self, meeting_id: str) -> dict:
        try:
            return json.loads(self._path(meeting_id).read_text())
        except FileNotFoundError:
            return {"version": 1, "meeting_id": meeting_id, "segments": []}

    def _write(self, meeting_id: str, snapshot: dict) -> None:
        path = self._path(meeting_id)
        private_dir(path.parent)
        canonical = self._read(meeting_id)
        lines = lambda items: [(i.get("source"), i.get("timestamp"), i.get("text")) for i in items]
        if canonical.get("final_transcript") and lines(snapshot["segments"]) != lines(canonical.get("segments", [])):
            # The final transcript arrived while this edit was open (MEETONTRACK-94).
            raise ValueError("Стенограмма изменилась. Откройте разметку снова")
        for field in ("meeting", "status", "started_at", "updated_at", "latest_at", "capture_warnings"):
            if field in snapshot:
                canonical[field] = snapshot[field]
        canonical["segments"] = snapshot["segments"]
        canonical["speaker_names"] = snapshot.get("speaker_names", {})
        if review := canonical.get("speaker_review"):
            # Lines the person has now assigned by hand are reviewed (MEETONTRACK-117); a listed
            # name is resolved once the person has given it to a line (MEETONTRACK-119).
            manual = [s for s in snapshot["segments"] if s.get("speaker_identity") == "manual"]
            done = {segment_id(s) for s in manual}
            named = {s.get("speaker") for s in manual}
            review["segment_ids"] = [key for key in review.get("segment_ids", []) if key not in done]
            if "spans" in review:
                review["spans"] = {key: span for key, span in review["spans"].items() if key in review["segment_ids"]}
                if not review["spans"]:
                    review.pop("spans")
            review["names"] = [name for name in review.get("names", []) if name not in named]
            if not review["segment_ids"] and not review["names"]:
                canonical.pop("speaker_review")
        canonical["speaker_revision"] = int(canonical.get("speaker_revision", 0)) + 1
        canonical["speaker_corrected_at"] = datetime.now(timezone.utc).isoformat()
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(canonical, ensure_ascii=False, indent=2) + "\n")
        temporary.chmod(0o600)
        temporary.replace(path)

    @staticmethod
    def _name(value: str) -> str:
        value = str(value).strip()
        if not value or len(value) > 80 or any(ord(char) < 32 for char in value):
            raise ValueError("Укажите имя длиной до 80 символов без переносов строк")
        return value

    def annotate(self, snapshot: dict, *, canonical=None, not_by_id: frozenset[str] | set[str] = frozenset()) -> dict:
        """`not_by_id`: lines whose saved correction belongs to other text with the same start."""
        result = copy.deepcopy(snapshot)
        meeting_id = str(result.get("meeting_id") or "")
        if not meeting_id:
            return result
        if canonical is None:
            with self.lock:
                canonical = self._read(meeting_id)
        names = canonical.get("speaker_names", {})
        # Recorder names come from speakers.json and can be edited there again.
        corrected = {segment_id(s): s for s in canonical.get("segments", [])
                     if s.get("speaker_identity") == "manual" and s.get("speaker_confidence") != "recorder-naming"}
        counts = Counter()
        labels = dict(names)
        for segment in result.get("segments", []):
            key = segment_id(segment)
            if key not in not_by_id and (saved := corrected.get(key)):
                for field in ("speaker", "speaker_id", "speaker_confidence", "speaker_identity"):
                    if field in saved:
                        segment[field] = saved[field]
            if segment.get("source") == "microphone" and segment.get("speaker_confidence") == "capture-channel-loss":
                # Stored by an older version (MEETONTRACK-207): the line is the local user's.
                for field in ("speaker", "speaker_confidence", "speaker_identity"):
                    segment.pop(field, None)
            identity, label = base_speaker(segment)
            if segment.get("speaker_confidence") == "call-window" and segment.get("voice_id") in names:
                identity = segment["voice_id"]  # An earlier hand rename of this voice still wins.
            elif "unnamed-" + identity in names:
                identity = "unnamed-" + identity
            segment["segment_id"] = key
            target = identity
            labels.setdefault(target, label if target == identity else "Собеседник")
            label = names.get(target) or labels[target]
            segment["speaker_id"] = target
            segment["speaker_label"] = label
            if target in names:
                segment["speaker"] = label
                segment["speaker_confidence"] = "manual"
                segment["speaker_identity"] = "manual"
            elif target == "unassigned":
                segment["speaker"] = label
            counts[target] += 1
        result["speakers"] = [
            {"id": key, "name": labels[key], "count": counts[key],
             "manual": key in names, "unassigned": key == "unassigned"}
            for key in sorted(labels, key=lambda key: (key == "unassigned", key != "self", key))
            if counts[key] or key in names
        ]
        result["speaker_names"] = dict(names)
        result["speaker_revision"] = canonical.get("speaker_revision", 0)
        return result

    def rename(self, snapshot: dict, speaker_id: str, name: str) -> dict:
        name = self._name(name)
        meeting_id = str(snapshot.get("meeting_id") or "")
        with self.lock:
            annotated = self._editing_snapshot(snapshot)
            if speaker_id == "unassigned" or speaker_id not in {p["id"] for p in annotated.get("speakers", [])}:
                raise ValueError("Выберите спикера. Неразмеченные реплики сначала нужно распределить")
            # A voice shared with window speakers only represents the remaining turns here.
            shared = any(s.get("voice_id") == speaker_id and s["speaker_id"].startswith("named-")
                         for s in annotated["segments"])
            target = "unnamed-" + speaker_id if shared else speaker_id
            annotated["speaker_names"][target] = name
            for segment in annotated["segments"]:
                if segment["speaker_id"] == speaker_id:
                    segment.update(speaker_id=target, speaker=name, speaker_label=name,
                                   speaker_identity="manual", speaker_confidence="manual")
            self._write(meeting_id, annotated)
            return self.annotate(annotated)

    def assign(self, snapshot: dict, segment_ids: list[str], speaker_id: str = "", name: str = "") -> dict:
        if not isinstance(segment_ids, list) or not segment_ids or len(segment_ids) > 20000:
            raise ValueError("Выберите реплики")
        meeting_id = str(snapshot.get("meeting_id") or "")
        with self.lock:
            annotated = self._editing_snapshot(snapshot)
            available = {segment["segment_id"] for segment in annotated.get("segments", [])}
            if not set(segment_ids) <= available:
                raise ValueError("Стенограмма изменилась. Откройте разметку снова")
            if name:
                name = self._name(name)
                speaker_id = "manual-" + hashlib.sha256(name.casefold().encode()).hexdigest()[:12]
                annotated["speaker_names"][speaker_id] = name
            elif speaker_id not in {p["id"] for p in annotated.get("speakers", [])} or speaker_id == "unassigned":
                raise ValueError("Укажите участника или новое имя")
            # Remember the default label so assigned snippets have a name even
            # when the automatic source group disappears on the next refresh.
            label = annotated["speaker_names"].get(speaker_id) or next(p["name"] for p in annotated["speakers"] if p["id"] == speaker_id)
            selected = set(segment_ids)
            for segment in annotated["segments"]:
                if segment["segment_id"] in selected:
                    segment.update(speaker_id=speaker_id, speaker=label, speaker_label=label,
                                   speaker_identity="manual", speaker_confidence="manual")
            self._write(meeting_id, annotated)
            return self.annotate(annotated)

    def _editing_snapshot(self, snapshot: dict) -> dict:
        # A stale browser or capture snapshot must not erase archived turns.
        result = copy.deepcopy(snapshot)
        canonical = self._read(str(result.get("meeting_id") or ""))
        segments = {segment_id(s): s for s in canonical.get("segments", [])}
        segments.update({segment_id(s): s for s in result.get("segments", [])})
        result["segments"] = sorted(segments.values(), key=lambda s: str(s.get("timestamp") or ""))
        return self.annotate(result)
