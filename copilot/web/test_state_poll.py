import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import server
from calendar_meetings import CalendarMeetings
from call_plan import CallPlans
from google_context import run_gws


def request(method, path, disconnect=None):
    raw = (f"{method} {path} HTTP/1.0\r\nHost: localhost:8000\r\nContent-Length: 2\r\n\r\n{{}}").encode()
    output = io.BytesIO()

    def send(data):
        if disconnect:
            raise disconnect()
        output.write(data)

    connection = SimpleNamespace(makefile=lambda *args: io.BytesIO(raw), sendall=send)
    server.Handler(connection, ("127.0.0.1", 1), SimpleNamespace(server_port=8000))
    if not disconnect:
        return json.loads(output.getvalue().split(b"\r\n\r\n")[1])


class PollTests(unittest.TestCase):
    def test_abandoned_gets_share_one_successor_after_post(self):
        started, release = threading.Event(), threading.Event()
        joined = threading.Barrier(31)
        builds = []
        version = 0

        def build():
            builds.append(version)
            started.set()
            self.assertTrue(release.wait(3))
            return {"version": builds[-1]}

        def post(_):
            nonlocal version
            version += 1
            return {}

        def registered(*args, **kwargs):
            joined.wait(3)
            return wait(*args, **kwargs)

        with patch.dict(server.POLLS, {"/api/state": server.SharedPoll(build)}), \
                patch.object(server.UPDATES, "configure", post), patch.object(server, "wait", registered), \
                ThreadPoolExecutor(30) as pool:
            first = pool.submit(request, "GET", "/api/state")
            self.assertTrue(started.wait(2))
            request("POST", "/api/updates/settings")
            errors = [BrokenPipeError, ConnectionResetError] + [None] * 27
            others = [pool.submit(request, "GET", "/api/state", error) for error in errors]
            joined.wait(3)
            self.assertEqual(builds, [0])
            release.set()
            self.assertEqual(first.result(2), {"version": 0})
            for error, future in zip(errors, others):
                self.assertEqual(future.result(2), None if error else {"version": 1})
            self.assertEqual(builds, [0, 1])

    def test_failure_releases_waiters_and_next_build_recovers(self):
        started, release = threading.Event(), threading.Event()
        joined = threading.Barrier(4)

        def build():
            if not started.is_set():
                started.set()
                self.assertTrue(release.wait(3))
                return {}
            raise ValueError("failed")

        def registered(*args, **kwargs):
            joined.wait(3)
            return wait(*args, **kwargs)

        poll = server.SharedPoll(build)
        with ThreadPoolExecutor(3) as pool, patch.object(server, "wait", registered):
            first = pool.submit(poll.get)
            self.assertTrue(started.wait(2))
            others = [pool.submit(poll.get) for _ in range(2)]
            joined.wait(3)
            release.set()
            first.result(2)
            for future in others:
                with self.assertRaisesRegex(ValueError, "failed"):
                    future.result(2)
        poll.build = lambda: {"ok": True}
        self.assertTrue(json.loads(poll.get())["ok"])

    def test_timeout_checks_logical_meeting(self):
        current = "physical"
        release, checked = threading.Event(), threading.Event()

        def identity():
            checked.set()
            return current

        def build():
            self.assertTrue(release.wait(3))
            return {"transcript": {"meeting_id": current}}

        poll = server.SharedPoll(build, identity)
        release.set()
        old = poll.get()
        release.clear()
        self.assertEqual(poll.get(timeout=0), old)
        current = "logical"
        checked.clear()
        with ThreadPoolExecutor(1) as pool:
            fresh = pool.submit(poll.get, 0)
            self.assertTrue(checked.wait(2))
            release.set()
            self.assertEqual(json.loads(fresh.result(2))["transcript"]["meeting_id"], current)

    def test_calendar_decides_before_time_fallback_binds(self):
        started, release = threading.Event(), threading.Event()
        at = "2026-09-29T10:00:00+02:00"
        live = {"meeting_id": "call", "meeting": "Zoom", "started_at": at}
        tentative = {"id": "tentative", "starts_at": at, "items": [], "title": "Tentative"}
        actual = {**tentative, "id": "actual", "title_aliases": ["Pilot review"],
                  "starts_at": "2026-09-29T10:30:00+02:00"}

        def read(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(3))
            event = {"summary": "Pilot review", "start": {"dateTime": at},
                     "end": {"dateTime": "2026-09-29T11:00:00+02:00"}}
            return SimpleNamespace(returncode=0, stdout=json.dumps({"items": [event]}))

        with tempfile.TemporaryDirectory() as root, patch("calendar_meetings.run_gws", side_effect=read) as run:
            config = Path(root) / "plans.json"
            config.write_text(json.dumps({"version": 1, "plans": [tentative, actual]}))
            calendar = CalendarMeetings(executable="fake")
            plans = CallPlans(config, Path(root) / "state.json", calendar=calendar)
            self.assertIsNone(plans.snapshot(live))
            self.assertTrue(started.wait(2))
            self.assertIsNone(plans.snapshot(live))
            self.assertFalse(plans.state_path.exists())
            release.set()
            calendar.for_day(datetime.fromisoformat(at).astimezone().date())
            self.assertEqual(plans.snapshot(live)["id"], "actual")
            run.assert_called_once()

    def test_failed_calendar_still_leaves_the_time_fallback(self):
        at = "2026-09-29T10:00:00+02:00"
        live = {"meeting_id": "call", "meeting": "Zoom", "started_at": at}
        plan = {"id": "planned", "starts_at": at, "items": [], "title": "Planned"}
        failed = SimpleNamespace(returncode=1, stdout="")
        with tempfile.TemporaryDirectory() as root, patch("calendar_meetings.run_gws", return_value=failed):
            config = Path(root) / "plans.json"
            config.write_text(json.dumps({"version": 1, "plans": [plan]}))
            plans = CallPlans(config, Path(root) / "state.json", calendar=CalendarMeetings(executable="fake"))
            deadline = time.monotonic() + 3
            while (found := plans.snapshot(live)) is None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(found["id"], "planned")

    @unittest.skipUnless(os.name == "posix", "POSIX process groups")
    def test_timeout_kills_child(self):
        import fcntl
        # The child alone holds this lock. Even an unreaped zombie has released it.
        child = """import fcntl, sys, time
f = open(sys.argv[1], 'w')
fcntl.flock(f, fcntl.LOCK_EX)
f.write('ready')
f.flush()
time.sleep(10)"""
        parent = "import subprocess, sys; subprocess.run([sys.executable, '-c', sys.argv[1], sys.argv[2]])"
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root) / "child"
            with self.assertRaises(subprocess.TimeoutExpired):
                run_gws([sys.executable, "-c", parent, child, str(marker)], timeout=0.5)
            with marker.open() as stream:
                self.assertEqual(stream.read(), "ready")
                deadline = time.monotonic() + 1
                while True:
                    try:
                        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            self.fail("child still holds its lock after timeout")
                        time.sleep(0.01)
