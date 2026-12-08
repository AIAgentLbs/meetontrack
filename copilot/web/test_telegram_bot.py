"""MEETONTRACK-135: Telegram through the user's own bot: connect from a pasted token, deliver the report."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import telegram_bot
from archive import MeetingArchive

TOKEN = "123456789:" + "A" * 35


class FakeTelegram:
    """The Bot API: a bot named example_bot; Start is pressed when `started` is set."""
    def __init__(self):
        self.started, self.sent = False, []

    def __call__(self, token, method, data=None, content_type="", timeout=20):
        assert token == TOKEN
        if method == "getMe":
            return {"username": "example_bot"}
        if method == "getUpdates":
            return [{"message": {"chat": {"type": "private", "id": 777}, "text": "/start"}}] if self.started else []
        if method == "sendDocument":
            self.sent.append(data)
            return {"message_id": 42}
        raise AssertionError(method)


class TelegramBotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "config").mkdir()
        self.archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", root / "config")
        stored = {}
        store = self.archive.delivery_settings.telegram_tokens
        for name, fn in (("get", lambda: stored.get("t", "")), ("set", lambda v: stored.update(t=v)),
                         ("delete", lambda: stored.pop("t", None))):
            patcher = patch.object(store, name, fn)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.fake = FakeTelegram()
        patcher = patch("telegram_bot._call", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.pdf = root / "meeting-report.pdf"
        self.pdf.write_bytes(b"%PDF-test")

    def test_connect_waits_for_start_then_delivers_to_that_chat(self):
        settings = self.archive.delivery_settings
        self.assertEqual(settings.telegram_connect({"token": "nonsense"})["state"], "telegram_invalid_token")
        first = settings.telegram_connect({"token": TOKEN})
        self.assertEqual((first["state"], first["link"]), ("telegram_start_needed", "https://t.me/example_bot"))
        self.assertFalse(settings.snapshot()["telegram_configured"])
        self.fake.started = True
        self.assertEqual(settings.telegram_connect({})["state"], "connected")  # Check reuses the saved token
        settings.configure({"telegram_enabled": True, "email_enabled": False, "drive_enabled": False})
        detail = {"meeting_id": "m1", "title": "Pilot call", "started_at": datetime.now().astimezone().isoformat(),
                  "status": "finished", "final_transcript": "1:1"}
        result = self.archive.deliver(detail, {"pdf_path": str(self.pdf)})
        self.assertEqual((result["telegram_status"], result["telegram_message_id"]), ("sent", 42))
        self.assertIn(b'name="chat_id"\r\n\r\n777', self.fake.sent[0])
        self.assertIn(b"%PDF-test", self.fake.sent[0])
        self.assertEqual(len(self.fake.sent), 1)
        self.archive.deliver(detail, {"pdf_path": str(self.pdf)}, previous=result)
        self.assertEqual(len(self.fake.sent), 1)  # never twice
        self.assertFalse(settings.telegram_disconnect()["telegram_configured"])

    def test_a_lost_upload_acknowledgement_is_unknown_and_a_revoked_token_asks_to_reconnect(self):
        settings = self.archive.delivery_settings
        self.fake.started = True
        settings.telegram_connect({"token": TOKEN})
        settings.configure({"telegram_enabled": True, "email_enabled": False, "drive_enabled": False})
        detail = {"meeting_id": "m2", "title": "Call", "started_at": datetime.now().astimezone().isoformat(),
                  "status": "finished", "final_transcript": "1:1"}
        for error, status in (("timeout", "unknown"), ("unauthorized", "auth_required")):
            with patch("telegram_bot.send_document", side_effect=telegram_bot.TelegramError(error)):
                result = self.archive.deliver({**detail, "meeting_id": "m-" + error}, {"pdf_path": str(self.pdf)})
            self.assertEqual(result["telegram_status"], status)


if __name__ == "__main__":
    unittest.main()
