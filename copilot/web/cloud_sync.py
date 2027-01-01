"""Opt-in upload of new, finished reports to MeetOnTrack Cloud (MEETONTRACK-272)."""
import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import cloud_usage
from archive import _atomic_json, _date, _json
from delivery_settings import PasswordStore
from interface_preferences import CHOICES, interface_preferences, save_preferences
from private_dirs import private_dir
from stt import _atomic_write


DEFAULT_URL = "https://cloud.meetontrack.com"
REFRESH_INTERVAL = 6 * 3600


def connection(url):
    parsed = urlsplit(url)
    if (re.search(r"[\s\\]", url) or not parsed.hostname or parsed.username is not None
            or parsed.path or parsed.query or parsed.fragment):
        raise ValueError("Enter the server origin")
    if parsed.scheme == "https":
        return http.client.HTTPSConnection(parsed.netloc, timeout=300)
    if parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"):
        return http.client.HTTPConnection(parsed.netloc, timeout=300)
    raise ValueError("Use HTTPS or a local server")


class TokenFile:
    """keys/meetontrack_cloud, private like the speech keys beside it. The recorder is another program and
    reads it too: a Keychain item of this process would ask the person for a password in every recording."""
    def __init__(self, path):
        self.path = path

    def get(self):
        return self.path.read_text(encoding="utf-8")

    def set(self, value):
        private_dir(self.path.parent)
        _atomic_write(self.path, value)

    def delete(self):
        self.path.unlink(missing_ok=True)


def credentials(config):
    if os.name == "nt":  # Every program of the same Windows user can open this one.
        return PasswordStore(config.parent, "com.aiagentlbs.meetontrack.cloud", "cloud.dpapi")
    return TokenFile(config.parent / "keys" / "meetontrack_cloud")


def request(url, path, body=None, token=None):
    conn = connection(url)
    try:
        conn.timeout = 15
        headers = {"Authorization": "Bearer " + token} if token else {}
        if body is None:
            conn.request("GET", path, headers=headers)
        else:
            headers["Content-Type"] = "application/json"
            conn.request("POST", path, body=json.dumps(body).encode(), headers=headers)
        reply = conn.getresponse()
        return reply.status, json.loads(reply.read(16384)) if reply.status in (200, 201) else {}
    finally:
        conn.close()


def account_info(url, data):
    identity = {"url": url, "email": data.get("email"), "workspace": data.get("workspace")}
    status = {key: {k: data[key][k] for k in ("storage_bytes", "transcription_seconds")}
              for key in ("limits", "usage")}
    status["features"] = data["features"]
    status["plan"] = {k: data["plan"][k] for k in ("name", "until")}
    status["reason"] = ""
    if not CHOICES["cloud_account"](identity) or not CHOICES["cloud_status"](status):
        raise ValueError("Invalid cloud account")
    if not status["features"]["transcription"]:
        limit = status["limits"]["transcription_seconds"]
        used = status["usage"]["transcription_seconds"]
        exhausted = data["plan"].get("active", True) and limit is not None and used >= limit
        status["reason"] = "hours_used" if exhausted else "plan_inactive"
    expire(status)
    return identity, status


def expire(status):
    until = status.get("plan", {}).get("until")
    if until is not None and until <= time.time() and any(status["features"].values()):
        status.update(features={"sync": False, "transcription": False}, reason="plan_inactive")
        return True
    return False


def blocked_upload(prefs):
    status = prefs.get("cloud_status", {})
    expire(status)
    if not status.get("features", {}).get("sync"):
        return "expired" if status.get("reason") == "expired" else "waiting"


def bound_token(config, account):
    identity, token = json.loads(credentials(config).get())
    if identity != account:
        raise ValueError("Invalid cloud account")
    return token


def revoke(url, token):
    try:
        request(url, "/api/sign-out", {}, token)
    except Exception:
        pass  # Offline sign-out still removes the local credential.


