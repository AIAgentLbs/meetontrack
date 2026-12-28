"""Zoom account chips from Vision observations (MEETONTRACK-197)."""

import re
from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache

from twenty_crm import same_person_name


ZOOM_CONTROL_LABELS = {
    "unmute", "mute", "video", "start video", "stop video", "participants", "chat",
    "share", "share screen", "record", "reactions", "apps", "more", "leave", "end",
    "audio", "whiteboards", "captions", "show captions", "meeting chat", "end meeting",
    "ai companion", "meeting summary", "view options", "stop share", "stop sharing",
    "security", "raise hand", "включить звук", "выключить звук", "начать видео",
    "остановить видео", "участники", "чат", "демонстрация экрана", "запись",
    "invite", "mute all", "unmute all", "ask all to unmute", "rename",
    "пригласить", "выключить звук для всех", "включить звук для всех", "попросить всех включить звук",
    "переименовать", "дополнительно", "реакции", "ещё", "еще", "выйти", "завершить",
}
ZOOM_OVERLAYS = {"talking", "recording", "gallery view", "speaker view", "zoom meeting", "zoom workplace"}
SHARING = re.compile(r"you are viewing|is sharing|you are screen sharing|stop shar(?:e|ing)|view options|"
                     r"демонстрирует экран|остановить демонстрацию|вы просматриваете экран", re.I)


ZOOM_OCR_SPEAKERS = {"visual-active-speaker", "zoom-floating-speaker", "zoom-main-tile"}
_ROLE = re.compile(r"\s*\((?:guest|host|co-host|me|гость|организатор|соорганизатор|я)\)$", re.I)


def zoom_name(text: str) -> str:
    """MEETONTRACK-296: the participants panel leaks buttons and cropped text into account chips."""
    text = _ROLE.sub("", text.strip())
    if text.casefold() in ZOOM_CONTROL_LABELS or text.casefold() in ZOOM_OVERLAYS:
        return ""
    prefix, _, rest = text.partition(" ")
    rest = rest.lstrip()
    if len(prefix) <= 4 and prefix.isalpha() and prefix.islower() and rest[:1].isupper():
        text = rest
    return "" if text.casefold() in ZOOM_CONTROL_LABELS else text


def _label_fragment_of(short: str, full: str) -> bool:
    """True when OCR `short` reads like `full` with word edges dropped
    ("ат umar&Sol" from "Катя из Kumar&Solo"): every short word sits inside a
    later full word, at least one is cut, and half the letters survive. Whole
    words alone ("Anna" vs "Anna Smith") may be another person: no match."""
    words, targets = short.casefold().split(), full.casefold().split()
    if not words or len(targets) > 6 or any(char.isdigit() for char in full):
        return False
    letters = len("".join(words))
    if letters < 4 or letters < len("".join(targets)) * 0.5:
        return False
    index, cut = 0, False
    for word in words:
        while index < len(targets) and word not in targets[index]:
            index += 1
        if index == len(targets):
            return False
        cut = cut or word != targets[index]
        index += 1
    return cut


def snap_zoom_label(label: str, rows: tuple[frozenset[str], ...]) -> str:
    """Only complete a fragment when one label fits and the two were never visible together."""
    together = set().union(*(row for row in rows if label in row))
    matches = {other for other in set().union(*rows) - together if _label_fragment_of(label, other)}
    return matches.pop() if len(matches) == 1 else ""


def shared_screen_speaker(label, attendees, frames):
    """A highlighted strip can overlap slide text. Require independent evidence from this call."""
    label = zoom_name(label)
    if not label:
        return ""
    known = set(attendees)
    for frame in frames:
        known.update(frame.get("participant_labels") or [])
    known = {zoom_name(person) for person in known if isinstance(person, str)} - {""}
    if label in known:
        return label
    matches = {person for person in known if same_person_name(label, person)}
    if matches:
        return matches.pop() if len(matches) == 1 else ""
    return snap_zoom_label(label, (frozenset(known),))


@lru_cache(maxsize=512)
def snapped_labels(labels: frozenset[str], rows: tuple[frozenset[str], ...]) -> tuple[tuple[str, str], ...]:
    """MEETONTRACK-290: reuse only immutable OCR inputs and answers, never a frame or transcript."""
    return tuple((label, snap_zoom_label(label, rows) or label) for label in labels)


# Synthetic Vision geometry (origin bottom left). Verify these bands on the next real Zoom call.
ADDRESS_Y, TOOLBAR_Y = .85, .075
CHIP_BOTTOM, CHIP_TOP, MAX_WIDTH, MAX_HEIGHT = .06, .81, .26, .045
SPEAKER_LEFT, SPEAKER_BOTTOM = .12, .19
ROW_TOLERANCE, TILE_GAP = .018, .15


