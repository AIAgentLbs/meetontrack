"""Desktop sign-in and shared sign-in limits."""
import hashlib
import os
import re
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage

from flask import Response, abort, g, redirect, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from plans import billing_enabled

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices(
  hash TEXT PRIMARY KEY, code TEXT UNIQUE, computer TEXT, expires INTEGER,
  email TEXT, workspace TEXT, denied INTEGER DEFAULT 0,
  FOREIGN KEY(email,workspace) REFERENCES members ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS attempts(action TEXT, address TEXT, at INTEGER, recipient TEXT);
CREATE INDEX IF NOT EXISTS attempts_by_action ON attempts(action,at);
"""
MAIL_LIMIT = 100
MAIL_PER_IP = 10
INVITE_PER_IP = 50  # paid seats bound invitations as well
DEVICE_PER_IP = 30
GUESSES = 30


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def limit(action, maximum, recipient=None):
    now = int(time.time())
    address = digest(request.remote_addr or "")
    g.db.execute("DELETE FROM attempts WHERE at<=?", (now - 3600,))
    total, local = g.db.execute("SELECT count(*),sum(address=?) FROM attempts WHERE action=?",
                                (address, action)).fetchone()
    if (local or 0) >= maximum or (action == "mail" and total >= MAIL_LIMIT):
        abort(429)
    if recipient and g.db.execute("SELECT 1 FROM attempts WHERE recipient=? AND at>?",
                                  (recipient, now - 60)).fetchone():
        abort(429)
    return g.db.execute("INSERT INTO attempts VALUES(?,?,?,?)",
                        (action, address, now, recipient)).lastrowid


def email_address():
    email = request.form["email"].strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]+", email):
        abort(400)
    return email


def send_link(email, link, *, inviter=None):
    env = os.environ
    msg = EmailMessage()
    msg["To"], msg["From"] = email, env["SMTP_FROM"]
    if inviter:
        privacy = " Read our privacy notice at https://meetontrack.com/privacy.html" if billing_enabled() else ""
        msg["Subject"] = f"{inviter} invited you to MeetOnTrack Cloud"
        msg.set_content(f"{inviter} invited you to a workspace with shared meetings. Use this link within 7 days to join the workspace. If you did not expect it, ignore this email.\n{link}\n\nWe got your email address from {inviter} to send you this invitation.{privacy}")
    else:
        msg["Subject"] = "Sign in to MeetOnTrack Cloud"
        msg.set_content(f"Sign in within 15 minutes using this link. If you did not request it, ignore this email.\n{link}")
    with smtplib.SMTP_SSL(env["SMTP_HOST"], int(env.get("SMTP_PORT", 465)),
                          context=ssl.create_default_context(), timeout=20) as mail:
        mail.login(env["SMTP_USER"], env["SMTP_PASSWORD"])
        mail.send_message(msg)


def deliver(url, dev, email, token, attempt, *, code="", inviter=None):
    path = "invite" if inviter else "verify"
    link = f"{url}/{path}?token={token}"
    if dev:
        print(link, flush=True)
        return
    try:
        send_link(email, link, inviter=inviter)
    except (OSError, KeyError, ValueError):
        with g.db:
            if inviter:
                g.db.execute("DELETE FROM invitations WHERE hash=?", (digest(token),))
            else:
                g.db.execute("DELETE FROM links WHERE hash=?", (digest(token),))
            g.db.execute("UPDATE attempts SET recipient=NULL WHERE rowid=?", (attempt,))
            if code:
                g.db.execute("UPDATE devices SET email=NULL WHERE code=? AND workspace IS NULL", (digest(code),))
        return Response("We could not send the email. Please try again.", 503, mimetype="text/plain")


def register(app, url, dev, session, require, issue):
    proxies = int(os.environ.get("TRUSTED_PROXIES", 0))
    if proxies < 0:
        raise ValueError("Invalid TRUSTED_PROXIES")
    if proxies:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies, x_proto=0)

    @app.post("/login")
    def login():
        email = email_address()
        code = request.form.get("code", "")
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        if code:
            with g.db:
                limit("connect", GUESSES)
            # The hash binds the return code to the link across browsers.
            token += "." + code
        with g.db:
            attempt = limit("mail", MAIL_PER_IP, digest(email))
            g.db.execute("DELETE FROM links WHERE expires<=?", (now,))
            g.db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            if code and not g.db.execute("""UPDATE devices SET email=? WHERE code=? AND expires>?
                    AND workspace IS NULL AND denied=0 AND (email IS NULL OR email=?)""",
                    (email, digest(code), now, email)).rowcount:
                abort(410)
            g.db.execute("INSERT INTO links VALUES(?,?,?)", (digest(token), email, now + 900))
        return deliver(url, dev, email, token, attempt, code=code) or render_template("account.html", sent=True)

    @app.post("/api/device")
    def start_device():
        data = request.get_json(silent=True)
        computer = data.get("computer") if isinstance(data, dict) else None
        if not isinstance(computer, str) or not computer.strip() or len(computer) > 60 or not computer.isprintable():
            abort(400)
        secret = secrets.token_urlsafe(32)
        letters = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
        code = letters[:4] + "-" + letters[4:]
        now = int(time.time())
        with g.db:
            limit("device", DEVICE_PER_IP)
            g.db.execute("DELETE FROM devices WHERE expires<=?", (now,))
            g.db.execute("INSERT INTO devices(hash,code,computer,expires) VALUES(?,?,?,?)",
                         (digest(secret), digest(code), computer.strip(), now + 900))
        return dict(device_code=secret, user_code=code, verify_url=f"{url}/connect?code={code}",
                    interval=3, expires_in=900)

    @app.route("/connect", methods=["GET", "POST"])
    def connect_device():
        code = (request.args if request.method == "GET" else request.form).get("code", "")
        with g.db:
            limit("connect", GUESSES)
        with g.db:
            if request.method == "POST":
                g.db.execute("BEGIN IMMEDIATE")
            user = require() if request.method == "POST" else session()
            row = g.db.execute("""SELECT computer,email FROM devices
                WHERE code=? AND expires>? AND workspace IS NULL AND denied=0""",
                (digest(code), time.time())).fetchone()
            if not row:
                return render_template("connect.html", expired=True), 410
            computer, email = row
            if user and email and user[0] != email:
                abort(403)
            if request.method == "GET":
                return render_template("connect.html", code=code, computer=computer, user=user)
            decision = request.form["decision"]
            if decision not in ("connect", "deny"):
                abort(400)
            g.db.execute("UPDATE devices SET email=?,workspace=?,denied=? WHERE code=?",
                         (*user, decision == "deny", digest(code)))
        return render_template("connect.html", decision=decision)

    @app.post("/api/device/token")
    def poll():
        data = request.get_json(silent=True)
        secret = data.get("device_code") if isinstance(data, dict) else None
        if not isinstance(secret, str) or not secret or not secret.isascii():
            abort(400)
        key = digest(secret)
        with g.db:
            row = g.db.execute("""DELETE FROM devices WHERE hash=? AND workspace IS NOT NULL AND expires>?
                                  RETURNING email,workspace,computer,denied""", (key, time.time())).fetchone()
            if row:
                email, workspace, computer, denied = row
                if denied:
                    return dict(error="denied"), 403
                return dict(token=issue(email, workspace, "app", computer))
            if g.db.execute("SELECT 1 FROM devices WHERE hash=? AND expires>?", (key, time.time())).fetchone():
                return dict(error="pending"), 428
            limit("poll", GUESSES)
        return dict(error="expired"), 410

    @app.post("/api/sign-out")
    def sign_out():
        require("app")
        with g.db:
            key = digest(request.headers["Authorization"][7:])
            g.db.execute("DELETE FROM sessions WHERE hash=? AND kind='app'", (key,))
        return "", 204

    @app.route("/computers", methods=["GET", "POST"])
    def computers():
        user = require()
        if request.method == "POST":
            with g.db:
                if not g.db.execute("""DELETE FROM sessions WHERE email=? AND workspace=?
                        AND kind='app' AND hash=?""", (*user, request.form["id"])).rowcount:
                    abort(404)
            return redirect("/computers")
        rows = g.db.execute("""SELECT hash,computer,datetime(last_used,'unixepoch') FROM sessions
            WHERE email=? AND workspace=? AND kind='app' AND expires>? ORDER BY last_used DESC""",
            (*user, time.time()))
        return render_template("connect.html", computers=rows)
