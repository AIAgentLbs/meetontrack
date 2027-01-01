"""Desktop cloud contract. The local handler and both HTTP transports run without sockets."""
import io
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cloud_sync
import cloud_usage
import test_final_after_next_call as fixture
from cloud_sync import request
from interface_preferences import interface_preferences, save_preferences


URL = "https://cloud.example.test"
TOKEN = "x" * 43
RELEASE = {"platform": "macos", "version": "1.2.3"}
DEVICE = {"device_code": "private", "user_code": "ABCD-EFGH", "verify_url": URL + "/connect?code=ABCD-EFGH",
          "interval": 3, "expires_in": 900}


def account(sync=True, transcription=True, until=None):
    return {"email": "fern@example.invalid", "workspace": "team",
            "plan": {"name": "personal", "active": True, "status": "active", "until": until, "seats": 1,
                     "cancel_at_period_end": False},
            "features": {"sync": sync, "transcription": transcription},
            "limits": {"storage_bytes": 1000000000, "transcription_seconds": 7200},
            "usage": {"storage_bytes": 1234, "transcription_seconds": 3600, "period_start": 1}}


class TokenFileTest(unittest.TestCase):
    @unittest.skipIf(cloud_sync.os.name == "nt", "DPAPI on Windows")
    def test_private_file_the_recorder_reads(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = cloud_sync.credentials(Path(tmp) / "config.json")
            store.set("[]")
            path = Path(tmp) / "keys/meetontrack_cloud"
            self.assertEqual((store.get(), path.stat().st_mode & 0o777), ("[]", 0o600))
            store.delete()
            store.delete()
            self.assertFalse(path.exists())


class CloudTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name) / "config.json"
        self.config.write_text('{"other":42}')
        self.archive = SimpleNamespace(reports_root=Path(tmp.name))
        self.cloud = cloud_sync.Cloud(self.config, self.archive, RELEASE)
        self.store = self.enterContext(patch("cloud_sync.credentials")).return_value
        self.store.get.side_effect = lambda: self.store.set.call_args.args[0]
        self.http = self.enterContext(patch("cloud_sync.request"))
        self.http.return_value = (200, account())

    def prefs(self):
        return interface_preferences(self.config)

    def connect(self, sync=False):
        result = self.cloud.begin({"url": URL, "token": TOKEN, "id": "test", "sync": sync}, pasted=True)
        self.assertEqual(result["state"], "connected")

    def post(self, path, **payload):
        import server
        body = json.dumps(payload).encode()
        raw = (f"POST /api/{path} HTTP/1.0\r\nHost: localhost:8000\r\nOrigin: http://localhost:8000\r\n"
               f"Content-Length: {len(body)}\r\n\r\n").encode() + body
        output = io.BytesIO()
        connection = SimpleNamespace(makefile=lambda *args: io.BytesIO(raw), sendall=output.write)
        with patch.object(server, "CLOUD", self.cloud), patch.object(server, "CAPTURE_CONFIG_FILE", self.config):
            server.Handler(connection, ("127.0.0.1", 1), SimpleNamespace(server_port=8000))
        return json.loads(output.getvalue().split(b"\r\n\r\n")[1])

    def test_device_to_connected_through_handler_and_offline_sign_out(self):
        self.http.side_effect = [(200, DEVICE), (428, {"error": "pending"}), (200, {"token": TOKEN}),
                                 (200, account()), OSError()]
        with patch("cloud_sync.socket.gethostname", return_value="a" * 100):
            view = self.post("cloud/device", id="a", url=URL)
        self.http.assert_called_once_with(URL, "/api/device", {"computer": "a" * 60})
        self.assertEqual(view, {"ok": True, "state": "pending", "interval": 3,
                                "user_code": DEVICE["user_code"], "verify_url": DEVICE["verify_url"]})
        self.assertEqual(self.post("cloud/poll", id="a")["state"], "pending")
        self.http.assert_called_with(URL, "/api/device/token", {"device_code": DEVICE["device_code"]})
        self.store.set.assert_not_called()
        self.assertEqual(self.post("cloud/poll", id="a")["state"], "connected")
        self.http.assert_called_with(URL, "/api/account", token=TOKEN)
        self.assertFalse(self.prefs()["cloud_sync"])
        self.assertNotIn(TOKEN, self.config.read_text())
        self.assertEqual(self.prefs()["cloud_status"]["usage"]["storage_bytes"], 1234)
        self.assertFalse(self.post("preferences", cloud_status={})["ok"])
        self.assertTrue(self.post("preferences", cloud_sync=True)["ok"])
        self.assertIn("cloud_since", self.prefs())
        self.assertTrue(self.post("cloud/refresh")["ok"])
        self.assertEqual(self.cloud.next_refresh, 0)
        self.assertTrue(self.post("cloud/sign-out")["ok"])
        self.http.assert_called_with(URL, "/api/sign-out", {}, TOKEN)
        self.store.delete.assert_called_once()
        self.assertEqual(json.loads(self.config.read_text()), {"other": 42, "cloud_sync": False})

    def test_denied_expired_cancel_and_restart_leave_no_credentials(self):
        for status, expected in ((403, "denied"), (410, "expired")):
            self.http.side_effect = [(200, DEVICE), (status, {})]
            self.cloud.begin({"id": "a", "url": URL})
            self.assertEqual(self.cloud.poll("a")["state"], expected)
        self.http.side_effect = None
        self.http.return_value = (200, DEVICE)
        self.cloud.begin({"id": "a", "url": URL})
        self.assertEqual(cloud_sync.Cloud(self.config, self.archive, RELEASE).poll("a")["state"], "expired")
        self.post("cloud/cancel", id="a")
        self.assertEqual(self.cloud.poll("a")["state"], "expired")
        self.http.return_value = (200, dict(DEVICE, expires_in=0))
        self.cloud.begin({"id": "b", "url": URL})
        self.assertEqual(self.cloud.poll("b")["state"], "expired")
        self.assertEqual(self.prefs(), {})
        self.store.set.assert_not_called()

    def test_cancel_during_approval_revokes_late_token(self):
        self.http.return_value = (200, DEVICE)
        self.cloud.begin({"id": "a", "url": URL})

        def approve(url, path, *args, **kwargs):
            if path == "/api/device/token":
                self.cloud.cancel("a")
                return 200, {"token": TOKEN}
            return 200, account()

        self.http.side_effect = approve
        self.assertEqual(self.post("cloud/poll", id="a")["state"], "failed")
        self.http.assert_called_with(URL, "/api/sign-out", {}, TOKEN)
        self.store.set.assert_not_called()
        self.assertEqual(self.prefs(), {})

    def test_default_address_does_not_open_a_different_origin(self):
        self.http.return_value = (200, DEVICE)
        self.assertEqual(self.post("cloud/device", id="a")["state"], "failed")
        self.assertEqual(self.http.call_args.args[0], "https://cloud.meetontrack.com")
        for bad in ("http://example.test", "https://name@example.test", "https://example.test/path"):
            with self.assertRaises(ValueError):
                cloud_sync.connection(bad)

    def test_refresh_and_analytics_only_use_the_bound_server(self):
        self.connect()
        self.http.reset_mock()
        save_preferences(self.config, {"cloud_account": dict(self.prefs()["cloud_account"], url=URL + ".invalid")})
        self.cloud.refresh()
        self.cloud.usage.flush(self.cloud.send_events)
        self.cloud.sign_out()
        self.http.assert_not_called()

    def test_only_active_plans_can_run_out_of_hours(self):
        data = account(transcription=False)
        data["usage"]["transcription_seconds"] = data["limits"]["transcription_seconds"]
        self.assertEqual(cloud_sync.account_info(URL, data)[1]["reason"], "hours_used")
        data["plan"]["active"] = False
        self.assertEqual(cloud_sync.account_info(URL, data)[1]["reason"], "plan_inactive")

    def test_features_are_independent_offline_until_expiry_and_401(self):
        until = int(time.time()) + 500
        self.http.return_value = (200, account(False, True, until))
        self.connect(True)
        self.assertTrue(self.prefs()["cloud_sync"])
        status = self.prefs()["cloud_status"]
        self.assertEqual(status["features"], {"sync": False, "transcription": True})
        self.http.side_effect = OSError()
        self.cloud.refresh()
        self.assertEqual(self.prefs()["cloud_status"], status)
        with patch("cloud_sync.time.time", return_value=until):
            self.cloud.refresh()
        self.assertFalse(self.prefs()["cloud_status"]["features"]["transcription"])
        self.http.side_effect = None
        self.http.return_value = (200, account(True, False))
        self.cloud.refresh()
        self.assertEqual(self.prefs()["cloud_status"]["features"], {"sync": True, "transcription": False})
        self.http.return_value = (401, {})
        self.cloud.refresh()
        self.assertEqual(self.prefs()["cloud_status"]["reason"], "expired")
        self.assertFalse(any(self.prefs()["cloud_status"]["features"].values()))
        self.http.return_value = (200, account())
        self.connect()
        self.assertFalse(self.prefs()["cloud_sync"])

    def test_sign_out_wins_over_in_flight_refresh(self):
        self.connect()
        def sign_out(url, path, *args, **kwargs):
            if path == "/api/account":
                self.cloud.sign_out()
            return 200, account()
        self.http.side_effect = sign_out
        self.cloud.refresh()
        self.assertEqual(self.prefs(), {"cloud_sync": False})

    def test_startup_six_hour_refresh_and_three_minute_batches(self):
        self.connect()
        restarted = cloud_sync.Cloud(self.config, self.archive, RELEASE)
        stop = threading.Event()
        now = 0
        sent = []

        def respond(url, path, *args, **kwargs):
            sent.append((now, path))
            return (200, account()) if path == "/api/account" else (204, {})

        def advance(seconds):
            nonlocal now
            now += seconds
            if now > 21600:
                stop.set()
            elif now <= 360:
                restarted.usage.record("question_asked")

        self.http.side_effect = respond
        with patch("cloud_sync.time.monotonic", side_effect=lambda: now), patch.object(restarted.wake, "wait", advance):
            restarted.loop(stop)
        self.assertEqual(sent, [(0, "/api/account"), (180, "/api/events"), (360, "/api/events"),
                                (21600, "/api/account")])

    def test_no_account_or_opt_out_never_sends_events(self):
        for name in cloud_usage.EVENTS:
            self.cloud.usage.record(name)
        self.cloud.refresh()
        self.cloud.usage.flush(self.cloud.send_events)
        self.http.assert_not_called()
        self.cloud.preferences({"usage_analytics": False})
        self.connect()
        self.http.reset_mock()
        self.cloud.usage.record("report_ready")
        self.cloud.usage.flush(self.cloud.send_events)
        self.cloud.preferences({"usage_analytics": True})
        self.cloud.usage.record("report_ready")
        self.cloud.preferences({"usage_analytics": False})
        self.cloud.preferences({"usage_analytics": True})
        self.cloud.usage.flush(self.cloud.send_events)
        self.http.assert_not_called()

    def test_usage_exact_wire_allowlist_and_never_any_meeting_data(self):
        self.connect()
        self.cloud.usage.clear()
        with patch("cloud_usage.time.time", return_value=100):
            for private in ("A meeting title", "Fern Example", "fern@example.invalid", "/private/file",
                            "an arbitrary question", "valid_but_private_code"):
                self.cloud.usage.record(private)
                self.cloud.usage.record("error", private)
                self.cloud.usage.record("question_asked", private)
            self.cloud.usage.record("error", "ai_choice")
        with patch("cloud_sync.request", request), patch("cloud_sync.connection") as transport:
            conn = transport.return_value
            conn.getresponse.return_value.status = 204
            self.cloud.usage.flush(self.cloud.send_events)
            transport.assert_called_once_with(URL)
            self.assertEqual(conn.request.call_args.args, ("POST", "/api/events"))
            self.assertEqual(json.loads(conn.request.call_args.kwargs["body"]),
                             {"events": [{"name": "question_asked", "at": 100}] * 6 +
                              [{"name": "error", "code": "ai_choice", "at": 100}],
                              "version": "1.2.3", "platform": "mac"})

    def test_opt_out_drops_batch_even_while_keychain_is_open(self):
        self.connect()
        self.http.reset_mock()
        def unlock():
            self.cloud.preferences({"usage_analytics": False})
            self.cloud.preferences({"usage_analytics": True})
            return self.store.set.call_args.args[0]
        self.store.get.side_effect = unlock
        self.cloud.usage.flush(self.cloud.send_events)
        self.http.assert_not_called()

    def test_events_are_bounded_and_failures_are_discarded(self):
        self.connect()
        self.http.reset_mock()
        self.http.side_effect = OSError()
        for _ in range(60):
            self.cloud.usage.record("app_started")
        self.cloud.usage.flush(self.cloud.send_events)
        self.cloud.usage.flush(self.cloud.send_events)
        self.http.assert_called_once()
        events = self.http.call_args.args[2]["events"]
        self.assertEqual(len(events), 50)
        self.assertEqual(events[0]["name"], "signed_in")


