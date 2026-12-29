"""Workspace subscriptions and Stripe hosted pages (MEETONTRACK-275)."""
import hashlib
import os
import time
from contextlib import nullcontext

import stripe
from flask import abort, current_app, g, render_template, request

from plans import GRACE, billing_enabled, entitlement, subscription_active

SCHEMA = """
CREATE TABLE IF NOT EXISTS trial_emails(hash TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS billing(
  workspace TEXT PRIMARY KEY REFERENCES workspaces ON DELETE CASCADE,
  trial_start INTEGER, customer TEXT UNIQUE, subscription TEXT,
  plan TEXT NOT NULL DEFAULT 'none', status TEXT NOT NULL DEFAULT 'none',
  seats INTEGER NOT NULL DEFAULT 1, started INTEGER, until INTEGER,
  cancel INTEGER NOT NULL DEFAULT 0, retry INTEGER);
"""

EVENTS = ["checkout.session.completed", "customer.subscription.created",
          "customer.subscription.updated", "customer.subscription.deleted",
          "invoice.payment_failed", "invoice.paid", "invoice.updated",
          "charge.refunded", "charge.dispute.created", "charge.dispute.closed"]


def start_trial(db, email, workspace):
    if not billing_enabled():
        return
    key = hashlib.sha256(email.strip().lower().encode()).hexdigest()
    new = db.execute("INSERT OR IGNORE INTO trial_emails VALUES(?)", (key,)).rowcount
    db.execute("INSERT INTO billing(workspace,trial_start) VALUES(?,?)",
               (workspace, int(time.time()) if new else None))


def init_db(db):
    db.executescript(SCHEMA)
    db.execute("BEGIN IMMEDIATE")
    if "checked" not in {row[1] for row in db.execute("PRAGMA table_info(billing)")}:
        db.execute("ALTER TABLE billing ADD COLUMN checked INTEGER NOT NULL DEFAULT 0")
    if not billing_enabled():
        return
    # Attribute a pre-existing workspace to its first owner.
    for email, workspace in db.execute("""SELECT email,workspace FROM members
            WHERE rowid IN (SELECT min(rowid) FROM members WHERE role='owner' GROUP BY workspace)
            AND workspace NOT IN (SELECT workspace FROM billing)""").fetchall():
        start_trial(db, email, workspace)


def is_owner(email, workspace):
    return g.db.execute("SELECT role FROM members WHERE email=? AND workspace=?",
                        (email, workspace)).fetchone() == ("owner",)


def subscriptions(customer):
    result = g.stripe.subscriptions.list({"customer": customer, "expand": ["data.latest_invoice"]})
    return [s for s in result.auto_paging_iter() if s.status not in ("canceled", "incomplete_expired")]


def reconcile(workspace=None):
    now = int(time.time())
    query = """SELECT customer, checked, status, trial_start, until, retry, cancel FROM billing
               WHERE customer IS NOT NULL AND EXISTS
               (SELECT 1 FROM members WHERE members.workspace=billing.workspace)"""
    rows = (g.db.execute(query + " AND workspace=?", (workspace,)) if workspace else g.db.execute(query))
    for customer, checked, status, trial, until, retry, cancel in rows.fetchall():
        due = trial + 14 * 86400 if trial else until
        if status == "past_due" and retry:
            due = min(due, retry)
        active = status in ("active", "trialing")
        interval = 86400 if active and due and now < due else 3600
        boundary = due and checked < due <= now
        if due and not cancel and (active or status == "past_due") and now >= due:
            # A check during grace cannot authorize withdrawal at the deadline.
            if now < due + GRACE:
                interval = 300
            elif checked < due + GRACE:
                boundary = True
        if not boundary and now - checked < interval:
            continue
        # Seat and upload checks can already be inside a write transaction.
        with nullcontext() if g.db.in_transaction else g.db:
            try:
                refresh(customer, checked=checked)
            except stripe.StripeError:
                current_app.logger.warning("Stripe renewal check failed for customer %s", customer)


