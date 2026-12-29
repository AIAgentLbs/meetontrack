"""Subscriber transcription (MEETONTRACK-273). Only opaque local IDs leave the proxy."""
import http.client
import json
import math
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from flask import Blueprint, g, jsonify, request

from elevenlabs import ElevenLabs
from plans import entitlement


UPLOAD_LIMIT = 2_200_000_000
SPOOL_LIMIT = 3_000_000_000  # all audio waiting beside the database


class ProviderError(Exception):
    pass


def options(body, audio, model):
    data = {"audio_url": audio, "speech_models": [model]}
    for key in ("multichannel", "speaker_labels", "punctuate", "format_text", "language_detection"):
        if isinstance(body.get(key), bool):
            data[key] = body[key]

    def language(value):
        return isinstance(value, str) and re.fullmatch(r"[a-zA-Z]{2,3}([-_][a-zA-Z]{2,4})?", value)

    if language(body.get("language_code")):
        data["language_code"] = body["language_code"]
    detection = body.get("language_detection_options")
    if isinstance(detection, dict):
        allowed = {}
        if isinstance(detection.get("code_switching"), bool):
            allowed["code_switching"] = detection["code_switching"]
        expected = detection.get("expected_languages")
        if isinstance(expected, list) and expected and all(map(language, expected)):
            allowed["expected_languages"] = expected
            if detection.get("fallback_language") in expected:
                allowed["fallback_language"] = detection["fallback_language"]
        if allowed:
            data["language_detection_options"] = allowed
    return data


def result(data):
    status = data.get("status")
    if status in ("queued", "processing"):
        return dict(status=status)
    if status == "error":
        return dict(status="error", error="transcription_failed")
    seconds = data.get("audio_duration")
    if (status != "completed" or type(seconds) not in (int, float)
            or not 0 <= seconds < 2**63):
        raise ProviderError
    reply = dict(status=status, audio_duration=seconds)
    if isinstance(data.get("text"), str):
        reply["text"] = data["text"]
    if isinstance(data.get("utterances"), list) and data["utterances"]:
        reply["utterances"] = [
            {k: item[k] for k in ("start", "end", "speaker", "channel", "text")
             if type(item.get(k)) in (int, str)} for item in data["utterances"] if isinstance(item, dict)]
    return reply


