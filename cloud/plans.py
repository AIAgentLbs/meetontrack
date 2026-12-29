"""What a workspace may use (cloud/API.md). Without Stripe settings the server is self-hosted: everything is on."""
import calendar
import time


def month_start(now=None):
    t = time.gmtime(now or time.time())
    return calendar.timegm((t.tm_year, t.tm_mon, 1, 0, 0, 0))


def speech_seconds(db, workspace, since):
    return db.execute("SELECT coalesce(sum(seconds),0) FROM speech_jobs WHERE workspace=? AND created>=?",
                      (workspace, since)).fetchone()[0]


def entitlement(db, workspace):
    quota, = db.execute("SELECT quota FROM workspaces WHERE id=?", (workspace,)).fetchone()
    stored, = db.execute("SELECT coalesce(sum(size),0) FROM meetings WHERE workspace=?", (workspace,)).fetchone()
    since = month_start()
    return {
        "plan": {"name": "self_hosted", "status": "active", "active": True, "seats": None,
                 "until": None, "cancel_at_period_end": False},
        "features": {"sync": True, "transcription": True},
        "limits": {"storage_bytes": quota, "transcription_seconds": None},
        "usage": {"storage_bytes": stored, "transcription_seconds": speech_seconds(db, workspace, since),
                  "period_start": since},
    }
