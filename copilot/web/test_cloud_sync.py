import json
import time
import unittest
from unittest.mock import patch

import cloud_sync
import test_final_after_next_call as fixture
from interface_preferences import save_preferences


class CloudSyncTest(unittest.TestCase):
    def test_only_new_finished_meetings_leave_the_device(self):
        case = fixture.FinalTranscriptAfterNextCallTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.next_call_ends()
        archive = case.archive
        config = case.config / "config.json"
        config.write_text('{"other":42}')
        account = dict(url="http://127.0.0.1:18727", workspace="team", email="fern@example.invalid")
        save_preferences(config, {"cloud_account": account})
        mid = "FIRST-CALL"
        archive.after_report = lambda name: cloud_sync.schedule(archive, config, name)
        marker = archive.reports_root / mid / "cloud.json"
        with patch("cloud_sync.credentials") as store, patch("cloud_sync.upload") as send, \
                patch.object(archive, "_print_pdf", side_effect=lambda html, pdf: pdf.write_bytes(b"pdf")):
            store.return_value.get.return_value = json.dumps([account, "synthetic"])
            send.return_value = 201
            archive.finalize_history()
            self.assertTrue(marker.with_name("index.html").exists())
            send.assert_not_called()
            with patch("interface_preferences.time.time", return_value=case.start.timestamp()):
                save_preferences(config, {"cloud_sync": True})
            archive.generate_report(mid, deliver=False)
            for _ in range(500):
                if marker.exists() and json.loads(marker.read_text())["status"] == "uploaded":
                    break
                time.sleep(.01)
            self.assertEqual(json.loads(marker.read_text())["status"], "uploaded")
            send.assert_called_once()
            files = dict(send.call_args.args[-1])
            self.assertIn(b"Final goodbye", files["transcript.txt"])
            self.assertEqual(files["audio-0.m4a"], case.first / "audio.m4a")
            self.assertEqual(json.loads(config.read_text())["other"], 42)
            self.assertNotIn("synthetic", config.read_text())
            save_preferences(config, {"cloud_sync": False})
            with patch("cloud_sync.threading.Thread") as thread:
                cloud_sync.schedule(archive, config, "another")
                thread.assert_not_called()