class UploadTest(unittest.TestCase):
    mid = "FIRST-CALL"

    def setUp(self):
        case = self.case = fixture.FinalTranscriptAfterNextCallTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.next_call_ends()
        self.archive = case.archive
        self.config = case.config / "config.json"
        self.config.write_text('{"other":42}')
        self.cloud = cloud_sync.Cloud(self.config, self.archive, RELEASE)
        self.marker = self.archive.reports_root / self.mid / "cloud.json"
        self.store = self.enterContext(patch("cloud_sync.credentials")).return_value
        self.send = self.enterContext(patch("cloud_sync.upload", return_value=201))
        self.http = self.enterContext(patch("cloud_sync.request", return_value=(200, account())))
        self.cloud.begin({"id": "a", "url": URL, "token": TOKEN}, pasted=True)
        self.store.get.return_value = self.store.set.call_args.args[0]
        self.archive.after_report = self.cloud.schedule
        self.archive.after.pause = 0
        case.finalize()
        self.assertTrue(self.marker.with_name("index.html").exists())
        self.cloud.sync(self.mid)
        self.send.assert_not_called()
        with patch("interface_preferences.time.time", return_value=case.start.timestamp()):
            self.cloud.preferences({"cloud_sync": True})

    def saved(self):
        return json.loads(self.marker.read_text())

    def test_only_new_finished_meetings_leave_the_device(self):
        self.cloud.sync(self.mid)
        self.assertEqual(self.saved()["status"], "uploaded")
        self.send.assert_called_once()
        files = dict(self.send.call_args.args[-1])
        self.assertIn(b"Final goodbye", files["transcript.txt"])
        self.assertEqual(files["audio-0.m4a"], self.case.first / "audio.m4a")
        self.assertEqual(files["seconds"], b"3650")
        self.assertEqual(files["started_at"], fixture.iso(self.case.start).encode())
        self.assertRegex(files["digest"], rb"^[a-f0-9]{64}$")
        self.assertEqual(json.loads(self.config.read_text())["other"], 42)
        self.assertNotIn(TOKEN, self.config.read_text())
        self.cloud.preferences({"cloud_sync": False})
        self.cloud.preferences({"cloud_sync": True})
        self.marker.unlink()
        self.cloud.sync(self.mid)
        self.send.assert_called_once()

    def test_capture_diagnostics_keep_the_saved_report_rewrite_and_pending_upload(self):
        rewrite = {"source_signature": self.archive.source_signature(self.archive.detail(self.mid)),
                   "points": ["Saved rewrite"]}
        (self.archive.archive_root / self.mid / "library.json").write_text(json.dumps({"rewrite": rewrite}))
        path = self.case.first / "meta.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "capture_problems": ["mic_not_recorded"]}))
        detail = self.archive.report_detail(self.mid)
        self.assertEqual(detail["capture_problems"], ["mic_not_recorded"])
        detail["report"]["mail_status"] = "failed"
        self.assertFalse(self.archive.needs_report(self.mid, detail))
        self.assertEqual(self.archive.detail(self.mid)["overview"]["points"], rewrite["points"])
        self.cloud.sync(self.mid)
        self.send.assert_called_once()

    def test_legacy_html_is_never_uploaded_with_different_speaker_names(self):
        frames = [{"meeting_id": self.mid, "id": str(i), "participant_platform": "zoom",
                   "participant_labels": ["Lina Mossvale."]} for i in range(2)]
        self.archive.frames_provider = lambda: frames
        detail = self.archive.report_detail(self.mid)
        report = detail["report"]
        report.pop("raw_signature", None)
        report.update(mail_status="sent", source_signature=self.archive.source_signature(dict(detail, frames=frames)))
        self.marker.with_name("report.json").write_text(json.dumps(report))
        self.assertFalse(self.archive.needs_report(self.mid))
        self.cloud.sync(self.mid)
        self.send.assert_not_called()

    def test_changed_report_and_transcript_replace_but_identical_content_skips(self):
        self.cloud.sync(self.mid)
        self.cloud.sync(self.mid)
        self.send.assert_called_once()
        self.marker.with_name("index.html").write_text("Edited HTML")
        self.cloud.sync(self.mid)
        self.case.write_final([{"speaker": "me", "start_ms": 0, "end_ms": 1000, "text": "Updated"}])
        self.case.finalize()
        self.cloud.sync(self.mid)
        fields = [dict(call.args[-1]) for call in self.send.call_args_list]
        self.assertEqual(len({f["digest"] for f in fields}), 3)
        self.assertIn(b"Updated", fields[-1]["transcript.txt"])

    def test_deleted_meeting_is_silent_and_final_even_after_rebuild_or_restart(self):
        self.cloud.pending.clear()
        self.send.return_value = 410
        self.cloud.sync(self.mid)
        self.assertFalse(self.saved().get("status"))
        self.assertFalse(self.cloud.pending)
        self.marker.with_name("index.html").write_text("Rebuilt")
        restarted = cloud_sync.Cloud(self.config, self.archive, RELEASE)
        restarted.restore()
        self.assertFalse(restarted.pending)
        restarted.sync(self.mid)
        self.send.assert_called_once()

    def test_hold_blocks_finalization_restart_retry_and_last_moment_upload(self):
        import server
        self.cloud.pending.clear()
        self.archive.after.hold(self.mid)
        self.case.write_final([{"speaker": "me", "start_ms": 0, "end_ms": 1000, "text": "Updated"}])
        self.case.finalize()
        self.cloud.restore()
        self.assertNotIn(self.mid, self.cloud.pending)
        self.cloud.sync(self.mid)
        self.send.assert_not_called()
        with patch.object(server, "ARCHIVE", self.archive), patch.object(server, "CLOUD", self.cloud):
            server.after_action("/api/after/send", self.mid, {})
        self.assertIn(self.mid, self.cloud.pending)
        self.cloud.pending.clear()
        self.send.return_value = 503
        self.cloud.sync(self.mid)
        self.assertIn(self.mid, self.cloud.pending)
        self.archive.after.hold(self.mid)
        self.cloud.sync(self.mid)
        self.send.assert_called_once()
        self.archive.after.send_now(self.mid)

        def unlock():
            self.archive.after.hold(self.mid)
            return self.store.get.return_value

        self.store.get.side_effect = unlock
        self.cloud.sync(self.mid)
        self.send.assert_called_once()

    def test_cloud_waits_for_preview_and_rechecks_hold_before_text_fallback(self):
        after = self.archive.after
        after.pause = 30
        self.cloud.pending.clear()
        self.cloud.schedule(self.mid)
        self.assertGreater(self.cloud.pending[self.mid], time.monotonic())
        self.cloud.sync(self.mid)
        self.send.assert_not_called()
        after.send_now(self.mid)
        self.send.return_value = 413
        digest = cloud_sync.digest

        def hold_before_fallback(files):
            if "audio-0.m4a" not in files:
                after.hold(self.mid)
            return digest(files)

        with patch("cloud_sync.digest", hold_before_fallback):
            self.cloud.sync(self.mid)
        self.send.assert_called_once()
        self.assertFalse(self.saved().get("status"))

    def test_cloud_remains_in_flight_when_ordinary_delivery_finishes(self):
        after = self.archive.after

        def deliver():
            after.begin_send(self.mid, None)
            after.end_send(self.mid)

        def upload(*args):
            worker = threading.Thread(target=deliver)
            worker.start()
            worker.join()
            with self.assertRaisesRegex(ValueError, "sending"):
                after.hold(self.mid)
            return 201

        self.send.side_effect = upload
        self.cloud.sync(self.mid)
        self.send.assert_called_once()
        after.hold(self.mid)

    def test_audio_stays_local_after_413_until_space_returns(self):
        full = account()
        full["limits"]["storage_bytes"] = full["usage"]["storage_bytes"]
        self.http.return_value = (200, full)
        self.cloud.refresh()
        self.cloud.pending.clear()
        self.send.side_effect = [413, 201, 200]
        self.cloud.sync(self.mid)
        self.cloud.sync(self.mid)
        self.assertEqual(self.saved()["status"], "audio_local")
        first, second = [dict(call.args[-1]) for call in self.send.call_args_list]
        self.assertIn("audio-0.m4a", first)
        self.assertNotIn("audio-0.m4a", second)
        self.assertNotEqual(first["digest"], second["digest"])
        self.assertTrue(first["audio-0.m4a"].exists())
        self.assertIn("audio_local", [m.get("cloud_status") for m in self.archive.list_meetings()])
        self.cloud.refresh()
        self.assertFalse(self.cloud.pending)
        self.http.return_value = (200, account())
        self.cloud.refresh()
        self.assertIn(self.mid, self.cloud.pending)
        self.cloud.sync(self.mid)
        self.assertIn("audio-0.m4a", dict(self.send.call_args.args[-1]))
        self.assertEqual(self.saved()["status"], "uploaded")

    def test_busy_workspace_retries_with_backoff(self):
        self.cloud.pending.clear()
        self.send.side_effect = [409, 200]
        self.cloud.sync(self.mid)
        self.assertGreater(self.cloud.pending.get(self.mid, 0), time.monotonic())
        self.assertGreater(self.saved()["retry_at"], time.time())
        self.cloud.sync(self.mid)
        self.assertEqual(self.saved()["status"], "uploaded")

    def test_402_restart_waiting_and_renewal(self):
        self.send.return_value = 402
        self.cloud.sync(self.mid)
        self.assertEqual(self.saved()["status"], "waiting")
        self.assertEqual(self.cloud.next_refresh, 0)
        self.http.return_value = (200, account(sync=False))
        self.cloud.refresh()
        restarted = cloud_sync.Cloud(self.config, self.archive, RELEASE)
        restarted.restore()
        self.assertIn(self.mid, restarted.pending)
        restarted.pending.clear()
        restarted.sync(self.mid)
        self.send.assert_called_once()
        self.http.return_value = (200, account())
        restarted.refresh()
        self.assertIn(self.mid, restarted.pending)
        self.send.return_value = 200
        restarted.sync(self.mid)
        self.assertEqual(self.saved()["status"], "uploaded")

    def test_401_refresh_and_stop(self):
        self.send.return_value = 401
        self.cloud.sync(self.mid)
        self.assertEqual(self.cloud.next_refresh, 0)
        self.http.return_value = (401, {})
        self.cloud.refresh()
        self.http.assert_called_with(URL, "/api/account", token=TOKEN)
        self.cloud.sync(self.mid)
        self.send.assert_called_once()
        self.assertEqual(self.saved()["status"], "expired")

    def test_backoff_survives_restart(self):
        self.send.side_effect = [OSError(), 503, 200]
        self.cloud.sync(self.mid)
        first = self.saved()["delay"]
        restarted = cloud_sync.Cloud(self.config, self.archive, RELEASE)
        restarted.restore()
        self.assertGreater(restarted.pending[self.mid], time.monotonic())
        restarted.sync(self.mid)
        self.assertGreater(self.saved()["delay"], first)
        restarted.sync(self.mid)
        self.assertEqual(self.saved()["status"], "uploaded")

    def test_single_worker_allows_report_edits_and_rechecks_opt_in_before_fallback(self):
        def upload(*args):
            self.assertTrue(self.archive.report_gate(self.mid).acquire(blocking=False))
            self.archive.report_gate(self.mid).release()
            self.cloud.preferences({"cloud_sync": False})
            return 413
        self.send.side_effect = upload
        self.cloud.sync(self.mid)
        self.send.assert_called_once()
        self.assertEqual(self.saved()["status"], "full")

    def test_worker_serializes_and_coalesces_new_jobs(self):
        stop = threading.Event()
        self.cloud.pending.clear()
        self.cloud.schedule("a")
        seen = []

        def run(mid):
            seen.append(mid)
            if mid == "a":
                self.cloud.schedule("b")
                self.cloud.schedule("b")
                seen.append("a finished")
            else:
                stop.set()

        with patch.object(self.cloud, "sync", run), patch.object(self.cloud, "restore"):
            self.cloud.uploads(stop)
        self.assertEqual(seen, ["a", "a finished", "b"])
        self.assertFalse(self.cloud.pending)


