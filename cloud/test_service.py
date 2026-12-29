import base64
import io
import os
import re
import sqlite3
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import boto3
from moto import mock_aws

import service
from service import create_app


@mock_aws
class CloudTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = temp.name + "/cloud.db"
        self.app = self.application()
        self.s3 = boto3.client("s3", region_name="us-east-1")

    def application(self, **settings):
        env = dict(CLOUD_URL="http://127.0.0.1:18727", DEV_LOGIN="1", TRUSTED_PROXIES="0",
                   S3_BUCKET="meetings", INIT_BUCKET="1", QUOTA_BYTES="100")
        with patch.dict(os.environ, env):
            os.environ.pop("S3_ENDPOINT", None)
            os.environ.pop("CLOUD_ENCRYPTION_KEY", None)
            os.environ.update(settings)
            with patch("service.threading.Thread") as thread:
                app = create_app(self.path)
                self.maintenance = thread.call_args.kwargs["args"][1]
                self.maintenance()
        app.testing = True
        return app

    def login(self, email):
        client = self.app.test_client()
        with redirect_stdout(io.StringIO()) as log:
            self.assertEqual(client.post("/login", data=dict(email=email)).status_code, 200)
        link = log.getvalue().strip()
        self.assertIn(b"Confirm", client.get(link).data)
        data = dict(token=link.split("=")[-1])
        self.assertEqual(client.post("/verify", data=data).status_code, 302)
        self.assertEqual(client.post("/verify", data=data).status_code, 401)
        token = re.search(rb"<code>(.*?)</code>", client.post("/app-token").data)[1].decode()
        auth = {"Authorization": "Bearer " + token}
        return client, auth, client.get("/api/account", headers=auth).json["workspace"]

    def upload(self, client, auth, mid="call"):
        return client.post("/api/meetings/" + mid, headers=auth, data={
            "title": "First call", "index.html": (io.BytesIO(b"<h1>Notes</h1>"), "index.html"),
            "transcript.txt": (io.BytesIO(b"Hello"), "text"), "audio-1.wav": (io.BytesIO(b"x"*40), "audio"),
            "assets/frame-01.jpg": (io.BytesIO(b"image"), "frame.jpg")}).status_code

    def test_page_error_is_readable(self):
        self.login("a@example.invalid")
        reply = self.app.test_client().post("/login", data=dict(email="a@example.invalid"))
        self.assertEqual(reply.status_code, 429)
        self.assertIn(b"Wait a minute", reply.data)
        reply = self.app.test_client().get("/computers")
        self.assertEqual((reply.status_code, reply.location), (303, "/"))
        self.assertNotIn(b"terms.html", self.app.test_client().get("/").data)  # self-hosted: another operator

    def count(self):
        return self.s3.list_objects_v2(Bucket="meetings")["KeyCount"]

    def test_roundtrip(self):
        client, auth, workspace = self.login("sky@example.invalid")
        other, _, _ = self.login("fern@example.invalid")
        self.assertEqual(self.upload(client, {}), 401)
        self.assertEqual(self.upload(client, auth), 201)
        self.assertEqual(self.upload(client, auth), 200)
        self.assertEqual(self.upload(client, auth, "second"), 413)
        self.assertEqual(self.count(), 4)
        account = client.get("/api/account", headers=auth).json
        self.assertEqual(account["features"], {"sync": True, "transcription": True})
        self.assertEqual((account["plan"]["name"], account["usage"]["storage_bytes"]), ("self_hosted", 64))
        self.assertIn(b"First call", client.get("/").data)
        self.assertIn(b"audio-1.wav", client.get("/meetings/call").data)
        self.assertEqual(client.get("/files/call/transcript.txt").data, b"Hello")
        self.assertNotIn(b"First call", other.get("/").data)
        self.assertEqual(other.get("/files/call/index.html").status_code, 404)
        self.assertEqual(other.post("/meetings/call/delete").status_code, 404)
        self.assertEqual(client.post("/meetings/call/delete").status_code, 302)
        self.assertEqual(self.count(), 0)
        self.assertEqual(client.get("/meetings/call").status_code, 404)

    def test_team(self):
        owner, auth, workspace = self.login("owner@example.invalid")
        with sqlite3.connect(self.path) as db:
            for role in ("member", "owner"):
                email = "other-" + role + "@example.invalid"
                db.execute("INSERT INTO users VALUES(?)", (email,))
                db.execute("INSERT INTO members VALUES(?,?,?)", (email, workspace, role))
        for role in ("member", "owner"):
            client, headers, team = self.login("other-" + role + "@example.invalid")
            self.assertEqual(team, workspace)
            if role == "member":
                self.assertEqual(self.upload(client, headers), 201)
            self.assertIn(b"First call", client.get("/").data)
            self.assertEqual(self.upload(owner, auth, "second"), 413)
            self.assertEqual(client.post("/delete-account").status_code, 302)
            self.assertEqual(client.get("/api/account", headers=headers).status_code, 401)
            self.assertEqual(self.count(), 4)
        self.assertEqual(owner.post("/delete-account").status_code, 409)
        self.assertEqual(owner.post("/delete-account", data=dict(owned=workspace)).status_code, 302)
        self.assertEqual(self.count(), 0)
        self.assertEqual(owner.get("/api/account", headers=auth).status_code, 401)


    def test_device_different_browser_wrong_account_and_reuse(self):
        app = self.app.test_client()
        reply = app.post("/api/device", json={"computer": "Office <PC>"}).json
        code, secret = reply["user_code"], reply["device_code"]
        self.assertRegex(code, r"^[A-Z2-9]{4}-[A-Z2-9]{4}$")
        self.assertEqual((reply["interval"], reply["expires_in"]), (3, 900))
        self.assertIn(code.encode(), app.get(reply["verify_url"]).data)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT hash,code FROM devices").fetchone(),
                             (service.digest(secret), service.digest(code)))
        poll = dict(device_code=secret)
        waiting = app.post("/api/device/token", json=poll)
        self.assertEqual((waiting.status_code, waiting.json), (428, {"error": "pending"}))
        with redirect_stdout(io.StringIO()) as log:
            response = app.post("/login", data=dict(email="dev@example.invalid", code=code))
        self.assertEqual(response.status_code, 200)
        wrong, _, _ = self.login("wrong@example.invalid")
        decision = dict(code=code, decision="connect")
        self.assertEqual(wrong.post("/connect", data=decision).status_code, 403)
        browser = self.app.test_client()
        page = browser.get(log.getvalue().strip())
        token = re.search(rb'name="token" value="([^"]+)"', page.data)[1].decode()
        result = browser.post("/verify", data=dict(token=token))
        self.assertEqual(result.location, "/connect?code=" + code)
        page = browser.get(result.location).data
        for expected in [b"Office &lt;PC&gt;", b"in front of you", code.encode()]:
            self.assertIn(expected, page)
        self.assertEqual(browser.post("/connect", data=decision).status_code, 200)
        self.assertEqual(browser.post("/connect", data=decision).status_code, 410)
        token = app.post("/api/device/token", json=poll).json["token"]
        self.assertEqual(app.post("/api/device/token", json=poll).status_code, 410)
        auth = {"Authorization": "Bearer " + token}
        self.assertEqual(app.get("/api/account", headers=auth).json["email"], "dev@example.invalid")
        page = browser.get("/computers").data
        self.assertIn(b"Office &lt;PC&gt;", page)
        self.assertIn(b"Last used", page)
        key = re.search(rb'name="id" value="([^"]+)"', page)[1].decode()
        self.assertEqual(wrong.post("/computers", data=dict(id=key)).status_code, 404)
        self.assertEqual(browser.post("/computers", data=dict(id=key)).status_code, 302)
        self.assertEqual(app.get("/api/account", headers=auth).status_code, 401)

    def test_denial_expiry_and_limits(self):
        client, _, _ = self.login("app@example.invalid")
        for computer in ["", "x" * 61, 3]:
            self.assertEqual(client.post("/api/device", json=dict(computer=computer)).status_code, 400)
        with patch("device.DEVICE_PER_IP", 2):
            first, second = [client.post("/api/device", json=dict(computer="Mac")).json for _ in range(2)]
            self.assertEqual(client.post("/api/device", json=dict(computer="Mac"),
                                         headers={"X-Forwarded-For": "192.0.2.1"}).status_code, 429)
        self.assertEqual(client.post("/connect", data=dict(code=first["user_code"], decision="deny")).status_code, 200)
        response = client.post("/api/device/token", json=dict(device_code=first["device_code"]))
        self.assertEqual((response.status_code, response.json), (403, {"error": "denied"}))
        with patch("time.time", return_value=time.time() + 901):
            self.assertEqual(client.get(second["verify_url"]).status_code, 410)
            expired = client.post("/api/device/token", json=dict(device_code=second["device_code"]))
            self.assertEqual((expired.status_code, expired.json), (410, {"error": "expired"}))
        with patch("device.GUESSES", 2):
            self.assertEqual(client.get("/connect?code=ABCD-EFGH").status_code, 429)

    def test_renewal_and_sign_out(self):
        client, auth, _ = self.login("app@example.invalid")
        with sqlite3.connect(self.path) as db:
            def usage():
                return db.execute("SELECT last_used,expires FROM sessions WHERE kind='app'").fetchone()
            start = usage()
            with patch("time.time", return_value=start[0] + 86399):
                self.assertEqual(client.get("/api/account", headers=auth).status_code, 200)
                self.assertEqual(usage(), start)
            with patch("time.time", return_value=start[0] + 86400):
                self.assertEqual(client.get("/api/account", headers=auth).status_code, 200)
                self.assertEqual(usage(), (start[0] + 86400, start[1] + 86400))
            with patch("time.time", return_value=start[1] + 86401):
                self.assertEqual(client.get("/api/account", headers=auth).status_code, 401)
        self.assertEqual(client.post("/api/sign-out", headers=auth).status_code, 204)
        self.assertEqual(client.get("/api/account", headers=auth).status_code, 401)
        self.assertEqual(client.get("/computers").status_code, 200)

    def test_mail_limits_proxy_and_retry(self):
        app = self.application(CLOUD_URL="https://cloud.example.invalid", DEV_LOGIN="0", TRUSTED_PROXIES="2")
        client = app.test_client()

        def fail(email, link, **_):
            with sqlite3.connect(self.path, timeout=0) as db:
                db.execute("BEGIN IMMEDIATE")
            raise OSError("private failure")

        def send(name, address):
            return client.post("/login", data=dict(email=name + "@example.invalid"),
                               headers={"X-Forwarded-For": "192.0.2.99, " + address + ", 192.0.2.3"})

        with patch("device.send_link", side_effect=fail):
            response = send("one", "192.0.2.1")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"private", response.data)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM links").fetchone()[0], 0)
        with patch("device.send_link") as mail, patch("device.MAIL_PER_IP", 2), patch("device.MAIL_LIMIT", 3):
            self.assertEqual(send("one", "192.0.2.1").status_code, 200)
            self.assertEqual(send("two", "192.0.2.1").status_code, 429)
            self.assertEqual(send("one", "192.0.2.2").status_code, 429)
            self.assertEqual(send("two", "192.0.2.2").status_code, 200)
            self.assertEqual(send("three", "192.0.2.4").status_code, 429)
            self.assertEqual(mail.call_count, 2)

    def put(self, client, auth, mid="call", text="Hello", audio=None, **fields):
        data = {"transcript.txt": (io.BytesIO(text.encode()), "text"), **fields}
        if audio is not None:
            data["audio-0.wav"] = (io.BytesIO(audio), "audio")
        return client.post("/api/meetings/" + mid, data=data, headers=auth)

    def test_early_rejection_and_no_audio(self):
        client, auth, _ = self.login("quota@example.invalid")
        with patch("service.entitlement", return_value={"features": {"sync": False}}):
            denied = self.put(client, auth)
            self.assertEqual((denied.status_code, denied.json), (402, {"error": "plan_inactive"}))
        with patch("flask.Request._load_form_data", side_effect=AssertionError("body read")):
            response = client.post("/api/meetings/large", headers=auth,
                                   environ_overrides={"CONTENT_LENGTH": str(110_000_000)})
            self.assertEqual((response.status_code, response.json), (413, {"error": "storage_full"}))
            self.assertEqual(client.post("/api/meetings/large", headers=auth).status_code, 411)
        self.assertEqual(self.put(client, auth, audio=b"x" * 96).status_code, 413)
        self.assertEqual(self.put(client, auth, text="x" * 101).status_code, 201)
        with patch("service.TEXT_LIMIT", 10):
            self.assertEqual(self.put(client, auth, "extra", text="x" * 11).status_code, 413)
            self.assertEqual(self.put(client, auth, "extra", text="x" * 10).status_code, 201)
        self.assertEqual(self.put(client, auth, "final", digest="invalid").status_code, 400)

    def test_replacement_storage_failure_and_idempotence(self):
        client, auth, _ = self.login("replace@example.invalid")
        first, second = service.digest("first"), service.digest("second")
        self.assertEqual(self.put(client, auth, digest=first, audio=b"x" * 90).status_code, 201)
        with patch("service.store", side_effect=AssertionError("duplicate upload")):
            self.assertEqual(self.put(client, auth, digest=first).json, {"id": "call"})
        self.assertEqual(self.put(client, auth, digest=second, audio=b"x" * 96).status_code, 413)
        store = service.store

        def halfway(*args):
            if args[2].endswith(".wav"):
                self.assertEqual(self.count(), 3)
                with self.app.app_context():
                    self.assertEqual(client.get("/files/call/transcript.txt").data, b"Hello")
                raise OSError("storage error")
            store(*args)

        with patch("service.store", side_effect=halfway), self.assertLogs("service", "ERROR"):
            result = self.put(client, auth, digest=second, text="New", audio=b"new")
        self.assertEqual(result.status_code, 503)
        self.assertEqual(self.count(), 2)
        self.assertEqual(client.get("/files/call/transcript.txt").data, b"Hello")
        self.assertIn(b"Hello", client.get("/meetings?q=hello").data)
        result = self.put(client, auth, digest=second, text="New", audio=b"x" * 97)
        self.assertEqual(result.json, {"id": "call", "replaced": True})
        self.assertEqual(self.count(), 2)
        self.assertEqual(client.get("/files/call/transcript.txt").data, b"New")
        self.assertNotIn(b"Hello", client.get("/meetings?q=hello").data)
        self.assertEqual(client.get("/api/account", headers=auth).json["usage"]["storage_bytes"], 100)

    def test_text_fallback_replaces_report_but_keeps_encrypted_audio_and_its_size(self):
        first, second = [base64.b64encode(os.urandom(32)).decode() for _ in range(2)]
        self.app = self.application(CLOUD_ENCRYPTION_KEY=first)
        client, auth, workspace = self.login("fallback@example.invalid")
        audio = b"x" * 90
        self.assertEqual(self.put(client, auth, audio=audio, digest=service.digest("first")).status_code, 201)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE workspaces SET quota=10 WHERE id=?", (workspace,))
        rotated = self.application(CLOUD_ENCRYPTION_KEY=second + "," + first).test_client()
        rotated.set_cookie("cloud", client.get_cookie("cloud").value)
        self.assertEqual(self.put(rotated, auth, text="New", audio=audio, digest=service.digest("full")).status_code, 413)
        for text in ("New", "Updated"):
            self.assertEqual(self.put(rotated, auth, text=text, digest=service.digest(text)).status_code, 200)
            self.assertEqual(rotated.get("/files/call/transcript.txt").data, text.encode())
            self.assertEqual(rotated.get("/files/call/audio-0.wav").data, audio)
            usage = rotated.get("/api/account", headers=auth).json["usage"]
            self.assertEqual(usage["storage_bytes"], len(text) + len(audio))
            self.assertEqual(self.count(), 2)
        self.assertEqual(rotated.post("/meetings/call/delete").status_code, 302)
        self.assertEqual(self.count(), 0)

    def test_screenshot_part_limit_is_separate_from_storage_quota(self):
        client, auth, workspace = self.login("frames@example.invalid")
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE workspaces SET quota=50000000000 WHERE id=?", (workspace,))
        files = {f"assets/frame-{i:04d}.jpg": (io.BytesIO(b"x"), "frame.jpg") for i in range(995)}
        files["index.html"] = (io.BytesIO(b"page"), "report")
        with patch("service.store"):
            result = self.put(client, auth, title="Frames", seconds="600", started_at="1",
                              digest=service.digest("frames"), **files)
        self.assertEqual(result.status_code, 201)
        result = self.put(client, auth, "over", **{f"field{i}": "x" for i in range(4097)})
        self.assertEqual((result.status_code, result.json), (400, {"error": "invalid_request"}))
        result.request.input_stream.close()

    def test_parallel_uploads_and_stale_reservation(self):
        client, auth, workspace = self.login("one@example.invalid")
        other, other_auth, _ = self.login("two@example.invalid")
        started, release = threading.Event(), threading.Event()
        store = service.store

        def pause(*args):
            if args[2].startswith(workspace):
                started.set()
                self.assertTrue(release.wait(10))
            store(*args)

        with ThreadPoolExecutor(1) as pool, patch("service.store", side_effect=pause):
            future = pool.submit(self.put, self.app.test_client(), auth, audio=b"x" * 50)
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(self.put(client, auth, "second", audio=b"y" * 50).status_code, 409)
                self.assertEqual(self.put(other, other_auth).status_code, 201)
            finally:
                release.set()
            self.assertEqual(future.result().status_code, 201)
        self.assertEqual(self.put(client, auth, "second", audio=b"y" * 50).status_code, 413)
        prefix = workspace + "/interrupted/"
        self.s3.put_object(Bucket="meetings", Key=prefix + "index.html", Body=b"x")
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO uploads VALUES(?,?,?,?)", (prefix, workspace, 40, 0))
        restarted = self.application().test_client()
        self.assertEqual(self.put(restarted, auth, "second", audio=b"x").status_code, 201)
        self.assertEqual(self.s3.list_objects_v2(Bucket="meetings", Prefix=prefix)["KeyCount"], 0)


    def test_revocation_during_upload_and_cleanup_retry(self):
        client, auth, workspace = self.login("revoke@example.invalid")
        store = service.store

        def revoke(s3, *args):
            store(s3, *args)
            with sqlite3.connect(self.path, timeout=0) as db:
                db.execute("DELETE FROM sessions WHERE kind='app'")
            s3.delete_object = unittest.mock.Mock(side_effect=OSError("unavailable"))

        with patch("service.store", side_effect=revoke), self.assertLogs("service", "WARNING"):
            self.assertEqual(self.put(client, auth).status_code, 401)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT workspace FROM uploads").fetchall(), [(None,)])
            self.assertFalse(db.execute("SELECT * FROM meetings WHERE workspace=?", (workspace,)).fetchall())
        self.assertEqual(self.count(), 1)
        self.application().test_client().get("/")
        self.assertEqual(self.count(), 0)

    def test_encrypted_ranges_rotation_and_integrity(self):
        client, auth, workspace = self.login("audio@example.invalid")
        self.assertEqual(self.put(client, auth, "legacy", audio=b"0123456789").status_code, 201)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE workspaces SET quota=5000000 WHERE id=?", (workspace,))
        first, second = [base64.b64encode(os.urandom(32)).decode() for _ in range(2)]
        app = self.application(CLOUD_ENCRYPTION_KEY=first)
        uploader = app.test_client()
        audio = b"A" * service.CHUNK + b"B" * service.CHUNK + b"END"
        with self.put(uploader, auth, audio=audio) as result:
            result.request.input_stream.close()
            self.assertEqual(result.status_code, 201)
        path = "/files/call/audio-0.wav"
        with sqlite3.connect(self.path) as db:
            prefix, key_id = db.execute("SELECT prefix,key_id FROM meetings WHERE id='call'").fetchone()
        for name, plain in [("transcript.txt", b"Hello"), ("audio-0.wav", audio)]:
            obj = self.s3.get_object(Bucket="meetings", Key=prefix + name)
            self.assertEqual(obj["Metadata"]["key-id"], key_id)
            encrypted = obj["Body"].read()
            self.assertNotEqual(encrypted, plain)
        self.assertEqual(client.get(path).status_code, 503)
        rotated = self.application(CLOUD_ENCRYPTION_KEY=second + "," + first).test_client()
        rotated.set_cookie("cloud", client.get_cookie("cloud").value)
        self.assertEqual(rotated.get(path).data, audio)
        self.assertEqual(rotated.get("/files/call/transcript.txt").data, b"Hello")
        self.assertEqual(rotated.get("/files/legacy/audio-0.wav", headers={"Range": "bytes=3-5"}).data, b"345")
        self.assertEqual(self.put(rotated, auth, "new", text="").status_code, 201)
        self.assertEqual(rotated.get("/files/new/transcript.txt").data, b"")
        with sqlite3.connect(self.path) as db:
            self.assertNotEqual(db.execute("SELECT key_id FROM meetings WHERE id='new'").fetchone()[0], key_id)
        n = service.CHUNK
        for header, start, end in [(f"{n-2}-{n+2}", n-2, n+3), ("-3", len(audio)-3, len(audio)),
                                   (f"{2*n}-", 2*n, len(audio)), ("1-2", 1, 3)]:
            result = rotated.get(path, headers={"Range": "bytes=" + header})
            self.assertEqual(result.status_code, 206)
            self.assertEqual(result.headers["Content-Range"], f"bytes {start}-{end-1}/{len(audio)}")
            self.assertEqual(result.content_length, end - start)
            self.assertEqual(result.data, audio[start:end])
        self.assertEqual(rotated.get(path, headers={"Range": "bytes=9999999-"}).status_code, 416)
        block = n + service.OVERHEAD
        for invalid in [encrypted[:-1], encrypted[block:2*block] + encrypted[:block] + encrypted[2*block:]]:
            self.s3.put_object(Bucket="meetings", Key=prefix + "audio-0.wav", Body=invalid, Metadata=obj["Metadata"])
            self.assertEqual(rotated.get(path).status_code, 502)

    def test_temporary_space_is_capped_and_released(self):
        client, auth, _ = self.login("space@example.invalid")
        with patch.object(service, "SPOOL_LIMIT", 10):
            for _ in range(2):
                busy = self.put(client, auth, title="Call", text="Hello")
                self.assertEqual((busy.status_code, busy.json), (503, {"error": "busy"}))
        with patch.object(service, "UPLOAD_LIMIT", 10):
            self.assertEqual(self.put(client, auth, title="Call", text="Hello").json, {"error": "storage_full"})
        self.assertEqual(self.put(client, auth, title="Call", text="Hello").status_code, 201)

    def test_search_scope_literals_and_pagination(self):
        client, auth, workspace = self.login("find@example.invalid")
        other, headers, _ = self.login("other@example.invalid")
        self.assertEqual(self.put(client, auth, title="Планы", text="First <line> встреча",
                                  started_at="2026-03-01T04:00:00+02:00", seconds="3661").status_code, 201)
        self.assertEqual(self.put(other, headers, title="Private", text="First встреча").status_code, 201)
        for word in ["first", "ВСТРЕЧА", "планы", "встр"]:
            page = client.get("/meetings", query_string=dict(q=word)).get_data(as_text=True)
            self.assertIn("Планы", page)
            self.assertIn("First &lt;line&gt;", page)
            self.assertIn("2026-03-01", page)
            self.assertIn("1 h 2 min", page)
            self.assertNotIn("Private", page)
        for attack in ['" OR first*', 'NEAR(first)', "title:Планы", '"', '*', "(' OR 1=1)"]:
            result = client.get("/", query_string=dict(q=attack))
            self.assertEqual(result.status_code, 200)
            self.assertNotIn(b"/meetings/call", result.data)
        with sqlite3.connect(self.path) as db:
            db.executemany("""INSERT INTO meetings(workspace,id,title,files,size,started_at,prefix)
                             VALUES(?,?,?,'[]',0,?,?)""",
                           [(workspace, str(i), "Title", i, f"test/{i}/") for i in range(50)])
        page = client.get("/meetings").data
        self.assertEqual(page.count(b'href="/meetings/'), 50)
        self.assertLess(page.index(b"/meetings/call"), page.index(b'"/meetings/49"'))
        self.assertNotIn(b'"/meetings/0"', page)
        self.assertIn(b'"/meetings/0"', client.get("/meetings?page=2").data)
        client.post("/meetings/call/delete")
        self.assertNotIn(b"/meetings/call", client.get("/meetings?q=first").data)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM search WHERE workspace=?", (workspace,)).fetchone(), (0,))
        self.assertIn(b"Private", other.get("/meetings?q=first").data)

    def test_events_privacy_stats_and_deletion(self):
        client, auth, workspace = self.login("activity@example.invalid")
        other, headers, _ = self.login("another@example.invalid")
        at = int(time.time())
        event = dict(name="error", at=at, code="device_error", message="dropped")
        payload = dict(platform="windows", version="1.2.3", events=[event, dict(name="unknown"), event])
        self.assertEqual(client.post("/api/events", json=payload).status_code, 401)
        for invalid in [dict(events=[event] * 51), dict(platform="linux"), dict(version="me@example.invalid"),
                        dict(events=[dict(event, code="private data")]), dict(events=[dict(event, at=None)])]:
            self.assertEqual(client.post("/api/events", headers=auth, json=payload | invalid).status_code, 400)
        self.assertEqual(client.post("/api/events", headers=auth, json=payload).status_code, 204)
        self.assertEqual(other.post("/api/events", headers=headers, json=payload | dict(
            platform="mac", events=[dict(name="app_started", at=at), dict(event, at="2000-01-01")])).status_code, 204)
        with sqlite3.connect(self.path) as db:
            records = db.execute("SELECT * FROM events").fetchall()
            self.assertEqual(len(records), 3)
            self.assertNotIn("dropped", str(records))
            self.assertNotIn("@", str(records))
            day = time.strftime("%Y-%m-%d", time.gmtime(at))
            self.assertEqual(records[0][:6], (day, "error", "device_error", "1.2.3", "windows", workspace))
        with patch("sys.argv", ["service.py", "stats"]), redirect_stdout(io.StringIO()) as log:
            service.main(self.path)
        self.assertIn("error 2 1", log.getvalue())
        self.assertIn("total 3 2", log.getvalue())
        self.assertNotIn("@", log.getvalue())
        self.assertNotIn(workspace, log.getvalue())
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO members VALUES(?,?,'owner')", ("another@example.invalid", workspace))
        self.assertEqual(client.post("/delete-account").status_code, 302)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT name FROM events").fetchall(), [("app_started",)])

    def test_health_and_online_backup(self):
        self.assertEqual(self.app.test_client().get("/health").json, {"ok": True})
        client, auth, _ = self.login("backup@example.invalid")
        self.assertEqual(self.put(client, auth).status_code, 201)
        saved = self.path + ".copy"
        with patch("sys.argv", ["service.py", "backup", saved]):
            service.main(self.path)
            self.assertEqual(self.put(client, auth, "second").status_code, 201)
            service.main(self.path)
        with sqlite3.connect(saved) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("SELECT count(*) FROM meetings").fetchone(), (2,))
            self.assertEqual(db.execute("SELECT count(*) FROM search WHERE search MATCH 'Hello'").fetchone(), (2,))
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TABLE workspaces")
        self.assertEqual(client.get("/health").status_code, 503)

    def test_backup_forgets_deleted_transcript_words(self):
        client, auth, workspace = self.login("erase@example.invalid")
        # Simulate the old index with a stale posting and a surviving meeting.
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO search(search,rank) VALUES('secure-delete',0)")
        self.assertEqual(self.put(client, auth, "old", text="zirquaveld").status_code, 201)
        self.assertEqual(client.post("/meetings/old/delete").status_code, 302)
        self.assertEqual(self.put(client, auth, text="vexquillora").status_code, 201)
        with sqlite3.connect(self.path) as db:
            statements = []
            db.set_trace_callback(statements.append)
            service.initialize(db)
            service.initialize(db)
            self.assertEqual(sum("'rebuild'" in sql for sql in statements), 1)
        self.assertIn(b"vexquillora", client.get("/meetings?q=vexquillora").data)
        self.assertEqual(client.post("/delete-account", data={"owned": workspace}).status_code, 302)
        with patch("sys.argv", ["service.py", "backup", self.path + ".copy"]):
            service.main(self.path)
        backup = Path(self.path + ".copy").read_bytes()
        for word in (b"zirquaveld", b"vexquillora"):
            self.assertFalse(word in backup, word)

    def test_existing_database_migration(self):
        old = self.path + ".old"
        now = int(time.time())
        with sqlite3.connect(old) as db:
            db.executescript(service.SCHEMA.split("CREATE TABLE IF NOT EXISTS uploads")[0])
            db.execute("INSERT INTO workspaces VALUES('w',100)")
            db.execute("INSERT INTO users VALUES('user@example.invalid')")
            db.execute("INSERT INTO members VALUES('user@example.invalid','w','owner')")
            for kind in ("web", "app"):
                db.execute("INSERT INTO sessions VALUES(?,'user@example.invalid','w',?,?)",
                           (service.digest(kind), kind, now + 86400))
            db.execute("""INSERT INTO meetings VALUES('w','old','Legacy','["transcript.txt","audio-0.wav"]',8)""")
            service.initialize(db)
            service.initialize(db)
            self.assertEqual(db.execute("SELECT count(*) FROM search").fetchone(), (1,))
        self.s3.put_object(Bucket="meetings", Key="w/old/transcript.txt", Body=b"old")
        self.s3.put_object(Bucket="meetings", Key="w/old/audio-0.wav", Body=b"sound")
        self.path = old
        client = self.application().test_client()
        client.set_cookie("cloud", "web")
        self.assertIn(b"Legacy", client.get("/meetings?q=legacy").data)
        self.assertEqual(client.get("/files/old/transcript.txt").data, b"old")
        auth = {"Authorization": "Bearer app"}
        self.assertEqual(client.get("/api/account", headers=auth).status_code, 200)
        self.assertEqual(self.put(client, auth, "old", text="New", digest=service.digest("new")).status_code, 200)
        self.assertEqual(client.get("/files/old/audio-0.wav").data, b"sound")
        self.assertEqual(client.get("/api/account", headers=auth).json["usage"]["storage_bytes"], 8)
        self.assertEqual(self.put(client, auth, "old", audio=b"updated", digest=service.digest("all")).status_code, 200)
        self.assertEqual(client.get("/files/old/audio-0.wav").data, b"updated")
        self.assertEqual(self.count(), 2)


if __name__ == "__main__":
    unittest.main()
