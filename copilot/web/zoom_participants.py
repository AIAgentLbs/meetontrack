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
SHARING = re.compile(r"you are viewing|is sharing|screen sharing|shared screen|stop shar(?:e|ing)|view options|"
                     r"is presenting$|представляет экран|показывает экран|демонстрирует экран|"
                     r"остановить демонстрацию|вы просматриваете экран", re.I | re.M)


ZOOM_OCR_SPEAKERS = {"visual-active-speaker", "zoom-floating-speaker", "zoom-main-tile"}
TILE_SPEAKERS = ZOOM_OCR_SPEAKERS | {"visual-voice-map", "zoom-one-on-one", "meet-active-tile",
                                     "meet-one-on-one", "teams-one-on-one"}
_ROLE = re.compile(r"\s*\((?:guest|host|co-host|me|гость|организатор|соорганизатор|я)\)$", re.I)


def zoom_name(text: str, *, zoom=True) -> str:
    """MEETONTRACK-296: the participants panel leaks buttons and cropped text into account chips."""
    text = _ROLE.sub("", " ".join(text.strip(" /%🔇🎙•-–—").split())).strip()
    if not re.search(r"\s[^\W\d_]\.$", text):  # Keep a surname initial.
        text = text.rstrip(" .-–—")
    if text.casefold() in ZOOM_CONTROL_LABELS:
        return ""
    prefix, _, rest = text.partition(" ")
    rest = rest.lstrip()
    if zoom and prefix in {"il", "ail", "al", "all"} and rest[:1].isupper():
        text = rest
    return "" if text.casefold() in ZOOM_CONTROL_LABELS or text.casefold() in ZOOM_OVERLAYS else text


def _clean_labels(labels, rows, zoom):
    """Keep the original spellings if cleanup would collapse two distinct tiles."""
    cleaned = {n: zoom_name(n, zoom=n in zoom) for n in labels}
    keep = set()
    for row in rows:
        counts = Counter(cleaned[n] for n in row)
        keep.update(n for n in row if cleaned[n] and counts[cleaned[n]] > 1)
    return {n: n if n in keep else clean for n, clean in cleaned.items()}


def _label_fragment_of(short: str, full: str) -> bool:
    """True when OCR `short` reads like `full` with word edges dropped
    ("ат umar&Sol" from "Катя из Kumar&Solo"): every short word sits inside a
    later full word, at least one is cut, and half the letters survive. Whole
    words alone ("Anna" vs "Anna Smith") may be another person: no match."""
    words, targets = short.casefold().split(), full.casefold().split()
    if not words or len(targets) > 6 or any(char.isdigit() for char in full):
        return False
    if (len(words) == 1 and len(words[0]) < 7) or len(words[-1].rstrip(".")) == 1:
        return False
    if full.casefold().startswith(short.casefold()) and len(full) == len(short) + 1:
        return False  # A trailing letter can be extra on the longer spelling.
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


def recurring_tiles(frames):
    """MEETONTRACK-320: beside a shared screen one highlighted caption can be slide text, a recurring one is a person.

    Returns {spelling: person}: a rare spelling cut or misread at the end goes with a far more frequent one.
    ponytail: a capitalised window caption that stays highlighted for three frames still passes.
    """
    everywhere, shared = Counter(), Counter()
    for frame in frames:
        if not frame.get("speaker_candidate") and frame.get("speaker_confidence") not in ZOOM_OCR_SPEAKERS:
            continue
        name = zoom_name(frame.get("speaker") or frame.get("speaker_candidate") or "")
        everywhere[name] += 1
        if (frame.get("speaker_candidate") or frame["speaker_confidence"] == "visual-active-speaker") and shared_frame(frame):
            shared[name] += 1
    frequent = [name for name, count in everywhere.items() if count >= 3]
    people = {}
    for name, count in shared.items():
        word = re.match(r"[^\W\d_]{3,}", name)
        full = [n for n in frequent if everywhere[n] >= 5 * everywhere[name] and _end_variant(name, n)]
        if word and word[0].istitle() and (full or count >= 3):
            people[name] = max(full, key=everywhere.get, default=name)
    return people