def parts(archive, detail):
    mid = detail["meeting_id"]
    yield "title", detail["title"].encode()
    yield "started_at", str(detail["started_at"]).encode()
    yield "seconds", str(detail["duration_seconds"]).encode()
    yield "index.html", archive.report_path(mid, "index.html")
    yield "transcript.txt", "\n".join(f"{line.get('speaker') or line.get('source') or ''}: {line.get('text', '')}"
                                      for line in detail["transcript"]).encode()
    if not detail.get("explicit_boundary"):  # A split recording can contain unrelated calls.
        for i, source in enumerate(detail.get("source_meeting_ids") or [mid]):
            if (archive.detail(source) or {}).get("audio_file"):
                path = archive.local_target(source, "audio")
                yield f"audio-{i}{path.suffix.lower()}", path
    frames = detail.get("frames", [])
    # Reuse the printed selection without opening every screenshot again under the archive lock.
    report = detail.get("report") or {}
    ids = report.get("included_frame_ids")
    selected = ([frame for frame in frames if (frame.get("id") or frame.get("path")) in ids]
                if isinstance(ids, list) and all(ids) else archive._choose_frames(frames))
    printed = report.get("included_frames", len(selected))
    for i in range(1, printed + 1):
        name = f"assets/frame-{i:02d}.jpg"
        yield name, archive.report_path(mid, name)
    roots = archive.recording_locations.roots() if archive.recording_locations else [archive.recordings_root]
    for i, frame in enumerate(frames, printed + 1):
        path = Path(frame.get("path") or "").resolve()
        if (frame not in selected and path.is_file() and path.suffix.lower() == ".jpg"
                and path.parent.name == "screenshots" and any(path.is_relative_to(Path(r).resolve()) for r in roots)):
            yield f"assets/frame-{i:02d}.jpg", path


def upload(url, token, mid, fields):
    boundary = secrets.token_hex(24)
    chunks = []
    for name, value in fields:
        filename = "" if name in ("title", "digest", "started_at", "seconds") else f'; filename="{name}"'
        chunks.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"{filename}\r\n\r\n'.encode(),
                       value, b"\r\n"])
    chunks.append(f"--{boundary}--\r\n".encode())
    length = sum(c.stat().st_size if isinstance(c, Path) else len(c) for c in chunks)
    conn = connection(url)
    try:
        try:
            conn.request("POST", "/api/meetings/" + mid, body=stream(chunks), headers={
                "Content-Length": str(length), "Content-Type": "multipart/form-data; boundary=" + boundary,
                "Authorization": "Bearer " + token})
        except (BrokenPipeError, ConnectionResetError):
            pass  # The server can reply 410 or 413 before the recording finishes streaming.
        return conn.getresponse().status
    finally:
        conn.close()


def stream(chunks):
    for chunk in chunks:
        if isinstance(chunk, Path):
            with chunk.open("rb") as file:
                while data := file.read(256 * 1024):
                    yield data
        else:
            yield chunk


def digest(files):
    result = hashlib.sha256()
    for name, value in files.items():
        size = value.stat().st_size if isinstance(value, Path) else len(value)
        result.update(f"{name}:{size}:".encode())
        for chunk in stream([value]):
            result.update(chunk)
    return result.hexdigest().encode()


