"""One explicit retry at a time; durable request IDs survive browser retries."""
import re
import threading
from datetime import datetime, timezone
from after_state import CHANNELS, channel_status
from delivery_settings import read_json, write_json, enabled


class _Nothing(Exception):
    """Every channel the request named has been delivered since: nothing to send."""


class DeliveryRetry:
    def __init__(self, archive):
        self.archive = archive
        self.lock = threading.Lock()
        self.job = {"state": "idle"}

    def snapshot(self):
        with self.lock:
            return dict(self.job)

    def submit(self, payload):
        identity = str(payload.get("meeting_id", ""))
        request = str(payload.get("request_id", ""))
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", identity) or not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", request):
            raise ValueError("invalid_retry_request")
        channels = payload.get("channels")
        if not isinstance(channels, list) or not channels or any(c not in {"email", "drive", "telegram", "twenty"} for c in channels):
            raise ValueError("invalid_retry_channels")
        with self.lock:
            if self.job.get("state") == "sending":
                if self.job.get("request_id") == request:
                    return dict(self.job)
                raise ValueError("delivery_busy")
            self.job = {"state": "sending", "request_id": request, "meeting_id": identity}
            thread = threading.Thread(target=self._run, args=(identity, request, set(channels), payload.get("confirm") is True,
                                                              payload.get("after") is True, payload.get("retry") is True),
                                      daemon=True)
            thread.start()
            return dict(self.job)

    def _run(self, identity, request, channels, confirm, after=False, retry=False):
        result = {"state": "failed", "request_id": request, "meeting_id": identity}
        try:
            with self.archive.report_gate(self.archive.report_identity(identity)), self.archive.lock:
                path = self.archive.reports_root / identity / "report.json"
                report = read_json(path)
                if not report:
                    raise ValueError("report_not_ready")
                if report.get("last_delivery_request") == request:
                    result.update(state="complete", report=report.get("last_delivery_result", {}))
                else:
                    # Before the text is read: an edit after this moment is not in what goes out.
                    checked = self.archive.after.clock() if after else None
                    detail = self.archive.report_detail(identity)
                    if not detail or not self.archive._ready_for_delivery(detail):
                        # MEETONTRACK-94: only a final transcript is ever sent, also on request.
                        raise ValueError("final_transcript_missing" if detail and detail.get("status") == "finished"
                                         and not detail.get("final_transcript") else "meeting_not_finished")
                    pdf = self.archive.report_path(identity, "meeting-report.pdf")
                    # MEETONTRACK-120: a report saved without a PDF goes out as its HTML file.
                    standalone = self.archive.report_path(identity, "meeting-report.html")
                    if not (pdf or standalone) or not self.archive.report_matches(detail, report):
                        raise ValueError("report_not_ready")
                    settings = self.archive.delivery_settings.read()
                    if after:
                        channels = {c for c in channels if enabled(settings, c)}
                    elif any(not enabled(settings, c) for c in channels):
                        raise ValueError("channel_disabled")
                    fields = dict(CHANNELS)
                    receipts = self.archive.delivery_receipts(path.parent)
                    acknowledged = {**report, **receipts}
                    sent = {"sent", "uploaded"}
                    if after and not retry:
                        # Recheck what After displayed under the same lock as the send.
                        channels = {c for c in channels if channel_status(report, fields[c]) in sent
                                    and channel_status(acknowledged, fields[c]) in sent}
                    elif retry:
                        waiting = {None, "not_configured", "waiting_for_end", "pending", "needs_choice", "skipped"}
                        channels = {c for c in channels if channel_status(report, fields[c]) not in sent | waiting
                                    and (c == "twenty" or acknowledged.get(fields[c]) not in sent)}
                    crm_status = channel_status(acknowledged, "twenty_status")
                    note_id = acknowledged.get("twenty_note_workspace") and acknowledged.get("twenty_note_id")
                    if (crm_status == "skipped" or (after and crm_status == "needs_choice")
                            or ((after or crm_status in {"sent", "unknown"}) and not note_id)):
                        channels.discard("twenty")
                    if not channels:
                        raise _Nothing
                    if not confirm and any(acknowledged.get(fields[c]) in {"sent", "uploaded", "unknown"} for c in channels):
                        raise ValueError("resend_confirmation_required")
                    previous = dict(acknowledged)
                    for channel in channels:
                        previous[fields[channel]] = "pending"
                    if "email" in channels:
                        previous.pop("mail_error", None)
                    # Persist uncertainty BEFORE the send; a crash must never
                    # trigger an unconfirmed automatic duplicate on restart.
                    report["last_delivery_request"] = request
                    report["last_delivery_result"] = {"state": "outcome_unknown"}
                    if "email" in channels and acknowledged.get("mail_status") != "sent":
                        report["mail_status"] = "unknown"
                    if "telegram" in channels:
                        report["telegram_status"] = "unknown"
                    if "twenty" in channels:
                        if note_id:
                            if retry or crm_status in {"unknown", "failed"}:
                                previous["twenty_update_status"] = channel_status(report, "twenty_status")
                            report["twenty_note_id"] = note_id
                            report["twenty_update_status"] = "unknown"
                        else:
                            report["twenty_status"] = "unknown"
                    write_json(path, report)
                    delivery = self.archive.deliver(detail, {**report, "pdf_path": str(pdf or "")},
                                                    previous=previous, channels=channels, manual=True)
                    report.update(delivery)
                    if ("email" in channels and acknowledged.get("mail_status") == "sent"
                            and delivery.get("mail_status") != "sent"):
                        report.update(mail_status="sent", gmail_message_id=acknowledged.get("gmail_message_id"))
                    if "twenty" in channels and note_id:
                        if delivery.get("twenty_status") == "sent":
                            report.pop("twenty_update_status", None)
                            report.pop("twenty_error", None)
                        else:
                            # The original delivery still stands. Only the edit needs a retry.
                            report["twenty_update_status"] = delivery.get("twenty_status", "failed")
                            report["twenty_status"] = "sent"
                    if ("drive" in channels and acknowledged.get("drive_status") == "uploaded"
                            and delivery.get("drive_status") != "uploaded"):
                        # The job describes this failure, the report still points to the earlier upload.
                        report.update({key: value for key, value in acknowledged.items()
                                       if key.startswith("drive_") and key != "drive_error"})
                    report["delivery_checked_at"] = datetime.now(timezone.utc).isoformat()
                    report["last_delivery_result"] = delivery
                    write_json(path, report)
                    result.update(state="complete", report=delivery)
                    if after and any(delivery.get(fields[c]) in {"sent", "uploaded"} for c in channels):
                        # After's Send again reached someone: an edit made before this check is now sent
                        # (MEETONTRACK-163). One that reached no channel changes nothing.
                        self.archive.after.resent(identity, checked)
        except _Nothing:
            result.update(state="complete", report={})
        except ValueError as error:
            result["error"] = str(error)
        except Exception:
            result["error"] = "delivery_failed"
        finally:
            with self.lock:
                self.job = result
            self.archive.check_delivery_health()
