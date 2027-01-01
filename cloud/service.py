"""MeetOnTrack Cloud (MEETONTRACK-272). One SQLite database and a private S3 bucket."""
import argparse
import base64
import fcntl
import hashlib
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
import weakref
from contextlib import closing
from itertools import chain
from pathlib import Path
from urllib.parse import urlsplit

import boto3
from flask import Flask, Response, abort, g, redirect, render_template, request
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

import billing
import device
import events
import speech
import team
from device import digest
from plans import entitlement

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(email TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS deletions(email TEXT PRIMARY KEY REFERENCES users ON DELETE CASCADE, owned TEXT NOT NULL);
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
CREATE TABLE IF NOT EXISTS uploads(
  prefix TEXT PRIMARY KEY, workspace TEXT UNIQUE, size INTEGER, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS deleted_meetings(
  workspace TEXT REFERENCES workspaces ON DELETE CASCADE,
  id TEXT, PRIMARY KEY(workspace,id));
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(workspace UNINDEXED,mid UNINDEXED,title,transcript);
CREATE TRIGGER IF NOT EXISTS unindex_meeting AFTER DELETE ON meetings BEGIN
  DELETE FROM search WHERE workspace=old.workspace AND mid=old.id;
END;
"""
DATABASE = "/data/cloud.sqlite"
TEXT_LIMIT = 100_000_000
UPLOAD_LIMIT = 2_000_000_000  # one request
SPOOL_LIMIT = 10_000_000_000  # temporary files of all uploads in progress
CHUNK = 1024 * 1024
OVERHEAD = 12 + 16  # AES-GCM nonce and tag
FILE = re.compile(r'index\.html|transcript\.txt|assets/frame-\d+\.jpg|audio-\d+\.(wav|m4a|mp3|caf|flac|ogg)')


def initialize(db, database=None):
    db.execute("PRAGMA secure_delete=ON")
    db.executescript(SCHEMA + device.SCHEMA + events.SCHEMA + team.SCHEMA)
    db.execute("BEGIN IMMEDIATE")
    if not db.execute("SELECT 1 FROM search_config WHERE k='secure-delete' AND v=1").fetchone():
        db.execute("INSERT INTO search(search,rank) VALUES('secure-delete',1)")
        db.execute("INSERT INTO search(search) VALUES('rebuild')")
    for table, columns in (
        ("sessions", ("computer TEXT", "last_used INTEGER")),
        ("meetings", ("digest TEXT", "prefix TEXT", "key_id TEXT", "started_at INTEGER", "seconds INTEGER",
                      "uploader TEXT", "private INTEGER NOT NULL DEFAULT 0",
                      "audio_prefix TEXT", "audio_key_id TEXT", "audio_size INTEGER")),
    ):
        existing = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column.split()[0] not in existing:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
                if column == "last_used INTEGER":
                    db.execute("UPDATE sessions SET last_used=expires-90*86400 WHERE kind='app'")
                if column == "prefix TEXT":
                    db.execute("UPDATE meetings SET prefix=workspace||'/'||id||'/'")
                    db.execute("INSERT INTO search(workspace,mid,title) SELECT workspace,id,title FROM meetings")
    db.execute("""CREATE TRIGGER IF NOT EXISTS discard_retained_audio AFTER DELETE ON meetings
WHEN old.audio_prefix IS NOT NULL BEGIN
  INSERT INTO uploads(prefix,expires) VALUES(old.audio_prefix,0);
END""")
    events.purge(db)
    billing.init_db(db)
    speech.init_db(db, database)


def keyring(value):
    keys = {}
    if value is not None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        for encoded in value.split(","):
            key = base64.b64decode(encoded.strip(), validate=True)
            if len(key) != 32:
                raise ValueError("CLOUD_ENCRYPTION_KEY needs 32 bytes per key")
            keys[hashlib.sha256(key).hexdigest()[:16]] = AESGCM(key)
    return keys


def store(s3, bucket, path, stream, size, keys):
    stream.seek(0)
    if not keys:
        s3.upload_fileobj(stream, bucket, path)
        return
    key_id = next(iter(keys))
    metadata = {"key-id": key_id, "size": str(size)}
    with tempfile.TemporaryFile() as output:
        for offset in range(0, max(1, size), CHUNK):
            nonce = secrets.token_bytes(12)
            aad = f"{path}:{size}:{offset}".encode()
            output.write(nonce + keys[key_id].encrypt(nonce, stream.read(CHUNK), aad))
        output.seek(0)
        s3.upload_fileobj(output, bucket, path, ExtraArgs={"Metadata": metadata})


def download(s3, bucket, path, key_id, keys):
    head = s3.head_object(Bucket=bucket, Key=path)
    metadata = head["Metadata"]
    size = head["ContentLength"]
    if key_id:
        if key_id not in keys:
            abort(503)
        if metadata.get("key-id") != key_id or not metadata.get("size", "").isdigit():
            abort(502)
        size = int(metadata["size"])
        chunks = max(1, (size + CHUNK - 1) // CHUNK)
        if head["ContentLength"] != size + chunks * OVERHEAD:
            abort(502)
    start, end = 0, size
    partial = "Range" in request.headers
    if partial:
        span = request.range and request.range.range_for_length(size)
        if not span or not size:
            return Response(status=416, headers={"Content-Range": f"bytes */{size}"})
        start, end = span
    options = {}
    if partial:
        first, stop = start, end
        if key_id:
            first = (start // CHUNK) * (CHUNK + OVERHEAD)
            stop = min(head["ContentLength"], ((end - 1) // CHUNK + 1) * (CHUNK + OVERHEAD))
        options["Range"] = f"bytes={first}-{stop - 1}"
    body = s3.get_object(Bucket=bucket, Key=path, **options)["Body"]

    def decrypted():
        for offset in range(start // CHUNK * CHUNK, max(1, end), CHUNK):
            block = body.read(min(CHUNK, size - offset) + OVERHEAD)
            aad = f"{path}:{size}:{offset}".encode()
            plain = keys[key_id].decrypt(block[:12], block[12:], aad)
            yield plain[max(0, start - offset):end - offset]

    data = body.iter_chunks(65536)
    if key_id:
        from cryptography.exceptions import InvalidTag

        data = decrypted()
        try:
            first_chunk = next(data)
        except (InvalidTag, ValueError):
            body.close()
            abort(502)
        data = chain((first_chunk,), data)
    response = Response(data, status=206 if partial else 200, mimetype=mimetypes.guess_type(path)[0])
    response.call_on_close(body.close)
    response.content_length = end - start
    response.headers["Accept-Ranges"] = "bytes"
    if partial:
        response.headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
    response.headers["Content-Security-Policy"] = ("sandbox; default-src 'none'; style-src 'unsafe-inline'; "
                                                   "img-src data:; frame-ancestors 'self'; base-uri 'none'")
    return response


def database_lock(database, exclusive=False):
    # SQLite closes between requests. Keep a separate lock across idle time and atomic replacement.
    lock = open(str(Path(database).resolve()) + ".lock", "a")
    try:
        fcntl.flock(lock, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        raise
    return lock


def create_app(database=DATABASE):
    app = Flask(__name__)
    weakref.finalize(app, database_lock(database).close)
    env = os.environ
    url = env["CLOUD_URL"].rstrip("/")
    dev = env.get("DEV_LOGIN") == "1"
    if not url.startswith("https://") and not (dev and url.startswith("http://127.0.0.1:")):
        raise ValueError("Use HTTPS outside local development")
    quota = int(env.get("QUOTA_BYTES", 50_000_000_000))
    keys = keyring(env.get("CLOUD_ENCRYPTION_KEY"))
    bucket = env["S3_BUCKET"]
    s3 = boto3.client("s3", endpoint_url=env.get("S3_ENDPOINT"),
                      region_name=env.get("AWS_DEFAULT_REGION", "us-east-1"))
    if env.get("INIT_BUCKET") == "1":
        if bucket not in [b["Name"] for b in s3.list_buckets()["Buckets"]]:
            s3.create_bucket(Bucket=bucket)
        s3.put_bucket_encryption(Bucket=bucket, ServerSideEncryptionConfiguration={
            "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
    with closing(sqlite3.connect(database)) as db, db:
        initialize(db, database)

    def connection():
        db = sqlite3.connect(database, timeout=60)
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        return db

    @app.before_request
    def connect():
        if request.method == "POST" and request.headers.get("Origin", url) != url:
            abort(403)
        try:
            g.db = connection()
        except sqlite3.Error:
            if request.endpoint == "health":
                return dict(ok=False), 503
            raise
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
        key = digest(token)
        now = int(time.time())
        row = g.db.execute("SELECT email,workspace,last_used FROM sessions WHERE hash=? AND kind=? AND expires>?",
                           (key, kind, now)).fetchone()
        if row and kind == "app" and row[2] <= now - 86400 and not g.db.in_transaction:
            with g.db:
                g.db.execute("""UPDATE sessions SET last_used=?,expires=?
                                WHERE hash=? AND last_used<=? AND expires>?""",
                             (now, now + 90 * 86400, key, now - 86400, now))
        user = row[:2] if row else None
        if kind == "web":
            g.web_user = user
        return user

    def require(kind="web"):
        user = session(kind) or abort(401)
        # A form opened before switching workspaces must not act on the new workspace.
        if kind == "web" and request.method == "POST" and request.form.get("workspace", user[1]) != user[1]:
            abort(403)
        return user

    stripe_api = billing.register(app, url, require)
    purge_speech, speech_cleanup = speech.register(app, database, require)

    def issue(email, workspace, kind, computer=None):
        if g.db.execute("SELECT 1 FROM deletions WHERE email=?", (email,)).fetchone():
            abort(401)
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        g.db.execute("""INSERT INTO sessions(hash,email,workspace,kind,expires,computer,last_used)
                        VALUES(?,?,?,?,?,?,?)""",
                     (digest(token), email, workspace, kind, now + 86400 * (90 if kind == "app" else 7), computer, now))
        return token

    device.register(app, url, dev, session, require, issue)

    @app.post("/api/events")
    def record_events():
        email, workspace = require("app")
        return events.record(workspace, digest(email))

    @app.get("/health")
    def health():
        try:
            g.db.execute("SELECT 1 FROM workspaces LIMIT 1").fetchone()
        except sqlite3.Error:
            return dict(ok=False), 503
        return dict(ok=True)

    def sign_in(email, workspace, code=""):
        token = issue(email, workspace, "web")
        response = redirect("/connect?code=" + code if code else "/")
        response.set_cookie("cloud", token, httponly=True, secure=url.startswith("https:"), samesite="Lax")
        return response

    @app.route("/verify", methods=["GET", "POST"])
    def verify():
        if request.method == "GET":
            return render_template("account.html", verify=request.args["token"])
        with g.db:
            row = g.db.execute("DELETE FROM links WHERE hash=? AND expires>? RETURNING email",
                               (digest(request.form["token"]), time.time())).fetchone()
            if not row:
                abort(401, "This link has expired or was already used. Sign in again.")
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
                billing.start_trial(g.db, email, workspace)
            return sign_in(email, workspace, request.form["token"].partition(".")[2])

    @app.post("/app-token")
    def app_token():
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            token = issue(*require(), "app")
        return render_template("account.html", token=token)

    @app.get("/api/account")
    def account():
        email, workspace = require("app")
        return dict(email=email, workspace=workspace, **entitlement(g.db, workspace))

    def last_owned(email):
        return [w for w, in g.db.execute("""SELECT workspace FROM members WHERE role='owner'
            GROUP BY workspace HAVING count(*)=1 AND min(email)=?""", (email,))]

    @app.get("/account")
    def settings():
        user = session()
        if not user:
            return redirect("/")
        email, workspace = user
        return render_template("account.html", email=email, owned=last_owned(email),
                               **billing.account(email, workspace))

    @app.get("/meetings", endpoint="meeting_list")
    @app.get("/")
    def home():
        user = session()
        if not user:
            return render_template("account.html")
        email, workspace = user
        page = min(10**9, max(1, request.args.get("page", 1, type=int)))
        query = request.args.get("q", "").strip()[:200]
        params = [workspace]
        source, excerpt = "meetings m WHERE m.workspace=?", "NULL"
        if query:
            # Only quoted words, matched by their beginning, reach MATCH. Operators, quotes and column names are literal.
            terms = re.findall(r"[^\W_]+", query)
            params.append(" AND ".join(f'"{term}"*' for term in terms) or '""')
            source = """search JOIN meetings m ON m.workspace=search.workspace AND m.id=search.mid
                        WHERE m.workspace=? AND search MATCH ?"""
            excerpt = "substr(snippet(search,3,'','','…',24),1,240)"
        rows = g.db.execute(f"""SELECT m.id,m.title,date(m.started_at,'unixepoch'),m.seconds,{excerpt}
            FROM {source} AND (m.private=0 OR m.uploader=?)
            ORDER BY m.started_at DESC,m.rowid DESC LIMIT 51 OFFSET ?""",
            (*params, email, (page - 1) * 50)).fetchall()
        return render_template("meetings.html", results=rows[:50], q=query, page=page, more=len(rows) > 50)

    def meeting(user, mid):
        email, workspace = user
        return g.db.execute("""SELECT title,files,prefix,key_id,uploader=?,private,audio_prefix,audio_key_id FROM meetings
            WHERE workspace=? AND id=? AND (private=0 OR uploader=?)""",
            (email, workspace, mid, email)).fetchone() or abort(404)

    @app.get("/meetings/<mid>")
    def detail(mid):
        user = require()
        title, files, _, _, uploader, private, _, _ = meeting(user, mid)
        return render_template("account.html", mid=mid, title=title, files=json.loads(files),
                               uploader=uploader, private=private,
                               deletable=uploader or billing.is_owner(*user))

    @app.post("/meetings/<mid>/private")
    def privacy(mid):
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            email, workspace = require()
            value = request.form.get("private", "0")
            if value not in ("0", "1"):
                abort(400)
            if not g.db.execute("UPDATE meetings SET private=? WHERE workspace=? AND id=? AND uploader=?",
                                (value, workspace, mid, email)).rowcount:
                abort(404)
        return redirect("/meetings/" + mid)

    @app.get("/files/<mid>/<path:name>")
    def file(mid, name):
        _, files, prefix, key_id, _, _, audio_prefix, audio_key = meeting(require(), mid)
        if name not in json.loads(files):
            abort(404)
        if audio_prefix and name.startswith("audio-"):
            prefix, key_id = audio_prefix, audio_key
        return download(s3, bucket, prefix + name, key_id, keys)

    def discard(prefix):
        g.db.execute("INSERT OR REPLACE INTO uploads(prefix,expires) VALUES(?,0)", (prefix,))

    def cleanup():
        if purge_speech:
            purge_speech()
        with g.db:  # Expired rows still hold email addresses.
            for table in ("links", "devices", "invitations"):
                g.db.execute(f"DELETE FROM {table} WHERE expires<=?", (time.time(),))
        # A committed prefix is never in this table. Expired reservations cannot commit.
        due = g.db.execute("SELECT prefix FROM uploads WHERE expires<=?", (time.time(),)).fetchall()
        for prefix, in due:
            with g.db:
                if not g.db.execute("UPDATE uploads SET workspace=NULL WHERE prefix=? AND expires<=?",
                                    (prefix, time.time())).rowcount:
                    continue
            try:
                for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
                    for obj in page.get("Contents", []):
                        s3.delete_object(Bucket=bucket, Key=obj["Key"])
            except Exception:
                app.logger.warning("Storage cleanup failed. Will retry.")
                continue
            with g.db:
                g.db.execute("DELETE FROM uploads WHERE prefix=?", (prefix,))

    team.register(app, url, dev, session, require, sign_in, cleanup)

    def check_deleted(workspace, mid):
        if g.db.execute("SELECT 1 FROM deleted_meetings WHERE workspace=? AND id=?", (workspace, mid)).fetchone():
            abort(410)

    def finish_deletions():
        for email, in g.db.execute("SELECT email FROM deletions").fetchall():
            try:
                finish_deletion(email)
            except Exception as error:
                app.logger.warning("Account deletion failed (%s). Will retry.", type(error).__name__)

    def allowance(workspace, mid, email):
        check_deleted(workspace, mid)
        plan = entitlement(g.db, workspace)
        if not plan["features"]["sync"]:
            abort(app.make_response((dict(error="plan_inactive"), 402)))
        old = g.db.execute("""SELECT prefix,digest,size,uploader,private,files,key_id,audio_prefix,audio_key_id,audio_size
                             FROM meetings WHERE workspace=? AND id=?""", (workspace, mid)).fetchone()
        if old and old[4] and old[3] != email:
            abort(404)
        cap = plan["limits"]["storage_bytes"]
        if cap is not None:
            cap += (old[2] if old else 0) - plan["usage"]["storage_bytes"]
        return old, cap

    # ponytail: counted per process. The service runs as one process because of SQLite.
    spool, spool_lock = [0], threading.Lock()

    @app.post("/api/meetings/<mid>")
    def upload(mid):
        # The body and one encrypted copy of a file lie on disk together.
        need = min(request.content_length or 0, UPLOAD_LIMIT) * (2 if keys else 1)
        with spool_lock:
            if spool[0] + need > SPOOL_LIMIT:
                return dict(error="busy"), 503
            spool[0] += need
        try:
            return receive(mid)
        finally:
            with spool_lock:
                spool[0] -= need

    def receive(mid):
        if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,199}', mid):
            abort(400)
        email, workspace = require("app")
        old, free = allowance(workspace, mid, email)
        if request.content_length is None:
            abort(411)
        request.max_content_length = min(UPLOAD_LIMIT, max(TEXT_LIMIT, UPLOAD_LIMIT if free is None else free) + 1024 * 1024)
        if request.content_length > request.max_content_length:
            abort(413)
        request.max_form_parts = 4096
        try:
            checksum = request.form.get("digest")
        except RequestEntityTooLarge:
            abort(400)  # The body fits. Dropping audio cannot fix a multipart parser limit.
        if checksum is not None:
            if not re.fullmatch("[a-fA-F0-9]{64}", checksum):
                abort(400)
            checksum = checksum.lower()
        if old and (checksum is None or old[1] == checksum):
            return dict(id=mid)
        parts = list(request.files.items(multi=True))
        names = [name for name, _ in parts]
        if not names or len(set(names)) != len(names) or not all(FILE.fullmatch(n) for n in names):
            abort(400)
        title = request.form.get("title", mid)[:200]
        try:
            started = request.form.get("started_at")
            started = int(events.timestamp(started).timestamp()) if started else None
            seconds = request.form.get("seconds")
            seconds = float(seconds) if seconds else None
            if seconds is not None and not 0 <= seconds < 2**63:
                abort(400)
            if seconds is not None:
                seconds = int(seconds)
        except (ValueError, OverflowError, OSError):
            abort(400)
        sizes = {name: part.stream.seek(0, 2) for name, part in parts}
        size = sum(sizes.values())
        audio = any(name.startswith("audio-") for name in names)
        prefix = f"{workspace}/.uploads/{secrets.token_hex(16)}/"
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            require("app")
            old, free = allowance(workspace, mid, email)
            if old and (checksum is None or old[1] == checksum):
                return dict(id=mid)
            if (audio and free is not None and size > free) or (not audio and size > TEXT_LIMIT):
                abort(413)
            g.db.execute("UPDATE uploads SET workspace=NULL WHERE workspace=? AND expires<=?",
                         (workspace, time.time()))
            if not g.db.execute("INSERT OR IGNORE INTO uploads VALUES(?,?,?,?)",
                                (prefix, workspace, size, int(time.time()) + 3600)).rowcount:
                abort(409)
        try:
            audio_prefix = audio_key = None
            audio_size = sum(n for name, n in sizes.items() if name.startswith("audio-"))
            if old and not audio:
                # Encrypted files authenticate their original path. Keep the audio there across text edits.
                files, key, retained, retained_key, audio_size = old[5:]
                tracks = [name for name in json.loads(files) if name.startswith("audio-")]
                if tracks:
                    audio_prefix, audio_key = (retained, retained_key) if retained else (old[0], key)
                    if audio_size is None:  # Older rows only recorded the combined size.
                        audio_size = 0
                        for name in tracks:
                            head = s3.head_object(Bucket=bucket, Key=audio_prefix + name)
                            audio_size += int(head["Metadata"]["size"]) if audio_key else head["ContentLength"]
                    names.extend(tracks)
                    size += audio_size
            transcript = ""
            for name, part in parts:
                if name == "transcript.txt":
                    part.stream.seek(0)
                    transcript = part.stream.read().decode("utf-8", errors="replace")
                store(s3, bucket, prefix + name, part.stream, sizes[name], keys)
            with g.db:
                g.db.execute("BEGIN IMMEDIATE")
                require("app")
                if not g.db.execute("DELETE FROM uploads WHERE prefix=? AND workspace=? AND expires>?",
                                    (prefix, workspace, time.time())).rowcount:
                    abort(409)
                uploader, private = email, False
                if old:
                    # The uploader may have changed privacy while the files were in transit.
                    previous = g.db.execute("""DELETE FROM meetings WHERE workspace=? AND id=? AND prefix=?
                        AND (private=0 OR uploader=?) RETURNING uploader,private""",
                        (workspace, mid, old[0], email)).fetchone()
                    if not previous:
                        check_deleted(workspace, mid)
                        abort(409)
                    uploader, private = previous[0] or email, previous[1]
                    if audio_prefix == old[0]:
                        for name in ("index.html", "transcript.txt", "assets/"):
                            discard(old[0] + name)
                    else:
                        discard(old[0])
                        if audio_prefix:  # The replacement still owns the audio queued by the delete trigger.
                            g.db.execute("DELETE FROM uploads WHERE prefix=?", (audio_prefix,))
                g.db.execute("""INSERT INTO meetings(workspace,id,title,files,size,digest,prefix,key_id,
                    started_at,seconds,uploader,private,audio_prefix,audio_key_id,audio_size)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (workspace, mid, title, json.dumps(names), size, checksum, prefix, next(iter(keys), None),
                     started, seconds, uploader, private, audio_prefix, audio_key, audio_size))
                g.db.execute("INSERT INTO search VALUES(?,?,?,?)", (workspace, mid, title, transcript))
        except Exception as error:
            with g.db:
                discard(prefix)
            cleanup()
            if isinstance(error, HTTPException):
                raise
            app.logger.error("Meeting upload failed (%s)", type(error).__name__)
            return dict(error="upload_failed"), 503
        if old:
            cleanup()
            return dict(id=mid, replaced=True)
        return dict(id=mid), 201

    @app.errorhandler(HTTPException)
    def api_error(error):
        if not request.path.startswith("/api/"):
            if error.code == 401 and request.method == "GET":
                return redirect("/", 303)
            return error if error.response else (render_template("error.html", error=error), error.code)
        codes = {400: "invalid_request", 401: "unauthorized", 403: "forbidden",
                 409: "upload_busy", 411: "length_required", 413: "storage_full", 429: "rate_limited"}
        return dict(error=codes.get(error.code, "request_failed")), error.code

    @app.post("/meetings/<mid>/delete")
    def delete(mid):
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            user = require()
            _, _, prefix, _, uploader, _, _, _ = meeting(user, mid)
            if not (uploader or billing.is_owner(*user)):
                abort(403)
            discard(prefix)
            g.db.execute("INSERT INTO deleted_meetings VALUES(?,?)", (user[1], mid))
            g.db.execute("DELETE FROM meetings WHERE workspace=? AND id=?", (user[1], mid))
        cleanup()
        return redirect("/")

    @app.post("/delete-account")
    def delete_account():
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            email, _ = require()
            owned = last_owned(email)
            if set(owned) != set(request.form.getlist("owned")):
                abort(409)
            # Freeze the confirmed scope and revoke sessions and devices before contacting Stripe.
            g.db.execute("INSERT INTO deletions VALUES(?,?)", (email, json.dumps(owned)))
            for workspace, in g.db.execute("SELECT workspace FROM members WHERE email=?", (email,)):
                speech.cancel(g.db, workspace, None if workspace in owned else email)
            g.db.execute("DELETE FROM members WHERE email=?", (email,))
            for workspace in owned:
                g.db.execute("DELETE FROM members WHERE workspace=?", (workspace,))
                g.db.execute("DELETE FROM invitations WHERE workspace=?", (workspace,))
        g.web_user = None
        if purge_speech:
            purge_speech()
        finish_deletions()  # Accepted already: a failure here is not the person's to repeat.
        cleanup()
        return logout()

    def finish_deletion(email):
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            row = g.db.execute("SELECT owned FROM deletions WHERE email=?", (email,)).fetchone()
            if not row:
                return
            owned = json.loads(row[0])
            billing.cancel_owned(owned)
            for workspace in owned:
                discard(workspace + "/")
                g.db.execute("DELETE FROM workspaces WHERE id=?", (workspace,))
            g.db.execute("DELETE FROM links WHERE email=?", (email,))
            g.db.execute("DELETE FROM invitations WHERE email=?", (email,))
            g.db.execute("DELETE FROM events WHERE account=?", (digest(email),))
            g.db.execute("DELETE FROM devices WHERE email=?", (email,))
            g.db.execute("DELETE FROM users WHERE email=?", (email,))

    @app.post("/logout")
    def logout():
        with g.db:
            g.db.execute("DELETE FROM sessions WHERE hash=?", (digest(request.cookies.get("cloud", "")),))
        response = redirect("/")
        response.delete_cookie("cloud")
        return response

    def maintenance():
        with app.app_context(), closing(connection()) as g.db:
            if stripe_api:
                stripe_api()
            finish_deletions()
            cleanup()
            if stripe_api:
                billing.reconcile()
        if speech_cleanup:
            speech_cleanup()

    # Gunicorn runs one worker with threaded requests. One clock owns all durable retries.
    threading.Thread(target=maintain, args=(app, maintenance), name="maintenance", daemon=True).start()
    return app


def maintain(app, maintenance):
    while True:
        try:
            maintenance()
        except Exception as error:
            app.logger.warning("Maintenance will retry (%s)", type(error).__name__)
        time.sleep(60)


def configuration_errors(env):
    prices = ["STRIPE_PRICE_PERSONAL_MONTH", "STRIPE_PRICE_PERSONAL_YEAR"]
    team_prices = ["STRIPE_PRICE_TEAM_MONTH", "STRIPE_PRICE_TEAM_YEAR"]
    if any(env.get(name) for name in team_prices):
        prices.extend(team_prices)
    required = ["SMTP_HOST", "SMTP_FROM", "SMTP_USER", "SMTP_PASSWORD", "S3_BUCKET",
                "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "STRIPE_SECRET_KEY",
                "STRIPE_WEBHOOK_SECRET", "STRIPE_PORTAL_CONFIGURATION_ID", *prices,
                "SPEECH_KEY", "SPEECH_MODEL"]
    errors = {name for name in required if not env.get(name, "").strip()}
    for name in prices:
        if any(other != name and env.get(name) == env.get(other) for other in prices):
            errors.add(name)
    if env.get("DEV_LOGIN", "") not in ("", "0"):
        errors.add("DEV_LOGIN")
    if env.get("SPEECH_ENGINE", "assemblyai") not in ("assemblyai", "elevenlabs"):
        errors.add("SPEECH_ENGINE")
    for name in ("CLOUD_URL", "SPEECH_URL", "S3_ENDPOINT"):
        value = env.get(name, "")
        try:
            url = urlsplit(value)
            if (not url.hostname or url.username is not None or url.port == 0
                    or url.query or url.fragment or re.search(r"[\s\\]", value)
                    or (url.scheme != "https" and not (name == "S3_ENDPOINT" and url.scheme == "http"))
                    or (name == "CLOUD_URL" and (url.path not in ("", "/") or not value.startswith("https://")))):
                errors.add(name)
        except ValueError:
            errors.add(name)
    try:
        if not 1 <= int(env.get("SMTP_PORT", "465")) <= 65535:
            errors.add("SMTP_PORT")
    except ValueError:
        errors.add("SMTP_PORT")
    try:
        keyring(env.get("CLOUD_ENCRYPTION_KEY", ""))
    except ValueError:
        errors.add("CLOUD_ENCRYPTION_KEY")
    return sorted(errors)


def validate_snapshot(db, destination):
    tables = {name for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    if not {"users", "workspaces", "members", "meetings", "sessions"} <= tables:
        raise ValueError("Missing core cloud tables")

    initialize(db, destination)
    if (db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
            or db.execute("PRAGMA foreign_key_check").fetchone()):
        raise ValueError("Database integrity check failed")

    def columns(connection):
        return set(connection.execute("""SELECT t.name, c.name FROM pragma_table_list t, pragma_table_info(t.name) c
            WHERE t.schema='main' AND t.type IN ('table','virtual') AND t.name NOT LIKE 'sqlite_%'"""))

    with closing(sqlite3.connect(":memory:")) as reference:
        initialize(reference)
        if not columns(reference) <= columns(db):
            raise ValueError("Incompatible cloud schema")
    db.execute("INSERT INTO search(search) VALUES('integrity-check')")


def snapshot(source, destination, restore=False):
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        path = Path(temp) / "snapshot.sqlite"
        with closing(sqlite3.connect(path)) as target, target:
            source.backup(target, pages=256)
            if restore:
                validate_snapshot(target, destination)
        path.chmod(0o600)
        path.replace(destination)


def main(database=DATABASE):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    commands.add_parser("stats")
    commands.add_parser("backup").add_argument("file", type=Path)
    restore = commands.add_parser("restore")
    restore.add_argument("file", type=Path)
    restore.add_argument("--force", action="store_true", help="replace a non-empty offline database")
    args = parser.parse_args()
    if args.command == "check":
        errors = configuration_errors(os.environ)
        if errors:
            raise SystemExit("\n".join(errors))
        return
    live = Path(database).resolve()
    restoring = args.command == "restore"
    try:
        with database_lock(live, restoring):
            if args.command != "stats" and args.file.resolve() == live:
                parser.error("Choose a separate backup file")
            if restoring:
                if live.exists() and live.stat().st_size and not args.force:
                    parser.error("Use --force to replace a non-empty database")
                if any(Path(str(live) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
                    parser.error("Recover SQLite sidecar files before restoring")
                with closing(sqlite3.connect(args.file.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                    snapshot(db, live, restore=True)
                return
            with closing(sqlite3.connect(live.as_uri() + "?mode=rw", uri=True)) as db:
                with db:
                    events.purge(db)
                if args.command == "stats":
                    events.stats(db)
                else:
                    snapshot(db, args.file)
    except BlockingIOError:
        parser.error("Stop the service and other database commands before restoring")
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
