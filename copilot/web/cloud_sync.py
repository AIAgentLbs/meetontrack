"""Opt-in upload of new, finished reports to MeetOnTrack Cloud (MEETONTRACK-272)."""
import http.client
import json
import re
import secrets
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

from archive import _atomic_json, _date, _json
from delivery_settings import PasswordStore
from interface_preferences import CHOICES, interface_preferences, save_preferences


def connection(url):
    parsed = urlsplit(url)
    if not parsed.hostname or parsed.username is not None or parsed.path or parsed.query or parsed.fragment:
        raise ValueError("Enter the server origin")
    if parsed.scheme == "https":
        return http.client.HTTPSConnection(parsed.netloc, timeout=300)
    if parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"):
        return http.client.HTTPConnection(parsed.netloc, timeout=300)
    raise ValueError("Use HTTPS or a local server")


def credentials(config):
    return PasswordStore(config.parent, "com.aiagentlbs.meetontrack.cloud", "cloud.dpapi")


def connect(config, payload):
    url = str(payload.get("url", "")).strip().rstrip("/")
    token = str(payload.get("token", "")).strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", token):
        raise ValueError("Invalid app token")
    conn = connection(url)
    try:
        conn.timeout = 15
        conn.request("GET", "/api/account", headers={"Authorization": "Bearer " + token})
        reply = conn.getresponse()
        if reply.status != 200:
            raise ValueError("Cloud sign-in failed")
        account = json.loads(reply.read(4096))
        if not isinstance(account, dict) or not isinstance(account.get("email"), str):
            raise ValueError("Invalid cloud account")
    finally:
        conn.close()
    # Bind the credential to its destination even if a config write fails or the URL changes.
    identity = {"url": url, "email": account["email"], "workspace": account.get("workspace")}
    if not CHOICES["cloud_account"](identity):
        raise ValueError("Invalid cloud account")
    credentials(config).set(json.dumps([identity, token]))
    save_preferences(config, {"cloud_account": identity, "cloud_sync": False})


def parts(archive, detail):
    mid = detail["meeting_id"]
    yield "title", detail["title"].encode()
    yield "index.html", archive.report_path(mid, "index.html")
    yield "transcript.txt", "\n".join(f"{line.get('speaker') or line.get('source') or ''}: {line.get('text', '')}"
                                      for line in detail["transcript"]).encode()
    if not detail.get("explicit_boundary"):  # A split recording can contain unrelated calls.
        for i, source in enumerate(detail.get("source_meeting_ids") or [mid]):
            if (archive.detail(source) or {}).get("audio_file"):
                path = archive.local_target(source, "audio")
                yield f"audio-{i}{path.suffix.lower()}", path
    frames = detail.get("frames", [])
    selected = archive._choose_frames(frames)
    for i, frame in enumerate(selected, 1):
        name = f"assets/frame-{i:02d}.jpg"
        yield name, archive.report_path(mid, name)
    roots = archive.recording_locations.roots() if archive.recording_locations else [archive.recordings_root]
    for i, frame in enumerate(frames, len(selected) + 1):
        path = Path(frame.get("path") or "").resolve()
        if (frame not in selected and path.is_file() and path.suffix.lower() == ".jpg"
                and path.parent.name == "screenshots" and any(path.is_relative_to(Path(r).resolve()) for r in roots)):
            yield f"assets/frame-{i:02d}.jpg", path


def upload(url, token, mid, fields):
    boundary = secrets.token_hex(24)
    chunks = []
    for name, value in fields:
        filename = "" if name == "title" else f'; filename="{name}"'
        chunks.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"{filename}\r\n\r\n'.encode(),
                       value, b"\r\n"])
    chunks.append(f"--{boundary}--\r\n".encode())
    length = sum(c.stat().st_size if isinstance(c, Path) else len(c) for c in chunks)
    conn = connection(url)
    try:
        conn.request("POST", "/api/meetings/" + mid, body=stream(chunks), headers={
            "Content-Length": str(length), "Content-Type": "multipart/form-data; boundary=" + boundary,
            "Authorization": "Bearer " + token})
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


def schedule(archive, config, mid):
    prefs = interface_preferences(config)
    account = prefs.get("cloud_account")
    if not account or not prefs.get("cloud_sync"):
        return
    path = archive.reports_root / mid / "cloud.json"
    previous = _json(path, {})
    if previous.get("workspace") == account["workspace"] and previous.get("status") == "uploaded":
        return

    def sync():
        try:
            with tempfile.TemporaryDirectory() as temp, archive.report_gate(mid):
                with archive.lock:
                    detail = archive.report_detail(mid)
                    ended = _date(detail.get("ended_at")) if detail else None
                    if not ended or ended.timestamp() < prefs["cloud_since"] or not archive._ready_for_delivery(detail):
                        return
                    if not archive.report_matches(detail, detail["report"]):
                        return
                    files = dict(parts(archive, detail))
                # Sandboxed reports cannot depend on cookies to load their inline images.
                standalone = Path(temp) / "index.html"
                archive._write_standalone_html(files["index.html"], standalone)
                files["index.html"] = standalone
                identity, token = json.loads(credentials(config).get())
                current = interface_preferences(config)
                if (not current.get("cloud_sync") or current.get("cloud_since") != prefs["cloud_since"]
                        or current.get("cloud_account") != account or identity != account):
                    return
                _atomic_json(path, {"status": "uploading"})
                code = upload(account["url"], token, mid, files.items())
                status = {200: "uploaded", 201: "uploaded", 401: "expired", 413: "full"}.get(code, "failed")
        except Exception:
            status = "failed"
        _atomic_json(path, {"status": status, "workspace": account["workspace"]})

    threading.Thread(target=sync, daemon=True, name="cloud-upload").start()
