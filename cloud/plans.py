"""What a workspace may use (cloud/API.md). Without Stripe settings the server is self-hosted: everything is on."""
import calendar
import os
import time
from contextlib import nullcontext

import stripe
from flask import current_app

GRACE = 86400


def billing_enabled():
    if current_app:
        return "stripe" in current_app.extensions
    return bool(os.environ.get("STRIPE_SECRET_KEY"))


def month_start(now=None):
    t = time.gmtime(now or time.time())
    return calendar.timegm((t.tm_year, t.tm_mon, 1, 0, 0, 0))


def speech_seconds(db, workspace, since):
    return db.execute("SELECT coalesce(sum(seconds),0) FROM speech_jobs WHERE workspace=? AND created>=?",
                      (workspace, since)).fetchone()[0]


def subscription_active(status, until, cancel, retry, now):
    grace = 0 if cancel else GRACE
    return now < (until or 0) + grace and (
        status in ("active", "trialing") or status == "past_due" and now < (retry or 0) + grace)


def entitlement(db, workspace):
    quota, = db.execute("SELECT quota FROM workspaces WHERE id=?", (workspace,)).fetchone()
    stored, = db.execute("SELECT coalesce(sum(size),0) FROM meetings WHERE workspace=?", (workspace,)).fetchone()
    now = time.time()
    since = month_start(now)
    name, status, active = "self_hosted", "active", True
    seats = until = seconds = None
    cancel = False
    if billing_enabled():
        query = """SELECT trial_start, plan, status, seats, started, until, cancel, retry,
                          customer, subscription, checked FROM billing WHERE workspace=?"""
        trial, name, status, seats, start, until, cancel, retry, customer, sub, checked = db.execute(
            query, (workspace,)).fetchone()
        due = min(until, retry) if retry and until else until
        if sub and customer and due and now >= due and (checked < due or checked <= now - 300):
            from billing import refresh

            # Seat and upload checks can already be inside a write transaction.
            with nullcontext() if db.in_transaction else db:
                try:
                    refresh(customer, checked=checked)
                except stripe.StripeError:
                    current_app.logger.warning("Stripe renewal check failed for subscription %s", sub)
                trial, name, status, seats, start, until, cancel, retry, *_ = db.execute(
                    query, (workspace,)).fetchone()
        if trial is not None:
            since, until, seconds = trial, trial + 14 * 86400, 3 * 3600
            active = now < until
            name, status = ("trial", "trialing") if active else ("none", "none")
        else:
            since = max(since, start or 0)
            # Stripe tells about a renewal or a retry some time after it happened.
            active = name != "none" and subscription_active(status, until, cancel, retry, now)
            if active and now >= until:
                until += GRACE  # The app switches off at this time by itself.
            if status == "unpaid":
                status = "past_due"
            elif status not in ("active", "trialing", "past_due", "canceled"):
                status = "none"
            if cancel and now >= until:
                status, cancel = "canceled", False
            if status == "canceled":
                name = "none"
            seconds = 20 * 3600 * seats if name != "none" else 0
        quota *= seats
    return {
        "plan": {"name": name, "status": status, "active": active, "seats": seats,
                 "until": until, "cancel_at_period_end": bool(cancel)},
        "features": {"sync": active, "transcription": active},
        "limits": {"storage_bytes": quota, "transcription_seconds": seconds},
        "usage": {"storage_bytes": stored, "transcription_seconds": speech_seconds(db, workspace, since),
                  "period_start": since},
    }
