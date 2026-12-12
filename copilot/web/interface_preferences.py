"""Interface preferences in the shared config.json: the web UI reads and writes only these keys."""

import json
import threading
from pathlib import Path

from ai_providers import _file_lock
from private_dirs import private_dir
from stt import _atomic_write

# Explicit supported values only. Do not expose keys, paths or other settings.
CHOICES = {
    "interface_language": lambda value: value in ("en", "ru"),
    "transcript_hidden": lambda value: isinstance(value, bool),
    # Call overview status filter: the statuses shown, each at most once (an empty list hides all).
    "call_overview_statuses": lambda value: isinstance(value, list)
    and all(isinstance(item, str) and item in ("open", "clarify", "resolved") for item in value)
    and len(set(value)) == len(value),
    # Local MCP server (MEETONTRACK-214): AI apps on this computer may read meetings. Off unless set to true.
    "ai_apps_read": lambda value: isinstance(value, bool),
    # Knowledge hub (MEETONTRACK-256): push the committed call outcome. On unless set to false.
    "kb_push": lambda value: isinstance(value, bool),
    # Markdown copy of each meeting (MEETONTRACK-219): an existing absolute folder, or "" for off.
    "markdown_folder": lambda value: isinstance(value, str)
    and (value == "" or (Path(value).is_absolute() and Path(value).is_dir())),
}
_WRITE_LOCK = threading.Lock()


def interface_preferences(config_path: Path) -> dict:
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(config, dict):
        return {}
    return {key: config[key] for key, valid in CHOICES.items() if key in config and valid(config[key])}


def save_preferences(config_path: Path, change) -> dict:
    """Writes only the given preference keys, under config.json.lock like the AI and speech choices:
    missing file = empty object, malformed or not an object = refuse; every other key is kept."""
    if not isinstance(change, dict) or not change or any(key not in CHOICES or not CHOICES[key](value)
                                                          for key, value in change.items()):
        raise ValueError("Send interface_language (en or ru), transcript_hidden (true or false), "
                         "call_overview_statuses (a list of open, clarify, resolved), ai_apps_read (true or false), kb_push (true or false) and/or markdown_folder (an existing folder, or empty)")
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
        data.update(change)
        _atomic_write(config_path, json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    return dict(change)
