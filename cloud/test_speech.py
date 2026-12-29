import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from service import SCHEMA, create_app, digest


class SpeechTest(unittest.TestCase):
    def setUp(self):
        bucket = patch("service.boto3.client")
        bucket.start()
        self.addCleanup(bucket.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = temp.name + "/cloud.db"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        with self.db:
            for workspace in ("one", "two"):
                self.db.execute("INSERT INTO workspaces VALUES(?,100)", (workspace,))
                self.db.execute("INSERT INTO users VALUES(?)", (workspace,))
                self.db.execute("INSERT INTO members VALUES(?,?,'owner')", (workspace, workspace))
                self.db.execute("INSERT INTO sessions VALUES(?,?,?,'app',?)",
                                (digest(workspace), workspace, workspace, int(time.time()) + 600))
            self.db.execute("INSERT INTO speech_jobs VALUES('old','one',7,1)")
        self.env = dict(CLOUD_URL="https://example.invalid", S3_BUCKET="meetings",
                        SPEECH_URL="https://speech.invalid/v2/", SPEECH_KEY="private", SPEECH_MODEL="chosen")
        with patch.dict(os.environ, self.env), patch("speech.threading.Thread") as thread:
            self.client = create_app(self.path).test_client()
            self.cleanup = thread.call_args.kwargs["args"][1]
        self.assertEqual(self.db.execute("SELECT seconds FROM speech_jobs WHERE id='old'").fetchone(), (7,))
        self.calls = []
        self.remote = {"status": "completed", "audio_duration": 42.2, "text": "Hi",
                       "utterances": [dict(start=0, end=250, text="Hi", speaker="1A", channel=1, words=["private"])],
                       "audio_url": "https://speech.invalid/file", "error": "private"}
        self.status = 200
        connection = patch("speech.http.client.HTTPSConnection")
        self.addCleanup(connection.stop)
        conn = connection.start().return_value
        conn.request.side_effect = self.request
        conn.getresponse.side_effect = self.response

    def request(self, method, path, body, headers):
        self.assertEqual(headers["Authorization"], "private")
        if path == "/v2/upload":
            self.assertFalse(isinstance(body, bytes))
            self.assertEqual(sum(len(chunk) for chunk in iter(lambda: body.read(16384), b"")), 90000)
            self.assertEqual(headers["Content-Length"], "90000")
        self.calls.append((method, path, json.loads(body) if path == "/v2/transcript" else None))

    def response(self):
        _, path, _ = self.calls[-1]
        data = {"/v2/upload": {"upload_url": self.remote["audio_url"]},
                "/v2/transcript": {"id": "upstream"}}.get(path, self.remote)
        reply = io.BytesIO(json.dumps(data).encode())
        reply.status = self.status
        return reply

    def call(self, path, workspace="one", **kwargs):
        reply = self.client.open("/stt/v2/" + path, method="POST" if kwargs else "GET",
                                 headers={"Authorization": "Bearer " + workspace}, **kwargs)
        for hidden in (b"private", b"speech.invalid", b"upstream"):
            self.assertNotIn(hidden, reply.data)
        return reply

    def upload(self):
        return self.call("upload", data=b"x" * 90000)

    def submit(self):
        handle = self.upload().json["upload_url"]
        reply = self.call("transcript", json=dict(audio_url=handle, language_code="ru", multichannel=True))
        return "transcript/" + reply.json["id"]

    def usage(self):
        return self.client.get("/api/account", headers={"Authorization": "Bearer one"}).json["usage"]["transcription_seconds"]

    def test_engine_switch_keeps_legacy_and_pending_jobs_on_their_provider(self):
        path = self.submit()
        with self.db:
            self.db.execute("INSERT INTO speech_jobs(id,workspace,created) VALUES('prior','one',?)", (int(time.time()),))
            self.db.execute("INSERT INTO speech_remote(id,remote,created) VALUES('prior','aai-123',?)",
                            (int(time.time()),))
        env = dict(SPEECH_ENGINE="elevenlabs", SPEECH_URL="https://other.invalid/v1", SPEECH_KEY="other",
                   ASSEMBLYAI_URL=self.env["SPEECH_URL"], ASSEMBLYAI_KEY=self.env["SPEECH_KEY"])
        with patch.dict(os.environ, {**self.env, **env}), patch("speech.threading.Thread") as thread:
            self.client = create_app(self.path).test_client()
            cleanup = thread.call_args.kwargs["args"][1]
        reply = self.call(path)
        self.assertEqual(reply.json["status"], "completed")
        reply.close()
        with patch("speech.time.time", return_value=time.time() + 86400):
            cleanup()
        self.assertEqual([x[:2] for x in self.calls[2:]], [
            ("GET", "/v2/transcript/upstream"), ("DELETE", "/v2/transcript/upstream"),
            ("GET", "/v2/transcript/aai-123"), ("DELETE", "/v2/transcript/aai-123")])

    def test_switch_without_old_credentials_keeps_job_for_later(self):
        path = self.submit()
        env = dict(SPEECH_ENGINE="elevenlabs", ASSEMBLYAI_URL="", ASSEMBLYAI_KEY="")
        with patch.dict(os.environ, {**self.env, **env}), patch("speech.threading.Thread") as thread:
            self.client = create_app(self.path).test_client()
            cleanup = thread.call_args.kwargs["args"][1]
        self.assertEqual(self.call(path).status_code, 503)
        cleanup()
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.db.execute("SELECT remote FROM speech_remote").fetchone(), ("upstream",))

    def test_refuse_before_streaming(self):
        reply = self.client.post("/stt/v2/upload")
        self.assertEqual((reply.status_code, reply.json), (401, {"error": "unauthorized"}))
        with patch.dict(os.environ, {**self.env, "SPEECH_MODEL": ""}), patch("speech.threading.Thread"):
            client = create_app(self.path).test_client()
            reply = client.post("/stt/v2/upload", headers={"Authorization": "Bearer one"})
            self.assertEqual((reply.status_code, reply.json), (503, {"error": "not_configured"}))
        for active, code in ((False, "plan_inactive"), (True, "hours_used")):
            with patch("speech.entitlement", return_value={"features": {"transcription": active},
                       "limits": {"transcription_seconds": 10}, "usage": {"transcription_seconds": 10}}):
                for reply in (self.upload(), self.call("transcript", json={})):
                    self.assertEqual((reply.status_code, reply.json), (402, {"error": code}))
        self.assertEqual(self.calls, [])
        self.assertEqual(list(Path(self.path + ".speech").iterdir()), [])

    def test_disk_limit(self):
        self.upload()
        with patch("speech.SPOOL_LIMIT", 179999):
            reply = self.upload()
        self.assertEqual((reply.status_code, reply.json), (503, {"error": "busy"}))
        self.assertEqual(self.upload().status_code, 200)

    def test_upload_and_job_isolation_and_allowlist(self):
        handle = self.upload().json["upload_url"]
        for workspace, url in (("two", handle), ("one", self.remote["audio_url"]), ("one", "https://example.invalid")):
            self.assertEqual(self.call("transcript", workspace, json={"audio_url": url}).status_code, 400)
        self.assertEqual(len(self.calls), 0)
        detection = dict(code_switching=True, expected_languages=["ru", "en"], fallback_language="ru")
        reply = self.call("transcript", json=dict(audio_url=handle, speech_models=["ignored"], speech_model="ignored",
                          speaker_labels=True, punctuate=True, format_text=True, webhook_url="ignored",
                          language_detection=True, language_detection_options={**detection, "other": 1}))
        self.assertEqual(self.calls[-1][2], dict(audio_url=self.remote["audio_url"], speech_models=["chosen"],
                         speaker_labels=True, punctuate=True, format_text=True,
                         language_detection=True, language_detection_options=detection))
        self.assertEqual(self.call("transcript", json={"audio_url": handle}).status_code, 400)
        self.assertEqual(self.call("transcript/" + reply.json["id"], "two").status_code, 404)
        self.assertEqual(len(self.calls), 2)

    def test_meter_once_delete_after_delivery_and_replay(self):
        path = self.submit()
        self.assertEqual(self.calls[-1][2]["language_code"], "ru")
        self.assertTrue(self.calls[-1][2]["multichannel"])
        self.remote["status"] = "processing"
        self.assertEqual(self.call(path).json, {"status": "processing"})
        self.assertEqual(self.usage(), 0)
        self.remote["status"] = "completed"
        reply = self.call(path)
        self.assertEqual(reply.json["utterances"][0]["text"], "Hi")
        self.assertEqual(self.calls[-1][0], "GET")
        reply.close()
        self.assertEqual(self.calls[-1][:2], ("DELETE", "/v2/transcript/upstream"))
        self.assertEqual(self.call(path).json, reply.json)
        self.assertEqual(self.call(path, "two").status_code, 404)
        self.assertEqual(self.usage(), 43)
        with patch("speech.time.time", return_value=time.time() + 301):
            self.cleanup()
        self.assertEqual(self.call(path).status_code, 404)

    def test_app_never_polls(self):
        self.submit()
        self.cleanup()
        self.cleanup()
        self.assertEqual(self.usage(), 43)
        self.assertEqual([x[0] for x in self.calls], ["POST", "POST", "GET"])
        with patch("speech.time.time", return_value=time.time() + 86400):
            self.cleanup()
        self.assertEqual(self.calls[-1][0], "DELETE")
        self.assertEqual(self.usage(), 43)

    def test_workspace_deletion_keeps_the_provider_cleanup(self):
        self.submit()
        self.db.execute("PRAGMA foreign_keys=ON")
        with self.db:
            self.db.execute("DELETE FROM workspaces WHERE id='one'")
        self.cleanup()
        self.assertEqual(self.calls[-1][:2], ("DELETE", "/v2/transcript/upstream"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM speech_remote").fetchone()[0], 0)

    def test_malformed_result_is_not_free_or_exposed(self):
        path = self.submit()
        del self.remote["audio_duration"]
        self.assertEqual(self.call(path).status_code, 502)
        self.remote["audio_duration"] = 20
        self.cleanup()
        self.assertEqual(self.usage(), 20)
        self.remote["audio_duration"] = 25
        reply = self.call(path)
        reply.close()
        self.assertEqual(self.usage(), 20)

    def test_abandoned_upload_expires_without_a_provider_copy(self):
        handle = self.upload().json["upload_url"]
        directory = Path(self.path + ".speech")
        self.assertEqual(len(list(directory.iterdir())), 1)
        with patch("speech.time.time", return_value=time.time() + 901):
            self.cleanup()
        self.assertEqual(list(directory.iterdir()), [])
        self.assertEqual(self.call("transcript", json={"audio_url": handle}).status_code, 400)
        self.assertEqual(self.calls, [])

    def test_upload_slower_than_the_expiry_is_kept(self):
        def slow(source, target, size):
            target.write(source.read())
            target.flush()
            later = time.time() + 1000
            os.utime(target.name, (later, later))  # still being written
            with patch("speech.time.time", return_value=later):
                self.cleanup()

        with patch("speech.shutil.copyfileobj", slow):
            self.assertEqual(self.upload().status_code, 200)

    def test_provider_errors_and_delete_retry(self):
        self.status = 500
        handle = self.upload().json["upload_url"]
        self.assertEqual(self.call("transcript", json={"audio_url": handle}).status_code, 502)
        self.assertEqual(list(Path(self.path + ".speech").iterdir()), [])
        self.status = 200
        self.remote.update(status="error")
        reply = self.call(self.submit())
        self.assertEqual(reply.json, dict(status="error", error="transcription_failed"))
        self.status = 503
        reply.close()
        self.status = 200
        self.cleanup()
        self.assertEqual([x[0] for x in self.calls[-2:]], ["DELETE", "DELETE"])
        self.assertEqual(self.usage(), 0)


if __name__ == "__main__":
    unittest.main()
