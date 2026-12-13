import os
import select
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import signal
import threading
import unittest
from unittest.mock import MagicMock, patch

import server


class ParentWatchTests(unittest.TestCase):
    def test_stdin_eof_stops_the_server_like_ctrl_c(self):
        # The app holds the write end of stdin; EOF means it is gone.
        read, write = os.pipe()
        os.write(write, b"noise")
        os.close(write)
        try:
            with patch.object(server.os, "kill") as kill:
                server.watch_parent(read).join(5)
        finally:
            os.close(read)
        kill.assert_called_once_with(server.os.getpid(), signal.SIGINT)

    @unittest.skipIf(os.name == "nt", "inherited SIGINT disposition is POSIX")
    def test_parent_eof_exits_with_inherited_sigint_ignored(self):
        # MEETONTRACK-240: wait for serve_forever before closing the parent's pipe.
        code = """import os, sys, server
sys.stdout = sys.stderr
server.ThreadingHTTPServer.service_actions = lambda self: os.write(1, b"ready")
server.main()
"""
        with tempfile.TemporaryDirectory() as home:
            config = Path(home) / ".config/meeting-copilot"
            config.mkdir(parents=True)
            for name in ("SESSION.md", "repos.json", "active-repos.json"):
                (config / name).write_text("{}")
            with subprocess.Popen([sys.executable, "-c", code, "--port", "0", "--no-open", "--exit-with-parent"],
                                  cwd=Path(server.__file__).parent, env={**os.environ, "HOME": home},
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_IGN)) as child:
                try:
                    self.assertTrue(select.select([child.stdout], [], [], 30)[0], "server did not start")
                    self.assertIn(b"ready", os.read(child.stdout.fileno(), 4096))
                    child.stdin.close()
                    self.assertEqual(child.wait(timeout=10), 0)
                finally:
                    child.kill()

    def test_a_server_stopped_while_the_app_holds_stdin_exits_cleanly(self):
        """MEETONTRACK-132: no "_enter_buffered_busy ... <stdin>" abort at interpreter shutdown."""
        code = "import time, server; server.watch_parent(); time.sleep(0.3)"
        with tempfile.TemporaryDirectory() as home:
            child = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                                     cwd=Path(server.__file__).parent, env={**os.environ, "HOME": home})
            try:
                # stdin stays open, as the app's pipe does while it stops the server.
                code = child.wait(60)
                stderr = child.stderr.read().decode(errors="replace")
            finally:
                child.kill()
                child.stdin.close()
                child.stderr.close()
        self.assertNotIn("Fatal Python error", stderr)
        self.assertEqual(code, 0, stderr[-2000:])

    @unittest.skipIf(os.name == "nt", "process groups are POSIX")
    def test_what_the_server_started_stops_with_it(self):
        """MEETONTRACK-114: a helper the server started does not outlive its shutdown."""
        code = ("import subprocess, server; assert server.own_process_group(); "
                "child = subprocess.Popen(['sleep', '60']); print(child.pid, flush=True); "
                "server.stop_process_group()")
        with tempfile.TemporaryDirectory() as home:
            result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                                    cwd=Path(server.__file__).parent, env={**os.environ, "HOME": home})
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        child = int(result.stdout.split()[-1])
        for _ in range(40):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            os.kill(child, signal.SIGKILL)
            self.fail("the helper outlived the server")

    def test_the_group_is_led_before_any_worker_starts(self):
        """MEETONTRACK-126: a helper a worker starts in the first moment is inside the group."""
        events = []

        class Server:
            def __init__(self, *args):
                events.append("bind")

            def serve_forever(self, **kwargs):
                raise KeyboardInterrupt

            def server_close(self):
                pass

        here = Path(server.__file__)
        with patch.object(server, "ThreadingHTTPServer", Server), \
                patch.object(server, "own_process_group", side_effect=lambda: events.append("group") or True), \
                patch.object(server.threading.Thread, "start", lambda thread: events.append(thread.name)), \
                patch.object(server, "watch_parent"), patch.object(server, "stop_process_group"), \
                patch.object(server, "TRANSCRIPT", MagicMock()), patch.object(server, "ARCHIVE", MagicMock()), \
                patch.object(server, "SESSION_FILE", here), patch.object(server, "MANIFEST_FILE", here), \
                patch.object(server, "ACTIVE_REPOS_FILE", here), \
                patch.object(sys, "argv", ["server", "--exit-with-parent", "--no-open"]):
            server.main()
        self.assertEqual(events[:2], ["bind", "group"])
        self.assertGreater(len(events), 2)  # the workers did start, after the group


if __name__ == "__main__":
    unittest.main()
