"""Workspace subscriptions and Stripe hosted pages (MEETONTRACK-275)."""
import hashlib
import os
import time

import stripe
from flask import abort, current_app, g, render_template, request

from plans import billing_enabled, entitlement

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
          "invoice.payment_failed", "invoice.paid", "invoice.updated"]


def start_trial(db, email, workspace):
    if not billing_enabled():
        return
    key = hashlib.sha256(email.strip().lower().encode()).hexdigest()
    new = db.execute("INSERT OR IGNORE INTO trial_emails VALUES(?)", (key,)).rowcount
    db.execute("INSERT INTO billing(workspace,trial_start) VALUES(?,?)",
               (workspace, int(time.time()) if new else None))


def init_db(db):
    db.executescript(SCHEMA)
    if not billing_enabled():
        return
    db.execute("BEGIN IMMEDIATE")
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
    live = [s for s in result.auto_paging_iter() if s.status not in ("canceled", "incomplete_expired")]
    if len(live) > 1:
        current_app.logger.error("Multiple live Stripe subscriptions for customer %s: %s",
                                 customer, [s.id for s in live])
    return live


def refresh(customer):
    # Serialize the remote read with the write so a stale response cannot win a race.
    row = g.db.execute("SELECT subscription FROM billing WHERE customer=?", (customer,)).fetchone()
    if not row:
        return False
    # A pending first payment must not consume the rest of a cardless trial.
    live = [s for s in subscriptions(customer) if s.status != "incomplete"]
    if not live:
        if row[0]:
            g.db.execute("""UPDATE billing SET subscription=NULL, status='canceled', cancel=0,
                            until=min(until,?), retry=NULL WHERE customer=?""", (int(time.time()), customer))
        return False
    sub = next((s for s in live if s.id == row[0]), live[0])
    item, = sub.items.data
    plan = g.prices.get(item.price.id, "none")
    seats = item.quantity
    if plan == "none" or (plan == "personal" and seats != 1) or (plan == "team" and seats < 2):
        current_app.logger.error("Unexpected Stripe price or quantity for subscription %s", sub.id)
        plan, seats = "none", 1
    end = min(sub.cancel_at, item.current_period_end) if sub.cancel_at else item.current_period_end
    retry = sub.latest_invoice.next_payment_attempt if sub.status == "past_due" and sub.latest_invoice else None
    g.db.execute("""UPDATE billing SET trial_start=NULL, subscription=?, plan=?, status=?, seats=?,
                    started=?, until=?, cancel=?, retry=? WHERE customer=?""",
                 (sub.id, plan, sub.status, seats, sub.start_date, end,
                  sub.cancel_at_period_end or bool(sub.cancel_at), retry, customer))
    return True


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
    customer, subscription = g.db.execute("SELECT customer,subscription FROM billing WHERE workspace=?",
                                          (workspace,)).fetchone()
    if owner and customer:
        try:
            if request.args.get("billing") == "return":
                with g.db:
                    g.db.execute("BEGIN IMMEDIATE")
                    subscription = refresh(customer)
            invoices = list(g.stripe.invoices.list({"customer": customer, "limit": 100}).auto_paging_iter())
        except stripe.StripeError:
            invoices = None
    return dict(owner=owner, subscribed=bool(subscription), invoices=invoices,
                offers=set(g.prices.values()), **entitlement(g.db, workspace))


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
                if refresh(customer):
                    return portal(customer)
            else:
                customer = api.customers.create({"email": email},
                    options={"idempotency_key": "workspace-" + workspace}).id
                g.db.execute("UPDATE billing SET customer=? WHERE workspace=?", (customer, workspace))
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
            with g.db:
                g.db.execute("BEGIN IMMEDIATE")
                refresh(event.data.object.customer)
        return "", 204