def refresh(customer, *, checked=None, reversed_payment=None, lost=False):
    # Concurrent requests for an expired period share the first Stripe read, even if it fails.
    now = int(time.time())
    row = g.db.execute("""UPDATE billing SET checked=? WHERE customer=?
                          AND checked=coalesce(?,checked) RETURNING subscription""",
                       (now, customer, checked)).fetchone()
    if not row:
        return
    live = subscriptions(customer)
    if live and reversed_payment:
        payments = g.stripe.invoice_payments.list({
            "payment": {"type": "payment_intent", "payment_intent": reversed_payment},
            "status": "paid", "expand": ["data.invoice"]})
        for payment in payments.auto_paging_iter():
            invoice = payment.invoice
            details = invoice.parent and invoice.parent.subscription_details
            sub = details and next((s for s in live if s.id == details.subscription), None)
            if not sub:
                continue
            item, = sub.items.data
            lines = getattr(invoice, "lines", None)
            if lines:
                # Stripe's invoice header is the billing window. Lines carry the service period.
                current = any(line.amount > 0 and line.period.end == item.current_period_end
                              and line.period.start == item.current_period_start for line in lines.data)
            elif getattr(invoice, "period_end", None):
                current = (invoice.period_end == item.current_period_end and
                           invoice.period_start == getattr(item, "current_period_start", sub.start_date))
            else:
                current = sub.latest_invoice and sub.latest_invoice.id == invoice.id
            if lost or (current and invoice.status == "paid" and payment.amount_paid == invoice.amount_paid > 0):
                g.stripe.subscriptions.cancel(sub.id)
                live.remove(sub)
                # The reversal can arrive before the first subscription webhook.
                g.db.execute("UPDATE billing SET trial_start=NULL WHERE customer=?", (customer,))
    choices = []
    for sub in live:
        if sub.status == "incomplete":
            continue  # Block another checkout without consuming the cardless trial.
        item, = sub.items.data
        plan = g.prices.get(item.price.id, "none")
        seats = item.quantity
        if plan == "none" or (plan == "personal" and seats != 1) or (plan == "team" and seats < 2):
            current_app.logger.error("Unexpected Stripe price or quantity for subscription %s", sub.id)
            plan, seats = "none", 1
        end = min(sub.cancel_at, item.current_period_end) if sub.cancel_at else item.current_period_end
        retry = sub.latest_invoice.next_payment_attempt if sub.status == "past_due" and sub.latest_invoice else None
        cancel = sub.cancel_at_period_end or bool(sub.cancel_at)
        active = plan != "none" and subscription_active(sub.status, end, cancel, retry, now)
        rank = (active, plan != "none", seats, end, sub.id == row[0])
        choices.append((rank, sub, plan, seats, end, cancel, retry))
    if not choices:
        if row[0]:
            g.db.execute("""UPDATE billing SET subscription=NULL, status='canceled', cancel=0,
                            until=min(until,?), retry=NULL WHERE customer=?""", (now, customer))
        return live[0] if live else None
    _, sub, plan, seats, end, cancel, retry = max(choices, key=lambda choice: choice[0])
    if len(live) > 1:
        current_app.logger.error("Multiple live Stripe subscriptions for customer %s: keeping %s, review %s",
                                 customer, sub.id, [s.id for s in live if s.id != sub.id])
    g.db.execute("""UPDATE billing SET trial_start=NULL, subscription=?, plan=?, status=?, seats=?,
                    started=?, until=?, cancel=?, retry=? WHERE customer=?""",
                 (sub.id, plan, sub.status, seats, sub.start_date, end, cancel, retry, customer))
    return sub


def expire_checkouts(customer):
    sessions = g.stripe.checkout.sessions
    for session in sessions.list({"customer": customer, "status": "open"}).auto_paging_iter():
        sessions.expire(session.id)


def cancel_owned(workspaces):
    for workspace in workspaces:
        row = g.db.execute("SELECT customer FROM billing WHERE workspace=?", (workspace,)).fetchone()
        if row and row[0]:
            if not billing_enabled():
                abort(503, description="Billing is unavailable. Please try again.")
            expire_checkouts(row[0])
            for sub in subscriptions(row[0]):
                g.stripe.subscriptions.cancel(sub.id)


def account(email, workspace):
    if not billing_enabled():
        return {}
    owner = is_owner(email, workspace)
    invoices = []
    customer, = g.db.execute("SELECT customer FROM billing WHERE workspace=?", (workspace,)).fetchone()
    if owner and customer:
        if request.args.get("billing") == "return":
            with g.db:
                try:
                    refresh(customer)
                except stripe.StripeError:
                    invoices = None  # Commit the attempt so entitlement won't immediately retry.
        if invoices is not None:
            try:
                invoices = list(g.stripe.invoices.list({"customer": customer, "limit": 100}).auto_paging_iter())
            except stripe.StripeError:
                invoices = None
    details = entitlement(g.db, workspace)
    subscription, = g.db.execute("SELECT subscription FROM billing WHERE workspace=?", (workspace,)).fetchone()
    return dict(owner=owner, subscribed=bool(subscription), invoices=invoices,
                offers=set(g.prices.values()), **details)


