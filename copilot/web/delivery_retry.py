"""One explicit retry at a time; durable request IDs survive browser retries."""
import re
import threading
from datetime import datetime, timezone
from after_state import CHANNELS, UPDATE_STATUS, channel_status, check_retry_destinations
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
                                                              payload.get("after") is True, payload.get("retry") is True,
                                                              payload.get("destinations")),
                                      daemon=True)
            thread.start()
            return dict(self.job)

    def _run(self, identity, request, channels, confirm, after=False, retry=False, destinations=None):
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
                    checked = self.archive.after.clock()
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
                    # A repeat can stop after one channel's receipt but before the job result.
                    last = report.get("last_delivery_request")
                    if last and report.get("last_delivery_result") == {"state": "outcome_unknown"}:
                        confirmed = {field for field in fields.values() if receipts.get(field + "_request") == last
                                     and receipts.get(field) == "sent"}
                        if confirmed:
                            report.update(receipts)
                            for field in confirmed:
                                report.pop(UPDATE_STATUS.get(field), None)
                            write_json(path, report)
                            if after and report.get("update_attempted_at"):
                                self.archive.after.resent(identity, report["update_attempted_at"])
                    acknowledged = {**report, **receipts}
                    sent = {"sent", "uploaded"}
                    if after and not retry:
                        # Recheck what After displayed under the same lock as the send.
                        if any(report.get(UPDATE_STATUS[fields[c]]) == "unknown" for c in channels & {"email", "telegram"}):
                            raise _Nothing
                        channels = {c for c in channels if channel_status(report, fields[c]) in sent
                                    and channel_status(acknowledged, fields[c]) in sent}
                    elif retry:
                        waiting = {None, "not_configured", "waiting_for_end", "pending", "needs_choice", "skipped"}
                        channels = {c for c in channels if channel_status(report, fields[c]) not in sent | waiting
                                    and (c == "twenty" or channel_status(acknowledged, fields[c]) not in sent)}
                        check_retry_destinations(settings, channels, destinations)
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
                    if "twenty" in channels and note_id:
                        if retry or crm_status in {"unknown", "failed"}:
                            previous["twenty_update_status"] = channel_status(report, "twenty_status")
                        report["twenty_note_id"] = note_id
                    repeats = {}
                    for channel in channels - {"drive"}:
                        field = fields[channel]
                        if (channel in {"email", "telegram"} and acknowledged.get(field) == "sent") or (channel == "twenty" and note_id):
                            repeats[field] = UPDATE_STATUS[field]
                        report[repeats.get(field, field)] = "unknown"
                    if repeats:
                        report["update_attempted_at"] = checked
                    write_json(path, report)
                    delivery = self.archive.deliver(detail, {**report, "pdf_path": str(pdf or "")},
                                                    previous=previous, channels=channels, manual=True, settings=settings)
                    report.update(delivery)
                    for field, update in repeats.items():
                        if delivery.get(field) == "sent":
                            report.pop(update, None)
                            if field == "twenty_status":
                                report.pop("twenty_error", None)
                        else:
                            # The original delivery still stands. Only the edit needs a retry.
                            report[update] = delivery.get(field, "unknown")
                            report[field] = "sent"
                            if field == "mail_status":
                                report["gmail_message_id"] = acknowledged.get("gmail_message_id")
                            elif field == "telegram_status":
                                report["telegram_message_id"] = acknowledged.get("telegram_message_id")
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
