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
    """The Bot API: a bot named example_bot; `updates` holds the messages people sent it."""
    def __init__(self):
        self.updates, self.sent = [], []

    def start(self, chat_id, text, name="Owner"):
        self.updates.append({"message": {"chat": {"type": "private", "id": chat_id, "first_name": name}, "text": text}})

    def __call__(self, token, method, data=None, content_type="", timeout=20):
        assert token == TOKEN
        if method == "getMe":
            return {"username": "example_bot"}
        if method == "getUpdates":
            return list(self.updates)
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

    def pair(self):
        settings = self.archive.delivery_settings
        first = settings.telegram_connect({"token": TOKEN})
        code = first["link"].split("?start=")[1]
        self.fake.start(777, f"/start {code}")
        shown = settings.telegram_connect({})
        settings.telegram_confirm({"chat_id": shown["chat_id"]})
        settings.configure({"telegram_enabled": True, "email_enabled": False, "drive_enabled": False})

    def test_only_the_chat_with_this_install_code_is_offered_and_nothing_goes_before_confirmation(self):
        settings = self.archive.delivery_settings
        self.assertEqual(settings.telegram_connect({"token": "nonsense"})["state"], "telegram_invalid_token")
        first = settings.telegram_connect({"token": TOKEN})
        self.assertEqual(first["state"], "telegram_start_needed")
        self.assertTrue(first["link"].startswith("https://t.me/example_bot?start="))
        code = first["link"].split("?start=")[1]
        # Bot names are public: a plain Start, or a wrong code, from someone else is never offered.
        self.fake.start(666, "/start")
        self.fake.start(665, "/start guessed")
        self.assertEqual(settings.telegram_connect({})["state"], "telegram_start_needed")
        self.fake.start(777, f"/start {code}", "Owner")
        shown = settings.telegram_connect({})
        self.assertEqual((shown["state"], shown["chat"], shown["chat_id"]), ("telegram_confirm", "Owner", 777))
        self.assertFalse(settings.snapshot()["telegram_configured"])  # fails closed until confirmed
        with self.assertRaises(ValueError):
            settings.telegram_confirm({"chat_id": 666})
        self.assertTrue(settings.telegram_confirm({"chat_id": 777})["telegram_configured"])
        # Once confirmed, a later Start with an old code or none does not move the recipient.
        self.fake.start(666, f"/start {code}", "Stranger")
        self.assertEqual(settings.telegram_connect({})["state"], "connected")
        self.assertEqual(settings.read()["telegram_chat_id"], 777)

    def test_delivers_once_to_the_confirmed_chat(self):
        self.pair()
        detail = {"meeting_id": "m1", "title": "Pilot call", "started_at": datetime.now().astimezone().isoformat(),
                  "status": "finished", "final_transcript": "1:1"}
        result = self.archive.deliver(detail, {"pdf_path": str(self.pdf)})
        self.assertEqual((result["telegram_status"], result["telegram_message_id"]), ("sent", 42))
        self.assertIn(b'name="chat_id"\r\n\r\n777', self.fake.sent[0])
        self.archive.deliver(detail, {"pdf_path": str(self.pdf)}, previous=result)
        self.assertEqual(len(self.fake.sent), 1)  # never twice
        self.assertFalse(self.archive.delivery_settings.telegram_disconnect()["telegram_configured"])

    def test_a_lost_upload_acknowledgement_is_unknown_and_a_revoked_token_asks_to_reconnect(self):
        self.pair()
        detail = {"meeting_id": "m2", "title": "Call", "started_at": datetime.now().astimezone().isoformat(),
                  "status": "finished", "final_transcript": "1:1"}
        for error, status in (("timeout", "unknown"), ("unauthorized", "auth_required")):
            with patch("telegram_bot.send_document", side_effect=telegram_bot.TelegramError(error)):
                result = self.archive.deliver({**detail, "meeting_id": "m-" + error}, {"pdf_path": str(self.pdf)})
            self.assertEqual(result["telegram_status"], status)


if __name__ == "__main__":
    unittest.main()
