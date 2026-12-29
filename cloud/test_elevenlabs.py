import errno
import io
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import closing, suppress
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import elevenlabs
import stripe
from elevenlabs import ElevenLabs, utterances
from service import SCHEMA, create_app, digest

real_split = elevenlabs.split


def word(text, start, end, voice="speaker_0", kind="word"):
    return dict(text=text, start=start, end=end, speaker_id=voice, type=kind)


class Failed(Exception):
    pass


class UtterancesTest(unittest.TestCase):
    def test_speakers_after_z_stay_distinct(self):
        words = [word("Hi", n, n + .5, f"speaker_{n}") for n in (25, 26, 27)]
        self.assertEqual([x["speaker"] for x in utterances(words, 2)], ["2Z", "2AA", "2AB"])

    def test_untimed_words_before_and_between_timed_words_survive(self):
        words = [word("No", None, None), word("deal", 1, 2), word(" ", None, None, kind="spacing"),
                 word("this", None, None), word(" ", None, None, kind="spacing"), word("time", 2, 3)]
        self.assertEqual(utterances(words, 2), [dict(start=1000, end=3000, text="No deal this time",
                                                   speaker="2A", channel=2)])

    def test_untimed_words_keep_their_speaker(self):
        words = [word("No.", None, None), word("Agreed.", 4, 5, "speaker_1")]
        said = [(x["speaker"], x["start"], x["end"], x["text"]) for x in utterances(words, 2)]
        self.assertEqual(said, [("2A", 0, 0, "No."), ("2B", 4000, 5000, "Agreed.")])
        words[1] = word("Agreed.", None, None, "speaker_1")
        said = [(x["speaker"], x["end"], x["text"]) for x in utterances(words, 2, 7)]
        self.assertEqual(said, [("2A", 0, "No."), ("2B", 7000, "Agreed.")])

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
                head = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                                      capture_output=True, text=True, check=True).stdout
                self.assertAlmostEqual(float(head), len(raw) / 32000, places=3)
                peaks.append(max(abs(x) for x in memoryview(raw).cast("h")))
            self.assertGreater(peaks[0], 1000)
            self.assertLess(peaks[1], 50)
            Path(folder, "bad").write_bytes(b"not audio")
            with self.assertRaises(subprocess.SubprocessError):
                elevenlabs.split(folder + "/bad", folder + "/other")
            self.assertEqual(list(Path(folder).glob("other*")), [])


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("service.boto3.client"))
        self.sleep = self.enterContext(patch("elevenlabs.time.sleep"))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name + "/cloud.db.speech")
        self.database = temp.name + "/cloud.db"
        db = sqlite3.connect(self.database, check_same_thread=False)
        db.execute("PRAGMA foreign_keys=ON")
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        with db:
            for name in ("one", "two"):
                db.execute("INSERT INTO workspaces VALUES(?,100)", (name,))
                db.execute("INSERT INTO users VALUES(?)", (name,))
                db.execute("INSERT INTO members VALUES(?,?,'owner')", (name, name))
                db.execute("INSERT INTO sessions VALUES(?,?,?,'app',?)",
                           (digest(name), name, name, int(time.time()) + 600))
        self.db, self.requests, self.statuses, self.broken = db, [], [], False
        self.channels, self.answer = (1, 2), {}

        def split(source, target, *args):
            self.assertEqual(Path(source).read_bytes(), b"stereo")
            if self.broken:
                raise ValueError
            files = [Path(f"{target}.{n}.flac") for n in self.channels]
            for n, path in enumerate(files, 1):
                path.write_bytes(b"channel%d" % n)
            return files

        for target, value in (("elevenlabs.split", split), ("elevenlabs.http.client.HTTPSConnection", self.connect)):
            started = patch(target, value)
            started.start()
            self.addCleanup(started.stop)
        # Work runs when the test says so.
        self.pool = self.enterContext(patch("elevenlabs.ThreadPoolExecutor")).return_value
        self.queue = []
        self.pool.submit.side_effect = lambda *call: self.queue.append(call)
        self.env = dict(CLOUD_URL="https://example.invalid", S3_BUCKET="meetings", SPEECH_ENGINE="elevenlabs",
                        SPEECH_URL="https://speech.invalid/v1", SPEECH_KEY="private", SPEECH_MODEL="chosen")
        self.restart()

    def restart(self, **env):
        self.queue.clear()
        with patch.dict(os.environ, {**self.env, **env}), patch("speech.threading.Thread") as thread:
            self.client = create_app(self.database).test_client()
            self.cleanup = thread.call_args.kwargs["args"][1]

    def drop_workspace(self):
        with self.db:
            self.db.execute("DELETE FROM workspaces WHERE id='one'")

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
                data = dict(transcription_id=f"remote{channel}", audio_duration_secs=61.5,
                            words=[word(f"Channel{channel}", 3 - channel, 3.5 - channel)])
                reply = io.BytesIO(json.dumps({**data, **test.answer}).encode())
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

    def call(self, path, workspace="one", **kwargs):
        return self.client.open("/stt/v2/" + path, method="POST" if kwargs else "GET",
                                headers={"Authorization": "Bearer " + workspace}, **kwargs)

    def submit(self, workspace="one", data=b"stereo"):
        handle = self.call("upload", workspace, data=data).json["upload_url"]
        reply = self.call("transcript", workspace, json=dict(audio_url=handle, multichannel=True, language_code="en_us"))
        self.assertEqual(reply.status_code, 200)
        return "transcript/" + reply.json["id"]

    def test_untimed_stereo_keeps_speaker_labels(self):
        self.answer = dict(text="Hello", words=[word("Hello", None, None)])
        path = self.submit()
        self.run_queue()
        turns = self.call(path).json["utterances"]
        self.assertEqual([(t["channel"], t.get("speaker")) for t in turns], [(1, "1A"), (2, "2A")])

    def test_a_task_left_by_a_failed_submit_does_not_run_twice(self):
        self.channels = (0,)
        failures = [RuntimeError]
        def submit(*call):  # As the executor does when a thread cannot start: queued, then raises.
            self.queue.append(call)
            if failures:
                raise failures.pop()
        with patch.object(self.pool.submit, "side_effect", submit):
            path = self.submit()
            self.cleanup()
        self.assertEqual(len(self.queue), 2)
        split, calls = elevenlabs.split, []
        def overlap(*args):
            calls.append(1)
            self.run_queue(1)
            return split(*args)
        with patch("elevenlabs.split", overlap):
            self.run_queue()
        self.assertEqual((len(calls), self.call(path).json["text"]), (1, "Channel1"))

    def test_dispatch_failure_still_returns_committed_job(self):
        self.channels = (0,)
        with patch.object(ElevenLabs, "dispatch", side_effect=sqlite3.OperationalError("locked")):
            path = self.submit()
        self.cleanup()
        self.run_queue()
        reply = self.call(path)
        self.assertEqual(reply.json["text"], "Channel1")
        reply.close()
        self.assertEqual(self.db.execute("SELECT seconds FROM speech_jobs").fetchall(), [(62,)])

    def test_failed_preparations_release_all_slots(self):
        self.channels = (0,)
        for workspace in ("one", "one", "two", "two"):
            self.submit(workspace)
        self.assertEqual(len(self.queue), 4)
        with patch.object(ElevenLabs, "connect", side_effect=sqlite3.OperationalError("offline")):
            for _ in range(4):
                with suppress(sqlite3.Error):
                    self.run_queue(1)
        with patch("time.time", return_value=time.time() + 86400):
            self.cleanup()
        path = self.submit()
        self.run_queue()
        self.assertEqual(self.call(path).json["status"], "completed")

    def locked_answer(self, exclusive=False):
        self.channels = (0,)
        path = self.submit()
        recognize = ElevenLabs.recognize

        def locked(engine, *args):
            reply = recognize(engine, *args)
            self.db.execute("BEGIN EXCLUSIVE" if exclusive else "BEGIN IMMEDIATE")
            return reply

        with patch.object(ElevenLabs, "recognize", locked), patch.object(
                ElevenLabs, "connect", lambda engine: closing(sqlite3.connect(self.database, timeout=0))):
            with suppress(sqlite3.Error):
                self.run_queue()
        self.db.rollback()
        return path

    def test_database_lock_does_not_lose_paid_answer(self):
        path = self.locked_answer()
        self.cleanup()
        self.run_queue()
        reply = self.call(path)
        self.assertEqual(reply.json.get("text"), "Channel1")
        reply.close()
        self.assertEqual([x[0] for x in self.requests], ["POST", "DELETE"])

    def test_restart_recovers_paid_answer_after_locked_save(self):
        path = self.locked_answer()
        self.restart()
        self.run_queue()
        reply = self.call(path)
        self.assertEqual(reply.json.get("text"), "Channel1")
        reply.close()
        self.assertEqual([x[0] for x in self.requests], ["POST", "DELETE"])

    def test_unsaved_id_survives_workspace_deletion_and_restart(self):
        self.locked_answer(exclusive=True)
        self.drop_workspace()
        self.restart()
        self.cleanup()
        self.assertEqual([x[:2] for x in self.requests], [
            ("POST", "/v1/speech-to-text"), ("DELETE", "/v1/speech-to-text/transcripts/remote1")])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_failed_unlink_is_retried_after_collection(self):
        self.channels = (0,)
        path = self.submit()
        self.run_queue()
        reply = self.call(path)
        unlink = Path.unlink

        def fail_json(file, **kwargs):
            if file.suffix == ".json":
                raise PermissionError
            unlink(file, **kwargs)

        with patch.object(Path, "unlink", fail_json):
            reply.close()
        self.drop_workspace()
        with patch("time.time", return_value=time.time() + 3 * 86400):
            self.cleanup()
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual([x[0] for x in self.requests], ["POST", "DELETE"])

    def test_terminal_failure_stops_a_sibling_retry(self):
        path = self.submit()
        self.statuses = [429, 422, 200]
        self.run_queue()
        with patch("time.time", return_value=time.time() + 60):
            self.cleanup()
            self.run_queue()
        self.assertEqual([x[0] for x in self.requests], ["POST", "POST"])
        self.assertEqual(self.call(path).json["status"], "error")

    def test_restart_discards_deleted_expired_and_unowned_before_work(self):
        for workspace in ("one", "two"):
            self.submit(workspace)
        self.run_queue(2)
        self.drop_workspace()
        with self.db:
            self.db.execute("UPDATE speech_remote SET created=1 WHERE id IN (SELECT id FROM speech_jobs)")
        (self.folder / "orphan.fields").write_text("{}")
        (self.folder / "orphan.0.flac").write_bytes(b"channel1")
        self.restart()
        self.run_queue()
        self.assertEqual(self.requests, [])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_switch_away_still_collects_and_deletes_elevenlabs(self):
        path = self.submit()
        self.restart(SPEECH_ENGINE="assemblyai", SPEECH_URL="https://other.invalid/v2", SPEECH_KEY="other",
                     ELEVENLABS_URL=self.env["SPEECH_URL"], ELEVENLABS_KEY=self.env["SPEECH_KEY"])
        self.run_queue()
        reply = self.call(path)
        self.assertEqual(reply.json["status"], "completed")
        reply.close()
        self.assertEqual([x[0] for x in self.requests], ["POST", "POST", "DELETE", "DELETE"])

    def test_legacy_job_migrates_with_its_payload(self):
        self.channels = (0,)
        path = self.submit()
        self.run_queue(1)
        with self.db:
            self.db.execute("DROP TABLE IF EXISTS eleven_channels")
            if "engine" in {row[1] for row in self.db.execute("PRAGMA table_info(speech_remote)")}:
                self.db.execute("ALTER TABLE speech_remote DROP COLUMN engine")
        self.restart(SPEECH_ENGINE="assemblyai", SPEECH_URL="https://other.invalid/v2", SPEECH_KEY="other",
                     ELEVENLABS_URL=self.env["SPEECH_URL"], ELEVENLABS_KEY=self.env["SPEECH_KEY"])
        self.run_queue()
        reply = self.call(path)
        self.assertEqual(reply.json["status"], "completed")
        reply.close()
        self.assertEqual([x[0] for x in self.requests], ["POST", "DELETE"])

    def test_late_answer_deletion_retries_after_restart_without_text(self):
        self.channels = (0,)
        self.submit()
        self.run_queue(1)
        recognize = ElevenLabs.recognize

        def late(engine, *args):
            reply = recognize(engine, *args)
            self.drop_workspace()
            self.cleanup()
            self.statuses = [503]
            return reply

        with patch.object(ElevenLabs, "recognize", late):
            self.run_queue()
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual(self.requests[-1][:2], ("DELETE", "/v1/speech-to-text/transcripts/remote1"))
        self.restart()
        self.cleanup()
        self.assertEqual([x[0] for x in self.requests], ["POST", "DELETE", "DELETE"])
        self.cleanup()
        self.assertEqual(len(self.requests), 3)

    def test_delete_while_billing_is_down_stops_speech(self):
        with patch("billing.stripe.StripeClient") as stripe_client:
            self.restart(STRIPE_SECRET_KEY="test")
        with self.db:
            self.db.execute("UPDATE billing SET customer='cus', checked=? WHERE workspace='one'", (int(time.time()),))
        self.submit()
        self.run_queue(1)
        self.call("upload", data=b"stereo")
        with self.db:
            self.db.execute("UPDATE sessions SET kind='web' WHERE workspace='one'")
        self.client.set_cookie("cloud", "one")
        api = stripe_client.return_value.v1
        api.checkout.sessions.list.side_effect = stripe.APIConnectionError("offline")
        with self.assertLogs("service"):
            self.assertEqual(self.client.post("/delete-account", data=dict(owned="one")).status_code, 302)
        self.assertTrue(self.db.execute("SELECT * FROM deletions").fetchall())
        self.run_queue()
        self.assertEqual(self.requests, [])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_only_the_departing_uploader_stops_queued_jobs(self):
        self.channels = (0,)
        with self.db:
            self.db.execute("UPDATE members SET role='member' WHERE email='one'")
            self.db.execute("INSERT INTO members VALUES('two','one','owner')")
            self.db.execute("UPDATE sessions SET workspace='one' WHERE email='two'")
            self.db.execute("""INSERT INTO sessions(hash,email,workspace,kind,expires)
                               VALUES(?,'one','one','web',?)""", (digest("web"), int(time.time()) + 600))
        self.client.set_cookie("cloud", "web")
        other = self.submit("two")
        self.run_queue(1)
        with self.db:
            self.db.execute("""INSERT INTO meetings(workspace,id,title,files,size,prefix,uploader,private)
                               VALUES('one','recording','Recording','[]',1,'one/input/','one',1)""")
        # A meeting arrives after its transcription, so its deletion concerns no job (another recording's answer stays).
        kept = self.submit()
        self.run_queue()
        self.assertEqual(self.client.post("/meetings/recording/delete").status_code, 302)
        self.assertEqual(self.call(kept).json["status"], "completed")
        job = self.submit()
        sent = len([m for m, _, _ in self.requests if m == "POST"])
        self.assertEqual(self.client.post("/delete-account").status_code, 302)
        self.run_queue()
        self.assertEqual(self.call(job, "two").status_code, 404)
        self.assertEqual(len([m for m, _, _ in self.requests if m == "POST"]), sent)
        self.assertEqual(self.call(other, "two").json["status"], "completed")

    def test_account_deletion_drops_local_text_before_provider_cleanup(self):
        self.channels = (0,)
        self.submit()
        self.run_queue()
        with self.db:
            self.db.execute("UPDATE sessions SET kind='web' WHERE workspace='one'")
        self.client.set_cookie("cloud", "one")
        reply = self.client.post("/delete-account", data=dict(owned="one"))
        self.assertEqual(reply.status_code, 302)
        self.assertEqual(list(self.folder.iterdir()), [])
        self.statuses = [503]
        self.cleanup()
        self.assertEqual([x[0] for x in self.requests], ["POST", "DELETE"])
        self.restart()
        self.cleanup()
        self.assertEqual([x[0] for x in self.requests], ["POST", "DELETE", "DELETE"])

    def test_deletion_during_publication_keeps_the_id(self):
        self.channels = (0,)
        self.submit()
        self.run_queue(1)
        rename = Path.rename
        started = threading.Event()
        errors = []

        def remove():
            try:
                self.drop_workspace()
                started.set()
                self.cleanup()
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=remove)

        def overlap(file, target):
            if file.suffix == ".part":
                thread.start()
                self.assertTrue(started.wait(1))
                thread.join(.1)
            return rename(file, target)

        with patch.object(Path, "rename", overlap):
            self.run_queue()
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.cleanup()
        self.assertIn(("DELETE", "/v1/speech-to-text/transcripts/remote1"), [x[:2] for x in self.requests])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_insert_failure_never_enqueues_or_keeps_audio(self):
        self.db.execute("""CREATE TRIGGER reject_job BEFORE INSERT ON speech_remote
                           BEGIN SELECT raise(ABORT, 'full'); END""")
        handle = self.call("upload", data=b"stereo").json["upload_url"]
        reply = self.call("transcript", json=dict(audio_url=handle))
        self.run_queue()
        self.assertEqual((self.requests, list(self.folder.iterdir())), ([], []))
        self.assertEqual(reply.json, {"error": "speech_unavailable"})

    def test_restart_finishing_prepare_during_scan_sends_once(self):
        self.channels = (0,)
        path = self.submit()

        def dispatch(fn, *args):
            if args[0].suffix == ".src":
                fn(*args)
            else:
                self.queue.append((fn, *args))

        self.pool.submit.side_effect = dispatch
        self.restart()
        self.assertEqual(len(self.queue), 1)
        self.run_queue()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.call(path).json["status"], "completed")

    def test_published_answer_wins_over_leftover_flac(self):
        self.channels = (0,)
        path = self.submit()
        self.run_queue()
        next(self.folder.glob("*.json")).with_suffix(".flac").write_bytes(b"channel2")
        self.restart()
        self.run_queue()
        reply = self.call(path)
        self.assertEqual(reply.json["text"], "Channel1")
        reply.close()
        self.assertEqual([x[0] for x in self.requests], ["POST", "DELETE"])
        self.assertTrue(self.requests[-1][1].endswith("/remote1"))

    def test_crash_in_post_is_not_replayed(self):
        self.channels = (0,)
        path = self.submit()
        with patch.object(ElevenLabs, "recognize", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.run_queue()
        self.restart()
        self.run_queue()
        self.assertEqual(self.requests, [])
        self.assertEqual(self.call(path).json["status"], "error")

    def test_lost_reply_is_never_bought_again(self):
        self.channels = (0,)
        path = self.submit()
        recognize = ElevenLabs.recognize

        def disconnect(engine, *args):
            reply = recognize(engine, *args)
            if len(self.requests) == 1:
                raise ConnectionResetError
            return reply

        with patch.object(ElevenLabs, "recognize", disconnect):
            self.run_queue()
        self.restart()
        self.run_queue()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.call(path).json["status"], "error")

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_expansion_cannot_overrun_remaining_space(self):
        source = self.folder.parent / "stereo.m4a"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=2", "-ac", "2",
                        "-b:a", "32k", str(source)], check=True)
        with patch("speech.SPOOL_LIMIT", source.stat().st_size + 2048), patch("elevenlabs.split", real_split):
            path = self.submit(data=source.read_bytes())
            self.run_queue()
        self.assertFalse(self.requests)
        reply = self.call(path)
        self.assertEqual(reply.json["status"], "error")
        reply.close()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_no_space_staging_or_publishing_leaves_a_clean_failure(self):
        handle = self.call("upload", data=b"stereo").json["upload_url"]
        with patch.object(Path, "write_text", side_effect=OSError(errno.ENOSPC, "full")):
            reply = self.call("transcript", json=dict(audio_url=handle))
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual(reply.json, {"error": "speech_unavailable"})
        self.channels = (0,)
        path = self.submit()
        self.run_queue(1)
        with patch.object(Path, "write_text", side_effect=OSError(errno.ENOSPC, "full")):
            self.run_queue()
        self.restart()
        self.run_queue()
        reply = self.call(path)
        self.assertEqual(reply.json["status"], "error")
        reply.close()
        self.cleanup()
        self.assertEqual([x[0] for x in self.requests], ["POST", "DELETE"])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_rate_limited_workspace_leaves_workers_free(self):
        self.submit()
        self.submit()
        self.run_queue(2)
        self.assertLess(len(self.queue), 4)
        self.statuses = [429] * 4
        self.run_queue()
        self.sleep.assert_not_called()
        self.assertEqual(len(self.requests), 4)
        self.channels = (0,)
        path = self.submit("two")
        self.run_queue()
        self.assertEqual(self.call(path, "two").json["status"], "completed")

    def test_second_poll_keeps_success_after_first_closes(self):
        path = self.submit()
        self.run_queue()
        status = ElevenLabs.status

        def interleave(engine, job):
            with self.client.application.app_context(), patch.object(ElevenLabs, "status", status):
                first = self.call(path)
                self.assertEqual(first.json["status"], "completed")
                first.close()
            return status(engine, job)

        with patch.object(ElevenLabs, "status", interleave):
            self.assertEqual(self.call(path).json["status"], "completed")
        self.assertEqual(self.call(path).json["status"], "completed")
        self.assertEqual(self.db.execute("SELECT seconds FROM speech_jobs").fetchone(), (62,))

    def test_untimed_speech_preserves_provider_text(self):
        self.channels = (0,)
        self.answer = dict(text="Hello", words=[word("Hello", None, None)])
        path = self.submit()
        self.run_queue()
        self.assertEqual(self.call(path).json["text"], "Hello")

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_missing_duration_measures_the_channel_including_silence(self):
        source = self.folder.parent / "mono.flac"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono:d=60",
                        str(source)], check=True)
        self.answer = dict(audio_duration_secs=None, words=[word("Hello", 0, 1)])
        with patch("elevenlabs.split", real_split):
            path = self.submit(data=source.read_bytes())
            self.run_queue()
        self.assertEqual(self.call(path).json["audio_duration"], 60)
        self.assertEqual(self.db.execute("SELECT seconds FROM speech_jobs").fetchone(), (60,))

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
        self.statuses = [429, 429, 200, 200]
        self.run_queue()
        self.assertEqual(self.call(path).json["status"], "processing")
        with patch("time.time", return_value=time.time() + 60):
            self.cleanup()
            self.run_queue()
        reply = self.call(path)
        self.assertEqual(reply.json["status"], "completed")
        reply.close()
        path = self.submit()
        self.requests.clear()
        self.statuses = [422]
        self.run_queue()
        self.assertEqual(len(self.requests), 1)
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
        self.assertEqual([call[1].suffix for call in self.queue], [".src"])
        self.run_queue(1)
        self.assertEqual([call[1].suffix for call in self.queue], [".flac", ".flac"])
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
            again.active[job, 1] = "one"  # As its own dispatch would.
            again.work(self.folder / f"{job}.1.flac")
        self.assertEqual(self.requests[-1][:2], ("DELETE", "/v1/speech-to-text/transcripts/remote1"))
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
