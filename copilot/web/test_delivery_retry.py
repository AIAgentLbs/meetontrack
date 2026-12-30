import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch
from archive import MeetingArchive
from delivery_retry import DeliveryRetry


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        self.archive=MeetingArchive(root/"recordings",root/"archive",root/"reports",root/"config")
        self.archive.config_root.mkdir(exist_ok=True)
        (self.archive.config_root/"delivery.json").write_text(json.dumps({"email_enabled":True,"email_to":"a@example.com"}))
        directory=self.archive.reports_root/"call-1"
        directory.mkdir()
        (directory/"meeting-report.pdf").write_bytes(b"%PDF-test")
        self.path=directory/"report.json"
        self.path.write_text(json.dumps({"mail_status":"failed","generated_at":datetime.now(timezone.utc).isoformat()}))
        self.retry=DeliveryRetry(self.archive)
        self.matches=True
        self.detail={"meeting_id":"call-1","status":"finished","final_transcript":"1:1","ended_at":(datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat()}

    def run_retry(self, confirm=False):
        with patch.object(self.archive,"report_detail",return_value=self.detail), \
             patch.object(self.archive,"report_matches",return_value=self.matches), \
             patch.object(self.archive,"deliver",return_value={"mail_status":"sent","gmail_message_id":"test-id"}) as send:
            self.retry._run("call-1","request-0123456789",{"email"},confirm)
        return send

    def test_success_request_is_idempotent(self):
        self.run_retry().assert_called_once()
        self.run_retry().assert_not_called()
        self.assertEqual(json.loads(self.path.read_text())["mail_status"],"sent")

    def test_drive_failed_resend_keeps_the_earlier_copy_and_mail_error(self):
        self.detail.update(title="Synthetic")
        (self.archive.config_root / "delivery.json").write_text('{"drive_remote": "test:reports"}')
        report = json.loads(self.path.read_text())
        report.update(drive_status="uploaded", drive_folder="original", mail_error={"reason": "client_failed"})
        self.path.write_text(json.dumps(report))
        with patch.object(self.archive, "report_detail", return_value=self.detail), \
             patch.object(self.archive, "report_matches", return_value=True), \
             patch("archive.subprocess.run", side_effect=OSError("private")):
            self.retry._run("call-1", "request-0123456789", {"drive"}, True)
        stored = json.loads(self.path.read_text())
        self.assertEqual((stored["drive_status"], stored["drive_folder"]), ("uploaded", "original"))
        self.assertEqual(stored["mail_error"], report["mail_error"])
        self.assertEqual(stored["drive_error"]["reason"], "client_unavailable")
        self.assertEqual(self.retry.snapshot()["report"]["drive_status"], "failed")
        receipts = json.loads((self.path.parent / "delivery-receipts.json").read_text())
        self.assertEqual(receipts["drive_status"], "uploaded")
        self.assertEqual(receipts["drive_error"], stored["drive_error"])

    def test_sent_message_requires_confirmation(self):
        self.path.write_text(json.dumps({"mail_status":"sent"}))
        self.run_retry().assert_not_called()
        self.assertEqual(self.retry.snapshot()["error"],"resend_confirmation_required")

    def test_failed_resend_keeps_delivered_mail(self):
        self.path.write_text(json.dumps({**json.loads(self.path.read_text()), "mail_status": "sent", "gmail_message_id": "original"}))
        self.detail["title"] = "Example"
        with patch.object(self.archive, "report_detail", return_value=self.detail), \
             patch.object(self.archive, "report_matches", return_value=True), \
             patch.object(self.archive, "_gws_call", return_value=None):
            self.retry._run("call-1", "r" * 16, {"email"}, True, after=True)
        report = json.loads(self.path.read_text())
        self.assertEqual((report["mail_status"], report["gmail_message_id"]), ("sent", "original"))
        self.assertEqual(report["last_delivery_result"]["mail_status"], "unknown")
        self.assertNotIn("mail_status", self.archive.delivery_receipts(self.path.parent))

    def test_send_again_only_delivered_channels(self):
        (self.archive.config_root / "delivery.json").write_text(json.dumps({
            "email_enabled": True, "email_to": "added@example.test", "twenty_enabled": True,
            "twenty_url": "https://crm.example.test", "twenty_key_saved": True}))
        self.path.write_text(json.dumps({"twenty_status": "sent", "twenty_note_id": "note-1", "twenty_note_workspace": "w"}))
        with patch.object(self.archive, "report_detail", return_value=self.detail), \
             patch.object(self.archive, "report_matches", return_value=True), \
             patch.object(self.archive, "deliver", return_value={"twenty_status": "sent"}) as send:
            self.retry._run("call-1", "r" * 16, {"email", "twenty"}, True, after=True)
            self.assertEqual(send.call_args.kwargs["channels"], {"twenty"})

    def test_retry_reconciles_uncertain_note_update(self):
        from test_twenty_crm import FakeCRM, KEY, TwentyClient
        from after_state import after_payload
        settings = {"twenty_enabled": True, "twenty_url": "https://crm.example.test", "twenty_key_saved": True}
        (self.archive.config_root / "delivery.json").write_text(json.dumps(settings))
        client = TwentyClient(settings["twenty_url"], KEY)
        fake = client._request = FakeCRM()
        self.detail.update(title="Synthetic", started_at=datetime.now(timezone.utc).isoformat())
        with patch.object(self.archive, "report_detail", return_value=self.detail), \
             patch.object(self.archive, "report_matches", return_value=True), \
             patch.object(self.archive.delivery_settings, "twenty_client", return_value=client):
            delivered = self.archive.deliver(self.detail, {}, previous={"twenty_choice": {"object": "company", "id": "c1"}})
            self.path.write_text(json.dumps({**json.loads(self.path.read_text()), **delivered}))
            self.detail["after_edits"] = {"summary": "New summary"}
            fake.calls.clear()
            fake.fail = {("PATCH", "/notes"): "timeout"}
            self.retry._run("call-1", "r" * 16, {"twenty"}, True, after=True)
            self.detail["report"] = json.loads(self.path.read_text())
            self.assertEqual(self.detail["report"]["twenty_status"], "sent")
            send = after_payload(self.archive, "call-1", settings, 0)["send"]
            self.assertEqual(send["state"], "failed")
            self.assertEqual(send["channels"][0]["status"], "unknown")
            self.assertTrue(send["channels"][0]["can_update"])
            fake.fail.clear()
            self.retry._run("call-1", "s" * 16, {"twenty"}, True, after=True, retry=True)
            self.assertEqual(self.retry.snapshot()["report"]["twenty_status"], "sent")
            self.assertEqual(len(fake.methods("PATCH")), 2)
            # The next PATCH succeeded but its acknowledgement was lost.
            self.detail["after_edits"] = {"summary": "Final summary"}
            fake.fail = {("PATCH", "/notes"): "timeout"}
            self.retry._run("call-1", "t" * 16, {"twenty"}, True, after=True)
            fake.note.update(fake.methods("PATCH")[-1][3], updatedAt="2026-11-11T15:00:00Z")
            fake.fail.clear()
            fake.calls.clear()
            self.retry._run("call-1", "u" * 16, {"twenty"}, True, after=True, retry=True)
            self.assertEqual(self.retry.snapshot()["report"]["twenty_status"], "sent")
            self.assertEqual([(m, p) for m, p, *_ in fake.calls], [("GET", "/notes/note-1")])
            self.detail["report"] = json.loads(self.path.read_text())
            self.assertEqual(after_payload(self.archive, "call-1", settings, 0)["send"]["state"], "sent")

    def test_send_again_uses_the_receipt_and_only_patches_the_edited_note(self):
        from test_twenty_crm import FakeCRM, KEY, TwentyClient
        (self.archive.config_root / "delivery.json").write_text(json.dumps({
            "twenty_enabled": True, "twenty_url": "https://crm.example.com", "twenty_key_saved": True}))
        client = TwentyClient("https://crm.example.com", KEY)
        fake = client._request = FakeCRM()
        self.detail.update(title="Synthetic", journal=[{"category": "COMMITMENT", "text": "Draft the plan"}])
        receipt = self.path.with_name("delivery-receipts.json")
        with patch.object(self.archive, "report_detail", return_value=self.detail), \
             patch.object(self.archive, "report_matches", return_value=True), \
             patch.object(self.archive.delivery_settings, "twenty_client", return_value=client):
            self.archive.deliver(self.detail, {}, previous={"twenty_choice": {"object": "company", "id": "c1"}})
            self.path.write_text(json.dumps({**json.loads(self.path.read_text()), "twenty_status": "sent"}))
            self.detail["after_edits"] = {"summary": "New summary", "next_steps": "Recheck the plan"}
            fake.calls.clear()
            self.retry._run("call-1", "r" * 16, {"twenty"}, True, after=True)
            self.assertEqual(self.retry.snapshot()["report"]["twenty_status"], "sent")
            self.retry._run("call-1", "r" * 16, {"twenty"}, True, after=True)
            self.assertEqual([(m, path) for m, path, *_ in fake.calls], [("GET", "/notes/note-1"), ("PATCH", "/notes")])
            markdown = fake.note["bodyV2"]["markdown"]
            self.assertIn("New summary", markdown)
            self.assertIn("Recheck the plan", markdown)
            self.assertNotIn("Draft the plan", markdown)
            for path in (receipt, self.path):
                saved = json.loads(path.read_text())
                self.assertEqual(saved["twenty_note_updated_at"], fake.note["updatedAt"])
                self.assertEqual(saved["twenty_target"]["id"], "c1")
            fake.note["updatedAt"] = "2026-11-11T14:00:00Z"
            self.retry._run("call-1", "s" * 16, {"twenty"}, True, after=True)
            self.assertEqual(self.retry.snapshot()["report"]["twenty_status"], "failed")
            self.assertEqual(json.loads(receipt.read_text())["twenty_note_id"], "note-1")
            self.archive.deliver(self.detail, {}, previous=json.loads(self.path.read_text()))
            self.assertEqual(len(fake.methods("PATCH")), 1)
            self.assertEqual(fake.methods("POST"), [])

    def test_send_again_never_creates_a_note_without_a_saved_id_or_after_an_uncertain_create(self):
        (self.archive.config_root / "delivery.json").write_text(json.dumps({
            "twenty_enabled": True, "twenty_url": "https://crm.example.com", "twenty_key_saved": True}))
        with patch.object(self.archive, "report_detail", return_value=self.detail), \
             patch.object(self.archive, "report_matches", return_value=True), patch.object(self.archive, "deliver") as send:
            for status in ("sent", "unknown", "skipped", "needs_choice", None):
                self.path.write_text(json.dumps({"twenty_status": status}))
                self.retry._run("call-1", "r" * 16, {"twenty"}, True, after=True)
            self.path.write_text(json.dumps({"twenty_status": "unknown", "twenty_note_id": "deleted"}))
            self.retry._run("call-1", "s" * 16, {"twenty"}, True, after=True)
            self.path.write_text(json.dumps({"twenty_status": "sent", "twenty_note_id": "older"}))  # no workspace recorded
            self.retry._run("call-1", "t" * 16, {"twenty"}, True, after=True)
            send.assert_not_called()

    def test_unreadable_receipts_require_confirmation(self):
        (self.path.parent/"delivery-receipts.json").write_text('{"mail_status": "se')
        self.run_retry().assert_not_called()
        self.assertEqual(self.retry.snapshot()["error"],"resend_confirmation_required")

    def test_disabled_channel_cannot_be_retried(self):
        (self.archive.config_root/"delivery.json").write_text('{"email_enabled":false}')
        self.run_retry().assert_not_called()
        self.assertEqual(self.retry.snapshot()["error"],"channel_disabled")

    def test_active_recording_cannot_be_retried(self):
        self.detail["status"]="recording"
        self.run_retry().assert_not_called()
        self.assertEqual(self.retry.snapshot()["error"],"meeting_not_finished")

    def test_live_text_is_not_sent_on_request(self):
        # MEETONTRACK-94: "Send again" waits for the final transcript like any send.
        del self.detail["final_transcript"]
        self.run_retry(confirm=True).assert_not_called()
        self.assertEqual(self.retry.snapshot()["error"],"final_transcript_missing")

    def test_pdf_from_older_text_is_not_sent_on_request(self):
        self.matches=False  # Made from live text before the final transcript was imported.
        self.run_retry(confirm=True).assert_not_called()
        self.assertEqual(self.retry.snapshot()["error"],"report_not_ready")

    def test_invalid_identity_rejected(self):
        with self.assertRaises(ValueError):
            self.retry.submit({"meeting_id":"../outside","request_id":"request-0123456789","channels":["email"]})


if __name__ == "__main__":
    unittest.main()
