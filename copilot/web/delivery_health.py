"""Local, durable delivery health and transition-only notices. No network I/O."""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from private_dirs import private_dir


def _read(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


_FILES: dict[Path, tuple[tuple[int, int], dict]] = {}


def _read_unchanged(path: Path) -> dict:
    """_read for files this module only reads, parsed again only when they change: the
    interface polls delivery health every 2.5 s over every report (MEETONTRACK-236). Never mutate."""
    try:
        stat = path.stat()
    except OSError:
        return {}
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _FILES.get(path)
    if cached and cached[0] == key:
        return cached[1]
    value = _read(path)
    _FILES[path] = (key, value)
    return value


def _date(value: object) -> datetime | None:
    try:
        date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return date.astimezone()  # Also accept old, naive local timestamps.
    except (ValueError, TypeError):
        return None


def drive_links_ready(report: dict) -> bool:
    for key, pattern in (
        ("drive_folder_url", r"/drive/folders/[A-Za-z0-9_-]+/?"),
        ("drive_html_url", r"/file/d/[A-Za-z0-9_-]+/view/?"),
        ("drive_pdf_url", r"/file/d/[A-Za-z0-9_-]+/view/?"),
    ):
        try:
            url = urlparse(str(report.get(key) or ""))
            if (url.scheme != "https" or url.netloc != "drive.google.com"
                    or not re.fullmatch(pattern, url.path)):
                return False
        except ValueError:
            return False
    return True


class DeliveryHealth:
    """Keep notices across reload/restart without exposing report contents."""

    channels = {"drive": "drive_status", "gmail": "mail_status", "telegram": "telegram_status",
                "twenty": "twenty_status"}
    # Failures that no automatic retry can fix: the person must sign in again.
    auth_reasons = {"authorization_expired", "authorization_required", "authorization_missing",
                    "permission_missing", "smtp_auth_failed"}

    def __init__(self, reports_root: Path, state_file: Path, retry_days: int = 3,
                 archive_root: Path | None = None, meeting_header=_read):
        self.reports_root = reports_root
        self.archive_root = archive_root or reports_root.parent / "archive"
        self.meeting_header = meeting_header
        self.state_file = state_file
        self.retry_days = retry_days
        self.lock = threading.RLock()

    @staticmethod
    def configured(settings: dict) -> dict[str, bool]:
        from delivery_settings import enabled
        return {
            "drive": enabled(settings, "drive"),
            "gmail": enabled(settings, "email"),
            "telegram": enabled(settings, "telegram"),
            "twenty": enabled(settings, "twenty"),
        }

    def _collect(self, settings: dict, now: datetime) -> tuple[dict, dict]:
        configured = self.configured(settings)
        channels = {key: {"configured": enabled, "state": "idle" if enabled else "not_configured",
                          "sent": 0, "pending": 0, "waiting": 0, "failed": 0,
                          "action_required": 0, "issues": []}
                    for key, enabled in configured.items()}
        observations = {}
        considered = 0
        with self.lock:
            tracked_meetings = {item.get("meeting_id") for item in _read(self.state_file).get("issues", {}).values()}
        for path in sorted(self.reports_root.glob("*/report.json")):
            report = _read_unchanged(path)
            generated = _date(report.get("generated_at"))
            # The retry window runs from the first send, not from a later
            # refresh of the report (MEETONTRACK-99). An old meeting's report
            # is sent only by the person's button and nothing retries it, so
            # its outcome is judged like one whose retries have ended.
            started = _date(report.get("delivery_started_at")) or generated
            expired = bool(report.get("delivery_on_request")) or bool(
                started and now - started > timedelta(days=self.retry_days))
            # Automatic retries also end after three attempts (MEETONTRACK-189
            # step 7); unlike the window, that is never history to skip.
            spent = int(report.get("delivery_attempts") or 0) >= 3
            # Completed historical reports do not fill the recent summary. An
            # unresolved delivery must not silently disappear when retry ends,
            # and a send the person asked for is judged too. A rebuilt status file
            # carries the old PDF's date, but whether it went out is unknown: it is
            # judged until delivered, never skipped as history (MEETONTRACK-93).
            if (expired and path.parent.name not in tracked_meetings and not report.get("last_delivery_request")
                    and not report.get("report_missing")  # Only the person can create it again: always offer it.
                    and not report.get("state_repaired_at")):
                continue
            considered += 1
            # Any channel that delivered means the person has this report.
            links_missing = bool(settings.get("drive_folder_id")) and not drive_links_ready(report)
            delivered = any(report.get(field) == ("uploaded" if channel == "drive" else "sent")
                            and not (channel == "drive" and links_missing)
                            for channel, field in self.channels.items())
            for channel, field in self.channels.items():
                if not configured[channel]:
                    continue
                raw = report.get(field)
                # Archive.deliver never sends a meeting that started before the
                # channel was turned on; such a report is not a failed delivery.
                boundary = _date(settings.get(("email" if channel == "gmail" else channel) + "_enabled_at"))
                if boundary and raw in {None, "not_configured"} and not report.get("report_missing"):
                    meeting_start = _date(self.meeting_header(self.archive_root / path.parent.name / "meeting.json").get("started_at"))
                    if (meeting_start or started or generated or boundary) < boundary:
                        continue
                if expired and raw in {None, "not_configured"} and not report.get("report_missing"):
                    continue
                if report.get("delivery_on_request") and raw in {None, "not_configured", "pending"}:
                    continue  # An old meeting's report waits for the person's button, not a retry.
                error = report.get(field.replace("_status", "_error"))
                state, reason = "pending", "pending"
                if not generated:
                    state, reason = "failed", "metadata_invalid"
                elif report.get("report_missing"):
                    # Only the person can ask for the report to be created again.
                    if delivered:
                        continue
                    state, reason = "action_required", "report_missing"
                elif raw == ("uploaded" if channel == "drive" else "sent"):
                    state, reason = "sent", "sent"
                    if channel == "drive" and links_missing:
                        state, reason = "failed", "links_missing"
                elif raw == "skipped":
                    continue  # MEETONTRACK-291: the person said this meeting needs no CRM record.
                elif raw == "needs_choice":
                    state, reason = "action_required", "needs_choice"
                elif raw == "waiting_for_end":
                    state, reason = "waiting", "waiting_for_end"
                elif raw == "auth_required" or (channel in {"gmail", "drive"} and raw == "failed"
                        and isinstance(error, dict) and error.get("reason") in self.auth_reasons):
                    state, reason = "action_required", "auth_required"
                elif raw not in {None, "not_configured", "pending"}:
                    state, reason = "failed", "delivery_failed"
                elif now - generated > timedelta(minutes=15):
                    state, reason = "failed", "retry_overdue"
                # "unknown" is never retried automatically (it may duplicate a
                # send), so it ends the same way as an expired retry window.
                # Spent retries end only plain failures: a sign-in or a CRM choice keeps its own action.
                if ((expired or raw == "unknown" or (spent and state == "failed"))
                        and state not in {"sent", "waiting"} and reason != "report_missing"):
                    if delivered:
                        # Retries ended but the report reached the person another
                        # way: close it. The failed channel stays visible only in
                        # that report's own delivery details.
                        continue
                    # An unknown outcome may already have arrived: say so.
                    state, reason = "action_required", "outcome_unknown" if raw == "unknown" else "retry_expired"
                key = f"{path.parent.name}:{channel}"
                observations[key] = {"meeting_id": path.parent.name, "channel": channel,
                                     "state": state, "reason": reason}
                item = channels[channel]
                item[state] += 1
                if state in {"failed", "action_required"}:
                    item["issues"].append({"meeting_id": path.parent.name, "reason": reason})
        for item in channels.values():
            if not item["configured"]:
                continue
            item["state"] = next((key for key in ("action_required", "failed", "pending", "waiting", "sent")
                                  if item[key]), "idle")
        states = {item["state"] for item in channels.values()}
        overall = next((key for key in ("action_required", "failed", "pending", "waiting", "sent", "idle")
                        if key in states), "not_configured")
        return {"channels": channels, "state": overall, "reports": considered,
                "issue_count": sum(item["failed"] + item["action_required"] for item in channels.values())}, observations

    def snapshot(self, settings: dict, *, now: datetime | None = None) -> dict:
        summary, _ = self._collect(settings, now or datetime.now().astimezone())
        with self.lock:
            stored = _read(self.state_file)
        ack = int(stored.get("acknowledged_through") or 0)
        tracked = stored.get("issues", {})
        # A failure notice whose problem was closed (or its channel disabled)
        # is stale: only open problems and recoveries are announced.
        notifications = [item for item in stored.get("events", []) if item["id"] > ack and (
            item["kind"] == "recovered" or f"{item['meeting_id']}:{item['channel']}" in tracked)]
        summary.update({"checked_at": stored.get("checked_at"),
                        "notifications": notifications,
                        "acknowledged_through": ack})
        # Backward compatibility for older installed web clients.
        mail = summary["channels"]["gmail"]
        summary.update({"mail_configured": mail["configured"],
                        "mail_pending": mail["pending"] + mail["failed"] + mail["action_required"],
                        "mail_auth_required": any(i["reason"] == "auth_required" for i in mail["issues"])})
        return summary

    def refresh(self, settings: dict, *, now: datetime | None = None) -> dict:
        now = now or datetime.now().astimezone()
        _, observations = self._collect(settings, now)
        with self.lock:
            stored = _read(self.state_file)
            previous = stored.get("issues", {})
            current = {key: item for key, item in observations.items()
                       if item["state"] in {"failed", "action_required"}}
            events = list(stored.get("events", []))
            sequence = int(stored.get("sequence") or 0)
            changes = [(item, item["state"]) for key, item in current.items()
                       if previous.get(key) != item]
            changes += [(observations[key], "recovered") for key in previous
                        if key in observations and observations[key]["state"] == "sent"]
            for item, kind in changes:
                sequence += 1
                events.append({**item, "kind": kind, "id": sequence,
                               "at": now.isoformat(timespec="seconds")})
            # A retry returning to pending is not recovery. Retain the failure
            # episode until success so the later restoration can be announced.
            tracked = {key: item for key, item in previous.items()
                       if key in observations and observations[key]["state"] in {"pending", "waiting"}}
            tracked.update(current)
            stored.update({"version": 1, "issues": tracked, "sequence": sequence,
                           "events": events[-50:], "checked_at": now.isoformat(timespec="seconds")})
            self._save(stored)
        return self.snapshot(settings, now=now)

    def first_seen(self, key: str) -> datetime:
        """When this install first asked for `key`, kept in the state file (stored on first use)."""
        with self.lock:
            stored = _read(self.state_file)
            seen = _date(stored.get(key))
            if seen is None:
                seen = datetime.now().astimezone()
                self._save({**stored, key: seen.isoformat(timespec="seconds")})
            return seen

    def acknowledge(self, through: int) -> None:
        if isinstance(through, bool) or not isinstance(through, int) or through < 0:
            raise ValueError("Invalid delivery notification ID")
        with self.lock:
            stored = _read(self.state_file)
            stored["acknowledged_through"] = max(int(stored.get("acknowledged_through") or 0),
                                                  min(through, int(stored.get("sequence") or 0)))
            self._save(stored)

    def _save(self, value: dict) -> None:
        private_dir(self.state_file.parent)
        temporary = self.state_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.chmod(0o600)
        temporary.replace(self.state_file)
