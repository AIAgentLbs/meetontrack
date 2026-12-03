"""A Markdown copy of each meeting in a folder the person picks (MEETONTRACK-219): an Obsidian vault, or a
folder Dropbox or Google Drive syncs. One-way and never deletes: a meeting's file is rewritten when its
report is made again, and a file MeetOnTrack did not write is never overwritten. Naming and ownership
follow Yogurt's autoExport.ts (MIT, Frigade; see capture/THIRD-PARTY-NOTICES.md).
"""
import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

ID_KEY = "meetontrack_id"
RECORD = "markdown.json"  # in the meeting's archive folder: the file this meeting was last written to
MAX_STEM = 120


def _time(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None


def file_stem(title: str, started_at: str) -> str:
    started = _time(started_at)
    prefix = started.strftime("%Y-%m-%d %H%M") if started else "Meeting"
    # Windows- and sync-safe: no reserved characters, no trailing dots or spaces.
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", str(title or "")).strip()
    clean = re.sub(r"\s+", " ", clean).rstrip(". ")
    return f"{prefix} {clean}".strip()[:MAX_STEM].rstrip(". ") or prefix


def _yaml(value: str) -> str:
    return json.dumps(str(value), ensure_ascii=False)  # a JSON string is a valid YAML scalar


def render(detail: dict) -> str:
    started = _time(detail.get("started_at"))
    people = [p.get("name") for p in detail.get("participants") or [] if isinstance(p, dict) and p.get("name")]
    lines = ["---", f"{ID_KEY}: {_yaml(detail['meeting_id'])}", f"title: {_yaml(detail.get('title') or '')}",
             f"date: {_yaml(started.isoformat(timespec='minutes') if started else '')}"]
    if people:
        lines.append("participants: [" + ", ".join(_yaml(p) for p in people) + "]")
    lines += ["---", "", f"# {detail.get('title') or 'Meeting'}", ""]
    overview = detail.get("overview") or {}
    if overview.get("points"):
        lines += ["## Summary", *[f"- {p}" for p in overview["points"]], ""]
    if overview.get("questions"):
        lines += ["## Open questions", *[f"- {q}" for q in overview["questions"]], ""]
    notes = [item for item in detail.get("journal") or []
             if item.get("category") in {"NOTE", "DECISION", "COMMITMENT"} and item.get("text")]
    if notes:
        label = {"NOTE": "Note", "DECISION": "Decision", "COMMITMENT": "Commitment"}
        lines += ["## Notes", *[f"- {label[i['category']]}: {i['text']}" for i in notes], ""]
    if detail.get("transcript"):
        lines += ["## Transcript", ""]
        for segment in detail["transcript"]:
            at = _time(segment.get("timestamp"))
            offset = max(int((at - started).total_seconds()), 0) if at and started else 0
            lines.append(f"[{offset // 60:02d}:{offset % 60:02d}] **{segment.get('speaker') or 'Them'}:** "
                         f"{str(segment.get('text') or '').strip()}  ")
        lines.append("")
    return "\n".join(lines)


def _owner(path: Path) -> str | None:
    """The meeting id in a file's front matter; None for a file MeetOnTrack did not write."""
    try:
        with path.open(encoding="utf-8") as handle:
            head = handle.read(2000)
    except (OSError, UnicodeDecodeError):
        return None
    match = re.search(rf"^{ID_KEY}: (.+)$", head, re.MULTILINE) if head.startswith("---") else None
    try:
        return json.loads(match.group(1)) if match else None
    except ValueError:
        return None


def pick_path(folder: Path, stem: str, meeting_id: str, previous: str | None) -> Path:
    if previous:
        old = Path(previous)
        if old.parent == folder and old.exists() and _owner(old) == meeting_id:
            return old  # keep the name it already has, even if the title changed since
    for number in range(1, 100):
        candidate = folder / (f"{stem}.md" if number == 1 else f"{stem} ({number}).md")
        if not candidate.exists() or _owner(candidate) == meeting_id:
            return candidate
    raise OSError("Too many files with this meeting's name")


def copy_meeting(archive, meeting_id: str, folder: str) -> Path | None:
    """Write one meeting's Markdown copy into folder; None when there is nothing to write."""
    if not folder:
        return None
    target = Path(folder).expanduser()
    if not target.is_absolute() or not target.is_dir():
        raise OSError(f"The Markdown folder is not available: {folder}")
    detail = archive.detail(meeting_id)
    if not detail or not detail.get("transcript") or detail.get("status") in {"recording", "loading", "overloaded"}:
        return None
    record_path = archive.archive_root / meeting_id / RECORD
    try:
        previous = json.loads(record_path.read_text(encoding="utf-8")).get("path")
    except (OSError, ValueError, AttributeError):
        previous = None
    path = pick_path(target, file_stem(detail.get("title"), detail.get("started_at")), meeting_id, previous)
    handle, temporary = tempfile.mkstemp(dir=target, prefix=".meetontrack-", suffix=".md")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(render(detail))
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    record_path.parent.mkdir(parents=True, exist_ok=True)
    record_path.write_text(json.dumps({"path": str(path)}), encoding="utf-8")
    return path


def copy_all(archive, folder: str) -> int:
    """Earlier meetings too, for the first time a folder is chosen."""
    count = 0
    for meeting_id in sorted(archive._known_ids()):
        try:
            if copy_meeting(archive, meeting_id, folder):
                count += 1
        except OSError:
            raise
        except Exception:
            continue  # one unreadable meeting does not stop the rest
    return count
