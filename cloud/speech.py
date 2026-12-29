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
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from flask import Blueprint, g, jsonify, request

from elevenlabs import ElevenLabs, RETENTION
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


def cancel(db, workspace, uploader=None):
    # Neither desktop sends a meeting ID. Include unowned jobs from before the migration.
    scope = "workspace=? AND (uploader=? OR uploader IS NULL OR ? IS NULL)"
    args = (workspace, uploader, uploader)
    db.execute(f"UPDATE speech_uploads SET created=0 WHERE {scope}", args)
    db.execute(f"""UPDATE speech_remote SET collected=1 WHERE id IN
                   (SELECT id FROM speech_jobs WHERE {scope})""", args)
    # Keep metered seconds, but no text or account identity.
    db.execute(f"UPDATE speech_jobs SET reply=NULL, expires=NULL, uploader=NULL WHERE {scope}", args)


def register(app, database, require):
    speech = Blueprint("speech", __name__, url_prefix="/stt/v2")
    engine = "elevenlabs" if os.getenv("SPEECH_ENGINE") == "elevenlabs" else "assemblyai"
    model = os.getenv("SPEECH_MODEL")

    def settings(name):
        prefix = "SPEECH" if engine == name else name.upper()
        url = urlsplit(os.getenv(prefix + "_URL", "").rstrip("/"))
        return url, os.getenv(prefix + "_KEY") if url.scheme == "https" and url.hostname else None

    base, key = settings("assemblyai")
    eleven_base, eleven_key = settings("elevenlabs")
    configured = model and (eleven_key if engine == "elevenlabs" else key)
    uploads = Path(str(database) + ".speech")
    if key or eleven_key:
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
        for column, kind in (("reply", "TEXT"), ("expires", "INTEGER"), ("uploader", "TEXT")):
            if column not in columns:
                db.execute(f"ALTER TABLE speech_jobs ADD COLUMN {column} {kind}")

        if "uploader" not in {row[1] for row in db.execute("PRAGMA table_info(speech_uploads)")}:
            db.execute("ALTER TABLE speech_uploads ADD COLUMN uploader TEXT")
            db.execute("ALTER TABLE speech_uploads ADD COLUMN claimed INTEGER NOT NULL DEFAULT 0")
        # A previous version may have revoked membership without stopping queued work.
        for owned, in db.execute("SELECT owned FROM deletions"):
            for workspace in json.loads(owned):
                cancel(db, workspace)

        if "engine" not in {row[1] for row in db.execute("PRAGMA table_info(speech_remote)")}:
            db.execute("ALTER TABLE speech_remote ADD COLUMN engine TEXT NOT NULL DEFAULT 'assemblyai'")
            # Earlier ElevenLabs jobs were the only ones with local channel payloads.
            for path in uploads.glob("*.*"):
                db.execute("UPDATE speech_remote SET engine='elevenlabs' WHERE remote=?", (path.name.split(".")[0],))

    reserved = {}
    lock = threading.RLock()

    @contextmanager
    def reserve(path, size):
        with lock:
            total = sum(reserved.values())
            for other in uploads.iterdir():
                if other not in reserved and other != path:
                    try:
                        total += other.stat().st_size
                    except FileNotFoundError:
                        pass
            if total + size > SPOOL_LIMIT:
                raise OSError
            reserved[path] = size
        try:
            yield
        finally:
            with lock:
                del reserved[path]

    def assemblyai(method, path, body=None, length=None):
        if not key:
            raise ProviderError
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
    eleven = ElevenLabs(eleven_base, eleven_key, model, uploads, ProviderError, reserve, lock) if uploads.exists() else None
    providers = {"assemblyai": assemblyai, "elevenlabs": eleven}
    provider = providers[engine]

    @speech.errorhandler(401)
    def unauthorized(error):
        return dict(error="unauthorized"), 401

    @speech.errorhandler(413)
    def too_large(error):
        return dict(error="too_large"), 413

    @speech.errorhandler(sqlite3.Error)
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

    @speech.post("/upload")
    def speech_upload():
        email, workspace = require("app")
        if refusal := denied(workspace):
            return refusal
        request.max_content_length = UPLOAD_LIMIT
        if request.content_length is None:
            return dict(error="length_required"), 411
        # There is no provider DELETE for an upload without a transcript ID.
        handle = secrets.token_hex(32)
        path = uploads / handle
        try:
            with reserve(path, request.content_length), path.open("xb") as file:
                with g.db:
                    g.db.execute("BEGIN IMMEDIATE")
                    require("app")
                    # A slow upload may outlast the 15 minutes a finished one is kept.
                    g.db.execute("INSERT INTO speech_uploads(id,workspace,created,uploader) VALUES(?,?,?,?)",
                                 (handle, workspace, int(time.time()) + 86400, email))
                shutil.copyfileobj(request.stream, file, 256 * 1024)
            with g.db:
                if not g.db.execute("UPDATE speech_uploads SET created=? WHERE id=? AND created>0",
                                    (int(time.time()), handle)).rowcount:
                    path.unlink(missing_ok=True)
                    return dict(error="invalid_upload"), 400
        except (OSError, sqlite3.Error):
            path.unlink(missing_ok=True)
            return dict(error="busy"), 503
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return dict(upload_url=handle)

    @speech.post("/transcript")
    def speech_submit():
        email, workspace = require("app")
        if refusal := denied(workspace):
            return refusal
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get("audio_url"), str):
            return dict(error="invalid_upload"), 400
        now = int(time.time())
        with g.db:
            # Keep ownership visible while the provider request is in flight.
            row = g.db.execute("""UPDATE speech_uploads SET claimed=1,created=? WHERE id=? AND workspace=? AND created>?
                                  AND NOT claimed AND (uploader=? OR uploader IS NULL) RETURNING id""",
                               (now, body["audio_url"], workspace, now - 900, email)).fetchone()
            if not row:
                return dict(error="invalid_upload"), 400
        path = uploads / row[0]
        job = secrets.token_hex(16)
        audio = None
        try:
            with path.open("rb") as file:
                audio = provider("POST", "/upload", file, os.fstat(file.fileno()).st_size).get("upload_url")
            if not isinstance(audio, str) or not audio:
                raise ProviderError
            if not g.db.execute("SELECT 1 FROM speech_uploads WHERE id=? AND created>0", row).fetchone():
                raise ProviderError
            remote = provider("POST", "/transcript", options(body, audio, model)).get("id")
            if not isinstance(remote, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", remote):
                raise ProviderError
            with g.db:
                g.db.execute("INSERT INTO speech_remote(id,remote,created,engine) VALUES(?,?,?,?)",
                             (job, remote, now, engine))
                owned = g.db.execute("""INSERT INTO speech_jobs(id,workspace,created,uploader)
                                        SELECT ?,workspace,?,? FROM speech_uploads WHERE id=? AND created>0""",
                                     (job, now, email, row[0]))
                if provider is eleven:
                    if not owned.rowcount:
                        raise ProviderError
                    g.db.execute("INSERT INTO eleven_channels(job,channel,state) VALUES(?,-1,'ready')", (remote,))
        except (OSError, sqlite3.Error, ProviderError) as exc:
            if provider is eleven and audio:
                for payload in uploads.glob(f"{audio}.*"):
                    payload.unlink(missing_ok=True)
            if isinstance(exc, FileNotFoundError):
                return dict(error="invalid_upload"), 400
            raise ProviderError from exc
        finally:
            path.unlink(missing_ok=True)
            with g.db:
                g.db.execute("DELETE FROM speech_uploads WHERE id=?", row)
        if provider is eleven:
            try:
                eleven.dispatch()
            except (sqlite3.Error, RuntimeError, OSError):
                pass  # The job is committed. Maintenance will dispatch it.
        return dict(id=job, status="queued")

    def poll(db, job, remote, provider):
        reply = result(provider("GET", "/transcript/" + remote))
        if reply["status"] in ("completed", "error"):
            with db:
                if db.execute("UPDATE speech_remote SET settled=1 WHERE id=? AND settled=0", (job,)).rowcount:
                    db.execute("UPDATE speech_jobs SET seconds=? WHERE id=?",
                               (math.ceil(reply.get("audio_duration", 0)), job))
        return reply

    def remove(db, job, remote, provider):
        provider("DELETE", "/transcript/" + remote)
        if provider is assemblyai:
            with db:
                db.execute("DELETE FROM speech_remote WHERE id=?", (job,))

    @speech.get("/transcript/<job>")
    def speech_poll(job):
        email, workspace = require("app")
        row = g.db.execute("""SELECT remote, reply, expires, engine FROM speech_jobs LEFT JOIN speech_remote USING(id)
                            WHERE id=? AND workspace=? AND (uploader=? OR uploader IS NULL)
                            AND (reply IS NOT NULL OR collected=0)""", (job, workspace, email)).fetchone()
        if row and row[1] and row[2] > time.time():
            return json.loads(row[1])
        if not row or not row[0]:
            return dict(error="not_found"), 404
        remote, provider = row[0], providers[row[3]]
        if not provider or (provider is assemblyai and not key):
            return dict(error="not_configured"), 503
        reply = poll(g.db, job, remote, provider)
        if reply["status"] not in ("completed", "error"):
            if provider is eleven and not eleven_key:
                return dict(error="not_configured"), 503
            return reply
        # A lost response can be retried briefly without another paid submission.
        with g.db:
            if not g.db.execute("""UPDATE speech_jobs SET reply=?,expires=? WHERE id=? AND reply IS NULL
                                   AND EXISTS (SELECT 1 FROM speech_remote WHERE id=speech_jobs.id AND NOT collected)""",
                                (json.dumps(reply), int(time.time()) + 300, job)).rowcount:
                cached = g.db.execute("SELECT reply FROM speech_jobs WHERE id=?", (job,)).fetchone()
                return json.loads(cached[0]) if cached and cached[0] else (dict(error="not_found"), 404)
        response = jsonify(reply)

        @response.call_on_close
        def delivered():
            try:
                with closing(sqlite3.connect(database, timeout=60)) as db:
                    with db:
                        db.execute("UPDATE speech_remote SET collected=1 WHERE id=?", (job,))
                    remove(db, job, remote, provider)
            except (ProviderError, sqlite3.Error, OSError):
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
                db.execute("DELETE FROM speech_uploads WHERE created>0 AND created<=?", (now - 900,))
                db.execute("UPDATE speech_jobs SET reply=NULL,expires=NULL WHERE expires<=?", (now,))
            eleven.maintain()
            rows = db.execute("""SELECT r.id,remote,engine,settled, collected OR j.id IS NULL OR r.created<=?
                                 FROM speech_remote r LEFT JOIN speech_jobs j USING(id)
                                 ORDER BY r.created""", (now - RETENTION,)).fetchall()
            for job, remote, name, settled, expired in rows:
                provider = providers[name]
                if not settled:
                    try:
                        poll(db, job, remote, provider)
                    except ProviderError:
                        pass  # Still attempt deletion at the retention deadline.
                if expired:
                    try:
                        remove(db, job, remote, provider)
                    except ProviderError:
                        pass  # The row stays until deletion succeeds.

    app.register_blueprint(speech)
    return (eleven.purge_deleted, cleanup) if eleven else (None, None)
