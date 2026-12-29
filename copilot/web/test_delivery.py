"""Regression checks for meeting report delivery and retries."""

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from archive import MeetingArchive
from functools import partial
from after_state import AfterState


def setUpModule():
    # Written before the 30 s pause in which After shows a ready report (MEETONTRACK-163);
    # test_after_archive covers the pause, these keep testing their own rule.
    patcher = patch("archive.AfterState", partial(AfterState, pause=0))
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.config = root / "config"
        self.config.mkdir()
        self.archive = MeetingArchive(
            root / "recordings", root / "archive", root / "reports", self.config
        )
        connector = patch.object(self.archive.delivery_settings, "executable", return_value="/fake/gws-personal")
        connector.start()
        self.addCleanup(connector.stop)
        (self.config / "delivery.json").write_text(json.dumps({
            "email_to": "owner@example.com",
            "google_account": "owner@example.com",
            "drive_folder_id": "folder-id",
        }), encoding="utf-8")
        self.detail = {
            "meeting_id": "meeting-1", "title": "Test call",
            "started_at": datetime.now().astimezone().isoformat(),
            "ended_at": (datetime.now().astimezone() - timedelta(minutes=5)).isoformat(),
            "status": "finished", "final_transcript": "1:1",
        }
        self.pdf = root / "meeting-report.pdf"
        self.pdf.write_bytes(b"%PDF-test")

    def test_email_is_attempted_when_drive_requires_auth(self):
        report = {"pdf_path": str(self.pdf)}
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("auth_required", {})), \
             patch("archive.subprocess.run", return_value=subprocess.CompletedProcess([], 0, '{"id":"sent"}', "")) as run:
            result = self.archive.deliver(self.detail, report)
            self.assertEqual(result["drive_status"], "auth_required")
            self.assertEqual(result["mail_status"], "sent")
            self.assertTrue(any("gmail" in call.args[0] for call in run.call_args_list))
            run.reset_mock()
            self.archive.deliver(self.detail, report, previous=result)
            self.assertFalse(any("gmail" in call.args[0] for call in run.call_args_list))

    def telegram_setup(self):
        settings = {"email_enabled": False, "drive_enabled": False,
                    "telegram_enabled": True, "telegram_account": "synthetic",
                    "telegram_config": str(self.config / "telegram.env")}
        (self.config / "telegram.env").write_text("# Synthetic fixture: no credentials")
        (self.config / "delivery.json").write_text(json.dumps(settings))

    def test_telegram_uses_own_runtime_and_does_not_require_drive(self):
        self.telegram_setup()
        with patch("archive.subprocess.run", return_value=subprocess.CompletedProcess(
                [], 0, '{"ok":true,"status":"sent","message_id":42}', "")) as run:
            result = self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)})
        self.assertEqual(result["telegram_status"], "sent")
        self.assertEqual(result["telegram_message_id"], 42)
        self.assertEqual(run.call_args.args[0][0], sys.executable)

    def test_telegram_lost_acknowledgement_does_not_automatically_repeat(self):
        self.telegram_setup()
        for error in (subprocess.TimeoutExpired([], 180), ValueError("broken json")):
            with patch("archive.subprocess.run", side_effect=error) as run:
                result = self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)})
                self.assertEqual(result["telegram_status"], "unknown")
                run.reset_mock()
                self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)}, previous=result)
                run.assert_not_called()

    def test_restart_between_email_and_telegram_never_sends_either_twice(self):
        """MEETONTRACK-122: the process dies during the Telegram send."""
        settings = json.loads((self.config / "delivery.json").read_text())
        settings.update(drive_enabled=False, telegram_enabled=True, telegram_account="synthetic",
                        telegram_config=str(self.config / "telegram.env"))
        (self.config / "telegram.env").write_text("# Synthetic fixture: no credentials")
        (self.config / "delivery.json").write_text(json.dumps(settings))
        receipts = self.archive.reports_root / "meeting-1" / "delivery-receipts.json"
        receipts.parent.mkdir(parents=True)
        report = {"pdf_path": str(self.pdf)}

        def run(command, **_):
            if "modify" in command:  # MEETONTRACK-188 self-send relabel
                return subprocess.CompletedProcess([], 0, '{"id":"mail-1"}', "")
            if "gmail" in command:
                self.assertEqual(json.loads(receipts.read_text())["mail_status"], "unknown",
                                 "uncertainty is on disk before the email leaves")
                return subprocess.CompletedProcess([], 0, '{"id":"mail-1"}', "")
            raise SystemExit("killed during the Telegram upload")
        with patch("archive.subprocess.run", side_effect=run), self.assertRaises(SystemExit):
            self.archive.deliver(self.detail, report)
        self.assertEqual(json.loads(receipts.read_text()),
                         {"mail_status": "sent", "gmail_message_id": "mail-1", "telegram_status": "unknown"})
        with patch("archive.subprocess.run") as after_restart:
            result = self.archive.deliver(self.detail, report)
        after_restart.assert_not_called()
        self.assertEqual((result["mail_status"], result["telegram_status"]), ("sent", "unknown"))

    def test_unreadable_receipts_never_send_again_on_their_own(self):
        receipts = self.archive.reports_root / "meeting-1" / "delivery-receipts.json"
        receipts.parent.mkdir(parents=True)
        receipts.write_text('{"mail_status": "se')  # cut off mid-write
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("auth_required", {})), \
             patch.object(self.archive, "_gws_call") as gws:
            self.assertEqual(self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)})["mail_status"], "unknown")
        gws.assert_not_called()

    def test_definite_failure_leaves_no_receipt_so_the_retry_still_sends(self):
        receipts = self.archive.reports_root / "meeting-1" / "delivery-receipts.json"
        receipts.parent.mkdir(parents=True)
        report = {"pdf_path": str(self.pdf)}
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("auth_required", {})), \
             patch.object(self.archive, "_gws_call", return_value=None) as gws:
            self.assertEqual(self.archive.deliver(self.detail, report)["mail_status"], "unknown")
        # missing_send_acknowledgement is an unknown outcome; a plain refusal is a failure.
        receipts.unlink()

        def refused(*args, diagnostics=None, **_):
            diagnostics.update(provider="gws", reason="google_api_failed")
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("auth_required", {})), \
             patch.object(self.archive, "_gws_call", side_effect=refused):
            self.assertEqual(self.archive.deliver(self.detail, report)["mail_status"], "failed")
        self.assertEqual(json.loads(receipts.read_text()), {})
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("auth_required", {})), \
             patch.object(self.archive, "_gws_call", return_value={"id": "mail-2"}) as gws:
            self.assertEqual(self.archive.deliver(self.detail, report)["mail_status"], "sent")
        self.assertEqual([call.args[1] for call in gws.call_args_list].count("+send"), 1)

    def test_telegram_missing_dependency_and_invalid_ack_are_not_sent(self):
        self.telegram_setup()
        for payload, expected in (({"status": "dependency_missing"}, "dependency_missing"),
                                  ({"ok": True, "status": "sent"}, "unknown")):
            with patch("archive.subprocess.run", return_value=subprocess.CompletedProcess(
                    [], 0, json.dumps(payload), "")):
                result = self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)})
            self.assertEqual(result["telegram_status"], expected)

    def test_failed_delivery_retries_once_then_waits(self):
        report_dir = self.archive.reports_root / "meeting-1"
        report_dir.mkdir()
        report_path = report_dir / "report.json"
        report_path.write_text(json.dumps({
            "generated_at": datetime.now().astimezone().isoformat(),
            "pdf_path": str(self.pdf),
            "drive_status": "auth_required", "mail_status": "auth_required",
        }), encoding="utf-8")
        with patch.object(self.archive, "report_detail", return_value=self.detail), \
             patch.object(self.archive, "report_matches", return_value=True), \
             patch.object(self.archive, "deliver", return_value={
                 "drive_status": "uploaded", "mail_status": "sent"
             }) as deliver:
            self.assertEqual(self.archive.retry_pending_deliveries(), 1)
            self.assertEqual(self.archive.retry_pending_deliveries(), 0)
            deliver.assert_called_once()
        stored = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(stored["mail_status"], "sent")
        self.assertTrue(stored["delivery_retry_at"])
        self.assertEqual(self.archive.delivery_health()["mail_pending"], 0)

    def test_fast_retry_wakes_between_full_scans_and_only_retries_drive(self):
        report = self.drive_report()
        path = self.pdf.parent / "report.json"
        path.write_text(json.dumps(report))
        with patch.object(self.archive, "report_detail", return_value=self.detail), \
             patch.object(self.archive, "report_matches", return_value=True), \
             patch.object(self.archive, "_upload_drive_report_gws", return_value=("failed", {})) as drive, \
             patch.object(self.archive, "_gws_call", return_value={"id": "mail-1"}) as mail, \
             patch.object(self.archive, "_mark_self_send_unread", return_value=None):
            self.assertEqual(self.archive.retry_pending_deliveries(), 1)
            due = datetime.fromisoformat(json.loads(path.read_text())["delivery_retry_at"])
            self.assertEqual(self.archive.retry_pending_deliveries(), 0)
            self.archive.after.clock = lambda: due.timestamp() - 1
            self.assertEqual(self.archive.after.due(), set())
            self.archive.after.clock = lambda: due.timestamp()
            self.assertEqual(self.archive.after.due(), {"meeting-1"})
            self.assertTrue(self.archive._retry_report(path, self.archive.delivery_settings.read(), due))
            self.assertEqual(drive.call_count, 2)
            self.assertEqual([c.args[1] for c in mail.call_args_list].count("+send"), 1)

    def test_active_meeting_is_not_eligible_for_delivery(self):
        self.detail["status"] = "recording"
        self.assertFalse(self.archive._ready_for_delivery(self.detail))
        self.detail["status"] = "finished"
        marker = self.archive.recordings_root / "chunk" / ".recording.json"
        marker.parent.mkdir(parents=True)
        marker.write_text("{}", encoding="utf-8")
        self.assertFalse(self.archive._ready_for_delivery(self.detail))

    def test_delivery_records_where_it_went(self):
        """After names the address a report went to, even after the settings change (MEETONTRACK-163)."""
        report = {"pdf_path": str(self.pdf)}
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("auth_required", {})), \
             patch.object(self.archive, "_gws_call", return_value={"id": "sent-id"}):
            result = self.archive.deliver(self.detail, report)
        self.assertEqual(result["mail_to"], "owner@example.com")
        (self.config / "delivery.json").write_text(json.dumps({"email_to": "new@example.com"}), encoding="utf-8")
        self.assertEqual(self.archive.deliver(self.detail, report, previous=result)["mail_to"], "owner@example.com")

    def test_named_gws_account_delivers_without_gog(self):
        report = {"pdf_path": str(self.pdf)}
        links = {
            "drive_folder_url": "https://drive.google.com/drive/folders/test",
            "drive_html_url": "https://drive.google.com/file/d/html/view",
            "drive_pdf_url": "https://drive.google.com/file/d/pdf/view",
        }
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("uploaded", links)), \
             patch.object(self.archive, "_gws_call", return_value={"id": "sent-id"}) as gws:
            result = self.archive.deliver(self.detail, report)
        self.assertEqual(result["drive_status"], "uploaded")
        self.assertEqual(result["mail_status"], "sent")
        self.assertEqual(result["gmail_message_id"], "sent-id")
        self.assertEqual(result["drive_pdf_url"], links["drive_pdf_url"])
        self.assertEqual(gws.call_args_list[0].args[:2], ("gmail", "+send"))

    def test_a_pdf_gmail_bounces_is_sent_again_without_it(self):
        """MEETONTRACK-225: Gmail took the send, then bounced the PDF as a virus; the receipt said sent."""
        sends = []

        def gws(*args, diagnostics=None, **kwargs):
            if args[:2] == ("gmail", "+send"):
                sends.append(args)
                return {"id": f"sent-{len(sends)}", "threadId": f"thread-{len(sends)}"}
            if args[:4] == ("gmail", "users", "threads", "get"):
                bounced = json.loads(args[5])["id"] == "thread-1"
                sender = "Mail Delivery Subsystem <mailer-daemon@googlemail.com>" if bounced else "Owner <owner@example.com>"
                return {"messages": [{"payload": {"headers": [{"name": "From", "value": sender}]}}]}
            return {"id": "label"}
        settings = json.loads((self.config / "delivery.json").read_text())
        (self.config / "delivery.json").write_text(json.dumps({**settings, "email_to": "colleague@example.com"}))
        links = {"drive_folder_url": "https://drive.google.com/drive/folders/f",
                 "drive_html_url": "https://drive.google.com/file/d/html/view",
                 "drive_pdf_url": "https://drive.google.com/file/d/pdf/view"}
        with patch.object(MeetingArchive, "BOUNCE_WAITS", (0,)), patch("builtins.print"), \
             patch.object(self.archive, "_upload_drive_report_gws", return_value=("uploaded", links)), \
             patch.object(self.archive, "_gws_call", side_effect=gws):
            result = self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)})
        self.assertEqual(result["mail_status"], "sent")
        self.assertEqual(result["gmail_message_id"], "sent-2")
        self.assertIn("--attach", sends[0])
        self.assertNotIn("--attach", sends[1])
        body = sends[1][sends[1].index("--body") + 1]
        self.assertIn("Gmail вернул письмо с PDF", body)
        self.assertIn(links["drive_pdf_url"], body)
        self.assertEqual(len(sends), 2, "a resend that is not bounced is not repeated")
        # Mail to the account itself is already in its mailbox with the Drive links: no second mail, no wait.
        (self.config / "delivery.json").write_text(json.dumps(settings))
        sends.clear()
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("uploaded", links)), \
             patch.object(self.archive, "_gws_call", side_effect=gws), patch.object(self.archive, "_gmail_bounced") as check:
            self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)}, manual=True)
        self.assertEqual(len(sends), 1)
        check.assert_not_called()

    def test_a_bounce_without_drive_links_sends_the_report_as_html(self):
        """MEETONTRACK-225 review: no Drive links means the resend carries the report itself."""
        sends = []
        receipts = self.archive.reports_root / "meeting-1" / "delivery-receipts.json"
        report_dir = receipts.parent
        report_dir.mkdir(parents=True)
        (report_dir / "index.html").write_text("<p>synthetic report</p>", encoding="utf-8")
        settings = json.loads((self.config / "delivery.json").read_text())
        (self.config / "delivery.json").write_text(json.dumps({**settings, "email_to": "colleague@example.com"}))

        def gws(*args, diagnostics=None, **kwargs):
            if args[:2] == ("gmail", "+send"):
                sends.append(args)
                return {"id": f"sent-{len(sends)}", "threadId": f"thread-{len(sends)}"}
            if args[:4] == ("gmail", "users", "threads", "get"):
                # The first send is on disk as sent before Gmail is asked about a bounce.
                self.assertEqual(json.loads(receipts.read_text())["mail_status"], "sent")
                sender = "mailer-daemon@googlemail.com" if json.loads(args[5])["id"] == "thread-1" else "x@example.com"
                return {"messages": [{"payload": {"headers": [{"name": "From", "value": sender}]}}]}
            return None
        with patch.object(MeetingArchive, "BOUNCE_WAITS", (0,)), patch("builtins.print"), \
             patch.object(self.archive, "_upload_drive_report_gws", return_value=("auth_required", {})), \
             patch.object(self.archive, "_gws_call", side_effect=gws):
            result = self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)})
        self.assertEqual(result["mail_status"], "sent")
        attached = sends[1][sends[1].index("--attach") + 1]
        self.assertTrue(attached.endswith(".html"))
        self.assertIn("synthetic report", Path(attached).read_text(encoding="utf-8"))

    UNREAD_IN_INBOX = ("gmail", "users", "messages", "modify",
                       "--params", json.dumps({"userId": "me", "id": "sent-id"}),
                       "--json", json.dumps({"addLabelIds": ["UNREAD", "INBOX"]}))

    def test_self_send_lands_unread_in_inbox(self):
        """Gmail files mail to its own account as read; the memo must notify (MEETONTRACK-188)."""
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("auth_required", {})), \
             patch.object(self.archive, "_gws_call", return_value={"id": "sent-id"}) as gws:
            result = self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)})
        self.assertEqual(result["mail_status"], "sent")
        self.assertEqual([call.args[:2] for call in gws.call_args_list], [("gmail", "+send"), ("gmail", "users")])
        self.assertEqual(gws.call_args.args, self.UNREAD_IN_INBOX)
        self.assertEqual(result["mail_unread"], {"status": "added"})

    def test_send_to_another_address_keeps_gmail_labels(self):
        settings = json.loads((self.config / "delivery.json").read_text())
        (self.config / "delivery.json").write_text(json.dumps({**settings, "email_to": "colleague@example.com"}))
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("auth_required", {})), \
             patch.object(self.archive, "_gws_call", return_value={"id": "sent-id"}) as gws:
            result = self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)})
        self.assertEqual(result["mail_status"], "sent")
        self.assertEqual(gws.call_count, 1)
        self.assertIsNone(result["mail_unread"])

    def test_failed_unread_label_keeps_the_mail_sent_and_never_resends(self):
        receipts = self.archive.reports_root / "meeting-1" / "delivery-receipts.json"
        receipts.parent.mkdir(parents=True)

        def gws(*args, diagnostics=None, **kwargs):
            if args[:2] == ("gmail", "+send"):
                return {"id": "sent-id"}
            # The send is on disk before the relabel: a crash here never looks like an unknown send.
            self.assertEqual(json.loads(receipts.read_text())["mail_status"], "sent")
            diagnostics.update(provider="gws", reason="permission_missing", exit_code=1)
            return None
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("auth_required", {})), \
             patch.object(self.archive, "_gws_call", side_effect=gws), \
             patch("builtins.print") as log:
            result = self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)})
        self.assertEqual(result["mail_status"], "sent")
        self.assertEqual(result["gmail_message_id"], "sent-id")
        self.assertEqual(result["mail_error"], {})
        self.assertEqual(result["mail_unread"], {"status": "failed", "provider": "gws", "reason": "permission_missing"})
        self.assertIn("permission_missing", " ".join(str(call.args) for call in log.call_args_list))
        with patch.object(self.archive, "_upload_drive_report_gws", return_value=("auth_required", {})), \
             patch.object(self.archive, "_gws_call") as again:
            later = self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)}, previous=result)
        again.assert_not_called()
        self.assertEqual(later["mail_unread"], result["mail_unread"])

    def test_local_drive_copy_carries_the_plain_transcript(self):  # MEETONTRACK-257
        drive = Path(self.temporary.name) / "My Drive"
        drive.mkdir()
        (self.config / "delivery.json").write_text(json.dumps({"drive_local_path": str(drive / "Reports")}))
        source = self.archive.reports_root / "meeting-1"
        source.mkdir(parents=True)
        (source / "index.html").write_text("<p>report</p>")
        (source / "meeting-report.pdf").write_bytes(b"%PDF-test")
        started = datetime.fromisoformat(self.detail["started_at"])
        detail = {**self.detail, "transcript": [
            {"speaker": "Анна", "text": "Начнём", "timestamp": (started + timedelta(seconds=65)).isoformat()}]}
        result = self.archive.deliver(detail, {"pdf_path": str(source / "meeting-report.pdf")},
                                      channels={"drive"}, manual=True)
        self.assertEqual(result["drive_status"], "uploaded")
        copied = next((drive / "Reports").glob("*/transcript.txt"))
        self.assertEqual(copied.read_text(encoding="utf-8"), "[01:05] Анна: Начнём\n")

    def test_missing_drive_links_are_repaired_without_resending_successes(self):
        report_dir = self.archive.reports_root / "meeting-1"
        report_dir.mkdir()
        (report_dir / "report.json").write_text(json.dumps({
            "generated_at": datetime.now().astimezone().isoformat(),
            "pdf_path": str(self.pdf), "drive_status": "uploaded",
            "mail_status": "sent", "telegram_status": "sent",
        }), encoding="utf-8")
        with patch.object(self.archive, "report_detail", return_value=self.detail), \
             patch.object(self.archive, "report_matches", return_value=True), \
             patch.object(self.archive, "deliver", return_value={
                 "drive_status": "uploaded", "mail_status": "sent", "telegram_status": "sent",
             }) as deliver:
            self.assertEqual(self.archive.retry_pending_deliveries(), 1)
        self.assertEqual(deliver.call_args.kwargs["previous"]["mail_status"], "sent")
        self.assertEqual(deliver.call_args.kwargs["previous"]["telegram_status"], "sent")

    def drive_report(self):
        source = self.archive.reports_root / "meeting-1"
        source.mkdir()
        (source / "index.html").write_text("synthetic")
        self.pdf = source / "meeting-report.pdf"
        self.pdf.write_bytes(b"%PDF-test")
        return {"pdf_path": str(self.pdf), "generated_at": self.detail["started_at"]}

    def test_drive_failure_keeps_only_the_failed_step_and_safe_diagnostics(self):
        report = self.drive_report()
        path = self.pdf.parent / "report.json"
        report.update(mail_status="sent", delivery_attempts=2)
        path.write_text(json.dumps(report))
        empty = subprocess.CompletedProcess([], 0, '{"files":[]}', "")
        created = subprocess.CompletedProcess([], 0, '{"id":"synthetic"}', "")
        failed = subprocess.CompletedProcess([], 7, "https://private.test", "invalid_grant token=secret x@example.test")
        with patch.object(self.archive, "report_detail", return_value=self.detail), \
             patch.object(self.archive, "report_matches", return_value=True), \
             patch("archive.subprocess.run", side_effect=[empty, created, empty, created, empty, failed]), \
             patch("builtins.print") as log:
            self.assertEqual(self.archive.retry_pending_deliveries(), 1)
        stored = json.loads(path.read_text())
        self.assertEqual((stored["drive_status"], stored["delivery_attempts"]), ("failed", 3))
        error = {"provider": "gws", "step": "upload", "file": "meeting-report.pdf",
                 "reason": "authorization_expired", "exit_code": 7}
        self.assertEqual(stored["drive_error"], error)
        receipts = self.pdf.parent / "delivery-receipts.json"
        self.assertEqual(json.loads(receipts.read_text())["drive_error"], error)
        logged = str(log.call_args_list)
        self.assertIn("authorization_expired", logged)
        for private in ("secret", "private.test", "@", self.detail["title"], str(self.pdf.parent)):
            self.assertNotIn(private, logged)
        with patch("archive.subprocess.run", side_effect=[empty, created, empty, created, empty, created]):
            result = self.archive.deliver(self.detail, report, previous=stored)
        self.assertEqual(result["drive_status"], "uploaded")
        self.assertEqual(result["drive_error"], {})
        self.assertFalse(json.loads(receipts.read_text()).get("drive_error"))

    def test_drive_failed_list_is_never_an_empty_folder(self):
        report = self.drive_report()
        empty = subprocess.CompletedProcess([], 0, '{"files":[]}', "")
        folder = subprocess.CompletedProcess([], 0, '{"id":"folder"}', "")
        for before, step, name in (([], "list", None), ([empty], "folder", None), ([empty, folder], "list", "index.html")):
            with self.subTest(step=step, file=name), patch("archive.subprocess.run", side_effect=[
                    *before, subprocess.CompletedProcess([], 2, "private", "quota exceeded")]) as run:
                result = self.archive.deliver(self.detail, report, channels={"drive"})
                error = result["drive_error"]
                self.assertEqual((error["step"], error.get("file"), error["reason"], error["exit_code"]),
                                 (step, name, "rate_limited", 2))
                self.assertEqual(run.call_count, len(before) + 1)

    def test_drive_invalid_response_and_timeout_keep_only_the_failing_calls_exit_code(self):
        report = self.drive_report()
        empty = subprocess.CompletedProcess([], 0, '{"files":[]}', "")
        with patch("archive.subprocess.run", side_effect=[empty, subprocess.CompletedProcess([], 0, "private", "")]):
            error = self.archive.deliver(self.detail, report, channels={"drive"})["drive_error"]
        self.assertEqual(error, {"provider": "gws", "step": "folder", "reason": "invalid_response", "exit_code": 0})
        with patch("archive.subprocess.run", side_effect=[empty, subprocess.TimeoutExpired(["private"], 60)]):
            error = self.archive.deliver(self.detail, report, channels={"drive"})["drive_error"]
        self.assertEqual(error, {"provider": "gws", "step": "folder", "reason": "timeout_outcome_unknown"})

    def test_drive_oauth_local_and_rclone_failures(self):
        report = self.drive_report()

        def upload():
            return self.archive.deliver(self.detail, report, channels={"drive"})

        with patch.object(self.archive.delivery_settings, "profile", return_value="custom"), \
             patch.object(self.archive.delivery_settings, "own_google_status", return_value={"account": "x@example.test"}), \
             patch("google_api.delivery", side_effect=ValueError("permission_missing")):
            self.assertEqual(upload()["drive_error"], {"provider": "google_oauth", "step": "list", "reason": "permission_missing"})
        settings = self.config / "delivery.json"
        settings.write_text(json.dumps({"drive_local_path": str(self.config / "Drive")}))
        with patch("archive.shutil.copy2", side_effect=OSError("secret")):
            self.assertEqual(upload()["drive_error"], {"provider": "local", "step": "upload",
                                                     "file": "index.html", "reason": "client_failed"})
        settings.write_text(json.dumps({"drive_remote": "private:folder"}))
        with patch("archive.subprocess.run", return_value=subprocess.CompletedProcess([], 5, "secret", "")):
            result = upload()
        self.assertEqual(result["drive_status"], "auth_required")
        self.assertEqual(result["drive_error"], {"provider": "rclone", "step": "upload", "reason": "client_failed", "exit_code": 5})

    def test_drive_local_asset_failure_names_only_the_generated_frame(self):
        report = self.drive_report()
        (self.config / "delivery.json").write_text(json.dumps({"drive_local_path": str(self.config / "Drive")}))
        assets = self.pdf.parent / "assets"
        assets.mkdir()
        (assets / "frame-01.jpg").write_bytes(b"synthetic")
        with patch("archive.shutil.copy2", side_effect=[None, None, OSError("private")]):
            result = self.archive.deliver(self.detail, report, channels={"drive"})
        self.assertEqual(result["drive_error"], {"provider": "local", "step": "upload",
                                                 "file": "frame-01.jpg", "reason": "client_failed"})

    def test_delivery_diagnostics_never_persist_raw_output(self):
        result = subprocess.CompletedProcess([], 1, "private meeting text",
                                             "insufficient authentication scopes token=secret")
        error = self.archive._delivery_failure("gws", result)
        self.assertEqual(error, {"provider": "gws", "reason": "permission_missing", "exit_code": 1})
        self.assertNotIn("secret", json.dumps(error))

    def test_gws_failure_retains_safe_diagnostics(self):
        error = {}
        with patch("archive.shutil.which", return_value="/fake/gws"), \
             patch("archive.subprocess.run", return_value=subprocess.CompletedProcess(
                 [], 1, "", "invalid_grant private-details")):
            self.assertIsNone(self.archive._gws_call("gmail", "+send", diagnostics=error))
        self.assertEqual(error["reason"], "authorization_expired")
        self.assertEqual(error["provider"], "gws")

    def test_failed_send_preserves_diagnostics_without_unsafe_fallback(self):
        with patch("archive.subprocess.run", return_value=subprocess.CompletedProcess(
                 [], 1, "", "private error details")) as run:
            result = self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)}, previous={
                "drive_status": "uploaded", "drive_folder_url": "https://drive.google.com/drive/folders/a",
                "drive_pdf_url": "https://drive.google.com/file/d/b/view",
                "drive_html_url": "https://drive.google.com/file/d/c/view",
            })
        self.assertEqual(result["mail_status"], "failed")
        self.assertEqual(result["mail_error"], {"provider": "gws", "reason": "client_failed", "exit_code": 1})
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][0], "/fake/gws-personal")

    def test_attachment_and_upload_run_inside_file_directory(self):
        for flag in ("--attach", "--upload"):
            with patch("archive.subprocess.run", return_value=subprocess.CompletedProcess([], 0, '{"id":"ok"}', "")) as run:
                self.archive._gws_call("gmail", "+send", flag, str(self.pdf))
            self.assertEqual(run.call_args.kwargs["cwd"], str(self.pdf.resolve().parent))

    def test_disabled_channels_never_call_providers(self):
        settings = json.loads((self.config / "delivery.json").read_text())
        settings.update(email_enabled=False, drive_enabled=False, telegram_enabled=False)
        (self.config / "delivery.json").write_text(json.dumps(settings))
        with patch("archive.subprocess.run") as run:
            self.archive.deliver(self.detail, {"pdf_path":str(self.pdf)})
        run.assert_not_called()

    def test_enabling_email_does_not_backfill_old_meetings(self):
        settings = json.loads((self.config / "delivery.json").read_text())
        settings.update(email_enabled=True, drive_enabled=False, email_enabled_at=(datetime.now().astimezone()+timedelta(days=1)).isoformat())
        (self.config / "delivery.json").write_text(json.dumps(settings))
        with patch("archive.subprocess.run") as run:
            self.archive.deliver(self.detail, {"pdf_path":str(self.pdf)})
        run.assert_not_called()

    def test_unknown_send_is_not_automatically_repeated(self):
        with patch("archive.subprocess.run") as run:
            self.archive.deliver(self.detail, {"pdf_path":str(self.pdf)}, previous={
                "mail_status":"unknown", "drive_status":"uploaded",
                "drive_folder_url":"https://drive.google.com/drive/folders/a",
                "drive_pdf_url":"https://drive.google.com/file/d/b/view", "drive_html_url":"https://drive.google.com/file/d/c/view"})
        run.assert_not_called()

    def test_receipt_prevents_duplicate_after_report_regeneration(self):
        folder = self.archive.reports_root / "meeting-1"
        folder.mkdir()
        (folder / "delivery-receipts.json").write_text(json.dumps({
            "mail_status": "sent", "gmail_message_id": "acknowledged-id"}))
        with patch("archive.subprocess.run") as run:
            result = self.archive.deliver(self.detail, {"pdf_path": str(self.pdf)},
                previous={"mail_status": "failed", "mail_error": {"reason": "client_failed"}},
                channels={"email"})
        run.assert_not_called()
        self.assertEqual(result["mail_status"], "sent")
        self.assertEqual(result["gmail_message_id"], "acknowledged-id")
        self.assertEqual(result["mail_error"], {})

    def test_revised_report_refreshes_drive_without_resending_mail(self):
        receipts = self.archive.reports_root / "meeting-1" / "delivery-receipts.json"
        receipts.parent.mkdir()
        receipts.write_text(json.dumps({"drive_status": "uploaded", "mail_status": "sent"}))
        detail = {
            **self.detail,
            "duration_seconds": 300,
            "transcript": [{"speaker": "Ana", "text": "Pilot approved"}],
            "journal": [], "frames": [], "meeting_chat": [], "participants": [],
            "report": {
                "source_signature": "outdated", "drive_status": "uploaded",
                "mail_status": "sent", "telegram_status": "sent",
                "delivery_attempts": 3,
                "drive_folder_url": "https://drive.google.com/drive/folders/test",
                "drive_html_url": "https://drive.google.com/file/d/test-html/view",
                "drive_pdf_url": "https://drive.google.com/file/d/test-pdf/view",
            },
        }

        def print_pdf(_html, pdf):
            pdf.write_bytes(b"%PDF-test")

        def delivery_result(_detail, _report, *, previous):
            self.assertEqual(json.loads(receipts.read_text()), {"mail_status": "sent"})
            on_disk = json.loads((self.archive.reports_root / "meeting-1" / "report.json").read_text())
            self.assertEqual(on_disk["mail_status"], "sent")
            self.assertEqual(on_disk["telegram_status"], "sent")
            return {"drive_status": "uploaded", "mail_status": "sent", "telegram_status": "sent"}

        with patch.object(self.archive, "report_detail", return_value=detail), \
             patch.object(self.archive, "_print_pdf", side_effect=print_pdf), \
             patch.object(self.archive, "deliver", side_effect=delivery_result) as deliver:
            refreshed = self.archive.generate_report("meeting-1")
        self.assertTrue(refreshed["delivery_fast_retry"])
        previous = deliver.call_args.kwargs["previous"]
        self.assertEqual(previous["drive_status"], "pending")
        self.assertEqual(previous["mail_status"], "sent")
        self.assertEqual(previous["telegram_status"], "sent")


if __name__ == "__main__":
    unittest.main()
