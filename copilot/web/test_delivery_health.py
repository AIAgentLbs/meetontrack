"""Synthetic, offline delivery checks: no real mail, uploads or report data."""

import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from archive import MeetingArchive
from delivery_health import DeliveryHealth


class DeliveryHealthTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.reports = self.root / "reports"
        self.reports.mkdir()
        self.state = self.root / "config" / "delivery-health.json"
        self.monitor = DeliveryHealth(self.reports, self.state)
        self.now = datetime(2026, 10, 2, 12, tzinfo=timezone.utc)
        self.settings = {"drive_folder_id": "folder", "email_to": "synthetic@example.test",
                         "telegram_account": "test", "telegram_config": "/synthetic/config"}
        self.report = {"generated_at": (self.now - timedelta(hours=1)).isoformat(),
                       "drive_status": "uploaded", "mail_status": "sent", "telegram_status": "sent",
                       "drive_folder_url": "https://drive.google.com/drive/folders/folder",
                       "drive_html_url": "https://drive.google.com/file/d/html/view",
                       "drive_pdf_url": "https://drive.google.com/file/d/pdf/view"}
        self.save()

    def save(self, meeting="test"):
        path = self.reports / meeting / "report.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(self.report), encoding="utf-8")

    def refresh(self, offset=0):
        return self.monitor.refresh(self.settings, now=self.now + timedelta(minutes=offset))

    def test_healthy_and_unconfigured_channels_are_silent(self):
        self.assertEqual(self.refresh()["notifications"], [])
        self.assertEqual(self.refresh(60)["notifications"], [])
        health = self.monitor.refresh({}, now=self.now)
        self.assertEqual(health["state"], "not_configured")
        self.assertEqual(health["notifications"], [])

    def test_each_channel_is_independently_monitored_without_email(self):
        self.settings.pop("email_to")
        self.report.update(drive_status="failed", telegram_status="auth_required")
        self.save()
        health = self.refresh()
        self.assertEqual(health["issue_count"], 2)
        self.assertEqual(health["channels"]["gmail"]["state"], "not_configured")
        self.assertEqual({e["channel"] for e in health["notifications"]}, {"drive", "telegram"})

    def test_repeated_checks_and_restart_do_not_duplicate_events(self):
        self.report["mail_status"] = "failed"
        self.save()
        first = self.refresh()
        self.assertEqual(len(first["notifications"]), 1)
        self.monitor = DeliveryHealth(self.reports, self.state)
        self.assertEqual(self.refresh(1)["notifications"], first["notifications"])
        self.monitor.acknowledge(first["notifications"][0]["id"])
        self.assertEqual(self.refresh(2)["notifications"], [])
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)

    def test_reason_change_and_actual_recovery_are_announced_once(self):
        self.report["telegram_status"] = "failed"
        self.save()
        self.refresh()
        self.report["telegram_status"] = "auth_required"
        self.save()
        health = self.refresh(1)
        self.assertEqual([e["kind"] for e in health["notifications"]], ["failed", "action_required"])
        self.report["telegram_status"] = "sent"
        self.save()
        recovered = self.refresh(2)
        self.assertEqual(recovered["notifications"][-1]["kind"], "recovered")
        self.assertEqual(self.refresh(3)["notifications"], recovered["notifications"])

    def test_expired_failure_is_not_false_recovery_and_remains_visible(self):
        self.report.update(mail_status="failed", drive_status="failed", telegram_status="failed")
        self.save()
        self.refresh()
        health = self.refresh(3 * 24 * 60)
        self.assertEqual(health["notifications"][-1]["reason"], "retry_expired")
        self.assertEqual(health["channels"]["gmail"]["state"], "action_required")
        self.assertFalse(any(e["kind"] == "recovered" for e in health["notifications"]))

    def test_disabling_channel_or_removing_report_does_not_claim_recovery(self):
        self.report["mail_status"] = "failed"
        self.save()
        self.refresh()
        self.settings.pop("email_to")
        self.assertFalse(any(e["kind"] == "recovered" for e in self.refresh()["notifications"]))
        (self.reports / "test" / "report.json").unlink()
        self.assertFalse(any(e["kind"] == "recovered" for e in self.refresh()["notifications"]))

    def test_expired_failure_closes_when_another_channel_delivered(self):
        # Real case: Drive uploaded and Telegram sent, email failed for 3 days.
        self.report["mail_status"] = "failed"
        self.save()
        self.assertEqual(self.refresh()["channels"]["gmail"]["state"], "failed")
        health = self.refresh(3 * 24 * 60 + 1)
        self.assertEqual(health["issue_count"], 0)
        self.assertEqual(health["channels"]["gmail"]["issues"], [])
        self.assertNotEqual(health["state"], "action_required")
        # The earlier failure notice is closed too, without a false recovery.
        self.assertEqual(health["notifications"], [])
        self.assertEqual(self.refresh(3 * 24 * 60 + 2)["issue_count"], 0)

    def test_drive_without_links_does_not_count_as_delivered(self):
        self.report.update(mail_status="failed", telegram_status="failed",
                           drive_pdf_url="https://drive.google.com.evil.test/file/d/pdf/view")
        self.save()
        self.refresh()
        health = self.refresh(3 * 24 * 60 + 1)
        self.assertEqual(health["channels"]["gmail"]["issues"], [{"meeting_id": "test", "reason": "retry_expired"}])

    def test_crm_choice_until_record_or_no_crm(self):
        # MEETONTRACK-291: nothing found in the CRM still asks; the person's "No CRM" closes it.
        self.settings.update(twenty_enabled=True, twenty_url="https://crm.example.test", twenty_key_saved=True)
        self.report.update(twenty_status="needs_choice", twenty_candidates=[])
        self.save()
        self.assertEqual(self.refresh()["channels"]["twenty"]["issues"], [{"meeting_id": "test", "reason": "needs_choice"}])
        self.report["twenty_candidates"] = [{"object": "company", "id": "c-1", "name": "Example LLC"}]
        self.save()
        self.assertEqual(self.refresh(1)["channels"]["twenty"]["issues"], [{"meeting_id": "test", "reason": "needs_choice"}])
        self.report["twenty_status"] = "skipped"  # the person's "No CRM"
        self.save()
        self.assertEqual(self.refresh(2)["channels"]["twenty"]["issues"], [])

    def test_drive_permissions_need_sign_in_without_exposing_diagnostics(self):
        self.report.update(drive_status="failed", drive_error={"provider": "google_oauth", "reason": "permission_missing"})
        self.save()
        self.assertEqual(self.refresh()["channels"]["drive"]["issues"], [{"meeting_id": "test", "reason": "auth_required"}])

    def test_failures_no_retry_can_fix_stay_actionable(self):
        self.report.update(mail_status="failed", mail_error={"provider": "gws", "reason": "authorization_expired"})
        self.save()
        self.assertEqual(self.refresh()["channels"]["gmail"]["issues"], [{"meeting_id": "test", "reason": "auth_required"}])
        # An unknown outcome is never retried: closed when delivered elsewhere,
        # otherwise offered for an explicit resend right away.
        self.report.update(mail_status="unknown", mail_error={})
        self.save()
        self.assertEqual(self.refresh(1)["channels"]["gmail"]["issues"], [])
        self.report.update(drive_status="failed", telegram_status="failed")
        self.save()
        # Said as "may not have arrived", never as a confirmed failure.
        self.assertEqual(self.refresh(2)["channels"]["gmail"]["issues"], [{"meeting_id": "test", "reason": "outcome_unknown"}])

    def test_undelivered_report_offers_one_resend_that_requeues_delivery(self):
        from delivery_retry import DeliveryRetry
        config = self.root / "config"
        config.mkdir(exist_ok=True)
        (config / "delivery.json").write_text(json.dumps(self.settings), encoding="utf-8")
        archive = MeetingArchive(self.root / "recordings", self.root / "archive", self.reports, config)
        self.report.update(mail_status="failed", drive_status="failed", telegram_status="auth_required",
                           generated_at=(datetime.now().astimezone() - timedelta(days=4)).isoformat())
        self.save()
        (self.reports / "test" / "meeting-report.pdf").write_bytes(b"%PDF-test")
        label = {"title": "Weekly sync", "started_at": "2026-10-16T10:00:00+00:00"}
        archive.delivery_monitor.state_file.parent.mkdir(exist_ok=True)
        archive.delivery_monitor.state_file.write_text(json.dumps(
            {"issues": {"test:gmail": {"meeting_id": "test", "channel": "gmail"}}}), encoding="utf-8")
        archive.check_delivery_health()
        with patch.object(archive, "detail", return_value=label):
            undelivered = archive.delivery_health()["undelivered"]
        self.assertEqual(undelivered, [{"meeting_id": "test", "channels": ["drive", "email", "telegram"],
                                        "uncertain": False, **label}])
        sent = {"drive_status": "uploaded", "mail_status": "sent", "telegram_status": "sent"}
        with patch.object(archive, "report_detail", return_value={"meeting_id": "test", "status": "finished"}), \
             patch.object(archive, "report_matches", return_value=True), \
             patch.object(archive, "_ready_for_delivery", return_value=True), \
             patch.object(archive, "deliver", return_value=sent) as deliver:
            DeliveryRetry(archive)._run("test", "request-0123456789", set(undelivered[0]["channels"]), True)
        self.assertEqual(deliver.call_args.kwargs["channels"], {"drive", "email", "telegram"})
        self.assertEqual(json.loads((self.reports / "test" / "report.json").read_text())["mail_status"], "sent")
        health = archive.delivery_health()
        self.assertEqual(health["undelivered"], [])
        self.assertEqual(health["notifications"][-1]["kind"], "recovered")

    def _archive(self):
        config = self.root / "config"
        config.mkdir(exist_ok=True)
        (config / "delivery.json").write_text(json.dumps(self.settings), encoding="utf-8")
        return MeetingArchive(self.root / "recordings", self.root / "archive", self.reports, config)

    def test_unreadable_status_is_rebuilt_from_existing_report_files(self):
        # MEETONTRACK-92: nobody can repair report.json by hand.
        archive = self._archive()
        folder = self.reports / "test"
        (folder / "report.json").write_text("{broken", encoding="utf-8")
        (folder / "index.html").write_text("<p>report</p>", encoding="utf-8")
        (folder / "meeting-report.pdf").write_bytes(b"%PDF-test")
        (folder / "delivery-receipts.json").write_text(json.dumps({"mail_status": "sent"}), encoding="utf-8")
        archive.check_delivery_health()
        repaired = json.loads((folder / "report.json").read_text())
        self.assertEqual((folder / "report.json.broken").read_text(), "{broken")
        self.assertTrue(repaired["generated_at"])
        self.assertEqual(repaired["pdf_path"], str(folder / "meeting-report.pdf"))
        self.assertEqual(repaired["mail_status"], "sent")
        # Unknown whether Telegram went out: never resent automatically, the person decides.
        self.assertEqual(repaired["telegram_status"], "unknown")
        with patch.object(archive, "detail", return_value={"title": "Weekly sync"}):
            health = archive.delivery_health()
        reasons = {issue["reason"] for item in health["channels"].values() for issue in item["issues"]}
        self.assertNotIn("metadata_invalid", reasons)
        self.assertEqual(health["undelivered"], [])  # Email delivered it: nothing to resend.

    def test_an_old_repaired_report_still_offers_send_again(self):
        # MEETONTRACK-93: the rebuilt status takes the PDF's date, here 10 days old.
        archive = self._archive()
        folder = self.reports / "test"
        (folder / "report.json").write_text("{broken", encoding="utf-8")
        (folder / "index.html").write_text("<p>report</p>", encoding="utf-8")
        (folder / "meeting-report.pdf").write_bytes(b"%PDF-test")
        old = (datetime.now() - timedelta(days=10)).timestamp()
        os.utime(folder / "meeting-report.pdf", (old, old))
        archive.check_delivery_health()
        with patch.object(archive, "detail", return_value={"title": "Weekly sync"}):
            undelivered = archive.delivery_health()["undelivered"]
        self.assertEqual([item["meeting_id"] for item in undelivered], ["test"])
        self.assertTrue(undelivered[0]["uncertain"])

    def test_undated_status_without_receipts_offers_send_again(self):
        archive = self._archive()
        folder = self.reports / "test"
        (folder / "report.json").write_text(json.dumps({"drive_status": "failed"}), encoding="utf-8")
        (folder / "index.html").write_text("<p>report</p>", encoding="utf-8")
        (folder / "meeting-report.pdf").write_bytes(b"%PDF-test")
        archive.check_delivery_health()
        with patch.object(archive, "detail", return_value={"title": "Weekly sync"}):
            undelivered = archive.delivery_health()["undelivered"]
        self.assertEqual(len(undelivered), 1)
        self.assertTrue(undelivered[0]["uncertain"])
        self.assertNotIn("missing", undelivered[0])

    def test_missing_report_offers_to_create_it_again(self):
        archive = self._archive()
        (self.reports / "test" / "report.json").write_text("{broken", encoding="utf-8")
        detail = {"meeting_id": "test", "transcript": [{"text": "hello"}], "journal": [], "frames": []}
        with patch.object(archive, "report_detail", return_value=detail):
            archive.check_delivery_health()
        with patch.object(archive, "detail", return_value={"title": "Weekly sync"}):
            health = archive.delivery_health()
        self.assertEqual(health["undelivered"], [{"meeting_id": "test", "channels": ["drive", "email", "telegram"],
                                                  "uncertain": False, "missing": True, "title": "Weekly sync",
                                                  "started_at": ""}])
        self.assertEqual(health["channels"]["gmail"]["issues"][0]["reason"], "report_missing")

    def test_missing_report_is_never_sent_automatically(self):
        archive = self._archive()
        folder = self.reports / "test"
        (folder / "meeting-report.pdf").write_bytes(b"%PDF-test")  # index.html is gone
        (folder / "report.json").write_text(json.dumps({"pdf_path": str(folder / "meeting-report.pdf"),
                                                        "mail_status": "failed"}), encoding="utf-8")
        detail = {"meeting_id": "test", "status": "finished", "transcript": [{"text": "hello"}]}
        with patch.object(archive, "report_detail", return_value=detail), \
             patch.object(archive, "_ready_for_delivery", return_value=True), \
             patch.object(archive, "deliver") as deliver:
            archive.check_delivery_health()
            self.assertEqual(archive.retry_pending_deliveries(), 0)
        deliver.assert_not_called()
        self.assertNotIn("pdf_path", json.loads((folder / "report.json").read_text()))

    def test_missing_report_is_not_regenerated_in_the_background(self):
        archive = self._archive()
        (self.reports / "test" / "report.json").write_text("[1]", encoding="utf-8")
        detail = {"meeting_id": "test", "status": "finished", "transcript": [{"text": "hello"}],
                  "journal": [], "frames": []}
        with patch.object(archive, "report_detail", side_effect=lambda _id: {
                **detail, "report": json.loads((self.reports / "test" / "report.json").read_text())}), \
             patch.object(archive, "_ready_for_delivery", return_value=True), \
             patch.object(archive, "_capture_active", return_value=False):
            archive.check_delivery_health()
            self.assertFalse(archive.needs_report("test"))

    def test_missing_report_stays_visible_after_the_retry_window(self):
        self.report = {"generated_at": self.now.isoformat(), "report_missing": True}
        self.save()
        self.assertEqual(self.refresh()["channels"]["gmail"]["issues"][0]["reason"], "report_missing")
        health = self.refresh(4 * 24 * 60)
        self.assertEqual(health["channels"]["gmail"]["issues"][0]["reason"], "report_missing")

    def test_non_object_status_does_not_stop_the_health_check(self):
        archive = self._archive()
        (self.reports / "test" / "report.json").write_text("[1]", encoding="utf-8")
        self.report.update(mail_status="failed", generated_at=datetime.now().astimezone().isoformat())
        self.save("other")
        health = archive.check_delivery_health()
        self.assertEqual((self.reports / "test" / "report.json.broken").read_text(), "[1]")
        self.assertIn("other", {issue["meeting_id"] for issue in health["channels"]["gmail"]["issues"]})

    def test_status_without_report_or_meeting_is_set_aside(self):
        archive = self._archive()
        folder = self.reports / "test"
        (folder / "report.json").write_text("{broken", encoding="utf-8")
        with patch.object(archive, "report_detail", return_value=None):
            health = archive.check_delivery_health()
        self.assertFalse((folder / "report.json").exists())
        self.assertEqual((folder / "report.json.broken").read_text(), "{broken")
        self.assertEqual(health["issue_count"], 0)

    def test_old_report_can_recover_after_retry_window_ends(self):
        self.report.update(mail_status="failed", drive_status="failed", telegram_status="failed")
        self.save()
        self.refresh()
        self.refresh(3 * 24 * 60)
        self.report["mail_status"] = "sent"
        self.save()
        health = self.refresh(3 * 24 * 60 + 1)
        self.assertEqual(health["notifications"][-1]["kind"], "recovered")
        self.assertEqual(len(self.refresh(3 * 24 * 60 + 2)["notifications"]), len(health["notifications"]))

    def test_install_does_not_announce_unobserved_historical_failures(self):
        self.report.update(mail_status="auth_required", generated_at=(self.now - timedelta(days=10)).isoformat())
        self.save()
        self.assertEqual(self.refresh()["notifications"], [])
        self.assertEqual(self.refresh()["issue_count"], 0)

    def test_meeting_before_channel_was_enabled_is_not_overdue(self):
        # Archive.deliver skips meetings started before <channel>_enabled_at.
        self.report.update(generated_at=self.now.isoformat(), drive_status="not_configured",
                           mail_status="not_configured", telegram_status="not_configured")
        self.save()
        meeting = self.root / "archive" / "test" / "meeting.json"
        meeting.parent.mkdir(parents=True)
        meeting.write_text(json.dumps({"started_at": (self.now - timedelta(days=2)).isoformat()}), encoding="utf-8")
        enabled = (self.now - timedelta(minutes=1)).isoformat()
        self.settings.update(drive_enabled_at=enabled, email_enabled_at=enabled, telegram_enabled_at=enabled)
        self.assertEqual(self.refresh(60)["issue_count"], 0)
        self.report["report_missing"] = True
        self.save()
        self.assertEqual(self.refresh(60)["notifications"][0]["reason"], "report_missing")
        del self.report["report_missing"]
        self.save()
        meeting.write_text(json.dumps({"started_at": self.now.isoformat()}), encoding="utf-8")
        self.assertIn("retry_overdue", {n["reason"] for n in self.refresh(60)["notifications"]})

    def test_pending_grace_and_active_call_are_not_failures(self):
        self.report.update(generated_at=self.now.isoformat(), mail_status="pending")
        self.save()
        self.assertEqual(self.refresh()["notifications"], [])
        self.assertEqual(self.refresh(16)["notifications"][0]["reason"], "retry_overdue")
        self.report.update(drive_status="waiting_for_end", mail_status="waiting_for_end", telegram_status="waiting_for_end")
        self.save()
        health = self.refresh(17)
        self.assertEqual(health["state"], "waiting")
        self.assertFalse(any(e["kind"] == "recovered" for e in health["notifications"]))

    def test_pending_retry_does_not_hide_later_recovery(self):
        self.report["mail_status"] = "failed"
        self.save()
        self.refresh()
        self.report.update(mail_status="pending", generated_at=self.now.isoformat())
        self.save()
        self.assertEqual(len(self.refresh(1)["notifications"]), 1)
        self.report["mail_status"] = "sent"
        self.save()
        self.assertEqual(self.refresh(2)["notifications"][-1]["kind"], "recovered")

    def test_drive_links_and_local_only_destination(self):
        self.report["drive_pdf_url"] = "https://drive.google.com.evil.test/file/d/pdf/view"
        self.save()
        self.assertEqual(self.refresh()["channels"]["drive"]["issues"][0]["reason"], "links_missing")
        self.settings.pop("drive_folder_id")
        self.settings["drive_local_path"] = "/synthetic/local"
        self.assertEqual(self.refresh()["channels"]["drive"]["state"], "sent")

    def test_corrupt_metadata_and_naive_timestamp_are_safe(self):
        (self.reports / "test" / "report.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(self.refresh()["issue_count"], 3)
        self.report["generated_at"] = datetime.now().isoformat()
        self.save()
        self.assertEqual(self.monitor.snapshot(self.settings)["issue_count"], 0)

    def test_ack_does_not_swallow_future_events_or_race_with_new_failure(self):
        self.report["mail_status"] = "failed"
        self.save()
        first_id = self.refresh()["notifications"][-1]["id"]
        self.report["telegram_status"] = "failed"
        self.save()
        second_id = self.refresh()["notifications"][-1]["id"]
        self.monitor.acknowledge(first_id)
        self.assertEqual([e["id"] for e in self.refresh()["notifications"]], [second_id])
        self.monitor.acknowledge(999999)
        self.report["telegram_status"] = "sent"
        self.save()
        self.assertEqual(len(self.refresh()["notifications"]), 1)
        for invalid in (-1, True, "1", None):
            with self.assertRaises(ValueError):
                self.monitor.acknowledge(invalid)

    def test_health_contains_no_addresses_or_meeting_contents(self):
        self.report.update(title="PRIVATE_TITLE", body="PRIVATE_CONTENT", mail_status="failed")
        self.save()
        rendered = json.dumps(self.refresh())
        for secret in ("PRIVATE_TITLE", "PRIVATE_CONTENT", "synthetic@example.test"):
            self.assertNotIn(secret, rendered)

    def test_http_health_and_ack_preserve_origin_guard(self):
        import server
        config = self.root / "config"
        config.mkdir(exist_ok=True)
        (config / "delivery.json").write_text(json.dumps(self.settings), encoding="utf-8")
        archive = MeetingArchive(self.root / "recordings", self.root / "archive", self.reports, config)
        self.report["mail_status"] = "failed"
        self.report["generated_at"] = datetime.now().astimezone().isoformat()
        self.save()
        archive.check_delivery_health()
        with patch.object(server, "ARCHIVE", archive):
            http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
            worker = threading.Thread(target=http.serve_forever, daemon=True)
            worker.start()
            try:
                base = f"http://127.0.0.1:{http.server_port}"
                with urlopen(base + "/api/delivery") as response:
                    health = json.load(response)["delivery"]
                through = health["notifications"][-1]["id"]
                request = Request(base + "/api/delivery/ack", data=json.dumps({"through": through}).encode(),
                                  headers={"Content-Type": "application/json", "Origin": base})
                with urlopen(request) as response:
                    self.assertEqual(json.load(response)["delivery"]["notifications"], [])
                request.add_header("Origin", "https://untrusted.example.test")
                with self.assertRaises(HTTPError) as error:
                    urlopen(request)
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
            finally:
                http.shutdown()
                http.server_close()
                worker.join(2)


if __name__ == "__main__":
    unittest.main()
