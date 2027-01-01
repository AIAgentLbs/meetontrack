"""MEETONTRACK-163: the report carries the person's edits and waits for the send gate.

All names, texts and addresses are invented.
"""

import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import archive
from archive import MeetingArchive


def iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


class AfterArchiveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        config = root / "config"
        config.mkdir()
        (config / "delivery.json").write_text(json.dumps({"email_enabled": True, "email_to": "synthetic@example.test"}))
        self.archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", config)
        self.reports = root / "reports"
        ended = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=15)
        started = ended - timedelta(minutes=20)
        meeting = root / "archive" / "m1"
        meeting.mkdir(parents=True)
        (meeting / "meeting.json").write_text(json.dumps({
            "version": 1, "meeting_id": "m1", "meeting": "Synthetic planning call", "status": "finished",
            "started_at": iso(started), "updated_at": iso(ended), "latest_at": iso(ended),
            "final_transcript": "synthetic-final",
            "segments": [{"source": "system", "timestamp": iso(started + timedelta(minutes=1)),
                          "text": "We can approve the budget for one quarter."},
                         {"source": "microphone", "timestamp": iso(started + timedelta(minutes=2)),
                          "text": "Then we send the proposal on Friday."}],
        }))
        at = lambda minutes: iso(started + timedelta(minutes=minutes))  # noqa: E731
        (config / "journal.json").write_text(json.dumps({"items": [
            {"id": "j3", "meeting_id": "m1", "category": "FACT", "text": "Budget approved for one quarter.",
             "created_at": at(3)},
            {"id": "j2", "meeting_id": "m1", "category": "COMMITMENT", "text": "We send the proposal on Friday.",
             "created_at": at(4)},
            {"id": "j1", "meeting_id": "m1", "category": "RISK", "text": "Legal review may delay the pilot.",
             "created_at": at(5)},
        ]}))
        self.now = time.time()
        self.archive.after.clock = lambda: self.now
        self.ready = True
        self.sent = 0

        def deliver(detail, meta, **kwargs):
            self.sent += 1
            return {"mail_status": "sent"}

        for name, fake in (("_print_pdf", lambda html, pdf: pdf.write_bytes(b"%PDF synthetic")),
                           ("deliver", deliver),
                           ("_ready_for_delivery", lambda detail: self.ready)):
            patcher = patch.object(self.archive, name, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def report(self) -> dict:
        return json.loads((self.reports / "m1" / "report.json").read_text())

    def page(self) -> str:
        return (self.reports / "m1" / "index.html").read_text(encoding="utf-8")

    def due_retry(self) -> None:
        self.archive.retry_pending_deliveries(meeting_ids=self.archive.after.due())

    def test_calendar_names_reach_past_reports_without_a_matching_title(self):
        from memo_writer import past_reports
        path = self.archive.archive_root / "m1/meeting.json"
        meeting = json.loads(path.read_text())
        self.archive.sync_transcript({**meeting, "remote_attendees": ["Tavi Quill", " Tavi Quill ", ""]})
        self.archive.call_events = lambda _: [{"attendees": [{"name": "Tavi Quill"}, {"name": " Tavi Quill "}]}]
        self.archive.create_due_report("m1")
        self.assertEqual(self.archive.detail("m1")["participants"], [{"name": "Tavi Quill"}])
        words = {"names": ["Tavi Quill"], "company": "", "title": []}
        self.assertTrue(past_reports(self.archive, words, datetime.now(timezone.utc)))
        self.archive.sync_transcript({**meeting, "remote_attendees": ["Other guest"]})
        self.assertEqual(self.archive.detail("m1")["participants"], [{"name": "Tavi Quill"}])

    def test_calendar_answer_after_capture_reaches_the_first_report_without_crm(self):
        self.archive.call_events = lambda _: [{"note": True}, {"attendees": [
            {"self": True, "name": "Owner"}, {"name": "Lumi Finch", "email": "lumi@example.test"}]}]
        self.assertTrue(self.archive.create_due_report("m1"))
        self.assertEqual(self.archive.detail("m1")["participants"], [{"name": "Lumi Finch", "email": "lumi@example.test"}])
        self.assertIn("Lumi Finch", self.page())

    def test_live_guests_replace_backfill_before_first_report(self):
        detail = self.archive.report_detail("m1")
        calendar = Mock()
        calendar.for_day.return_value = [{"id": "e1", "start": detail["started_at"], "end": detail["ended_at"],
                                         "attendees": [{"name": "Tavi Quill"}]}]
        self.archive.backfill_participants(calendar)
        path = self.archive.archive_root / "m1/participants.json"
        self.assertEqual(json.loads(path.read_text())["source"], "calendar_backfill")
        self.archive.call_events = lambda _: [{"attendees": [{"name": "Lumi Finch"}]}]
        self.assertTrue(self.archive.create_due_report("m1"))
        self.assertEqual(json.loads(path.read_text())["source"], "calendar")
        self.assertIn("Lumi Finch", self.page())
        self.assertNotIn("Tavi Quill", self.page())

    def test_recorder_guests_reach_memos_offline(self):
        from memo_writer import past_reports
        path = self.archive.archive_root / "m1/meeting.json"
        meeting = json.loads(path.read_text())
        self.archive.sync_transcript({**meeting, "remote_attendees": [" Tavi Quill ", "Tavi Quill", "tavi@example.test"]})
        self.archive.create_due_report("m1")
        words = {"names": ["Tavi Quill"], "company": "", "title": []}
        self.assertTrue(past_reports(self.archive, words, datetime.now(timezone.utc)))
        listed = path.with_name("participants.json")
        self.assertEqual(json.loads(listed.read_text())["participants"], [{"name": "Tavi Quill"}, {"email": "tavi@example.test"}])
        listed.unlink()  # An older recording with only meeting.json.
        self.archive.backfill_participants(None)
        self.assertTrue(past_reports(self.archive, words, datetime.now(timezone.utc)))
        self.assertFalse(self.archive.needs_report("m1"))

    def test_participant_backfill_only_one_overlap_in_90_days_no_redelivery(self):
        root = self.archive.archive_root
        path = root / "m1/meeting.json"
        meeting = json.loads(path.read_text())
        self.archive.after.send_now("m1")
        self.archive.generate_report("m1")
        self.assertEqual(self.sent, 1)
        event = {"id": "e1", "start": meeting["started_at"], "end": meeting["updated_at"], "attendees": [
            {"self": True, "name": "Owner"}, {"resource": True, "name": "Room"},
            {"name": "Tavi Quill", "email": "tavi@example.test", "responseStatus": "accepted"}]}
        calendar = Mock()
        days = {}
        for identity, age in (("old", 91), ("ambiguous", 89), ("recent", 88), ("kept", 87), ("live", 86)):
            started = datetime.now(timezone.utc) - timedelta(days=age)
            ended = started + timedelta(minutes=10)
            archive._atomic_json(root / identity / "meeting.json", dict(meeting, meeting_id=identity,
                started_at=iso(started), updated_at=iso(ended), latest_at=iso(ended),
                status="recording" if identity == "live" else "finished"))
            call = dict(event, start=iso(started + timedelta(minutes=1)), end=iso(ended))
            days[started.astimezone().date()] = [call, dict(call, id="e2")] if identity == "ambiguous" else [call]
        archive._atomic_json(root / "kept/participants.json", {"participants": [{"name": "Original"}]})
        calendar.for_day.side_effect = lambda day: days.get(day, [event, dict(event, id="e2", start=event["end"])])
        self.archive.backfill_participants(calendar)
        for identity in ("old", "ambiguous", "live"):
            self.assertFalse((root / identity / "participants.json").exists())
        for identity in ("m1", "recent"):
            self.assertTrue(self.archive._library_matches(self.archive.detail(identity), "tavi quill"))
        self.assertEqual(self.archive.detail("kept")["participants"], [{"name": "Original"}])
        self.assertFalse(self.archive.needs_report("m1"))
        self.assertEqual(self.sent, 1)
        calendar.for_day.reset_mock()
        self.archive.backfill_participants(calendar)
        calendar.for_day.assert_not_called()

    def test_backfill_is_display_only(self):
        from memo_writer import past_reports
        self.archive.generate_report("m1", on_request=True)
        before = self.archive.report_detail("m1")
        calendar = Mock()
        calendar.for_day.return_value = [{"id": "e1", "start": before["started_at"], "end": before["ended_at"],
                                         "attendees": [{"name": "Lumi Finch"}]}]
        self.archive.backfill_participants(calendar)
        self.assertEqual(before, self.archive.report_detail("m1"))
        self.assertFalse(self.archive.needs_report("m1"))
        self.assertFalse(self.archive.create_due_report("m1"))
        self.assertTrue(self.archive._library_matches(self.archive.detail("m1"), "lumi finch"))
        words = {"names": ["Lumi Finch"], "company": "", "title": []}
        self.assertTrue(past_reports(self.archive, words, datetime.now(timezone.utc)))
        self.archive.deliver.assert_not_called()

    def test_calendar_overlap_across_midnight(self):
        start = (datetime.now().astimezone() - timedelta(days=2)).replace(hour=23, minute=50, second=0, microsecond=0)
        end = start + timedelta(minutes=20)
        def event(identity, left, right):
            return {"id": identity, "start": left.isoformat(), "end": right.isoformat(),
                    "attendees": [{"name": identity}]}
        early = event("Early", start, start + timedelta(minutes=10))
        late = event("Late", start + timedelta(minutes=10), end)
        short = event("Brief", end - timedelta(seconds=1), end + timedelta(hours=1))
        main = event("Main", start, end)
        calendar = Mock()
        detail = {"started_at": start.isoformat(), "ended_at": end.isoformat()}
        for first, second, expected in (([short], [], None), ([early], [late], None), ([main], [main, late], main)):
            calendar.for_day.side_effect = lambda day: first if day == start.date() else second
            self.assertEqual(archive.recording_event(calendar, *detail.values()), expected)
        path = self.archive.archive_root / "m1/meeting.json"
        calendar.for_day.side_effect = lambda day: [early] if day == start.date() else [late]
        archive._atomic_json(path, dict(json.loads(path.read_text()), **detail))
        self.archive.backfill_participants(calendar)
        self.assertFalse(path.with_name("participants.json").exists())

    def test_rematch_respects_saved_outcomes(self):
        self.archive.generate_report("m1", deliver=False)
        path = self.reports / "m1/report.json"
        meta = dict(self.report(), twenty_status="needs_choice", twenty_rematch=archive.TWENTY_REMATCH)
        archive._atomic_json(path, meta)
        self.archive.generate_report("m1", deliver=False)
        self.assertEqual(self.report().get("twenty_rematch"), archive.TWENTY_REMATCH)
        meta.pop("twenty_rematch")
        archive._atomic_json(path, dict(meta, kb_status="too_old"))
        self.archive.after.send_now("m1")
        settings = {"twenty_enabled": True, "twenty_key_saved": True, "twenty_url": "https://crm.example.test"}
        with patch.object(self.archive.delivery_settings, "read", return_value=settings):
            for receipt in ({"twenty_note_id": "n1"}, {"twenty_status": "sent"}, {"twenty_status": "unknown"}):
                archive._atomic_json(path.with_name("delivery-receipts.json"), receipt)
                self.archive.sync_call_outcomes([], push=False)
                self.archive.deliver.assert_not_called()
            path.with_name("delivery-receipts.json").write_text('{"twenty_status":')
            self.archive.sync_call_outcomes([], push=False)
            self.archive.deliver.assert_not_called()

    def test_active_window_survives_regeneration(self):
        self.archive.generate_report("m1", deliver=False)
        path = self.reports / "m1/report.json"
        now = datetime.now(timezone.utc)
        meta = dict(self.report(), mail_status="failed", delivery_started_at=iso(now - timedelta(minutes=2)),
                    delivery_retry_at=iso(now + timedelta(minutes=13)), delivery_attempts=1)
        archive._atomic_json(path, meta)
        meeting = self.archive.archive_root / "m1/meeting.json"
        old = now - timedelta(days=20)
        archive._atomic_json(meeting, dict(json.loads(meeting.read_text()), meeting="Revised synthetic call", started_at=iso(old - timedelta(minutes=20)),
                                           updated_at=iso(old), latest_at=iso(old)))
        self.assertTrue(self.archive.create_due_report("m1"))
        self.assertFalse(self.report().get("delivery_on_request"))
        for field in ("delivery_started_at", "delivery_retry_at", "delivery_attempts"):
            self.assertEqual(self.report()[field], meta[field])
        self.archive.deliver.assert_not_called()
        self.now += 60
        self.assertTrue(self.archive._retry_report(path, {"email_enabled": True}, now + timedelta(minutes=13)))

    def test_glossary_does_not_rebuild_pending_or_delivered_reports(self):
        meeting = self.archive.archive_root / "m1/meeting.json"
        meeting.write_text(meeting.read_text().replace("one quarter", "Zel map"))
        original = meeting.read_bytes()
        self.archive.generate_report("m1", deliver=False)
        before, html = self.report(), self.page()
        archive._atomic_json(self.archive.config_root / "config.json",
                             {"glossary": [{"name": "Zelmap", "mishearings": ["zel map"]}]})
        for status in ("pending", "sent"):
            archive._atomic_json(self.reports / "m1/report.json", dict(before, mail_status=status))
            detail = self.archive.report_detail("m1")
            self.assertIn("Zelmap", detail["transcript"][0]["text"])
            self.assertIn("Zel map", detail["transcript"][0]["original_text"])
            self.assertEqual(detail["raw_signature"], before["raw_signature"])
            self.assertEqual(self.archive.source_signature(detail), before["source_signature"])
            self.assertFalse(self.archive.needs_report("m1"))
            self.archive.create_due_report("m1")
            self.assertEqual(self.sent, 0)
            self.assertEqual(self.page(), html)
            self.assertEqual(meeting.read_bytes(), original)
        self.archive.generate_report("m1", deliver=False)
        self.assertIn("Zelmap", self.page())

    def test_product_cards_keep_released_report_signatures(self):
        rows = [{"id": kind, "meeting_id": "m1", "category": kind, "text": "SpindleFox"}
                for kind in ("SERVICE", "PRODUCT")]
        archive._atomic_json(self.archive.config_root / "journal.json", {"items": rows})
        detail = self.archive.report_detail("m1")
        # The released version signed both rows before displaying the report.
        original = self.archive.source_signature({**detail, "journal": rows})
        for status in ("pending", "sent"):
            archive._atomic_json(self.reports / "m1/report.json", {
                "mail_status": status, "raw_signature": detail["raw_signature"], "source_signature": original})
            self.archive.finalize_history()
            self.archive._print_pdf.assert_not_called()
            self.assertEqual(self.sent, 0)
            self.assertEqual(self.archive.source_signature(self.archive.report_detail("m1")), original)
        self.assertEqual(self.archive._report_html(detail, []).count("SpindleFox"), 1)

    def test_retry_cannot_send_a_removed_fact_on_upgrade(self):
        self.archive.generate_report("m1", deliver=False)
        meta = self.report()
        meta.pop("raw_signature")
        meta.update(mail_status="sent", drive_status="uploaded", telegram_status="failed")
        path = self.reports / "m1/report.json"
        archive._atomic_json(path, meta)
        self.now = time.time() + 1
        self.archive.after.remove("m1", "journal:j3", True)
        self.now += 120
        settings = {"telegram_enabled": True, "telegram_chat_id": "123"}
        for _ in range(2):
            self.archive._retry_report(path, settings, datetime.now(timezone.utc))
        self.assertEqual(self.sent, 0)
        self.assertTrue(self.archive.needs_report("m1"))
        self.archive.generate_report("m1", deliver=False)
        self.assertNotIn("Budget approved for one quarter.", self.page())

    def test_next_call_journal_does_not_rebuild_an_older_delivery(self):
        self.archive.generate_report("m1", deliver=False)
        meta = self.report()
        meta.pop("raw_signature")
        meta.update(source_signature="older spelling", mail_status="sent")
        archive._atomic_json(self.reports / "m1/report.json", meta)
        journal = self.archive.config_root / "journal.json"
        later = (self.reports / "m1/index.html").stat().st_mtime + 600
        os.utime(journal, (later, later))
        self.assertFalse(self.archive.needs_report("m1"))

    def old_delivery(self):
        self.archive.generate_report("m1", deliver=False)
        meta = self.report()
        meta.pop("raw_signature")
        meta.update(source_signature="older spelling", mail_status="sent")
        archive._atomic_json(self.reports / "m1/report.json", meta)

    def test_verdict_after_an_old_delivery_refreshes_it(self):
        self.old_delivery()
        for minutes, stale in ((-5, False), (5, True)):
            at = datetime.now(timezone.utc) + timedelta(minutes=minutes)
            archive._atomic_json(self.archive.config_root / "fact-checks.json", {"items": [
                {"id": "f1", "meeting_id": "m1", "status": "contradicted", "claim": "The call is on Thursday.",
                 "created_at": iso(at), "checked_at": iso(at)}]})
            meta = self.report()
            meta.pop("raw_signature", None)
            archive._atomic_json(self.reports / "m1/report.json", meta)
            self.assertEqual(self.archive.needs_report("m1"), stale)

    def test_edit_before_an_old_delivery_does_not_rebuild_it(self):
        self.archive.after.remove("m1", "journal:j3", True)
        self.old_delivery()
        later = time.time() + 60  # the delivery itself writes after.json once more
        os.utime(self.reports / "m1/after.json", (later, later))
        self.assertFalse(self.archive.needs_report("m1"))

    def test_drive_receipt_before_report_write_counts_as_delivery(self):
        self.archive.generate_report("m1", deliver=False)
        meta = self.report()
        meta.pop("raw_signature")
        meta.update(source_signature="older spelling", drive_status="pending")
        archive._atomic_json(self.reports / "m1/report.json", meta)
        archive._atomic_json(self.reports / "m1/delivery-receipts.json", {"drive_status": "uploaded"})
        self.assertFalse(self.archive.needs_report("m1"))
        self.assertEqual(self.report()["drive_status"], "uploaded")

    def test_recorder_identity_changes_a_delivered_report(self):
        directory = self.reports.parent / "recordings/call"
        directory.mkdir(parents=True)
        path = self.archive.archive_root / "m1/meeting.json"
        archive._atomic_json(path, dict(json.loads(path.read_text()), recording_dir=str(directory)))
        self.archive.frames_provider = lambda: [{"meeting_id": "m1", "window_title": "Tavi Quill's Personal Meeting Room"}]
        self.archive.generate_report("m1", deliver=False)
        archive._atomic_json(self.reports / "m1/report.json", dict(self.report(), mail_status="sent"))
        with patch.object(self.archive, "generate_report") as generate:
            self.archive.finalize_history()
            generate.assert_not_called()
            archive._atomic_json(directory / "speakers.json", {"speakers": {"me": {"name": "Tavi Quill"}}})
            self.archive.finalize_history()
            generate.assert_called_once()

    def test_first_ready_report_waits_while_shown(self):
        start = self.now
        self.archive.generate_report("m1")
        self.assertEqual(self.sent, 0)
        self.assertTrue(self.report().get("ready_at"))
        self.now = start + 10
        self.due_retry()
        self.assertEqual(self.sent, 0)
        self.now = start + 31
        self.due_retry()
        self.assertEqual(self.sent, 1)

    def test_one_fast_retry_then_original_backoff_even_across_rebuild_and_restart(self):
        self.archive.deliver.side_effect = None
        self.archive.deliver.return_value = {"mail_status": "failed", "telegram_status": "sent"}
        self.archive.generate_report("m1")
        self.now += 31
        self.due_retry()  # The first send usually happens in the retry loop.
        path = self.reports / "m1/report.json"
        first = self.report()
        self.archive.generate_report("m1")
        self.assertEqual(self.archive.deliver.call_count, 1)
        self.assertEqual(self.report()["delivery_retry_at"], first["delivery_retry_at"])
        root = self.reports.parent
        restarted = MeetingArchive(root / "recordings", root / "archive", self.reports, root / "config")
        restarted.after.clock = lambda: self.now
        with patch.object(restarted, "deliver", return_value={"mail_status": "failed"}) as send:
            for delay in (1, 15, 30, 60):
                meta = self.report()
                due = datetime.fromisoformat(meta["delivery_checked_at"]) + timedelta(minutes=delay)
                self.assertEqual(datetime.fromisoformat(meta["delivery_retry_at"]), due)
                for early in (due - timedelta(seconds=1), due - timedelta(microseconds=1)):
                    self.assertFalse(restarted._retry_report(path, {"email_enabled": True}, early))
                self.assertTrue(restarted._retry_report(path, {"email_enabled": True}, due))
                self.assertEqual(send.call_args.kwargs["previous"]["telegram_status"], "sent")
            self.assertNotIn("delivery_retry_at", self.report())
            self.assertFalse(restarted._retry_report(path, {"email_enabled": True}, due + timedelta(hours=2)))
            self.assertEqual(send.call_count, 4)

    def test_immediate_send_and_exception_use_the_same_schedule(self):
        self.archive.after.send_now("m1")
        self.archive.deliver.side_effect = None
        self.archive.deliver.return_value = {"mail_status": "failed"}
        self.archive.generate_report("m1")
        first = self.report()
        due = datetime.fromisoformat(first["delivery_checked_at"]) + timedelta(minutes=1)
        self.assertEqual(datetime.fromisoformat(first["delivery_retry_at"]), due)
        with patch("archive.traceback.print_exc"):
            self.archive._record_retry_error(self.reports / "m1/report.json", due, RuntimeError("offline"))
        self.assertEqual(datetime.fromisoformat(self.report()["delivery_retry_at"]), due + timedelta(minutes=15))

    def test_throw_on_initial_delivery_does_not_allow_an_immediate_retry(self):
        self.archive.after.send_now("m1")
        self.archive.deliver.side_effect = RuntimeError("offline")
        with patch("archive.traceback.print_exc"), self.assertRaises(RuntimeError):
            self.archive.generate_report("m1")
        self.assertEqual(self.archive.retry_pending_deliveries(), 0)
        self.archive.deliver.assert_called_once()
        meta = self.report()
        self.assertEqual(datetime.fromisoformat(meta["delivery_retry_at"]) - datetime.fromisoformat(meta["delivery_checked_at"]),
                         timedelta(minutes=1))

    def test_legacy_deadline_is_honoured_without_an_extra_fast_retry(self):
        self.archive.generate_report("m1")
        self.now += 31
        path = self.reports / "m1/report.json"
        due = datetime.now().astimezone() + timedelta(minutes=12)
        archive._atomic_json(path, dict(self.report(), mail_status="failed", delivery_retry_at=due.isoformat()))
        self.assertFalse(self.archive._retry_report(path, {"email_enabled": True}, due - timedelta(seconds=1)))
        self.assertTrue(self.archive._retry_report(path, {"email_enabled": True}, due))
        self.assertEqual(datetime.fromisoformat(self.report()["delivery_retry_at"]), due + timedelta(minutes=30))

    def test_held_report_never_goes(self):
        self.archive.after.hold("m1")
        self.archive.generate_report("m1")
        self.now += 2 * 3600
        self.archive.retry_pending_deliveries()
        self.due_retry()
        self.assertEqual(self.sent, 0)
        self.archive.after.send_now("m1")
        self.due_retry()
        self.assertEqual(self.sent, 1)
        self.assertTrue(self.report().get("delivery_started_at"))

    def test_send_now_after_the_window_is_one_attempt_for_just_this_report(self):
        self.archive.after.hold("m1")
        self.archive.generate_report("m1")
        path = self.reports / "m1" / "report.json"
        old = iso(datetime.now(timezone.utc) - timedelta(days=4))
        path.write_text(json.dumps({**self.report(), "generated_at": old}))
        other = self.reports / "m2"
        other.mkdir()
        (other / "report.json").write_text(path.read_text())
        (other / "after.json").write_text(json.dumps({"send_now_at": self.now - 4 * 86400}))
        with patch.object(self.archive, "report_detail", wraps=self.archive.report_detail) as detail:
            self.archive.retry_pending_deliveries()
            self.assertEqual(self.sent, 0)
            self.archive.after.send_now("m1")
            self.due_retry()
            self.assertEqual(self.sent, 1)
            self.archive.after.send_now("m1")
            self.due_retry()
            self.archive.retry_pending_deliveries()
            self.assertEqual(self.sent, 1)
            self.assertTrue(all(call.args[0] == "m1" for call in detail.call_args_list))
        self.assertTrue(self.report()["delivery_on_request"])
        self.assertNotIn("delivery_retry_at", self.report())

    def test_send_now_after_restart_on_request_failure_is_visible_and_never_retried(self):
        self.archive.after.hold("m1")
        self.archive.generate_report("m1", on_request=True)
        self.archive.after = archive.AfterState(self.reports)  # No in-memory list of held reports.
        self.archive.deliver.side_effect = None
        self.archive.deliver.return_value = {"mail_status": "failed"}
        self.archive.after.send_now("m1")
        self.due_retry()
        self.archive.deliver.assert_called_once()
        self.archive.after.send_now("m1")
        self.due_retry()
        self.assertEqual(self.archive.retry_pending_deliveries(), 0)
        self.archive.deliver.assert_called_once()
        self.assertNotIn("delivery_retry_at", self.report())
        health = self.archive.delivery_health()
        self.assertEqual(health["channels"]["gmail"]["issues"], [{"meeting_id": "m1", "reason": "retry_expired"}])

    def test_held_report_with_the_crm_is_not_a_failure(self):
        """A held report waits on every channel, the CRM included: no delivery failure after 15 min (J, final M1)."""
        settings = {"email_enabled": True, "email_to": "synthetic@example.test", "twenty_enabled": True,
                    "twenty_url": "https://crm.example.test", "twenty_key_saved": True}
        (self.archive.config_root / "delivery.json").write_text(json.dumps(settings))
        self.archive.after.hold("m1")
        self.archive.generate_report("m1")
        self.assertEqual(self.report()["twenty_status"], "waiting_for_end")
        later = datetime.now().astimezone() + timedelta(minutes=20)
        twenty = self.archive.delivery_monitor.snapshot(settings, now=later)["channels"]["twenty"]
        self.assertEqual(twenty["failed"] + twenty["action_required"], 0)

    def test_send_now_waits_for_final_transcript(self):
        self.ready = False
        self.archive.after.send_now("m1")
        self.archive.generate_report("m1")
        self.archive.retry_pending_deliveries()
        self.assertEqual(self.sent, 0)
        self.ready = True
        self.archive.generate_report("m1")
        self.assertEqual(self.sent, 1)

    def test_edit_goes_into_report_and_pauses(self):
        start = self.now
        self.archive.generate_report("m1")
        before = self.archive.source_signature(self.archive.report_detail("m1"))
        self.now = start + 5
        self.archive.after.edit("m1", "summary", "Budget approved for one quarter.\nPilot starts in March.")
        detail = self.archive.report_detail("m1")
        self.assertEqual(self.archive.report_summary(detail),
                         ["Budget approved for one quarter.", "Pilot starts in March."])
        self.assertNotEqual(self.archive.source_signature(detail), before)
        self.archive.generate_report("m1")  # what the next history pass does
        self.assertIn("Pilot starts in March.", self.page())
        self.assertEqual(self.sent, 0)
        self.now = start + 5 + 20
        self.due_retry()
        self.archive.retry_pending_deliveries()
        self.assertEqual(self.sent, 0)
        self.now = start + 5 + 31
        self.due_retry()
        self.assertEqual(self.sent, 1)

    def test_hold_pressed_while_retry_prepares_wins(self):
        start = self.now
        self.archive.generate_report("m1")
        self.now = start + 31
        real = self.archive.report_gate

        def gate(identity):
            self.archive.after.hold("m1")  # pressed after retry checked the gate, before it sends
            return real(identity)

        with patch.object(self.archive, "report_gate", side_effect=gate):
            self.due_retry()
        self.assertEqual(self.sent, 0)
        self.archive.after.send_now("m1")
        self.archive.retry_pending_deliveries()
        self.assertEqual(self.sent, 1)

    def test_removed_item_left_out(self):
        self.archive.after.remove("m1", "journal:j1", True)
        self.assertNotIn("j1", [item.get("id") for item in self.archive.report_detail("m1")["journal"]])
        self.archive.generate_report("m1")
        self.assertNotIn("Legal review may delay the pilot.", self.page())
        self.archive.after.remove("m1", "journal:j1", False)
        self.assertIn("j1", [item.get("id") for item in self.archive.report_detail("m1")["journal"]])
        self.archive.generate_report("m1")
        self.assertIn("Legal review may delay the pilot.", self.page())

    def test_history_pass_sees_edits(self):
        with patch.object(self.archive, "create_due_report", return_value=False) as due:
            self.archive.finalize_history()
            self.archive.finalize_history()
            self.assertEqual(due.call_count, 1)
            self.archive.after.edit("m1", "next_steps", "Send the proposal on Friday.")
            self.archive.finalize_history()
            self.assertEqual(due.call_count, 2)

    def test_unedited_summary_is_unchanged(self):
        detail = self.archive.report_detail("m1")
        self.assertFalse((self.reports / "m1" / "after.json").exists())
        self.assertNotIn("after_edits", {k for k, v in detail.items() if v})
        summary = self.archive.report_summary(detail)
        steps = self.archive.report_next_steps(detail)
        self.assertEqual(summary, ["Budget approved for one quarter.", "We send the proposal on Friday."])
        self.assertEqual(steps, [])  # neither line names an explicit next action
        page = self.archive._report_html(detail, [])
        for line in summary:
            self.assertIn(f"<li>{line}</li>", page)
        self.assertIn("Автоматически выделенных следующих шагов нет", page)
        self.archive.after.edit("m1", "next_steps", "\n".join(f"Step {n}" for n in range(12)) + "\n\n")
        self.assertEqual(self.archive.report_next_steps(self.archive.report_detail("m1")),
                         [f"Step {n}" for n in range(10)])


class DeliveryLoopTests(unittest.TestCase):
    def test_due_reports_go_first_and_the_full_scan_once_a_minute(self):
        import threading
        import server

        calls = []
        stop = threading.Event()

        def retry(**kwargs):
            calls.append(kwargs)
            if len(calls) == 3:
                stop.set()

        with patch.object(server.TRANSCRIPT, "stop", stop), \
             patch.object(server, "DELIVERY_WAKE") as wake, \
             patch.object(server.ARCHIVE.after, "due", side_effect=[{"m1"}, set(), {"m2"}]), \
             patch.object(server.ARCHIVE, "retry_pending_deliveries", side_effect=retry):
            server.delivery_loop()
        self.assertEqual(calls, [{"meeting_ids": {"m1"}}, {}, {"meeting_ids": {"m2"}}])
        wake.wait.assert_called_with(5)


if __name__ == "__main__":
    unittest.main()


class AtomicWriteRetryTests(unittest.TestCase):
    def test_a_briefly_held_target_is_retried_not_lost(self):
        """User report 2026-12-10: Windows WinError 5 on rename lost an analysis pass."""
        import pathlib
        from unittest import mock
        real, calls = pathlib.Path.replace, []

        def held(self, target):
            calls.append(target)
            if len(calls) < 3:
                raise PermissionError(5, "Access is denied")
            return real(self, target)
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(pathlib.Path, "replace", held):
            archive._atomic_json(Path(directory) / "x.json", {"a": 1})
            self.assertEqual(json.loads((Path(directory) / "x.json").read_text()), {"a": 1})
        self.assertEqual(len(calls), 3)