def is_zoom_meeting(observations: list[dict]) -> bool:
    controls = set()
    for item in observations:
        text = str(item.get("text") or "").strip().casefold()
        try:
            y = float(item["y"])
        except (KeyError, TypeError, ValueError):
            continue
        if y >= ADDRESS_Y and re.search(r"(?<![\w.-])app\.zoom\.us/wc(?:/|\b)", text):
            return True
        if 0 <= y <= TOOLBAR_Y:
            text = re.sub(r"\s*\(?\d+\)?$", "", text)
            if text in ZOOM_CONTROL_LABELS:
                controls.add(text)
    return len(controls) >= 2


def zoom_participant_labels(observations: list[dict]) -> list[str]:
    return zoom_tiles(observations)[0]


def zoom_tiles(observations: list[dict]) -> tuple[list[str], str]:
    if not is_zoom_meeting(observations):
        return [], ""
    chips = []
    for item in observations:
        text = str(item.get("text") or "").strip(" 🔇🎙•%")
        # A slide can contain aligned rows of names. Abstain while sharing is visible.
        if SHARING.search(text):
            return [], ""
        text = zoom_name(text)
        if not 2 <= len(text) <= 42:
            continue
        if not 1 <= len(text.split()) <= 4 or not all(c.isalpha() or c in " .'-’" for c in text):
            continue  # Includes counters and the separate Talking: overlay.
        if sum(c.isalpha() for c in text) < 2:
            continue
        try:
            x, y, width = (float(item[k]) for k in ("x", "y", "width"))
            height = float(item.get("height", 0))
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= x <= 1 - width and CHIP_BOTTOM <= y <= CHIP_TOP and 0 < width <= MAX_WIDTH and 0 <= height <= MAX_HEIGHT:
            chips.append((x, y, text))
    # A single main tile has its chip at bottom left. Gallery chips share a baseline.
    labels = []
    main = []
    for x, y, text in chips:
        if any(abs(y - oy) <= ROW_TOLERANCE and abs(x - ox) >= TILE_GAP for ox, oy, _ in chips):
            labels.append(text)
        elif x <= SPEAKER_LEFT and y <= SPEAKER_BOTTOM:
            labels.append(text)
            main.append(text)
    return list(dict.fromkeys(labels)), main[0] if len(main) == 1 else ""


def zoom_label_counts(frames: list[dict], owner_names=()) -> Counter:
    rows = [{clean for name in frame["participant_labels"] if isinstance(name, str) and (clean := zoom_name(name))}
            for frame in frames
            if frame.get("participant_platform") == "zoom" and frame.get("participant_labels")]
    names = set().union(*rows)
    canonical = dict(snapped_labels(frozenset(names), tuple(map(frozenset, rows))))
    mine = {name for name in names if any(SequenceMatcher(None, name.casefold(), owner.casefold()).ratio() >= .75
                                          for owner in owner_names)}
    counts = Counter()
    for row in rows:
        counts.update({canonical[name] for name in row if name not in mine and canonical[name] not in mine})
    return counts


def zoom_one_to_one_name(frames: list[dict], owner_names: list[str]) -> str:
    return _single_account(zoom_label_counts(frames, owner_names))


def _single_account(counts: Counter) -> str:
    if len(counts) != 1:
        return ""
    name, seen = next(iter(counts.items()))
    return name if seen >= 2 else ""


def zoom_segments(segments: list[dict], frames: list[dict], owners=()) -> list[dict]:
    """Use one repeated Zoom account for one inferred far voice, including archived transcripts."""
    counts = zoom_label_counts(frames, owners)
    if not counts and not any(s.get("speaker_confidence") in ZOOM_OCR_SPEAKERS for s in segments):
        return segments
    account = _single_account(counts)
    result = list(segments)
    remote = []
    slots: dict[str, set[str]] = {}
    for i, segment in enumerate(segments):
        if segment.get("source") != "system" or segment.get("speaker_identity") in {"manual", "unverified"}:
            continue
        if segment.get("speaker_confidence") in ZOOM_OCR_SPEAKERS:
            segment = {**segment, "speaker": zoom_name(segment.get("speaker") or "")}
            result[i] = segment
        remote.append(i)
        if voice := segment.get("voice_id"):
            slots.setdefault(voice, set()).add(segment.get("speaker") or "")

    aliases = {result[i]["speaker"].casefold() for i in remote if result[i].get("speaker")} - {account.casefold()}
    if not account or len(slots) > 1 or len(aliases) > 1:
        # A shared audio slot must not collapse two distinct Zoom accounts in the speaker list.
        shared = {voice for voice, names in slots.items() if len(names.intersection(counts)) > 1}
        for i in remote:
            if result[i].get("voice_id") in shared and result[i].get("speaker") in counts:
                result[i] = dict(result[i])
                result[i].pop("voice_id")
        return result

    for i in remote:
        segment = result[i]
        if segment.get("speaker_confidence") in {None, "", "recorder-naming", "calendar-one-on-one", "acoustic-diarization"}:
            segment = {**segment, "speaker": account, "speaker_confidence": "zoom-one-on-one"}
        # The speaker list keys diarized lines by voice ID and other lines by name.
        if slots and segment.get("speaker") == account and not segment.get("voice_id"):
            segment = {**segment, "voice_id": next(iter(slots))}
        result[i] = segment
    return result
