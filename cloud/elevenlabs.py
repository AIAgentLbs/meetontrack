"""ElevenLabs behind the four calls speech.py makes (MEETONTRACK-273).

Its multichannel mode cannot tell two voices on one channel apart, so every channel goes as its own
diarized file. One request blocks until the text is ready, so the files wait beside the database and
survive a restart: <job>.src is a recording to split, <job>.<channel>.flac is a channel to send,
<job>.<channel>.json is its answer.
"""
import http.client
import json
import re
import secrets
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

PAUSE = 1.0  # seconds of silence that end an utterance
ATTEMPTS = 4


class Refused(Exception):
    """An answer that another attempt cannot change."""


def split(source, target):
    """One mono file per channel, numbered from 1, or number 0 alone. Raises when it is not audio."""
    count = int(subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels",
         "-of", "csv=p=0", str(source)], capture_output=True, text=True, timeout=60, check=True).stdout.strip(" ,\n"))
    parts = [Path(f"{target}.{channel}.part") for channel in (range(1, count + 1) if count > 1 else [0])]
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source)]
    for index, path in enumerate(parts):
        command += ["-map", "0:a:0", "-af", f"pan=mono|c0=c{index}", "-ar", "16000",
                    "-compression_level", "0", "-f", "flac", str(path)]
    try:
        subprocess.run(command, capture_output=True, timeout=1800, check=True)
        return [path.rename(path.with_suffix(".flac")) for path in parts]
    except BaseException:
        for path in parts:
            path.unlink(missing_ok=True)
        raise


def utterances(words, channel):
    """Words to turns, in the labels the apps read: channel 2, second voice is 2B. Mono is A, B."""
    turns, last = [], None
    for word in words:
        if word.get("type") == "audio_event" or not isinstance(word.get("text"), str):
            continue
        start, end = word.get("start"), word.get("end")
        if word.get("type") == "spacing" or type(start) not in (int, float) or type(end) not in (int, float):
            if turns:
                turns[-1]["text"] += word["text"]
            continue
        voice = word.get("speaker_id") or "speaker_0"
        if not turns or voice != last or start * 1000 - turns[-1]["end"] > PAUSE * 1000:
            number = re.search(r"\d+$", voice)
            letter = chr(65 + min(int(number[0]) if number else 0, 25))
            turns.append(dict(start=round(start * 1000), end=0, text="", speaker=f"{channel or ''}{letter}",
                              **({"channel": channel} if channel else {})))
        turns[-1]["text"] += word["text"]
        turns[-1]["end"] = round(end * 1000)
        last = voice
    for turn in turns:
        turn["text"] = turn["text"].strip()
    return [turn for turn in turns if turn["text"]]


