"""Zoom account chips from Vision observations (MEETONTRACK-197)."""

import re
from collections import Counter
from difflib import SequenceMatcher


ZOOM_CONTROL_LABELS = {
    "unmute", "mute", "video", "start video", "stop video", "participants", "chat",
    "share", "share screen", "record", "reactions", "apps", "more", "leave", "end",
    "audio", "whiteboards", "captions", "show captions", "meeting chat", "end meeting",
    "ai companion", "meeting summary", "view options", "stop share", "stop sharing",
    "security", "raise hand", "включить звук", "выключить звук", "начать видео",
    "остановить видео", "участники", "чат", "демонстрация экрана", "запись",
    "реакции", "ещё", "еще", "выйти", "завершить",
}
ZOOM_OVERLAYS = {"talking", "recording", "gallery view", "speaker view", "zoom meeting", "zoom workplace"}
SHARING = re.compile(r"you are viewing|is sharing|you are screen sharing|stop shar(?:e|ing)|view options|"
                     r"демонстрирует экран|остановить демонстрацию|вы просматриваете экран", re.I)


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


def snap_zoom_label(label: str, rows: list[set[str]]) -> str:
    """Only complete a fragment when one label fits and the two were never visible together."""
    together = set().union(*(row for row in rows if label in row))
    matches = {other for other in set().union(*rows) - together if _label_fragment_of(label, other)}
    return matches.pop() if len(matches) == 1 else ""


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
    if not is_zoom_meeting(observations):
        return []
    chips = []
    for item in observations:
        text = str(item.get("text") or "").strip(" 🔇🎙•%")
        # A slide can contain aligned rows of names. Abstain while sharing is visible.
        if SHARING.search(text):
            return []
        if text.casefold() in ZOOM_CONTROL_LABELS or text.casefold() in ZOOM_OVERLAYS or not 2 <= len(text) <= 42:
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
    for x, y, text in chips:
        if (x <= SPEAKER_LEFT and y <= SPEAKER_BOTTOM) or any(
                abs(y - oy) <= ROW_TOLERANCE and abs(x - ox) >= TILE_GAP for ox, oy, _ in chips):
            labels.append(text)
    return list(dict.fromkeys(labels))


def zoom_label_counts(frames: list[dict], owner_names=()) -> Counter:
    rows = [{name.strip() for name in frame["participant_labels"] if isinstance(name, str) and name.strip()}
            for frame in frames
            if frame.get("participant_platform") == "zoom" and frame.get("participant_labels")]
    names = set().union(*rows)
    canonical = {name: snap_zoom_label(name, rows) or name for name in names}
    mine = {name for name in names if any(SequenceMatcher(None, name.casefold(), owner.casefold()).ratio() >= .75
                                          for owner in owner_names)}
    counts = Counter()
    for row in rows:
        counts.update({canonical[name] for name in row if name not in mine and canonical[name] not in mine})
    return counts


def zoom_one_to_one_name(frames: list[dict], owner_names: list[str]) -> str:
    counts = zoom_label_counts(frames, owner_names)
    if len(counts) != 1:
        return ""
    name, seen = counts.popitem()
    return name if seen >= 2 else ""
