import io
import os
import re
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import boto3
from moto import mock_aws

from service import create_app


@mock_aws
class CloudTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = temp.name + "/cloud.db"
        with patch.dict(os.environ, CLOUD_URL="http://127.0.0.1:18727", DEV_LOGIN="1",
                        S3_BUCKET="meetings", S3_ENDPOINT="", INIT_BUCKET="1", QUOTA_BYTES="100"):
            os.environ.pop("S3_ENDPOINT")
            self.app = create_app(self.path)
        self.app.testing = True
        self.s3 = boto3.client("s3", region_name="us-east-1")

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


if __name__ == "__main__":
    unittest.main()