def register(app, database, require):
    speech = Blueprint("speech", __name__, url_prefix="/stt/v2")
    base = urlsplit(os.getenv("SPEECH_URL", "").rstrip("/"))
    key, model = os.getenv("SPEECH_KEY"), os.getenv("SPEECH_MODEL")
    configured = base.scheme == "https" and base.hostname and key and model
    uploads = Path(str(database) + ".speech")
    if configured:
        uploads.mkdir(mode=0o700, exist_ok=True)
    with closing(sqlite3.connect(database, timeout=60)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS speech_uploads(
            id TEXT PRIMARY KEY, workspace TEXT REFERENCES workspaces ON DELETE CASCADE,
            created INTEGER NOT NULL)""")
        # A workspace deletion must not cancel the provider deletion.
        db.execute("""CREATE TABLE IF NOT EXISTS speech_remote(
            id TEXT PRIMARY KEY, remote TEXT NOT NULL UNIQUE, created INTEGER NOT NULL,
            settled INTEGER NOT NULL DEFAULT 0, collected INTEGER NOT NULL DEFAULT 0)""")
        db.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in db.execute("PRAGMA table_info(speech_jobs)")}
        for column, kind in (("reply", "TEXT"), ("expires", "INTEGER")):
            if column not in columns:
                db.execute(f"ALTER TABLE speech_jobs ADD COLUMN {column} {kind}")

    def provider(method, path, body=None, length=None):
        headers = {"Authorization": key}
        if isinstance(body, dict):
            headers["Content-Type"] = "application/json"
            body = json.dumps(body).encode()
        elif body is not None:
            headers["Content-Type"] = "application/octet-stream"
            if length is not None:
                headers["Content-Length"] = str(length)
        try:
            with closing(http.client.HTTPSConnection(base.netloc, timeout=300 if body is not None else 30,
                                                     blocksize=256 * 1024)) as conn:
                conn.request(method, base.path + path, body=body, headers=headers)
                response = conn.getresponse()
                if method == "DELETE" and response.status == 404:
                    return
                if 200 <= response.status < 300:
                    if method == "DELETE":
                        return
                    value = json.load(response)
                    if isinstance(value, dict):
                        return value
        except (OSError, ValueError, http.client.HTTPException):
            pass
        raise ProviderError

    # The apps speak the AssemblyAI format, so that engine is a plain proxy. Others translate.
    if configured and os.getenv("SPEECH_ENGINE") == "elevenlabs":
        provider = ElevenLabs(base, key, model, uploads, ProviderError)

    @speech.errorhandler(401)
    def unauthorized(error):
        return dict(error="unauthorized"), 401

    @speech.errorhandler(413)
    def too_large(error):
        return dict(error="too_large"), 413

    @speech.errorhandler(ProviderError)
    def unavailable(error):
        return dict(error="speech_unavailable"), 502

    def denied(workspace):
        account = entitlement(g.db, workspace)
        if not account["features"]["transcription"]:
            return dict(error="plan_inactive"), 402
        limit = account["limits"]["transcription_seconds"]
        if limit is not None and account["usage"]["transcription_seconds"] >= limit:
            return dict(error="hours_used"), 402
        if not configured:
            return dict(error="not_configured"), 503

    def waiting():
        total = 0
        for path in uploads.iterdir():
            try:
                total += path.stat().st_size
            except FileNotFoundError:
                pass  # Sent to the provider meanwhile.
        return total

    @speech.post("/upload")
    def speech_upload():
        _, workspace = require("app")
        if refusal := denied(workspace):
            return refusal
        request.max_content_length = UPLOAD_LIMIT
        if request.content_length is None:
            return dict(error="length_required"), 411
        # ponytail: two uploads that start together can both pass. Each stays under the request limit.
        if waiting() + request.content_length > SPOOL_LIMIT:
            return dict(error="busy"), 503
        # There is no provider DELETE for an upload without a transcript ID.
        handle = secrets.token_hex(32)
        path = uploads / handle
        try:
            with path.open("xb") as file:
                shutil.copyfileobj(request.stream, file, 256 * 1024)
            with g.db:
                g.db.execute("INSERT INTO speech_uploads VALUES(?,?,?)", (handle, workspace, int(time.time())))
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return dict(upload_url=handle)

    @speech.post("/transcript")
    def speech_submit():
        _, workspace = require("app")
        if refusal := denied(workspace):
            return refusal
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get("audio_url"), str):
            return dict(error="invalid_upload"), 400
        now = int(time.time())
        with g.db:
            row = g.db.execute("""DELETE FROM speech_uploads WHERE id=? AND workspace=? AND created>?
                                RETURNING id""", (body["audio_url"], workspace, now - 900)).fetchone()
            if not row:
                return dict(error="invalid_upload"), 400
        path = uploads / row[0]
        try:
            with path.open("rb") as file:
                audio = provider("POST", "/upload", file, os.fstat(file.fileno()).st_size).get("upload_url")
        except FileNotFoundError:
            return dict(error="invalid_upload"), 400
        finally:
            path.unlink(missing_ok=True)
        if not isinstance(audio, str) or not audio:
            raise ProviderError
        remote = provider("POST", "/transcript", options(body, audio, model)).get("id")
        if not isinstance(remote, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", remote):
            raise ProviderError
        job = secrets.token_hex(16)
        with g.db:
            g.db.execute("INSERT INTO speech_remote(id,remote,created) VALUES(?,?,?)", (job, remote, now))
            g.db.execute("""INSERT INTO speech_jobs(id,workspace,created)
                            SELECT ?,id,? FROM workspaces WHERE id=?""", (job, now, workspace))
        return dict(id=job, status="queued")

    def poll(db, job, remote):
        reply = result(provider("GET", "/transcript/" + remote))
        if reply["status"] in ("completed", "error"):
            with db:
                if db.execute("UPDATE speech_remote SET settled=1 WHERE id=? AND settled=0", (job,)).rowcount:
                    db.execute("UPDATE speech_jobs SET seconds=? WHERE id=?",
                               (math.ceil(reply.get("audio_duration", 0)), job))
        return reply

    def remove(db, job, remote):
        provider("DELETE", "/transcript/" + remote)
        with db:
            db.execute("DELETE FROM speech_remote WHERE id=?", (job,))

    @speech.get("/transcript/<job>")
    def speech_poll(job):
        _, workspace = require("app")
        row = g.db.execute("""SELECT remote, reply, expires FROM speech_jobs LEFT JOIN speech_remote USING(id)
                            WHERE id=? AND workspace=?""", (job, workspace)).fetchone()
        if row and row[1] and row[2] > time.time():
            return json.loads(row[1])
        if not row or not row[0]:
            return dict(error="not_found"), 404
        if not configured:
            return dict(error="not_configured"), 503
        remote = row[0]
        reply = poll(g.db, job, remote)
        if reply["status"] not in ("completed", "error"):
            return reply
        # A lost response can be retried briefly without another paid submission.
        with g.db:
            g.db.execute("UPDATE speech_jobs SET reply=?,expires=? WHERE id=?",
                         (json.dumps(reply), int(time.time()) + 300, job))
        response = jsonify(reply)

        @response.call_on_close
        def delivered():
            try:
                with closing(sqlite3.connect(database, timeout=60)) as db:
                    with db:
                        db.execute("UPDATE speech_remote SET collected=1 WHERE id=?", (job,))
                    remove(db, job, remote)
            except (ProviderError, sqlite3.Error):
                pass  # The worker retries from the durable row.

        return response

    def cleanup():
        with closing(sqlite3.connect(database, timeout=60)) as db:
            now = int(time.time())
            # Also reclaim files left before the row was written or after a workspace deletion.
            for path in uploads.iterdir():
                try:
                    if re.fullmatch(r"[a-f0-9]{64}", path.name) and path.stat().st_mtime <= now - 900:
                        path.unlink()
                except FileNotFoundError:
                    pass
            with db:
                db.execute("DELETE FROM speech_uploads WHERE created<=?", (now - 900,))
                db.execute("UPDATE speech_jobs SET reply=NULL,expires=NULL WHERE expires<=?", (now,))
            rows = db.execute("""SELECT r.id,remote,settled, collected OR j.id IS NULL OR r.created<=?
                                 FROM speech_remote r LEFT JOIN speech_jobs j USING(id)
                                 ORDER BY r.created""", (now - 86400 + 120,)).fetchall()
            for job, remote, settled, expired in rows:
                if not settled:
                    try:
                        poll(db, job, remote)
                    except ProviderError:
                        pass  # Still attempt deletion at the retention deadline.
                if expired:
                    try:
                        remove(db, job, remote)
                    except ProviderError:
                        pass  # The row stays until deletion succeeds.

    app.register_blueprint(speech)
    if configured:
        threading.Thread(target=maintain, args=(app, cleanup), name="speech-cleanup", daemon=True).start()


def maintain(app, cleanup):
    while True:
        try:
            cleanup()
        except (sqlite3.Error, OSError):
            app.logger.warning("Speech cleanup will retry")
        time.sleep(60)