def register(app, url, require):
    key = os.environ.get("STRIPE_SECRET_KEY")
    if not key:
        return
    api = stripe.StripeClient(key, http_client=stripe.RequestsClient(timeout=10)).v1
    app.extensions["stripe"] = api
    secret = os.environ.get("STRIPE_WEBHOOK_SECRET")
    config = os.environ.get("STRIPE_PORTAL_CONFIGURATION_ID")
    prices = {}
    for plan in ("personal", "team"):
        ids = {interval: os.environ.get(f"STRIPE_PRICE_{plan.upper()}_{interval.upper()}")
               for interval in ("month", "year")}
        if all(ids.values()):
            prices[plan] = ids

    plans = {price: plan for plan, ids in prices.items() for price in ids.values()}

    @app.before_request
    def stripe_api():
        g.stripe = api
        g.prices = plans

    @app.template_filter("date")
    def date(timestamp):
        return time.strftime("%d %b %Y", time.gmtime(timestamp))

    @app.errorhandler(stripe.StripeError)
    def unavailable(error):
        app.logger.warning("Stripe request failed: %s", type(error).__name__)
        return render_template("account.html", billing_error=True), 503

    def owner():
        email, workspace = require()
        if not is_owner(email, workspace):
            abort(403)
        customer, = g.db.execute("SELECT customer FROM billing WHERE workspace=?", (workspace,)).fetchone()
        return email, workspace, customer

    def portal(customer):
        params = {"customer": customer, "return_url": url + "/account?billing=return"}
        if config:
            params["configuration"] = config
        return render_template("redirect.html", destination=api.billing_portal.sessions.create(params).url)

    @app.post("/billing/portal")
    def manage():
        _, _, customer = owner()
        return portal(customer or abort(400))

    @app.post("/billing/checkout")
    def checkout():
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            email, workspace, customer = owner()
            plan = request.form["plan"]
            price = prices.get(plan, {}).get(request.form["interval"])
            seats = request.form.get("seats", type=int) if "seats" in request.form else 1
            if not price or seats is None or (seats != 1 if plan == "personal" else seats < 2):
                abort(400)
            if request.form.get("agree") != "yes":
                abort(400)
            if customer:
                expire_checkouts(customer)
                sub = refresh(customer)
                if sub:
                    if sub.status == "incomplete":
                        invoice = getattr(sub, "latest_invoice", None)
                        if invoice and invoice.hosted_invoice_url:
                            return render_template("redirect.html", destination=invoice.hosted_invoice_url)
                    return portal(customer)
            else:
                customer = api.customers.create({"email": email},
                    options={"idempotency_key": "workspace-" + workspace}).id
                g.db.execute("UPDATE billing SET customer=?, checked=? WHERE workspace=?",
                             (customer, int(time.time()), workspace))
            session = api.checkout.sessions.create({
                "customer": customer, "mode": "subscription",
                # The proof of consent stays with the subscription in Stripe, also after account deletion.
                "subscription_data": {"metadata": {"terms_accepted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}},
                "line_items": [{"price": price, "quantity": seats}],
                "automatic_tax": {"enabled": True}, "billing_address_collection": "required",
                "customer_update": {"name": "auto", "address": "auto"},
                "tax_id_collection": {"enabled": True}, "allow_promotion_codes": False,
                "adaptive_pricing": {"enabled": False},  # The site and the invoices say USD.
                "success_url": url + "/account?billing=return", "cancel_url": url + "/account",
            })
        return render_template("redirect.html", destination=session.url)

    @app.post("/stripe/webhook")
    def webhook():
        if not secret:
            abort(503)
        request.max_content_length = 4 * 1024 * 1024
        try:
            event = stripe.Webhook.construct_event(request.get_data(), request.headers.get("Stripe-Signature"), secret)
        except (ValueError, stripe.SignatureVerificationError):
            abort(400)
        if event.type in EVENTS:
            obj = event.data.object
            reversed_payment = None
            lost = False
            if event.type == "charge.refunded":
                charge = api.charges.retrieve(obj.id)
                customer = charge.customer
                if charge.refunded:
                    reversed_payment = charge.payment_intent
            elif event.type.startswith("charge.dispute."):
                dispute = api.disputes.retrieve(obj.id)
                charge = api.charges.retrieve(dispute.charge)
                customer = charge.customer
                lost = dispute.status == "lost"
                if lost:
                    reversed_payment = charge.payment_intent
            else:
                customer = obj.customer
            with g.db:
                g.db.execute("BEGIN IMMEDIATE")
                refresh(customer, reversed_payment=reversed_payment, lost=lost)
        return "", 204

    return stripe_api
