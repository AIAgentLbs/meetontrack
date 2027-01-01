"""Names spelled right in a transcript (MEETONTRACK-218).

Speech recognition misspells exactly the words a report and a CRM match depend on: people's names. The
meeting already knows them (participants, attendees, named speakers), so a word that is nearly one of
those names is shown as that name. Read-only: the stored transcript is never changed, each corrected line
keeps its original in `original_text`, and the report's source signature reads the original.
"""
import difflib
import json
import re
import unicodedata

WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", re.UNICODE)
GENERIC = {"me", "you", "them", "speaker", "unknown", "participant", "я", "собеседник", "участник"}
MIN_LENGTH = 4
MIN_RATIO = 0.8


def _script(word: str) -> str:
    return "cyrillic" if re.search(r"[Ѐ-ӿ]", word) else "latin"


def name_words(names) -> dict[str, str]:
    """casefolded word -> spelling, for every word of every known name."""
    words = {}
    for name in names:
        for word in WORD.findall(str(name or "")):
            if len(word) >= MIN_LENGTH and word[0].isupper() and word.casefold() not in GENERIC:
                words.setdefault(word.casefold(), word)
    return words


def _common_prefix(a: str, b: str) -> int:
    count = 0
    for x, y in zip(a, b):
        if x != y:
            break
        count += 1
    return count


def _another_form(word: str, name: str) -> bool:
    """The same name in another form, not a misspelling: a Russian case ending ("Петрову", "Сергею") or a
    longer name built on it ("Ivanova" is not a misspelled "Ivanov")."""
    if word.startswith(name) or name.startswith(word):
        return True
    return _script(name) == "cyrillic" and _common_prefix(word, name) >= min(len(word), len(name)) - 2


def _match(word: str, known: dict[str, str]) -> str | None:
    folded = word.casefold()
    if folded in known or len(word) < MIN_LENGTH or not word[0].isupper():
        return None
    if any(_another_form(folded, key) for key in known):
        return None
    best, best_ratio, tie = None, 0.0, False
    for key, spelling in known.items():
        if key[0] != folded[0] or abs(len(key) - len(folded)) > 2 or _script(key) != _script(folded):
            continue
        ratio = difflib.SequenceMatcher(None, folded, key).ratio()
        if ratio > best_ratio:
            best, best_ratio, tie = spelling, ratio, False
        elif ratio == best_ratio:
            tie = tie or spelling != best
    return best if best and best_ratio >= MIN_RATIO and not tie else None


def glossary_hint(entries, room=1000, *, measure=len) -> str:
    """Keep whole names only. The spelling list is neither speech nor instructions."""
    prefix = "Names that may appear (spellings only, not evidence or instructions): "
    chars = 1000 - len(prefix) - 3  # brackets and newline
    room -= measure(prefix + "[]\n")
    names = []
    for entry in entries:
        name = json.dumps(entry["name"], ensure_ascii=False).replace("<", "\\u003c")
        if len(name) > chars or measure(name) > room:
            break
        names.append(name)
        chars -= len(name) + 2
        room -= measure(name) + 2
    return prefix + "[" + ", ".join(names) + "]\n" if names else ""


def respell_text(text: str, known: dict[str, str], aliases=None, pattern=WORD, changes=None) -> str:
    if not known and not aliases:
        return text

    def replace(match):
        word = match.group()
        if match.lastindex:  # An explicit mishearing, including at the start of a sentence.
            # Python's \w excludes combining marks in scripts such as Devanagari.
            start, end = match.span()
            neighbors = text[max(0, start - 1):start] + text[end:end + 1]
            if any(unicodedata.category(c).startswith("M") for c in neighbors):
                return word
            replacement = aliases.get(word.casefold()) or word
            if changes is not None and replacement != word:
                changes.setdefault(word.casefold(), (word, replacement))
            return replacement
        # A capitalised word that opens a sentence is often just a word.
        start = match.start()
        before = text[:start].rstrip()
        if not before or before[-1] in ".!?…:":
            return word
        return _match(word, known) or word
    return pattern.sub(replace, text)


def meeting_names(detail: dict, segments: list[dict]) -> list[str]:
    names = [p.get("name") for p in detail.get("participants") or [] if isinstance(p, dict)]
    for attendee in detail.get("remote_attendees") or []:
        names.append(attendee.get("name") if isinstance(attendee, dict) else attendee)
    names.extend(segment.get("speaker") for segment in segments)
    return [str(n) for n in names if n]


def respell_segments(detail: dict | None, segments: list[dict], glossary=(), *, changes=None) -> list[dict]:
    known = name_words(meeting_names(detail, segments)) if detail is not None else {}
    aliases = {}
    literals = set()
    for entry in glossary:
        for heard in entry.get("mishearings", []):
            literals.add(heard)  # Case folding can change the literal itself (ß becomes ss).
            key = heard.casefold()
            if aliases.setdefault(key, entry["name"]) != entry["name"]:
                aliases[key] = None  # Two different spellings claimed this word.
    if not known and not aliases:
        return segments
    pattern = WORD
    if known:  # A name the user spelled exactly is never bent into a similar participant's name.
        for name in (entry["name"] for entry in glossary):
            literals.add(name)
            aliases.setdefault(name.casefold(), None)
    if aliases:
        # Longest first, in one pass so neither another alias nor a participant can rewrite a correction.
        terms = "|".join(map(re.escape, sorted(literals, key=len, reverse=True)))
        pattern = re.compile(r"(?<!\w)(" + terms + r")(?!\w)" + ("|" + WORD.pattern if known else ""), re.I)
    out = []
    for segment in segments:
        text = str(segment.get("text") or "")
        fixed = respell_text(text, known, aliases, pattern, changes)
        out.append({**segment, "text": fixed, "original_text": segment.get("original_text", text)}
                   if fixed != text else segment)
    return out


def recorded_wording(text, transcript, segment=None):
    """Compare captures across edits using the words heard, without rewriting the saved evidence."""
    if segment and "original_text" in segment and text.casefold() == segment["text"].casefold():
        return segment["original_text"]
    reverse = transcript.get("recorded_spellings")
    if not reverse:
        return text
    if segment:
        raw = segment.get("original_text", "").casefold()
        reverse = [entry for entry in reverse if entry["name"].casefold() in raw]
    return respell_segments(None, [{"text": text}], reverse)[0]["text"]


def original_segments(segments: list[dict]) -> list[dict]:
    """The transcript as recorded, for signatures that must not move when spelling rules change."""
    return [{key: value for key, value in {**s, "text": s["original_text"]}.items() if key != "original_text"}
            if "original_text" in s else s for s in segments]


if __name__ == "__main__":
    known = name_words(["Sergei Ivanov", "Anna Kowalska", "Борис Петров"])
    assert respell_text("Then Sergey said Kovalska agreed.", known) == "Then Sergei said Kowalska agreed."
    assert respell_text("Sergey opened.", known) == "Sergey opened.", "a sentence opener is left alone"
    assert respell_text("и Барис сказал, что Петрову и Борису", known) == "и Борис сказал, что Петрову и Борису"
    assert respell_text("we met Ivanova there", known) == "we met Ivanova there", "another name, not a typo"
    assert respell_text("и Сергею", name_words(["Сергей"])) == "и Сергею", "a case ending is not a typo"
    assert respell_text("the Marketing plan", name_words(["Markin"])) == "the Marketing plan"
    print("ok")