def shared_screen_speaker(label, transcript, frames, observations=()):
    """A highlighted strip can overlap slide text. Require independent evidence from this call."""
    label = zoom_name(label)
    if not label:
        return ""
    known = set(transcript.get("remote_attendees") or [])
    known.update((transcript.get("speaker_names") or {}).values())
    known.update(s.get("speaker") for s in transcript.get("segments", []) if s.get("speaker_identity") == "manual")
    known.update(recurring_tiles(frames))
    beside = {zoom_name(row["text"]) for row in observations}
    for frame in frames:
        names = frame.get("participant_labels") or []
        if not shared_frame(frame):
            known.update(names)
        if label in names or frame.get("speaker") == label:
            beside.update(zoom_name(n) for n in names if isinstance(n, str))
    known = {zoom_name(person) for person in known if isinstance(person, str)} - {""}
    if label in known:
        return label
    matches = {person for person in known if same_person_name(label, person)}
    if len(matches) > 1:
        return ""
    match = matches.pop() if matches else snap_zoom_label(label, (frozenset(known),))
    return "" if match in beside else match


def _end_variant(a: str, b: str) -> bool:
    short, long = sorted((a.casefold(), b.casefold()), key=len)
    if len(short) < 8 or not short[-1].isalpha() or len(short.split()[-1]) < 4:
        return False
    return long[-1].isalpha() and (short[:-1] == long[:-1] or short == long[:-1].rstrip())


@lru_cache(maxsize=512)
def snapped_labels(labels: frozenset[str], rows: tuple[frozenset[str], ...],
                   trusted: frozenset[str] = frozenset(), voices=frozenset()) -> tuple[tuple[str, str], ...]:
    """MEETONTRACK-290: reuse only immutable OCR inputs and answers, never a frame or transcript."""
    counts = Counter(name for row in rows for name in row)
    heard = {}
    for name, voice in voices:
        heard.setdefault(name, set()).add(voice)
    result = {}
    # MEETONTRACK-208: vote once per frame. Never chain near matches or join co-visible tiles.
    for label in sorted(labels, key=lambda n: (-counts[n], len(n), n)):
        matches = {n for n in trusted if n.casefold() == label.casefold() or _end_variant(label, n)}
        target = label
        if matches:
            if len(matches) == 1:
                target = matches.pop()
        else:
            candidates = {n for n in counts if n != label and (n.casefold() == label.casefold() or _end_variant(label, n))}
            if candidates:
                best = max(counts[n] for n in candidates)
                winners = {n for n in candidates if counts[n] == best}
                if len(winners) == 1 and best > counts[label]:
                    target = winners.pop()
            else:
                target = snap_zoom_label(label, rows) or label
        if target != label:
            together = set().union(*(row for row in rows if label in row))
            if (target in labels and counts[label] >= 2 and counts[target] >= 2
                    or result.get(target, target) != target or any(result.get(n, n) == target for n in together)
                    or (label in heard and target in heard and len(heard[label] | heard[target]) > 1)):
                target = label
            elif label in heard:
                heard[target] = heard[label]
        result[label] = target
    return tuple(result.items())


def shared_frame(frame: dict) -> bool:
    """Old archives have the share banner in the OCR but no structured verdict."""
    if isinstance(frame.get("shared_screen"), bool):
        return frame["shared_screen"]
    return bool(frame.get("kind") == "shared" or SHARING.search(str(frame.get("visual_text") or ""))
                or SHARING.search(str(frame.get("window_title") or ""))
                or re.search(r"\bshared (?:slides?|window|desktop|presentation)\b|демонстрация экрана",
                             str(frame.get("relevance") or ""), re.I))


def legacy_zoom_names(frames):
    """Old Zoom OCR can complete a cropped highlight, but cannot vote on spelling."""
    speakers = {f["speaker"] for f in frames if f.get("participant_labels") is None and f.get("speaker")
                and f.get("speaker_confidence") in ZOOM_OCR_SPEAKERS}
    if not speakers:
        return {}
    rows = []
    for frame in frames:
        if shared_frame(frame):
            continue
        lines = frame.get("participant_labels")
        if lines is None:
            lines = str(frame.get("visual_text") or "").splitlines()
        row = {n.strip() for n in lines if isinstance(n, str) and 2 <= len(n.strip()) <= 42}
        if frame.get("speaker"):
            row.add(frame["speaker"])
        rows.append(frozenset(row))
    seen = set().union(*rows)
    recurring = recurring_tiles(frames)
    return {n: zoom_name(snap_zoom_label(n, rows) or n) if n in seen else recurring.get(zoom_name(n), "") for n in speakers}


