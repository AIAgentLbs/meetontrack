"""Account-scoped usage counts. Only store the allowed fields and the UTC day."""
import re
from datetime import datetime, timezone

from flask import abort, g, request

SCHEMA = """
CREATE TABLE IF NOT EXISTS events(
  day TEXT NOT NULL, name TEXT NOT NULL, code TEXT, version TEXT, platform TEXT,
  workspace TEXT REFERENCES workspaces ON DELETE CASCADE, account TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_day ON events(day);
"""
NAMES = set("""app_started signed_in recording_finished report_ready report_failed sync_on sync_off
               upload_done upload_failed cloud_transcription_done cloud_transcription_failed
               question_asked error""".split())


def timestamp(value):
    if isinstance(value, str) and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
        date = datetime.fromisoformat(value)
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return date.astimezone(timezone.utc)
    if type(value) not in (int, float, str):
        raise ValueError
    return datetime.fromtimestamp(float(value), timezone.utc)


def purge(db):
    db.execute("DELETE FROM events WHERE day < date('now','-13 months')")


def record(workspace, account):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400)
    events, version, platform = data.get("events"), data.get("version"), data.get("platform")
    if (not isinstance(events, list) or len(events) > 50 or platform not in ("mac", "windows")
            or not isinstance(version, str) or not re.fullmatch(r"[0-9][0-9A-Za-z.+_-]{0,39}", version)):
        abort(400)
    rows = []
    today = datetime.now(timezone.utc).date()
    for event in events:
        if not isinstance(event, dict):
            abort(400)
        name = event.get("name")
        if not isinstance(name, str) or name not in NAMES:
            continue
        code = event.get("code")
        if code is not None and (not isinstance(code, str) or not re.fullmatch(r"[a-z0-9_]{1,40}", code)):
            abort(400)
        try:
            day = timestamp(event.get("at")).date()
        except (ValueError, OverflowError, OSError):
            abort(400)
        if day > today:
            abort(400)
        rows.append((day.isoformat(), name, code, version, platform, workspace, account))
    with g.db:
        g.db.executemany("INSERT INTO events VALUES(?,?,?,?,?,?,?)", rows)
        purge(g.db)
    return "", 204


def stats(db):
    print("week event count active_workspaces")
    for row in db.execute("""WITH weekly AS (
            SELECT date(day,'weekday 0','-6 days') AS week,name,workspace FROM events)
            SELECT week,name,count(*),count(DISTINCT workspace) FROM weekly GROUP BY week,name
            UNION ALL SELECT week,'total',count(*),count(DISTINCT workspace) FROM weekly GROUP BY week
            ORDER BY 1,2"""):
        print(*row)
