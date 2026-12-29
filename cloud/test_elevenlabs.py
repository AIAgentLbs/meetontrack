import io
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import elevenlabs
from elevenlabs import ElevenLabs, utterances
from service import SCHEMA, create_app, digest


def word(text, start, end, voice="speaker_0", kind="word"):
    return dict(text=text, start=start, end=end, speaker_id=voice, type=kind)


class Failed(Exception):
    pass


class UtterancesTest(unittest.TestCase):
    def test_turns_follow_voice_and_pause(self):
        words = [word("Hi", 0, .4), word(" ", .4, .5, kind="spacing"), word("there.", .5, .9),
                 word("(laughs)", .9, 1, kind="audio_event"), word("Yes.", 1, 1.3, "speaker_1"),
                 word("Later.", 4, 4.5, "speaker_1")]
        self.assertEqual([(x["speaker"], x["start"], x["end"], x["text"]) for x in utterances(words, 2)],
                         [("2A", 0, 900, "Hi there."), ("2B", 1000, 1300, "Yes."), ("2B", 4000, 4500, "Later.")])
        self.assertEqual(utterances(words[:1], 0), [dict(start=0, end=400, text="Hi", speaker="A")])
        self.assertEqual(utterances([], 1), [])


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class SplitTest(unittest.TestCase):
    def test_channels_keep_their_own_sound_and_length(self):
        with tempfile.TemporaryDirectory() as folder:
            source = folder + "/call.m4a"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=2", "-f", "lavfi", "-i",
                            "anullsrc=r=44100:cl=mono:d=2", "-filter_complex", "[0][1]join=inputs=2", source], check=True)
            files = elevenlabs.split(source, folder + "/job")
            self.assertEqual([p.name for p in files], ["job.1.flac", "job.2.flac"])
            peaks = []
            for path in files:
                raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-"],
                                     capture_output=True, check=True).stdout
                self.assertAlmostEqual(len(raw) / 32000, 2, delta=.1)
                peaks.append(max(abs(x) for x in memoryview(raw).cast("h")))
            self.assertGreater(peaks[0], 1000)
            self.assertLess(peaks[1], 50)
            Path(folder, "bad").write_bytes(b"not audio")
            with self.assertRaises(subprocess.SubprocessError):
                elevenlabs.split(folder + "/bad", folder + "/other")
            self.assertEqual(list(Path(folder).glob("other*")), [])


