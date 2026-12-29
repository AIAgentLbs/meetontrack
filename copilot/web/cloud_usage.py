"""Optional, in-memory desktop events. Only constants and a clock enter an event."""
import threading
import time

from interface_preferences import interface_preferences
from release_updates import version_key


EVENTS = ("app_started", "signed_in", "recording_finished", "report_ready", "report_failed",
          "sync_on", "sync_off", "upload_done", "upload_failed", "cloud_transcription_done",
          "cloud_transcription_failed", "question_asked", "error")
# The plain errors in app.js. Never take a code from an exception or an error message.
ERRORS = ("ai_limit", "ai_busy", "ai_login", "ai_update", "ai_model", "ai_missing", "ai_choice",
          "ai_network", "ai_sandbox", "ai_failed", "ai_unavailable", "generic", "unreachable")
INTERVAL = 180


def enabled(prefs):
    return (prefs.get("cloud_account") and prefs.get("usage_analytics") is not False
            and prefs.get("cloud_status", {}).get("reason") != "expired")


class Usage:
    def __init__(self, config, release):
        self.config = config
        self.platform = {"macos": "mac", "windows": "windows"}.get(release["platform"])
        version = release.get("version")
        self.version = version if isinstance(version, str) and version_key(version) else ""
        self.lock = threading.Lock()
        self.events = []
        self.account = None
        self.generation = 0

    def clear(self):
        with self.lock:
            self.events.clear()
            self.account = None
            self.generation += 1

    def record(self, name, code=None):
        if name not in EVENTS or (name == "error" and code not in ERRORS):
            return
        with self.lock:
            prefs = interface_preferences(self.config)
            active = enabled(prefs)
            if not active or self.account != prefs.get("cloud_account"):
                self.events.clear()
            if not active or len(self.events) >= 50:
                return
            self.account = prefs["cloud_account"]
            event = {"name": name, "at": int(time.time())}
            if name == "error":
                event["code"] = code
            self.events.append(event)

    def flush(self, send):
        with self.lock:
            events, self.events = self.events, []
            account, generation = self.account, self.generation
        if events and self.platform:
            try:
                send(account, generation, {"events": events, "version": self.version, "platform": self.platform})
            except Exception:
                pass  # No retry or durable queue for analytics.
