import http.client
import json
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import server
from ai_providers import AIService
from first_run import AIReadiness
from test_ai_providers import FakeAdapter


class AISettingsAPITests(unittest.TestCase):
    def test_list_options_save_choice_and_reject_unoffered(self):
        with tempfile.TemporaryDirectory() as directory:
            service = AIService(Path(directory) / "config.json", {}, adapters=[FakeAdapter()])
            with patch.object(server, "AI", service), patch.object(server, "AI_READINESS", AIReadiness(service)):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
                threading.Thread(target=httpd.serve_forever, daemon=True).start()

                def call(method, path, payload=None, origin=None):
                    connection = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
                    headers = {"Content-Type": "application/json", **({"Origin": origin} if origin else {})}
                    connection.request(method, path, None if payload is None else json.dumps(payload), headers)
                    response = connection.getresponse()
                    raw = response.read()
                    result = response.status, json.loads(raw) if "json" in (response.getheader("Content-Type") or "") else raw
                    connection.close()
                    return result
                try:
                    status, body = call("GET", "/api/ai")
                    self.assertEqual(status, 200)
                    self.assertEqual(body["providers"], [{"provider": "fake", "label": "Fake"}])
                    self.assertEqual(body["purposes"]["live_analysis"]["state"], "needs_choice")
                    self.assertEqual(body["choice"]["state"], "needs_choice")
                    status, body = call("GET", "/api/ai/options?provider=fake")
                    self.assertEqual([m["id"] for m in body["options"]["models"]], ["m1", "m2", "m3"])
                    choice = {"provider": "fake", "model": "m1", "effort": "y", "speed": "quick"}
                    self.assertEqual(call("POST", "/api/ai/choice", {"choice": choice}, "https://example.test")[0], 403)
                    status, body = call("POST", "/api/ai/choice", {"choice": choice})
                    self.assertEqual((status, body["status"]["state"]), (200, "ready"))
                    status, body = call("POST", "/api/ai/choice", {"choice": {**choice, "model": "absent"}})
                    self.assertEqual(status, 400)
                    self.assertIn("absent", body["error"])
                    body = call("GET", "/api/ai")[1]
                    self.assertEqual(body["choice"]["choice"], choice)
                    self.assertEqual({p["choice"]["model"] for p in body["purposes"].values()}, {"m1"})
                    call("POST", "/api/getting-started/check-ai", {})
                    self.assertNotEqual(call("GET", "/api/ai")[1]["check"]["purposes"]["live_analysis"]["state"], "unchecked")
                    call("POST", "/api/ai/choice", {"choice": {**choice, "speed": "standard"}})
                    # a changed choice is never shown with the old check result
                    self.assertEqual(call("GET", "/api/ai")[1]["check"]["purposes"]["live_analysis"]["state"], "unchecked")
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_sign_in_endpoint_starts_once_and_rejects_unknown_providers(self):
        from ai_providers import SignIns
        import ai_providers
        adapter = FakeAdapter("unavailable")
        adapter.sign_in_command = lambda: ["/x/fake", "login"]
        release = threading.Event()

        class Process:
            pid = 4242

            def wait(self, timeout=None):
                release.wait(5)
                return 1  # the person closed the sign-in

        with tempfile.TemporaryDirectory() as directory:
            service = AIService(Path(directory) / "config.json", {}, adapters=[adapter])
            with patch.object(server, "AI", service), patch.object(server, "AI_READINESS", AIReadiness(service)), \
                    patch.object(server, "SIGN_INS", SignIns(service, directory)), \
                    patch.object(ai_providers.subprocess, "Popen", return_value=Process()) as popen:
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
                threading.Thread(target=httpd.serve_forever, daemon=True).start()

                def post(payload):
                    connection = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
                    connection.request("POST", "/api/ai/sign-in", json.dumps(payload), {"Content-Type": "application/json"})
                    response = connection.getresponse()
                    result = response.status, json.loads(response.read())
                    connection.close()
                    return result
                try:
                    status, body = post({"provider": "fake"})
                    self.assertEqual((status, body["sign_in"]["running"]), (200, ["fake"]))
                    self.assertEqual(post({"provider": "fake"})[0], 409)
                    self.assertEqual(post({"provider": "nobody"})[0], 400)
                    self.assertEqual(popen.call_count, 1)
                    release.set()
                    for _ in range(100):
                        if not server.SIGN_INS.state()["running"]:
                            break
                        time.sleep(0.05)
                    self.assertEqual(server.SIGN_INS.state()["failed"], {"fake": "exit 1"})
                finally:
                    release.set()
                    httpd.shutdown()
                    httpd.server_close()

    def test_recorder_runs_an_api_key_provider_through_the_app(self):  # MEETONTRACK-252
        from http.server import BaseHTTPRequestHandler
        from ai_providers import ApiKeyAdapter
        from test_ai_providers import MemoryStore
        seen = []

        class Provider(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def reply(self, payload):
                body = json.dumps(payload).encode(); self.send_response(200); self.end_headers(); self.wfile.write(body)
            def do_GET(self):
                self.reply({"data": [{"id": "chat-a"}]})
            def do_POST(self):
                seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.reply({"model": "chat-a", "choices": [{"message": {"content": "## Summary"}}]})
        upstream = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        api = ApiKeyAdapter("demo", "Demo", f"http://127.0.0.1:{upstream.server_port}/v1", MemoryStore())
        api.set_key("k")
        with tempfile.TemporaryDirectory() as directory:
            service = AIService(Path(directory) / "config.json", {}, adapters=[api, FakeAdapter()])
            with patch.object(server, "AI", service), patch.object(server, "AI_READINESS", AIReadiness(service)):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
                threading.Thread(target=httpd.serve_forever, daemon=True).start()

                def post(path, payload):
                    connection = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
                    connection.request("POST", path, json.dumps(payload), {"Content-Type": "application/json"})
                    response = connection.getresponse()
                    result = response.status, json.loads(response.read())
                    connection.close()
                    return result
                try:
                    post("/api/ai/choice", {"choice": {"provider": "demo", "model": "chat-a", "effort": "", "speed": ""}})
                    status, body = post("/api/ai/recorder", {"system": "Write the memo.", "prompt": "Transcript"})
                    self.assertEqual((status, body["text"], body["model"]), (200, "## Summary", "chat-a"))
                    self.assertEqual(seen[-1]["messages"][0], {"role": "system", "content": "Write the memo."})
                    self.assertEqual(post("/api/ai/recorder", {"system": "", "prompt": " "})[0], 400)
                    post("/api/ai/choice", {"choice": {"provider": "fake", "model": "m1", "effort": "y", "speed": "quick"}})
                    self.assertEqual(post("/api/ai/recorder", {"system": "", "prompt": "x"})[0], 400)  # the recorder runs it
                finally:
                    httpd.shutdown(); httpd.server_close(); upstream.shutdown(); upstream.server_close()

    def test_swift_recorder_serves_every_api_key_provider(self):  # MEETONTRACK-252
        import re
        from ai_providers import API_PROVIDERS
        swift = (Path(server.__file__).parents[2] / "capture/Sources/meetingcopilot/Summary/AIChoice.swift").read_text()
        listed = re.search(r"static let served: Set<String> = \[([^\]]*)\]", swift).group(1)
        self.assertEqual(set(re.findall(r'"([^"]+)"', listed)), {p[0] for p in API_PROVIDERS} | {"custom"})

    def test_panel_shows_the_check_snapshot_for_the_saved_choice(self):
        source = (Path(server.__file__).parent / "getting-started.js").read_text(encoding="utf-8")
        self.assertIn("checked = (aiState.check?.purposes || {})[purpose]", source)
        self.assertIn("const payload = {choice: draft}", source)
        self.assertIn("if (windowsRecorder) payload.windows_recorder = true", source)
        self.assertIn('await api("/api/ai/choice", payload); await loadAI(true);', source)
        self.assertIn("if (aiState.check) current.ai = aiState.check;", source)
        self.assertNotIn("drafts[", source)  # one choice, no per-task rows
        for purpose in server.AI.PURPOSES:  # every task has a label, or its readiness never shows
            self.assertRegex(source, rf"\b{purpose}: \[")


if __name__ == "__main__":
    unittest.main()
