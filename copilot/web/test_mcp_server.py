import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import mcp_server
from archive import MeetingArchive

HERE = Path(__file__).resolve().parent


class MCPServerTests(unittest.TestCase):
    def test_off_by_default_every_tool_says_how_to_turn_it_on(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.json"
            self.assertFalse(mcp_server.enabled(config))
            config.write_text('{"ai_apps_read": "yes"}')
            self.assertFalse(mcp_server.enabled(config), "only a real true turns it on")
            config.write_text('{"ai_apps_read": true}')
            self.assertTrue(mcp_server.enabled(config))
        reply = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                   "params": {"name": "list_meetings", "arguments": {}}}, is_enabled=lambda: False)
        self.assertTrue(reply["result"]["isError"])
        self.assertIn("Let AI apps read your meetings", reply["result"]["content"][0]["text"])
        self.assertIsNone(mcp_server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertEqual(mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "nope"})["error"]["code"], -32601)

    def test_app_not_running_is_a_readable_tool_error(self):
        with patch.object(mcp_server, "base_url", lambda: "http://127.0.0.1:9"):
            reply = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                       "params": {"name": "list_meetings", "arguments": {}}}, is_enabled=lambda: True)
        self.assertEqual(reply["result"]["content"][0]["text"], mcp_server.NOT_RUNNING)

    def test_stdio_session_reads_meetings_through_the_app(self):
        import server
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config").mkdir()
            archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", root / "config")
            archive.sync_transcript({"meeting_id": "acme", "meeting": "Acme renewal", "status": "finished",
                                     "started_at": "2026-11-02T10:00:00Z", "updated_at": "2026-11-02T10:06:00Z",
                                     "segments": [{"timestamp": "2026-11-02T10:05:10Z", "speaker": "Anna",
                                                   "text": "Pricing goes up by ten percent."}]})
            home = root / "home"
            (home / ".config/meeting-copilot").mkdir(parents=True)
            (home / ".config/meeting-copilot/config.json").write_text('{"ai_apps_read": true}')
            with patch.object(server, "ARCHIVE", archive):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
                threading.Thread(target=httpd.serve_forever, daemon=True).start()
                (home / ".local/share/meeting-copilot").mkdir(parents=True)
                (home / ".local/share/meeting-copilot/server-port").write_text(str(httpd.server_port))
                messages = [
                    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                     "params": {"name": "list_meetings", "arguments": {"query": "pricing"}}},
                    {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                     "params": {"name": "get_transcript", "arguments": {"meeting_id": "acme"}}},
                    {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                     "params": {"name": "get_meeting", "arguments": {"meeting_id": "../etc"}}},
                ]
                try:
                    run = subprocess.run([sys.executable, str(HERE / "mcp_server.py")], cwd=directory,
                                         input="".join(json.dumps(m) + "\n" for m in messages),
                                         capture_output=True, text=True, timeout=30,
                                         env={**os.environ, "USERPROFILE": str(home)})
                finally:
                    httpd.shutdown()
                    httpd.server_close()
        replies = {r["id"]: r for r in map(json.loads, run.stdout.splitlines())}
        self.assertEqual(sorted(replies), [1, 2, 3, 4, 5], run.stderr)
        self.assertEqual(replies[1]["result"]["serverInfo"]["name"], "meetontrack")
        self.assertEqual({t["name"] for t in replies[2]["result"]["tools"]},
                         {"list_meetings", "get_meeting", "get_transcript", "ask"})
        self.assertEqual(json.loads(replies[3]["result"]["content"][0]["text"])[0]["meeting_id"], "acme")
        self.assertEqual(replies[4]["result"]["content"][0]["text"], "[05:10] Anna: Pricing goes up by ten percent.")
        self.assertTrue(replies[5]["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