def tile_names(frames, trusted=(), segments=()):
    """Map original OCR strings to observed spellings, including old transcript attributions."""
    spoken = [s["speaker"] for s in segments if s.get("speaker") and s.get("speaker_confidence") in TILE_SPEAKERS]
    rows, raw, blocked, zoom = [], set(), set(), set()
    legacy = legacy_zoom_names(frames)
    recurring = recurring_tiles(frames)
    for frame in frames:
        names = {n for n in frame.get("participant_labels") or [] if isinstance(n, str)}
        speaker = frame.get("speaker")
        if speaker:
            names.add(speaker)
        raw.update(names)
        if frame.get("participant_platform") == "zoom" or frame.get("speaker_confidence") in ZOOM_OCR_SPEAKERS:
            zoom.update(names)
        if shared_frame(frame):
            if not speaker and (speaker := frame.get("speaker_candidate")):
                names.add(speaker)
                raw.add(speaker)
            blocked.update(names)
            if spoken and "participant_labels" not in frame:
                blocked.update(str(frame.get("visual_text") or "").splitlines())
            if speaker and recurring.get(zoom_name(speaker)) == zoom_name(speaker):
                rows.append({speaker})
            continue
        # A legacy speaker copied from the title has no tile evidence of its own.
        if (speaker and not frame.get("speaker_confidence") and speaker not in (frame.get("participant_labels") or [])
                and zoom_name(speaker).casefold() == zoom_name(str(frame.get("window_title") or "")).casefold()):
            blocked.add(speaker)
            names.remove(speaker)
        rows.append(names)
    trusted = [*trusted, *(s.get("speaker") for s in segments
                            if s.get("speaker_identity") == "manual" and s.get("source") != "microphone")]
    known = frozenset(n.strip() for n in trusted if isinstance(n, str) and n.strip() and "@" not in n)
    raw.update(spoken)
    voices = {(s.get("speaker"), s["voice_id"]) for s in segments if s.get("source") == "system"
              and s.get("voice_id") and s.get("speaker_identity") != "unverified"}
    voiced = {n for n, _ in voices if n}
    multiple = len({v for _, v in voices}) > 1
    # Before the live voice vote, keep highlighted candidates apart.
    unmapped = set()
    if multiple and any(not n for n, _ in voices):
        unmapped = {f["speaker"] for f in frames if f.get("speaker") and not shared_frame(f)}
    cleaned = _clean_labels((raw | voiced | blocked).union(*rows), rows + [voiced, unmapped] if multiple else rows, zoom)
    rows = [frozenset(cleaned[n] for n in row if cleaned[n]) for row in rows]
    blocked = {cleaned[n] for n in blocked} - set().union(*rows) - known
    if not any(rows):
        rows = [frozenset([name]) for text in spoken if (name := cleaned[text]) and name not in blocked]
    aliases = dict(snapped_labels(frozenset(cleaned[n] for n in raw - legacy.keys()) - blocked - {""}, tuple(rows), known,
                                  frozenset((cleaned[n], voice) for n, voice in voices if n)))
    aliases.update({cleaned[n]: cleaned[n] if multiple else name for n, name in legacy.items() if cleaned[n] not in blocked})
    for n, person in recurring.items():
        mine, theirs = ({voice for name, voice in voices if name == who} for who in (n, person))
        if n != person and mine and theirs and mine != theirs:
            person = n  # Two voices are two people, however close the names.
        aliases[n] = aliases.get(n) or aliases.get(person, person)
    for n in unmapped:
        if cleaned[n] in aliases:
            aliases[cleaned[n]] = cleaned[n]
    return {**{n: n for n in aliases.values()}, **{n: aliases.get(cleaned[n], "") for n in raw}}