class TransportTest(unittest.TestCase):
    def test_server_rejects_deleted_meeting_before_body_finishes(self):
        conn = Mock()
        conn.request.side_effect = BrokenPipeError()
        conn.getresponse.return_value.status = 410
        with patch("cloud_sync.connection", return_value=conn):
            self.assertEqual(cloud_sync.upload(URL, TOKEN, "m", [("audio-0.wav", b"sound")]), 410)

    def test_metadata_is_sent_as_form_data_and_not_as_files(self):
        conn = Mock()
        conn.getresponse.return_value.status = 201
        fields = {"title": b"Title", "digest": b"f" * 64, "started_at": b"2026-10-22T00:00:00Z",
                  "seconds": b"60", "index.html": b"<html>"}
        with patch("cloud_sync.connection", return_value=conn):
            self.assertEqual(cloud_sync.upload(URL, TOKEN, "m", fields.items()), 201)
        header = conn.request.call_args.kwargs["headers"]
        wire = b"".join(conn.request.call_args.kwargs["body"])
        self.assertEqual(int(header["Content-Length"]), len(wire))
        self.assertEqual(header["Authorization"], "Bearer " + TOKEN)
        for key in ("title", "digest", "started_at", "seconds"):
            self.assertIn(f'name="{key}"\r\n\r\n'.encode() + fields[key], wire)
        self.assertIn(b'filename="index.html"', wire)
