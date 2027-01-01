"""ElevenLabs behind the four calls speech.py makes (MEETONTRACK-273).

Each channel is diarized separately. SQLite owns the queue and deletion records.
One web process owns the payload directory and worker pool (cloud/Dockerfile).
"""
import http.client
import json
import math
import re
import secrets
import sqlite3
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext, suppress
from itertools import chain
from pathlib import Path
from urllib.parse import quote

PAUSE = 1.0  # seconds of silence that end an utterance
ATTEMPTS = 4
RETENTION = 86400 - 120
LIVE = """SELECT r.remote, j.workspace FROM speech_remote r JOIN speech_jobs j USING(id)
          JOIN workspaces w ON w.id=j.workspace
          WHERE r.engine='elevenlabs' AND NOT r.collected AND r.created>?"""
RUNNABLE = LIVE + """ AND NOT EXISTS (SELECT 1 FROM eleven_channels
                                   WHERE job=r.remote AND state='failed')"""


class Retry(Exception):
    """The provider explicitly rejected this attempt."""


class Refused(Exception):
    """An answer that another attempt cannot change."""


def split(source, target, reserve=None):
    """One mono file per channel, numbered from 1, or number 0 alone. Raises when it is not audio."""
    count = int(subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels",
         "-of", "csv=p=0", str(source)], capture_output=True, text=True, timeout=60, check=True).stdout.strip(" ,\n"))
    parts = [Path(f"{target}.{channel}.flac") for channel in (range(1, count + 1) if count > 1 else [0])]
    try:
        # ffmpeg's -fs can overshoot and silently truncate. Check each block before it hits disk.
        for index, path in enumerate(parts):
            command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(source), "-map", "0:a:0",
                       "-af", f"pan=mono|c0=c{index}", "-ar", "16000", "-compression_level", "0", "-f", "flac", "-"]
            with path.open("xb") as file, subprocess.Popen(command, stdout=subprocess.PIPE,
                                                           stderr=subprocess.DEVNULL) as proc:
                timeout = threading.Timer(1800, proc.kill)
                timeout.start()
                try:
                    while block := proc.stdout.read(1024 * 1024):
                        if not path.exists():
                            raise FileNotFoundError
                        with reserve(path, file.tell() + len(block)) if reserve else nullcontext():
                            file.write(block)
                            file.flush()
                    if proc.wait():
                        raise subprocess.CalledProcessError(proc.returncode, command)
                finally:
                    timeout.cancel()
                    proc.kill()
            # A piped FLAC has no length in its header: 36 bits after the sample format. The provider bills by length.
            samples = round(duration(path) * 16000)
            with path.open("r+b") as file:
                file.seek(21)
                bits = file.read(1)[0] & 0xF0 | samples >> 32
                file.seek(21)
                file.write(bytes([bits]) + (samples & 0xFFFFFFFF).to_bytes(4, "big"))
        return parts
    except BaseException:
        for path in parts:
            path.unlink(missing_ok=True)
        raise


def duration(path):
    # Sum packet durations, including silence: right for a file without a length in its header too.
    packets = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                              "packet=duration_time", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=600, check=True)
    seconds = math.fsum(map(float, packets.stdout.splitlines()))
    if not 0 < seconds < 2**63:
        raise ValueError
    return seconds


def utterances(words, channel, seconds=0):
    """Words to turns, in the labels the apps read: channel 2, second voice is 2B. Mono is A, B.
    A word without times still belongs to its speaker. `seconds` ends a channel without any times."""
    turns, last = [], None
    for word in words:
        if word.get("type") == "audio_event" or not isinstance(word.get("text"), str):
            continue
        if word.get("type") == "spacing":
            if turns:
                turns[-1]["text"] += word["text"]
            continue
        start, end = word.get("start"), word.get("end")
        timed = type(start) in (int, float) and type(end) in (int, float)
        voice = word.get("speaker_id") or "speaker_0"
        pause = timed and turns and turns[-1]["end"] is not None and start * 1000 - turns[-1]["end"] > PAUSE * 1000
        if not turns or voice != last or pause:
            number = re.search(r"\d+$", voice)
            n, letter = (int(number[0]) if number else 0) + 1, ""
            while n:
                n, digit = divmod(n - 1, 26)
                letter = chr(65 + digit) + letter
            turns.append(dict(start=None, end=None, text="", speaker=f"{channel or ''}{letter}",
                              **({"channel": channel} if channel else {})))
        turn = turns[-1]
        if timed:
            if turn["start"] is None:
                turn["start"] = round(start * 1000)
                if turn["text"]:  # The provider may leave out the space next to a word without times.
                    turn["text"] = turn["text"].rstrip() + " "
            turn["end"] = round(end * 1000)
        turn["text"] += word["text"]
        last = voice
    known = 0
    for turn in turns:
        turn["text"] = turn["text"].strip()
        if turn["start"] is None:
            turn["start"] = turn["end"] = known
        known = turn["end"]
    if turns and not known:
        turns[-1]["end"] = round(seconds * 1000)
    return [turn for turn in turns if turn["text"]]