class ServiceTest(unittest.TestCase):
    def setUp(self):
        for target in ("service.boto3.client", "elevenlabs.time.sleep"):
            started = patch(target)
            started.start()
            self.addCleanup(started.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name + "/cloud.db.speech")
        db = sqlite3.connect(temp.name + "/cloud.db")
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        with db:
            db.execute("INSERT INTO workspaces VALUES('one',100)")
            db.execute("INSERT INTO users VALUES('one')")
            db.execute("INSERT INTO members VALUES('one','one','owner')")
            db.execute("INSERT INTO sessions VALUES(?,'one','one','app',?)", (digest("one"), int(time.time()) + 600))
        self.db, self.requests, self.statuses, self.broken = db, [], [], False

        def split(source, target):
            self.assertEqual(Path(source).read_bytes(), b"stereo")
            if self.broken:
                raise ValueError
            files = [Path(f"{target}.{n}.flac") for n in (1, 2)]
            for n, path in enumerate(files, 1):
                path.write_bytes(b"channel%d" % n)
            return files

        for target, value in (("elevenlabs.split", split), ("elevenlabs.http.client.HTTPSConnection", self.connect)):
            started = patch(target, value)
            started.start()
            self.addCleanup(started.stop)
        # Work runs when the test says so.
        pool = patch("elevenlabs.ThreadPoolExecutor").start()
        self.addCleanup(patch.stopall)
        self.queue = []
        pool.return_value.submit.side_effect = lambda *call: self.queue.append(call)
        env = dict(CLOUD_URL="https://example.invalid", S3_BUCKET="meetings", SPEECH_ENGINE="elevenlabs",
                   SPEECH_URL="https://speech.invalid/v1", SPEECH_KEY="private", SPEECH_MODEL="chosen")
        with patch.dict(os.environ, env), patch("speech.threading.Thread"):
            self.client = create_app(temp.name + "/cloud.db").test_client()

    def connect(self, host, **_):
        test = self

        class Connection:
            def request(self, method, path, body, headers):
                test.assertEqual((host, headers["xi-api-key"]), ("speech.invalid", "private"))
                data = b"".join(body) if body is not None else b""
                if body is not None:
                    test.assertEqual(int(headers["Content-Length"]), len(data))
                test.requests.append((method, path, data))

            def getresponse(self):
                channel = 2 if b"channel2" in test.requests[-1][2] else 1
                reply = io.BytesIO(json.dumps(dict(
                    transcription_id=f"remote{channel}", audio_duration_secs=61.5,
                    words=[word(f"Channel{channel}", 3 - channel, 3.5 - channel)])).encode())
                reply.status = test.statuses.pop(0) if test.statuses else 200
                return reply

            def close(self):
                pass

        return Connection()

    def run_queue(self, steps=99):
        while self.queue and steps:
            steps -= 1
            call, *args = self.queue.pop(0)
            call(*args)

    def call(self, path, **kwargs):
        return self.client.open("/stt/v2/" + path, method="POST" if kwargs else "GET",
                                headers={"Authorization": "Bearer one"}, **kwargs)

    def submit(self):
        handle = self.call("upload", data=b"stereo").json["upload_url"]
        reply = self.call("transcript", json=dict(audio_url=handle, multichannel=True, language_code="en_us"))
        self.assertEqual(reply.status_code, 200)
        return "transcript/" + reply.json["id"]

    def test_two_channels_become_one_answer_and_nothing_stays(self):
        path = self.submit()
        self.assertEqual(self.call(path).json, dict(status="processing"))
        self.run_queue()
        sent = self.requests[0][2]
        for part in (b'name="model_id"\r\n\r\nchosen\r\n', b'name="diarize"\r\n\r\ntrue\r\n',
                     b'name="language_code"\r\n\r\nen\r\n', b"\r\n\r\nchannel1\r\n--"):
            self.assertIn(part, sent)
        reply = self.call(path)
        self.assertEqual([(x["speaker"], x["channel"], x["start"]) for x in reply.json["utterances"]],
                         [("2A", 2, 1000), ("1A", 1, 2000)])
        self.assertEqual(reply.json["audio_duration"], 61.5)
        reply.close()
        self.assertEqual([x[:2] for x in self.requests[2:]],
                         [("DELETE", "/v1/speech-to-text/transcripts/remote1"),
                          ("DELETE", "/v1/speech-to-text/transcripts/remote2")])
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual(self.db.execute("SELECT seconds FROM speech_jobs").fetchone(), (62,))

    def test_busy_service_is_tried_again_and_a_refusal_is_not(self):
        path = self.submit()
        self.statuses = [429, 500, 200, 200]
        self.run_queue()
        reply = self.call(path)
        self.assertEqual(reply.json["status"], "completed")
        reply.close()
        path = self.submit()
        self.requests.clear()
        self.statuses = [422, 200]
        self.run_queue()
        self.assertEqual(len(self.requests), 2)
        reply = self.call(path)
        self.assertEqual(reply.json, dict(status="error", error="transcription_failed"))
        reply.close()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_file_that_is_not_audio_ends_with_an_error(self):
        self.broken = True
        path = self.submit()
        self.run_queue()
        reply = self.call(path)
        self.assertEqual(reply.json["status"], "error")
        reply.close()
        self.assertEqual((self.requests, list(self.folder.iterdir())), ([], []))

    def test_restart_continues_and_a_deleted_job_leaves_nothing_behind(self):
        path = self.submit()
        self.queue.clear()
        again = ElevenLabs(urlsplit("https://speech.invalid/v1"), "private", "chosen", self.folder, Failed)
        self.assertEqual([call[0].__name__ for call in self.queue], ["prepare"])
        self.run_queue(1)
        self.assertEqual([call[0].__name__ for call in self.queue], ["work", "work"])
        self.run_queue()
        reply = self.call(path)
        self.assertEqual(reply.json["status"], "completed")
        reply.close()
        self.submit()
        self.run_queue(1)
        self.queue.clear()
        job = next(self.folder.glob("*.fields")).stem
        self.requests.clear()
        inner = again.recognize

        def deleted_meanwhile(file, fields):
            reply = inner(file, fields)
            again.delete(job)
            return reply

        with patch.object(again, "recognize", deleted_meanwhile):
            again.work(self.folder / f"{job}.1.flac")
        self.assertEqual(self.requests[-1][:2], ("DELETE", "/v1/speech-to-text/transcripts/remote1"))
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
