"""Interface preferences in the shared config.json: the web UI reads and writes only these keys."""

import json
import threading
import time
from pathlib import Path

from ai_providers import _file_lock
from private_dirs import private_dir
from stt import _atomic_write


def _term(value):
    return isinstance(value, str) and 0 < len(value) <= 80 and value == value.strip() and value.isprintable()


def _glossary_entry(item):
    return (isinstance(item, dict) and set(item) <= {"name", "mishearings"} and _term(item.get("name"))
            and isinstance(item.get("mishearings", []), list) and all(map(_term, item.get("mishearings", []))))


def valid_cloud_status(value):
    if value == {"reason": "expired", "features": {"sync": False, "transcription": False}}:
        return True  # A token saved before plan status was available has already expired.
    if not isinstance(value, dict) or set(value) != {"plan", "features", "usage", "limits", "reason"}:
        return False
    plan, features = value["plan"], value["features"]
    return (isinstance(plan, dict) and set(plan) == {"name", "until"}
            and plan["name"] in ("personal", "team", "trial", "self_hosted", "none")
            and (plan["until"] is None or type(plan["until"]) in (int, float))
            and isinstance(features, dict) and set(features) == {"sync", "transcription"}
            and all(isinstance(flag, bool) for flag in features.values())
            and value["reason"] in ("", "expired", "plan_inactive", "hours_used")
            and all(isinstance(value[k], dict) and set(value[k]) == {"storage_bytes", "transcription_seconds"}
                    and all((k == "limits" and n is None) or (type(n) is int and n >= 0)
                            for n in value[k].values()) for k in ("limits", "usage")))


# Explicit supported values only. Do not expose keys, paths or other settings.
CHOICES = {
    "glossary": lambda value: isinstance(value, list) and all(map(_glossary_entry, value)),
    "interface_language": lambda value: value in ("en", "ru"),
    "transcript_hidden": lambda value: isinstance(value, bool),
    # Call overview status filter: the statuses shown, each at most once (an empty list hides all).
    "call_overview_statuses": lambda value: isinstance(value, list)
    and all(isinstance(item, str) and item in ("open", "clarify", "resolved") for item in value)
    and len(set(value)) == len(value),
    # Local MCP server (MEETONTRACK-214): AI apps on this computer may read meetings. Off unless set to true.
    "ai_apps_read": lambda value: isinstance(value, bool),
    "cloud_account": lambda v: isinstance(v, dict) and set(v) == {"url", "email", "workspace"}
    and all(isinstance(s, str) and 0 < len(s) <= 500 for s in v.values()),
    "cloud_sync": lambda v: isinstance(v, bool),
    "cloud_since": lambda v: type(v) in (int, float) and v > 0,
    "cloud_status": valid_cloud_status,
    "usage_analytics": lambda v: isinstance(v, bool),
    # Knowledge hub (MEETONTRACK-256): push the committed call outcome. On unless set to false.
    "kb_push": lambda value: isinstance(value, bool),
    # The owner's name for their own lines in the recorder (MEETONTRACK-246); "" leaves "me".
    "user_name": lambda value: isinstance(value, str) and len(value.strip()) <= 80,
    # Markdown copy of each meeting (MEETONTRACK-219): an existing absolute folder, or "" for off.
    "markdown_folder": lambda value: isinstance(value, str)
    and (value == "" or (Path(value).is_absolute() and Path(value).is_dir())),
}
_WRITE_LOCK = threading.Lock()


def _read_object(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def interface_preferences(config_path: Path) -> dict:
    config = _read_object(config_path)
    prefs = {key: config[key] for key, valid in CHOICES.items() if key in config and valid(config[key])}
    # MEETONTRACK-239: an explicit empty list clears the seeds, even after the repository selection changes.
    if "glossary" in prefs:
        return prefs
    entries = config.get("glossary")
    if isinstance(entries, list) and (valid := [entry for entry in entries if _glossary_entry(entry)]):
        prefs["glossary"] = valid
        return prefs
    repos = _read_object(config_path.with_name("active-repos.json")).get("repositories")
    names = {}
    if isinstance(repos, list):
        for repo in repos:
            if isinstance(repo, dict) and _term(name := repo.get("name")):
                names.setdefault(name.casefold(), {"name": name})
    if names:
        prefs["glossary"] = list(names.values())
    return prefs


def save_preferences(config_path: Path, change, *, sign_out=False) -> dict:
    """Writes only the given preference keys, under config.json.lock like the AI and speech choices:
    missing file = empty object, malformed or not an object = refuse; every other key is kept."""
    if not isinstance(change, dict) or not change or any(key not in CHOICES or not CHOICES[key](value)
                                                          for key, value in change.items()):
        raise ValueError("Send interface_language (en or ru), transcript_hidden (true or false), "
                         "call_overview_statuses (a list of open, clarify, resolved), ai_apps_read (true or false), kb_push (true or false), user_name (up to 80 characters) and/or markdown_folder (an existing folder, or empty)")
    private_dir(config_path.parent)
    with _WRITE_LOCK, _file_lock(config_path.with_name(config_path.name + ".lock")):
        try:
            text = config_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            text = None
        try:
            data = {} if text is None else json.loads(text)
        except ValueError:
            raise ValueError(f"{config_path} is not valid JSON; fix it before saving interface preferences") from None
        if not isinstance(data, dict):
            raise ValueError(f"{config_path} must hold a JSON object")
        if change.get("cloud_sync") and (not data.get("cloud_sync") or "cloud_account" in change):
            if not CHOICES["cloud_account"](change.get("cloud_account", data.get("cloud_account"))):
                raise ValueError("Sign in to MeetOnTrack Cloud first")
            data["cloud_since"] = time.time()
        elif "cloud_account" in change or sign_out:
            data.pop("cloud_since", None)
        data.update(change)
        if sign_out:
            data.pop("cloud_account", None)
            data.pop("cloud_status", None)
        _atomic_write(config_path, json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    return dict(change)


def best_owner_name(names: list[str]) -> str:
    """The owner's full name among their Gmail send-as names (MEETONTRACK-246): first and last name in
    letters, the one used most; "Michael S", "SM" and role words in capitals ("Michael CTO") do not count."""
    def full(name: str) -> bool:
        words = name.split()
        return 2 <= len(words) <= 4 and all(len(word) >= 2 and not word.isupper()
                                            and all(c.isalpha() or c in "-'’" for c in word) for word in words)
    found = [name.strip() for name in names if full(name.strip())]
    return max(found, key=lambda name: (found.count(name), len(name)), default="")


def fill_owner_name(config_path: Path, names: list[str]) -> str:
    """Put the owner's name into Settings once, when it was never set; a name the person typed or
    cleared is never replaced."""
    if "user_name" in json.loads(config_path.read_text(encoding="utf-8") if config_path.exists() else "{}"):
        return ""
    name = best_owner_name(names)
    if name:
        save_preferences(config_path, {"user_name": name})
    return name