class Cloud:
    def __init__(self, config, archive, release):
        self.config = config
        self.archive = archive
        self.usage = cloud_usage.Usage(config, release)
        self.lock = threading.RLock()
        self.attempt = None
        self.generation = 0
        self.wake = threading.Event()
        self.last_refresh = 0
        self.next_refresh = 0
        self.pending = {}
        self.work = threading.Condition()

    def cancel(self, attempt):
        with self.lock:
            if self.attempt and self.attempt["id"] == attempt:
                self.attempt = None

    def begin(self, payload, pasted=False):
        url = str(payload.get("url") or DEFAULT_URL).strip().rstrip("/")
        attempt = {"id": payload.get("id"), "url": url, "sync": payload.get("sync") is True}
        with self.lock:
            prefs = interface_preferences(self.config)
            if prefs.get("cloud_account") and prefs.get("cloud_status", {}).get("reason") != "expired":
                raise ValueError("Already connected")
            self.attempt = attempt
        if pasted:
            return self.finish(attempt, str(payload.get("token", "")).strip())
        code, data = request(url, "/api/device", {"computer": socket.gethostname()[:60]})
        if code not in (200, 201):
            raise ValueError("Cloud sign-in failed")
        user_code = data["user_code"]
        if (not re.fullmatch(r"[A-Za-z0-9]{4}-[A-Za-z0-9]{4}", user_code)
                or data["verify_url"] != f"{url}/connect?code={user_code}"):
            raise ValueError("Invalid verification link")
        attempt.update(device=data["device_code"], expires=time.monotonic() + int(data["expires_in"]))
        return {"state": "pending", "user_code": user_code, "verify_url": data["verify_url"],
                "interval": max(1, int(data["interval"]))}

    def poll(self, key):
        with self.lock:
            attempt = self.attempt
            if not attempt or attempt["id"] != key or time.monotonic() >= attempt.get("expires", 0):
                self.cancel(key)
                return {"state": "expired"}
        try:
            code, data = request(attempt["url"], "/api/device/token", {"device_code": attempt["device"]})
        except (OSError, http.client.HTTPException):
            return {"state": "pending"}
        if code == 428 or code >= 500:
            return {"state": "pending"}
        if code == 200:
            return self.finish(attempt, data["token"])
        self.cancel(key)
        return {"state": {403: "denied", 410: "expired"}.get(code, "failed")}

    def finish(self, attempt, token):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", token):
            raise ValueError("Invalid app token")
        url = attempt["url"]
        try:
            code, data = request(url, "/api/account", token=token)
            if code != 200:
                raise ValueError("Cloud sign-in failed")
            identity, status = account_info(url, data)
            with self.lock:
                if self.attempt is not attempt or time.monotonic() >= attempt.get("expires", float("inf")):
                    raise ValueError("Sign-in canceled")
                store = credentials(self.config)
                store.set(json.dumps([identity, token]))
                try:
                    save_preferences(self.config, {"cloud_account": identity, "cloud_status": status,
                                                   "cloud_sync": attempt["sync"]})
                except Exception:
                    store.delete()
                    raise
                self.attempt = None
                self.generation += 1
                self.next_refresh = time.monotonic() + REFRESH_INTERVAL
                self.wake.set()  # Recompute the wake time for the new plan's exact expiry.
                self.usage.clear()
                self.usage.record("signed_in")
                if attempt["sync"]:
                    self.usage.record("sync_on")
                return {"state": "connected"}
        except Exception:
            if "device" in attempt:
                revoke(url, token)
            raise

    def sign_out(self):
        with self.lock:
            account = interface_preferences(self.config).get("cloud_account")
            self.attempt = None
            self.generation += 1
            self.usage.clear()
            if not account:
                return
            try:
                token = bound_token(self.config, account)
            except Exception:
                token = None
            save_preferences(self.config, {"cloud_sync": False}, sign_out=True)
            credentials(self.config).delete()
        if token:
            revoke(account["url"], token)

    def preferences(self, change):
        if {"cloud_account", "cloud_status", "cloud_since"}.intersection(change):
            raise ValueError("Use Cloud sign-in")
        with self.lock:
            saved = save_preferences(self.config, change)
            if saved.get("usage_analytics") is False:
                self.usage.clear()
            if "cloud_sync" in saved:
                self.usage.record("sync_on" if saved["cloud_sync"] else "sync_off")
            return saved

    def request_refresh(self):
        self.next_refresh = 0
        self.wake.set()

    def refresh(self):
        with self.lock:
            generation = self.generation
            prefs = interface_preferences(self.config)
            account = prefs.get("cloud_account")
            if not account:
                return
            status = prefs.get("cloud_status", {})
            if expire(status):
                save_preferences(self.config, {"cloud_status": status})
            previous = status.get("features", {}).get("sync")
        try:
            token = bound_token(self.config, account)
            code, data = request(account["url"], "/api/account", token=token)
            if code == 200:
                identity, status = account_info(account["url"], data)
                if identity != account:
                    return
            elif code == 401 or (code == 402 and status):
                status.update(features={"sync": False, "transcription": False},
                              reason="expired" if code == 401 else "plan_inactive")
            else:
                return
        except Exception:
            return  # Keep the last known entitlement while offline, up to plan.until.
        with self.lock:
            current = interface_preferences(self.config)
            if self.generation != generation or current.get("cloud_account") != account:
                return
            if current.get("cloud_status") != status:
                save_preferences(self.config, {"cloud_status": status})
            if status["reason"] == "expired":
                self.usage.clear()
        if status["features"]["sync"]:
            self.last_refresh = time.time()
            self.restore(audio_only=previous)

    def rejected(self, account, code, feature=None):
        with self.lock:
            prefs = interface_preferences(self.config)
            if not account or prefs.get("cloud_account") != account:
                return
            status = prefs.get("cloud_status")
            if code == 401:
                status = status or {}
                status.update(features={"sync": False, "transcription": False}, reason="expired")
                self.usage.clear()
            elif status and feature:
                status["features"][feature] = False
                if feature == "transcription":
                    status["reason"] = "plan_inactive"
            if status:
                save_preferences(self.config, {"cloud_status": status})
            self.request_refresh()

    def send_events(self, account, generation, batch):
        token = bound_token(self.config, account)
        prefs = interface_preferences(self.config)
        if (generation != self.usage.generation or account != prefs.get("cloud_account")
                or not cloud_usage.enabled(prefs)):
            return
        code, _ = request(account["url"], "/api/events", batch, token)
        if code in (401, 402):
            self.rejected(account, code)

    def loop(self, stop):
        self.usage.record("app_started")
        next_flush = time.monotonic() + cloud_usage.INTERVAL
        while not stop.is_set():
            self.wake.clear()
            if time.monotonic() >= self.next_refresh:
                self.next_refresh = time.monotonic() + REFRESH_INTERVAL
                try:
                    self.refresh()
                except (OSError, ValueError):
                    pass  # A locked or unreadable local config must not kill the worker.
            if time.monotonic() >= next_flush:
                self.usage.flush(self.send_events)
                next_flush = time.monotonic() + cloud_usage.INTERVAL
            status = interface_preferences(self.config).get("cloud_status", {})
            until = status.get("plan", {}).get("until")
            if until is not None and any(status["features"].values()):
                self.next_refresh = min(self.next_refresh, time.monotonic() + max(1, until - time.time()))
            self.wake.wait(max(0, min(self.next_refresh, next_flush) - time.monotonic()))

    def ready_at(self, mid):
        report = _json(self.archive.reports_root / mid / "report.json", {})
        ready = _date(report.get("ready_at"))
        return ready.timestamp() if ready else None

    def schedule(self, mid, delay=0):
        after = self.archive.after
        gate = after.gate(mid, self.ready_at(mid))
        if not gate["open"]:
            if gate["send_at"] is None:
                return
            delay = max(delay, gate["send_at"] - after.clock())
        with self.work:
            due = time.monotonic() + delay
            self.pending[mid] = min(due, self.pending.get(mid, due))
            self.work.notify()

    def restore(self, audio_only=False):
        prefs = interface_preferences(self.config)
        if not prefs.get("cloud_sync") or not prefs.get("cloud_account") or not prefs.get("cloud_since"):
            return
        for report in self.archive.reports_root.glob("*/index.html"):
            try:
                if report.is_symlink() or report.parent.is_symlink() or report.stat().st_mtime < prefs["cloud_since"]:
                    continue
                path = report.with_name("cloud.json")
                saved = _json(path, {})
                same = saved.get("workspace") == prefs["cloud_account"]["workspace"]
                if same and saved.get("deleted"):
                    continue
                if audio_only and (not same or saved.get("status") != "audio_local"):
                    continue
                if same and saved.get("report_version") == report.stat().st_mtime_ns and (
                        saved.get("status") == "uploaded" or self.waiting_for_space(saved, prefs, path)):
                    continue
                self.schedule(report.parent.name, max(0, saved.get("retry_at", 0) - time.time()))
            except (OSError, ValueError, TypeError, AttributeError):
                continue

    def waiting_for_space(self, saved, prefs, path):
        if saved.get("status") != "audio_local":
            return False
        status = prefs.get("cloud_status", {})
        limit = status.get("limits", {}).get("storage_bytes")
        return self.last_refresh <= path.stat().st_mtime or (
            limit is not None and limit - status["usage"]["storage_bytes"] < saved.get("needed_bytes", 0))

    def uploads(self, stop):
        self.restore()
        while not stop.is_set():
            with self.work:
                if not self.pending:
                    self.work.wait()
                    continue
                mid = min(self.pending, key=self.pending.get)
                delay = self.pending[mid] - time.monotonic()
                if delay > 0:
                    self.work.wait(delay)
                    continue
                del self.pending[mid]
            try:
                self.sync(mid)
            except Exception:
                self.schedule(mid, 60)  # A local read or marker write failed.

    def sync(self, mid):
        archive = self.archive
        prefs = interface_preferences(self.config)
        account = prefs.get("cloud_account")
        if not account or not prefs.get("cloud_sync") or not prefs.get("cloud_since"):
            return
        path = archive.reports_root / mid / "cloud.json"
        previous = _json(path, {})
        marker = {"workspace": account["workspace"]}
        if previous.get("workspace") != account["workspace"]:
            previous = {}
        if previous.get("deleted"):
            return
        if not archive.after.gate(mid, self.ready_at(mid))["open"]:
            self.schedule(mid)
            return
        with tempfile.TemporaryDirectory() as temp:
            with archive.report_gate(mid):
                with archive.lock:
                    detail = archive.report_detail(mid)
                    ended = _date(detail.get("ended_at")) if detail else None
                    if (not ended or ended.timestamp() < prefs["cloud_since"] or detail["meeting_id"] != mid
                            or not archive._ready_for_delivery(detail) or not archive.report_matches(detail, detail["report"])):
                        return
                    if state := blocked_upload(prefs):
                        _atomic_json(path, dict(marker, status=state))
                        return
                # Never pair previously delivered HTML with a differently attributed transcript.
                if detail["report"].get("source_signature") != archive.source_signature(detail):
                    return
                # Older reports may still need image selection. Only hold this report's gate.
                files = dict(parts(archive, detail))
                # Snapshot generated files. A slow upload must not block local report edits.
                marker["report_version"] = files["index.html"].stat().st_mtime_ns
                standalone = Path(temp) / "index.html"
                archive._write_standalone_html(files["index.html"], standalone)
                files["index.html"] = standalone
                for name, value in files.items():
                    if name.startswith("assets/") and value.parent.name == "assets":
                        files[name] = Path(temp) / value.name
                        shutil.copyfile(value, files[name])
            fingerprint = digest(files)
            marker["digest"] = fingerprint.decode()
            if previous.get("digest") == marker["digest"] and (
                    previous.get("status") == "uploaded" or self.waiting_for_space(previous, prefs, path)):
                return
            try:
                no_audio = False
                token = bound_token(self.config, account)
                while True:
                    current = interface_preferences(self.config)
                    if (not current.get("cloud_sync") or current.get("cloud_since") != prefs["cloud_since"]
                            or current.get("cloud_account") != account):
                        if no_audio:
                            _atomic_json(path, dict(marker, status="full"))
                        return
                    if state := blocked_upload(current):
                        _atomic_json(path, dict(marker, status=state))
                        return
                    if archive.after.begin_send(mid, self.ready_at(mid)) is None:
                        if no_audio:
                            _atomic_json(path, previous)
                        self.schedule(mid)
                        return
                    try:
                        _atomic_json(path, dict(marker, status="uploading"))
                        code = upload(account["url"], token, mid, {**files, "digest": fingerprint}.items())
                    finally:
                        archive.after.end_send(mid)
                    if code != 413 or not any(k.startswith("audio-") for k in files):
                        break
                    audio_bytes = sum(v.stat().st_size for k, v in files.items() if k.startswith("audio-"))
                    files = {k: v for k, v in files.items() if not k.startswith("audio-")}
                    no_audio = True
                    fingerprint = digest(files)
            except (OSError, http.client.HTTPException):
                code = 503
            except ValueError:
                code = 401
        if code == 410:
            _atomic_json(path, {"workspace": account["workspace"], "deleted": True})
            return
        if code in (200, 201):
            marker["status"] = "audio_local" if no_audio else "uploaded"
            if no_audio and code == 201:  # Replacements may already have audio credited against quota.
                marker["needed_bytes"] = audio_bytes
            self.usage.record("upload_done")
        else:
            marker["status"] = {401: "expired", 402: "waiting", 413: "full"}.get(code, "failed")
            self.usage.record("upload_failed")
            if code >= 500 or code in (401, 402, 408, 409, 429):
                delay = min(3600, previous.get("delay", 15) * 2)
                marker.update(delay=delay, retry_at=time.time() + delay)
                if code not in (401, 402):
                    self.schedule(mid, delay)
        _atomic_json(path, marker)
        if code in (401, 402):
            self.rejected(account, code, "sync")
