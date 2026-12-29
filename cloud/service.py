"""MeetOnTrack Cloud (MEETONTRACK-272). One SQLite database and a private S3 bucket."""
import hashlib
import json
import mimetypes
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import time
from email.message import EmailMessage

import boto3
from flask import Flask, Response, abort, g, redirect, render_template, request

from plans import entitlement

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(email TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS workspaces(id TEXT PRIMARY KEY, quota INTEGER NOT NULL CHECK(quota>=0));
CREATE TABLE IF NOT EXISTS members(
  email TEXT REFERENCES users ON DELETE CASCADE,
  workspace TEXT REFERENCES workspaces ON DELETE CASCADE,
  role TEXT NOT NULL CHECK(role IN ('owner','member')), PRIMARY KEY(email,workspace));
CREATE TABLE IF NOT EXISTS integrations(
  workspace TEXT REFERENCES workspaces ON DELETE CASCADE,
  provider TEXT, credential_ref TEXT NOT NULL, PRIMARY KEY(workspace,provider));
CREATE TABLE IF NOT EXISTS meetings(
  workspace TEXT REFERENCES workspaces ON DELETE CASCADE,
  id TEXT, title TEXT NOT NULL, files TEXT NOT NULL, size INTEGER NOT NULL,
  PRIMARY KEY(workspace,id));
CREATE TABLE IF NOT EXISTS speech_jobs(
  id TEXT PRIMARY KEY, workspace TEXT REFERENCES workspaces ON DELETE CASCADE,
  seconds INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS links(hash TEXT PRIMARY KEY, email TEXT, expires INTEGER);
CREATE TABLE IF NOT EXISTS sessions(
  hash TEXT PRIMARY KEY, email TEXT, workspace TEXT, kind TEXT, expires INTEGER,
  FOREIGN KEY(email,workspace) REFERENCES members ON DELETE CASCADE);
"""
FILE = re.compile(r'index\.html|transcript\.txt|assets/frame-\d+\.jpg|audio-\d+\.(wav|m4a|mp3|caf|flac|ogg)')


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def create_app(database="/data/cloud.sqlite"):
    app = Flask(__name__)
    env = os.environ
    url = env["CLOUD_URL"].rstrip("/")
    dev = env.get("DEV_LOGIN") == "1"
    if not url.startswith("https://") and not (dev and url.startswith("http://127.0.0.1:")):
        raise ValueError("Use HTTPS outside local development")
    quota = int(env.get("QUOTA_BYTES", 50_000_000_000))
    bucket = env["S3_BUCKET"]
    s3 = boto3.client("s3", endpoint_url=env.get("S3_ENDPOINT"),
                      region_name=env.get("AWS_DEFAULT_REGION", "us-east-1"))
    if env.get("INIT_BUCKET") == "1":
        if bucket not in [b["Name"] for b in s3.list_buckets()["Buckets"]]:
            s3.create_bucket(Bucket=bucket)
        s3.put_bucket_encryption(Bucket=bucket, ServerSideEncryptionConfiguration={
            "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
    with sqlite3.connect(database) as db:
        db.executescript(SCHEMA)
    db.close()

    @app.before_request
    def connect():
        if request.method == "POST" and request.headers.get("Origin", url) != url:
            abort(403)
        g.db = sqlite3.connect(database, timeout=60)
        g.db.execute("PRAGMA foreign_keys=ON")
        request.max_content_length = 16384

    @app.teardown_request
    def close(error):
        if "db" in g:
            g.db.close()

    @app.after_request
    def private(response):
        response.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "strict-origin",
                                 "X-Content-Type-Options": "nosniff"})
        response.headers.setdefault("Content-Security-Policy",
                                    "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'")
        return response

    def session(kind="web"):
        token = request.cookies.get("cloud", "")
        if kind == "app":
            auth = request.headers.get("Authorization", "")
            if not auth.startswith("Bearer "):
                abort(401)
            token = auth[7:]
        return g.db.execute("SELECT email,workspace FROM sessions WHERE hash=? AND kind=? AND expires>?",
                            (digest(token), kind, time.time())).fetchone()

    def require(kind="web"):
        return session(kind) or abort(401)

    def issue(email, workspace, kind):
        token = secrets.token_urlsafe(32)
        g.db.execute("INSERT INTO sessions VALUES(?,?,?,?,?)",
                     (digest(token), email, workspace, kind, int(time.time()) + 86400 * (90 if kind == "app" else 7)))
        return token

    @app.post("/login")
    def login():
        email = request.form["email"].strip().lower()
        if len(email) > 254 or not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]+", email):
            abort(400)
        token = secrets.token_urlsafe(32)
        with g.db:
            g.db.execute("DELETE FROM links WHERE expires<=?", (time.time(),))
            g.db.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
            if g.db.execute("SELECT 1 FROM links WHERE email=? AND expires>?", (email, time.time()+840)).fetchone():
                abort(429)
            g.db.execute("INSERT INTO links VALUES(?,?,?)", (digest(token), email, int(time.time())+900))
        link = f"{url}/verify?token={token}"
        if dev:
            print(link, flush=True)
        else:
            msg = EmailMessage()
            msg["To"], msg["From"], msg["Subject"] = email, env["SMTP_FROM"], "Sign in to MeetOnTrack Cloud"
            msg.set_content(f"Sign in within 15 minutes using this link. If you did not request it, ignore this email.\n{link}")
            with smtplib.SMTP_SSL(env["SMTP_HOST"], int(env.get("SMTP_PORT", 465)),
                                  context=ssl.create_default_context(), timeout=20) as mail:
                mail.login(env["SMTP_USER"], env["SMTP_PASSWORD"])
                mail.send_message(msg)
        return render_template("account.html", sent=True)

    @app.route("/verify", methods=["GET", "POST"])
    def verify():
        if request.method == "GET":
            return render_template("account.html", verify=request.args["token"])
        with g.db:
            row = g.db.execute("DELETE FROM links WHERE hash=? AND expires>? RETURNING email",
                               (digest(request.form["token"]), time.time())).fetchone()
            if not row:
                abort(401)
            email, = row
            membership = g.db.execute("SELECT workspace FROM members WHERE email=? ORDER BY rowid LIMIT 1",
                                      (email,)).fetchone()
            if membership:
                workspace, = membership
            else:
                workspace = secrets.token_hex(16)
                g.db.execute("INSERT OR IGNORE INTO users VALUES(?)", (email,))
                g.db.execute("INSERT INTO workspaces VALUES(?,?)", (workspace, quota))
                g.db.execute("INSERT INTO members VALUES(?,?,'owner')", (email, workspace))
            token = issue(email, workspace, "web")
        response = redirect("/")
        response.set_cookie("cloud", token, httponly=True, secure=url.startswith("https:"), samesite="Lax")
        return response

    @app.post("/app-token")
    def app_token():
        with g.db:
            token = issue(*require(), "app")
        return render_template("account.html", token=token)

    @app.get("/api/account")
    def account():
        email, workspace = require("app")
        return dict(email=email, workspace=workspace, **entitlement(g.db, workspace))

    def last_owned(email):
        return [w for w, in g.db.execute("""SELECT workspace FROM members WHERE role='owner'
            GROUP BY workspace HAVING count(*)=1 AND min(email)=?""", (email,))]

    @app.get("/")
    def home():
        user = session()
        if not user:
            return render_template("account.html")
        email, workspace = user
        meetings = g.db.execute("SELECT id,title FROM meetings WHERE workspace=? ORDER BY rowid DESC", (workspace,))
        return render_template("account.html", email=email, meetings=meetings, owned=last_owned(email))

    def meeting(workspace, mid):
        return g.db.execute("SELECT title, files FROM meetings WHERE workspace=? AND id=?", (workspace, mid)).fetchone()

    @app.get("/meetings/<mid>")
    def detail(mid):
        title, files = meeting(require()[1], mid) or abort(404)
        return render_template("account.html", mid=mid, title=title, files=json.loads(files))

    @app.get("/files/<mid>/<path:name>")
    def file(mid, name):
        _, workspace = require()
        _, files = meeting(workspace, mid) or abort(404)
        if name not in json.loads(files):
            abort(404)
        obj = s3.get_object(Bucket=bucket, Key=f"{workspace}/{mid}/{name}")
        body = obj["Body"]
        response = Response(body.iter_chunks(65536), mimetype=mimetypes.guess_type(name)[0])
        response.content_length = obj["ContentLength"]
        response.call_on_close(body.close)
        response.headers["Content-Security-Policy"] = ("sandbox; default-src 'none'; style-src 'unsafe-inline'; "
                                                       "img-src data:; frame-ancestors 'self'; base-uri 'none'")
        return response

    def remove(prefix):
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                s3.delete_object(Bucket=bucket, Key=obj["Key"])

    @app.post("/api/meetings/<mid>")
    def upload(mid):
        if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,199}', mid):
            abort(400)
        _, workspace = require("app")
        cap, = g.db.execute("SELECT quota FROM workspaces WHERE id=?", (workspace,)).fetchone()
        request.max_content_length = cap + 1024 * 1024
        parts = list(request.files.items(multi=True))
        names = [name for name, _ in parts]
        if not names or len(set(names)) != len(names) or not all(FILE.fullmatch(n) for n in names):
            abort(400)
        title = request.form.get("title", mid)[:200]
        size = sum(part.stream.seek(0, 2) for _, part in parts)
        # Serialize quota checks, object writes and deletion across workers.
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            require("app")
            if meeting(workspace, mid):
                return dict(id=mid)
            free, = g.db.execute("""SELECT quota - coalesce(sum(size),0) FROM workspaces
                LEFT JOIN meetings ON workspace=workspaces.id WHERE workspaces.id=?""", (workspace,)).fetchone()
            if size > free:
                abort(413)
            prefix = f"{workspace}/{mid}/"
            try:
                for name, part in parts:
                    part.stream.seek(0)
                    s3.upload_fileobj(part.stream, bucket, prefix + name)
                g.db.execute("INSERT INTO meetings VALUES(?,?,?,?,?)", (workspace, mid, title, json.dumps(names), size))
            except Exception:
                remove(prefix)
                raise
        return dict(id=mid), 201

    @app.errorhandler(413)
    def full(error):
        return dict(error="Workspace storage limit exceeded"), 413

    @app.post("/meetings/<mid>/delete")
    def delete(mid):
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            _, workspace = require()
            if not meeting(workspace, mid):
                abort(404)
            remove(f"{workspace}/{mid}/")
            g.db.execute("DELETE FROM meetings WHERE workspace=? AND id=?", (workspace, mid))
        return redirect("/")

    @app.post("/delete-account")
    def delete_account():
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            email, _ = require()
            owned = last_owned(email)
            if set(owned) != set(request.form.getlist("owned")):
                abort(409)
            for workspace in owned:
                remove(workspace + "/")
                g.db.execute("DELETE FROM workspaces WHERE id=?", (workspace,))
            g.db.execute("DELETE FROM links WHERE email=?", (email,))
            g.db.execute("DELETE FROM users WHERE email=?", (email,))
        return logout()

    @app.post("/logout")
    def logout():
        with g.db:
            g.db.execute("DELETE FROM sessions WHERE hash=?", (digest(request.cookies.get("cloud", "")),))
        response = redirect("/")
        response.delete_cookie("cloud")
        return response

    return app