class ElevenLabs:
    def __init__(self, base, key, model, folder, error):
        self.base, self.key, self.model, self.folder, self.error = base, key, model, folder, error
        self.pool = ThreadPoolExecutor(4, thread_name_prefix="elevenlabs")
        # ponytail: one web process owns the folder (gunicorn runs one worker). More need a claim per file.
        for path in folder.glob("*.part"):
            path.unlink()
        for path in folder.glob("*.src"):
            for unfinished in folder.glob(path.stem + ".*.flac"):
                unfinished.unlink()
            if path.with_suffix(".fields").exists():
                self.pool.submit(self.prepare, path)
            else:
                path.unlink()
        for path in folder.glob("*.flac"):
            self.pool.submit(self.work, path)
        for path in folder.glob("*.fields"):  # Left by a stop between the paid request and the database row.
            if path.stat().st_mtime < time.time() - 2 * 86400:
                self.pool.submit(self.delete, path.stem)

    def __call__(self, method, path, body=None, length=None):
        job = path.rsplit("/", 1)[-1]
        if path == "/upload":
            job = secrets.token_hex(16)
            (self.folder / f"{job}.src").hardlink_to(body.name)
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
        source.with_suffix(".fields").write_text(json.dumps(fields))
        self.pool.submit(self.prepare, source)
        return dict(id=source.stem)

    def prepare(self, source):
        # Minutes for a long call on a busy machine, so the app does not wait for it.
        try:
            files = split(source, source.with_suffix(""))
        except (OSError, ValueError, subprocess.SubprocessError):
            files = []
            if source.exists():
                source.with_suffix(".0.json").write_text(json.dumps(dict(failed=True)))
        for path in files:
            if source.exists():
                self.pool.submit(self.work, path)
            else:  # Deleted meanwhile.
                path.unlink(missing_ok=True)
        source.unlink(missing_ok=True)

    def request(self, method, path, body=None, headers=()):
        with closing(http.client.HTTPSConnection(self.base.netloc, timeout=3600 if body is not None else 30,
                                                 blocksize=256 * 1024)) as conn:
            conn.request(method, self.base.path + path, body=body, headers={"xi-api-key": self.key, **dict(headers)})
            response = conn.getresponse()
            data = response.read()
            if 200 <= response.status < 300:
                return data
            if response.status == 404 and method == "DELETE":
                return data
            # 401 and 402 are ours to repair (key, credit), 408, 409, 425 and 429 pass by themselves.
            if 400 <= response.status < 500 and response.status not in (401, 402, 408, 409, 425, 429):
                raise Refused
            raise OSError(response.status)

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

        answer = json.loads(self.request("POST", "/speech-to-text", stream(), {
            "Content-Type": f"multipart/form-data; boundary={mark}",
            "Content-Length": str(len(head) + path.stat().st_size + len(tail))}))
        if not isinstance(answer, dict) or not isinstance(answer.get("words"), list):
            raise ValueError
        return answer

    def work(self, path):
        job, channel, _ = path.name.split(".")
        answer = dict(failed=True)
        for attempt in range(ATTEMPTS):
            try:
                fields = json.loads((self.folder / f"{job}.fields").read_text())
                # ponytail: a reply lost on the way leaves a transcript there whose ID we never learn.
                reply = self.recognize(path, fields)
                answer = dict(id=reply.get("transcription_id"), seconds=reply.get("audio_duration_secs")
                              or max((word.get("end") or 0 for word in reply["words"]), default=0),
                              turns=utterances(reply["words"], int(channel)))
                break
            except (FileNotFoundError, Refused):
                break
            except (OSError, ValueError, http.client.HTTPException):
                if attempt < ATTEMPTS - 1:
                    time.sleep(30 * 4 ** attempt)
        done = path.with_suffix(".json")
        part = path.with_suffix(".part")
        part.write_text(json.dumps(answer))
        part.rename(done)
        try:
            path.unlink()
        except FileNotFoundError:  # Deleted while it was being read: nobody will collect the answer.
            try:
                self.delete(job)
            except self.error:
                pass

    def answers(self, job):
        return [json.loads(path.read_text()) for path in sorted(self.folder.glob(f"{job}.*.json"))]

    def status(self, job):
        if (self.folder / f"{job}.src").exists() or any(self.folder.glob(f"{job}.*.flac")):
            return dict(status="processing")
        answers = self.answers(job)
        if not answers or any(answer.get("failed") for answer in answers):
            return dict(status="error")
        turns = sorted((turn for answer in answers for turn in answer["turns"]), key=lambda turn: turn["start"])
        return dict(status="completed", audio_duration=max(answer["seconds"] for answer in answers),
                    text=" ".join(turn["text"] for turn in turns), utterances=turns)

    def delete(self, job):
        for path in [self.folder / f"{job}.src", *self.folder.glob(f"{job}.*.flac")]:
            path.unlink(missing_ok=True)
        for answer in self.answers(job):
            if answer.get("id"):
                try:
                    self.request("DELETE", "/speech-to-text/transcripts/" + answer["id"])
                except (OSError, Refused, http.client.HTTPException):
                    raise self.error
        for path in self.folder.glob(f"{job}.*"):
            path.unlink(missing_ok=True)