def label_frames(frames, aliases):
    """Keep live and archived views consistent without changing the saved frame index."""
    for frame in frames:
        if frame.get("speaker"):
            frame["speaker"] = aliases.get(frame["speaker"], "")
        elif name := aliases.get(frame.get("speaker_candidate")):
            frame.update(speaker=name, speaker_confidence="visual-active-speaker")
        if frame.get("participant_labels"):
            frame["participant_labels"] = [] if shared_frame(frame) else list(dict.fromkeys(
                aliases[name] for name in frame["participant_labels"] if isinstance(name, str) and aliases.get(name)))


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


def zoom_tiles(observations: list[dict]) -> tuple[list[str], str]:
    if not is_zoom_meeting(observations):
        return [], ""
    chips = []
    for item in observations:
        text = str(item.get("text") or "").strip(" 🔇🎙•%")
        # A slide can contain aligned rows of names. Abstain while sharing is visible.
        if SHARING.search(text):
            return [], ""
        raw = text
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
            chips.append((x, y, raw))
    # A single main tile has its chip at bottom left. Gallery chips share a baseline.
    labels = []
    main = []
    for x, y, text in chips:
        if any(abs(y - oy) <= ROW_TOLERANCE and abs(x - ox) >= TILE_GAP for ox, oy, _ in chips):
            labels.append(text)
        elif x <= SPEAKER_LEFT and y <= SPEAKER_BOTTOM:
            labels.append(text)
            main.append(text)
    names = set(labels)
    cleaned = _clean_labels(names, [names], names)
    return list(dict.fromkeys(cleaned[n] for n in labels)), cleaned[main[0]] if len(main) == 1 else ""


def owner_tiles(rows, owners):
    """A spelling seen beside the owner belongs to someone else."""
    rows = [{name.casefold() for name in row if name} for row in rows]
    names = set().union(*rows)
    mine = set()
    for owner in owners:
        owner = owner.casefold()
        mine.add(owner)
        beside = set().union(*(row for row in rows if owner in row))
        mine.update(n for n in names - beside if SequenceMatcher(None, n, owner).ratio() >= .75)
    return mine


def zoom_label_counts(frames: list[dict], owner_names=(), aliases=None) -> Counter:
    if aliases is None:
        aliases = tile_names(frames)
    rows = [{aliases.get(name) for name in frame.get("participant_labels") or [] if isinstance(name, str)}
            for frame in frames if frame.get("participant_platform") == "zoom" and not shared_frame(frame)]
    mine = owner_tiles(rows, owner_names)
    return Counter(n for row in rows for n in row if n and n.casefold() not in mine)


def _single_account(counts: Counter) -> str:
    if len(counts) != 1:
        return ""
    name, seen = next(iter(counts.items()))
    return name if seen >= 2 else ""


def zoom_segments(segments: list[dict], frames: list[dict], owners=(), aliases=None) -> list[dict]:
    """Use one repeated Zoom account for one inferred far voice, including archived transcripts."""
    if aliases is None:
        aliases = tile_names(frames, segments=segments)
    counts = zoom_label_counts(frames, owners, aliases)
    if not aliases and not counts:
        return segments
    account = _single_account(counts)
    mine = {name.casefold() for name in owners}
    result = list(segments)
    remote = []
    slots: dict[str, set[str]] = {}
    for i, segment in enumerate(segments):
        if segment.get("source") == "microphone" or segment.get("speaker_identity") in {"manual", "unverified"}:
            continue
        if segment.get("speaker_confidence") in TILE_SPEAKERS or (
                not segment.get("speaker_confidence") and segment.get("speaker") in aliases):
            name = aliases.get(segment.get("speaker"), "")
            segment = {**segment, "speaker": "" if name.casefold() in mine else name}
            result[i] = segment
        if segment.get("source") != "system":
            continue
        remote.append(i)
        if voice := segment.get("voice_id"):
            slots.setdefault(voice, set()).add(segment.get("speaker") or "")

    other_names = {result[i]["speaker"].casefold() for i in remote if result[i].get("speaker")} - {account.casefold()}
    if not account or len(slots) > 1 or len(other_names) > 1:
        # A shared audio slot must not collapse two distinct Zoom accounts in the speaker list.
        shared = {voice for voice, names in slots.items() if len(names.intersection(counts)) > 1}
        for i in remote:
            if result[i].get("voice_id") in shared and result[i].get("speaker") in counts:
                result[i] = dict(result[i], shared_voice=True)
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