class ElevenLabs:
    def __init__(self, base, key, model, folder, error, reserve=None, lock=None):
        self.base, self.key, self.model, self.folder, self.error = base, key, model, folder, error
        self.database = str(folder).removesuffix(".speech")
        self.reserve = reserve
        self.lock = lock or threading.RLock()
        self.active = {}
        self.running = set()
        self.pending = {}
        self.pool = ThreadPoolExecutor(4, thread_name_prefix="elevenlabs")
        with self.connect() as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS eleven_channels(
                job TEXT, channel INTEGER, state TEXT NOT NULL, transcript TEXT,
                attempt INTEGER DEFAULT 0, retry INTEGER DEFAULT 0, PRIMARY KEY(job,channel))""")
            live = dict(db.execute(LIVE, (time.time() - RETENTION,)))
            handles = {row[0] for row in db.execute("""SELECT u.id FROM speech_uploads u
                       JOIN workspaces w ON u.workspace=w.id WHERE u.created>?""", (time.time() - 900,))}
            jobs = set()
            for path in folder.iterdir():
                if re.fullmatch(r"[a-f0-9]{64}", path.name) and path.name not in handles:
                    path.unlink()
                elif re.fullmatch(r"[a-zA-Z0-9_-]+\.(src|fields|[0-9]+\.(part|json|flac|id))", path.name):
                    jobs.add(path.name.split(".")[0])
            jobs.update(job for job, in db.execute("SELECT DISTINCT job FROM eleven_channels"))
            for job in jobs - live.keys():
                self.restore_answers(db, job)
                self.discard(db, job)
            for job in live:
                self.recover(db, job)
        self.dispatch()

    def connect(self):
        return closing(sqlite3.connect(self.database, timeout=60))

    def restore_answers(self, db, job):
        # Older versions kept provider IDs only in the payload. A .part may also be unfinished audio.
        for path in self.folder.glob(f"{job}.*.part"):
            done = path.with_suffix(".json")
            with path.open("rb") as file:
                if not done.exists() and file.read(1) == b"{":
                    path.rename(done)
                else:
                    path.unlink()
        # A complete answer supersedes an ID saved before SQLite became writable.
        for path in chain(self.folder.glob(f"{job}.*.id"), self.folder.glob(f"{job}.*.json")):
            channel = int(path.name.split(".")[1])
            try:
                answer = json.loads(path.read_text())
                valid = (isinstance(answer.get("turns"), list) and
                         type(answer.get("seconds")) in (float, int) and not answer.get("failed"))
            except (ValueError, AttributeError):
                answer, valid = {}, False
            transcript = answer.get("id")
            db.execute("""INSERT INTO eleven_channels(job,channel,state,transcript) VALUES(?,?,?,?)
                          ON CONFLICT(job,channel) DO UPDATE SET state=excluded.state,
                          transcript=coalesce(eleven_channels.transcript,excluded.transcript)""",
                       (job, channel, "done" if valid else "failed", transcript if isinstance(transcript, str) else None))
            path.with_suffix(".flac").unlink(missing_ok=True)

    def recover(self, db, job):
        # Only legacy jobs need their queue reconstructed from the file names.
        legacy = not db.execute("SELECT 1 FROM eleven_channels WHERE job=?", (job,)).fetchone()
        self.restore_answers(db, job)
        db.execute("UPDATE eleven_channels SET state='failed' WHERE job=? AND state='sending'", (job,))
        channels = dict(db.execute("SELECT channel,state FROM eleven_channels WHERE job=?", (job,)))
        source = self.folder / f"{job}.src"
        if legacy and not channels and source.exists():
            db.execute("INSERT INTO eleven_channels(job,channel,state) VALUES(?,-1,'ready')", (job,))
            channels[-1] = "ready"
        if -1 in channels and len(channels) > 1:
            db.execute("DELETE FROM eleven_channels WHERE job=? AND channel=-1", (job,))
            del channels[-1]
        if -1 not in channels:
            source.unlink(missing_ok=True)
        for path in self.folder.glob(f"{job}.*.flac"):
            channel = int(path.name.split(".")[1])
            if legacy and -1 not in channels and channel not in channels:
                db.execute("INSERT INTO eleven_channels(job,channel,state) VALUES(?,?,'ready')", (job, channel))
            elif channels.get(channel) != "ready":
                path.unlink()

    def dispatch(self):
        if not self.key:
            return
        with self.lock, self.connect() as db:
            now = time.time()
            rows = db.execute(f"""SELECT job,channel,workspace FROM eleven_channels
                                 JOIN ({RUNNABLE}) ON remote=job WHERE state='ready' AND retry<=?
                                 ORDER BY retry,eleven_channels.rowid""", (now - RETENTION, now)).fetchall()
            for job, channel, workspace in rows:
                if len(self.active) >= 4:
                    break
                if (job, channel) in self.active or (job, channel) in self.pending:
                    continue
                if list(self.active.values()).count(workspace) >= 2:
                    continue
                self.active[job, channel] = workspace
                name = f"{job}.src" if channel == -1 else f"{job}.{channel}.flac"
                try:
                    self.pool.submit(self.work, self.folder / name)
                except Exception:
                    self.active.pop((job, channel), None)
                    raise

    def __call__(self, method, path, body=None, length=None):
        job = path.rsplit("/", 1)[-1]
        if path == "/upload":
            job = secrets.token_hex(16)
            with self.lock:
                Path(body.name).rename(self.folder / f"{job}.src")
            return dict(upload_url=job)
        if method == "POST":
            return self.submit(body)
        if method == "DELETE":
            return self.delete(job)
        return self.status(job)

    def submit(self, body):
        source = self.folder / (body["audio_url"] + ".src")
        fields = dict(model_id=self.model, diarize="true", tag_audio_events="false", timestamps_granularity="word")
        if body.get("language_code"):
            fields["language_code"] = re.split("[-_]", body["language_code"])[0].lower()
        self.write(source.with_suffix(".fields"), fields)
        return dict(id=source.stem)

    def write(self, path, value):
        data = json.dumps(value)
        with self.reserve(path, len(data)) if self.reserve else nullcontext():
            path.write_text(data)

    def request(self, method, path, body=None, headers=()):
        with closing(http.client.HTTPSConnection(self.base.netloc, timeout=3600 if body is not None else 30,
                                                 blocksize=256 * 1024)) as conn:
            conn.request(method, self.base.path + path, body=body, headers={"xi-api-key": self.key, **dict(headers)})
            response = conn.getresponse()
            data = response.read()
            if method == "DELETE":
                if response.status in (200, 204, 404):
                    return data
                raise Refused
            if 200 <= response.status < 300:
                return data
            if response.status in (401, 402, 425, 429):
                raise Retry
            raise Refused

    def recognize(self, path, fields):
        mark = secrets.token_hex(16)
        head = "".join(f'--{mark}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
                       for name, value in fields.items())
        head = (head + f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="audio.flac"\r\n'
                       "Content-Type: audio/flac\r\n\r\n").encode()
        tail = f"\r\n--{mark}--\r\n".encode()

        def stream():
            yield head
            with path.open("rb") as file:
                while chunk := file.read(256 * 1024):
                    yield chunk
            yield tail

        return json.loads(self.request("POST", "/speech-to-text", stream(), {
            "Content-Type": f"multipart/form-data; boundary={mark}",
            "Content-Length": str(len(head) + path.stat().st_size + len(tail))}))

    def work(self, path):
        job, suffix = path.name.split(".", 1)
        channel = -1 if suffix == "src" else int(suffix.split(".")[0])
        with self.lock:
            # The pool can keep a task whose submit failed, and dispatch then submits it again.
            if (job, channel) in self.running or (job, channel) not in self.active:
                return
            self.running.add((job, channel))
        try:
            if channel == -1:
                try:
                    files = split(path, path.with_suffix(""), self.reserve) if path.exists() else []
                except (OSError, ValueError, subprocess.SubprocessError):
                    files = []
                result = dict(files=files) if files else dict(failed=True)
            else:
                result = self.send(job, channel, path)
                if result is None:
                    return
            with self.lock:
                if result.get("id") and (job, channel) not in self.pending:
                    return  # Deletion already took the ID while we measured the audio.
                self.pending[job, channel] = result
                deleted = self.finish(job, channel)
            if deleted:
                self.retry_deletes(job)
        except sqlite3.Error:
            return  # Maintenance resumes an unclaimed input or finishes the pending result.
        finally:
            with self.lock:
                self.running.discard((job, channel))
                self.active.pop((job, channel), None)
        self.dispatch()

    def send(self, job, channel, path):
        # No synchronous idempotency key or lookup without a returned ID. An interrupted POST
        # may already have been billed, so only an explicit rejection may put it back in the queue.
        with self.lock, self.connect() as db, db:
            if any(owner == job and result.get("failed") for (owner, _), result in self.pending.items()):
                return
            row = db.execute(f"""UPDATE eleven_channels SET state='sending'
                                 WHERE job=? AND channel=? AND state='ready'
                                 AND job IN (SELECT remote FROM ({RUNNABLE})) RETURNING attempt""",
                             (job, channel, time.time() - RETENTION)).fetchone()
            if not row:
                return

        transcript = None
        try:
            fields = json.loads((self.folder / f"{job}.fields").read_text())
            reply = self.recognize(path, fields)
            transcript = reply.get("transcription_id")
            if not isinstance(transcript, str) or not transcript:
                transcript = None
            else:
                # The ID must survive a locked database and a restart, even if probing fails.
                with self.lock, suppress(OSError):
                    self.pending[job, channel] = dict(id=transcript)
                    self.write(path.with_suffix(".id"), self.pending[job, channel])
            seconds = reply.get("audio_duration_secs")
            if type(seconds) not in (int, float) or not 0 < seconds < 2**63:
                seconds = duration(path)
            text = reply.get("text")
            words = reply.get("words")
            if not isinstance(words, list) and not isinstance(text, str):
                raise ValueError
            turns = utterances(words or [], channel, seconds)
            if not turns and isinstance(text, str) and text.strip():
                turns = utterances([dict(start=0, end=seconds, text=text)], channel)
            return dict(id=transcript, seconds=seconds, turns=turns)
        except Retry:
            if row[0] < ATTEMPTS - 1:
                return dict(retry=int(time.time()) + 30 * 4 ** row[0])
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, Refused,
                http.client.HTTPException, subprocess.SubprocessError):
            pass
        return dict(id=transcript, failed=True)

    def finish(self, job, channel):
        result = self.pending[job, channel]
        with self.connect() as db, db:
            if not db.execute(LIVE + " AND r.remote=?", (time.time() - RETENTION, job)).fetchone():
                self.discard(db, job)
                return True
            if "files" in result:
                db.execute("DELETE FROM eleven_channels WHERE job=? AND channel=-1", (job,))
                db.executemany("INSERT INTO eleven_channels(job,channel,state) VALUES(?,?,'ready')",
                               [(job, int(path.name.split(".")[1])) for path in result["files"]])
            elif "retry" in result:
                db.execute("""UPDATE eleven_channels SET state='ready',attempt=attempt+1,retry=?
                              WHERE job=? AND channel=? AND state='sending'""", (result["retry"], job, channel))
            else:
                part = self.folder / f"{job}.{channel}.part"
                done = part.with_suffix(".json")
                if channel != -1:
                    with suppress(OSError):  # Discard retries any remaining files.
                        part.with_suffix(".flac").unlink(missing_ok=True)
                if not result.get("failed") and not done.exists():
                    try:
                        self.write(part, result)
                        part.rename(done)
                    except OSError:
                        pass
                # A published answer also recovers the ID if SQLite cannot commit yet.
                db.execute("UPDATE eleven_channels SET state=?,transcript=? WHERE job=? AND channel=?",
                           ("done" if done.exists() else "failed", result.get("id"), job, channel))
        del self.pending[job, channel]
        if channel == -1:
            (self.folder / f"{job}.src").unlink(missing_ok=True)
        elif "retry" not in result:
            part.unlink(missing_ok=True)
            part.with_suffix(".id").unlink(missing_ok=True)

    def status(self, job):
        with self.lock, self.connect() as db:
            channels = db.execute("SELECT channel,state FROM eleven_channels WHERE job=?", (job,)).fetchall()
            if not channels or any(state in ("failed", "delete", "cleanup") or
                                   (state == "sending" and (job, n) not in self.active
                                    and (job, n) not in self.pending) for n, state in channels):
                return dict(status="error")
            if any(state != "done" for _, state in channels):
                return dict(status="processing")
            try:
                answers = [json.loads((self.folder / f"{job}.{n}.json").read_text()) for n, _ in channels]
                turns = sorted((turn for answer in answers for turn in answer["turns"]), key=lambda turn: turn["start"])
                return dict(status="completed", audio_duration=max(answer["seconds"] for answer in answers),
                            text=" ".join(turn["text"] for turn in turns), utterances=turns)
            except (OSError, ValueError, KeyError, TypeError):
                return dict(status="error")

    def discard(self, db, job):
        pending = [key for key in self.pending if key[0] == job]
        for key in pending:
            if transcript := self.pending[key].get("id"):
                db.execute("INSERT OR REPLACE INTO eleven_channels(job,channel,state,transcript) VALUES(?,?,'delete',?)",
                           (*key, transcript))
        db.execute("DELETE FROM speech_remote WHERE engine='elevenlabs' AND remote=?", (job,))
        db.execute("DELETE FROM eleven_channels WHERE job=? AND transcript IS NULL", (job,))
        db.execute("UPDATE eleven_channels SET state='delete' WHERE job=?", (job,))
        db.execute("INSERT INTO eleven_channels(job,channel,state) VALUES(?,-1,'cleanup')", (job,))
        db.commit()
        for key in pending:
            del self.pending[key]
        self.remove_files(db, job)

    def remove_files(self, db, job):
        failed = False
        for path in self.folder.glob(f"{job}.*"):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                failed = True
        if not failed:
            db.execute("DELETE FROM eleven_channels WHERE job=? AND state='cleanup'", (job,))

    def maintain(self):
        with self.lock:
            for key in list(self.pending):
                if key in self.pending and key not in self.active:
                    self.finish(*key)
            with self.connect() as db, db:
                for job, in db.execute("SELECT job FROM eleven_channels WHERE state='cleanup'").fetchall():
                    self.remove_files(db, job)
        self.dispatch()
        self.retry_deletes()

    def purge_deleted(self):
        with self.lock, self.connect() as db, db:
            rows = db.execute("""SELECT remote FROM speech_remote r LEFT JOIN speech_jobs j USING(id)
                                 WHERE engine='elevenlabs' AND (j.id IS NULL OR r.collected)""").fetchall()
            for job, in rows:
                self.discard(db, job)
            for handle, in db.execute("SELECT id FROM speech_uploads WHERE created=0").fetchall():
                try:
                    (self.folder / handle).unlink(missing_ok=True)
                except OSError:
                    continue
                db.execute("DELETE FROM speech_uploads WHERE id=?", (handle,))

    def delete(self, job):
        with self.lock, self.connect() as db, db:
            self.discard(db, job)
        self.retry_deletes(job)

    def retry_deletes(self, job=None):
        if not self.key:
            return
        with self.connect() as db:
            rows = db.execute("""SELECT job,channel,transcript FROM eleven_channels
                                 WHERE state='delete' AND (? IS NULL OR job=?)""", (job, job)).fetchall()
            for remote, channel, transcript in rows:
                try:
                    self.request("DELETE", "/speech-to-text/transcripts/" + quote(transcript, safe=""))
                except (OSError, Refused, Retry, http.client.HTTPException):
                    continue
                with db:
                    db.execute("DELETE FROM eleven_channels WHERE job=? AND channel=? AND state='delete'",
                               (remote, channel))
