"""MEETONTRACK-242 and -204: a call's outcome reaches the hub its memo names; old CRM picks are matched again."""
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import knowledge_hub
from archive import MeetingArchive, TWENTY_REMATCH

MEMO = ("Профиль: sales/clients/oleg/PROFILE.md\nhttps://git.example.com/me/sales/-/blob/main/clients/oleg/PROFILE.md\n"
        "Мемо: sales/clients/oleg/2026-12-08-call-prep.md")


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


class CallOutcomeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.repo = self.base / "code" / "sales"
        (self.repo / "clients/oleg").mkdir(parents=True)
        (self.repo / "clients/oleg/PROFILE.md").write_text("# Олег\n")
        (self.repo / "clients/oleg/2026-12-08-call-prep.md").write_text("prep\n")
        (self.repo / "other.md").write_text("draft\n")
        git(self.repo, "init", "-q")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", ".")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "init")
        (self.repo / "other.md").write_text("the owner's unfinished edit\n")
        self.roots = [("sales", str(self.repo)), ("unrelated", str(self.base / "code" / "other"))]

    def test_hub_is_found_written_and_only_its_files_committed(self):
        root, hub = knowledge_hub.find_hub(MEMO, self.roots)
        self.assertEqual(hub, (self.repo / "clients/oleg/PROFILE.md").resolve())
        self.assertIsNone(knowledge_hub.find_hub("no hub here", self.roots))
        self.assertIsNone(knowledge_hub.find_hub("../../etc/passwd.md", self.roots))
        with patch.dict("os.environ", {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                                       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}):
            result = knowledge_hub.write(root, hub, "MEETING-12345678", "2026-12-08", "Олег: SaaS", "# Итоги\n- Решили")
            again = knowledge_hub.write(root, hub, "MEETING-12345678", "2026-12-08", "Олег: SaaS", "# Итоги\n- Решили")
        self.assertEqual(result, {"kb_status": "committed", "kb_path": "clients/oleg/2026-12-08-call.md"})
        self.assertEqual(again["kb_path"], "clients/oleg/2026-12-08-call.md", "the same call rewrites its own file")
        self.assertIn("<!-- meetontrack:MEETING-12345678 -->", (self.repo / "clients/oleg/2026-12-08-call.md").read_text())
        self.assertEqual(sum("2026-12-08-call.md" in line for line in (self.repo / "clients/oleg/PROFILE.md").read_text().splitlines()), 1)
        self.assertEqual(git(self.repo, "show", "--name-only", "--format=", "HEAD").split(),
                         ["clients/oleg/2026-12-08-call.md", "clients/oleg/PROFILE.md"])
        self.assertIn("other.md", git(self.repo, "status", "--short"), "the owner's edit stays uncommitted")

    def test_push_follows_the_kb_push_switch(self):  # MEETONTRACK-256
        (self.repo / "other.md").write_text("draft\n")  # a clean tree, so only the switch decides
        remote = self.base / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        git(self.repo, "remote", "add", "origin", str(remote))
        git(self.repo, "push", "-q", "-u", "origin", "HEAD")
        root, hub = knowledge_hub.find_hub(MEMO, self.roots)
        with patch.dict("os.environ", {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                                       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}):
            kept = knowledge_hub.write(root, hub, "MEETING-1", "2026-12-08", "Олег", "# Итоги", push=False)
            self.assertEqual(kept["kb_status"], "committed")
            self.assertIn("ahead 1", git(self.repo, "status", "-sb"))
            pushed = knowledge_hub.write(root, hub, "MEETING-2", "2026-12-09", "Олег", "# Итоги")
        self.assertEqual(pushed["kb_status"], "pushed")
        self.assertNotIn("ahead", git(self.repo, "status", "-sb"))

    def test_hub_ignores_repository_hooks_and_keeps_the_login_of_this_computer(self):
        root, hub = knowledge_hub.find_hub(MEMO, self.roots)
        hook = root / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        for scope in ("GLOBAL", "SYSTEM"):  # macOS and Windows keep the credential helper in the system config
            (self.base / scope).write_text(f"[user]\nname = t\nemail = t@example.com\n[credential]\nhelper = {scope}\n")
        with patch.dict("os.environ", {f"GIT_CONFIG_{scope}": str(self.base / scope) for scope in ("GLOBAL", "SYSTEM")}), \
                patch("knowledge_hub.subprocess.run", wraps=subprocess.run) as run:
            result = knowledge_hub.write(root, hub, "MEETING-1", "2026-12-08", "Test", "Notes")
        self.assertEqual(result["kb_status"], "committed")
        helpers = subprocess.check_output(["git", "-C", str(root), "config", "--get-all", "credential.helper"],
                                          env=run.call_args.kwargs["env"], text=True)
        self.assertEqual(helpers.split(), ["SYSTEM", "GLOBAL"])

    def test_unreadable_git_config_leaves_the_files_written_without_staging(self):
        root, hub = knowledge_hub.find_hub(MEMO, self.roots)
        (root / ".git/config").write_text("[broken")
        with patch("knowledge_hub.subprocess.run", wraps=subprocess.run) as run:
            result = knowledge_hub.write(root, hub, "MEETING-1", "2026-12-08", "Test", "Notes")
        self.assertEqual(result["kb_status"], "written")
        self.assertIn("Notes", (root / result["kb_path"]).read_text())
        self.assertIn("2026-12-08-call.md", hub.read_text())
        self.assertEqual(run.call_count, 1)
        self.assertIn("config", run.call_args.args[0])

    def test_background_pass_rematches_once_and_writes_the_outcome(self):
        archive = MeetingArchive(self.base / "recordings", self.base / "archive", self.base / "reports", self.base / "config")
        folder = self.base / "reports" / "m-1"
        folder.mkdir(parents=True)
        (folder / "report.json").write_text(json.dumps({"twenty_status": "needs_choice", "twenty_candidates": []}))
        detail = {"meeting_id": "m-1", "title": "Олег / Михаил", "started_at": datetime.now(timezone.utc).isoformat(),
                  "journal": [{"category": "DECISION", "text": "Созвониться в пятницу"}], "transcript": []}
        archive.memo_plan = lambda d: {"memo_markdown": MEMO}
        sent = []
        with patch.object(archive, "report_detail", return_value=detail), \
                patch.object(archive, "_ready_for_delivery", return_value=True), \
                patch.object(archive.delivery_settings, "read", return_value={"twenty_enabled": True, "twenty_key_saved": True}), \
                patch("archive.delivery_enabled", return_value=True), \
                patch.object(archive, "deliver", side_effect=lambda *a, **k: sent.append(k["channels"]) or
                             {"twenty_status": "sent", "twenty_note_id": "n-1", "mail_status": "sent"}), \
                patch("knowledge_hub.write", return_value={"kb_status": "pushed", "kb_path": "clients/oleg/x.md"}) as wrote:
            self.assertEqual(archive.sync_call_outcomes(self.roots), 1)
            self.assertEqual(archive.sync_call_outcomes(self.roots), 0, "done once")
        report = json.loads((folder / "report.json").read_text())
        self.assertEqual(sent, [{"twenty"}])
        self.assertEqual((report["twenty_status"], report["twenty_rematch"], report["kb_status"]),
                         ("sent", TWENTY_REMATCH, "pushed"))
        self.assertNotIn("mail_status", report, "only the CRM channel's fields are taken")
        self.assertIn("Созвониться в пятницу", wrote.call_args.args[5])

    def test_no_hub_is_checked_again_after_an_hour(self):
        """The calendar was not ready right after an update: the hub is found on a later pass, not never."""
        archive = MeetingArchive(self.base / "recordings", self.base / "archive", self.base / "reports", self.base / "config")
        folder = self.base / "reports" / "m-2"
        folder.mkdir(parents=True)
        (folder / "report.json").write_text(json.dumps({"mail_status": "sent"}))
        detail = {"meeting_id": "m-2", "title": "Олег", "started_at": datetime.now(timezone.utc).isoformat(),
                  "journal": [], "transcript": []}
        memo = {"memo_markdown": ""}
        archive.memo_plan = lambda d: memo
        with patch.object(archive, "report_detail", return_value=detail), \
                patch.object(archive, "_ready_for_delivery", return_value=True), \
                patch("knowledge_hub.write", return_value={"kb_status": "pushed", "kb_path": "x.md"}):
            self.assertEqual(archive.sync_call_outcomes(self.roots), 1)
            self.assertEqual(json.loads((folder / "report.json").read_text())["kb_status"], "no_hub")
            memo["memo_markdown"] = MEMO
            self.assertEqual(archive.sync_call_outcomes(self.roots), 0, "not again within the hour")
            report = json.loads((folder / "report.json").read_text())
            report["kb_checked_at"] = (datetime.now().astimezone() - timedelta(hours=2)).isoformat()
            (folder / "report.json").write_text(json.dumps(report))
            self.assertEqual(archive.sync_call_outcomes(self.roots), 1)
        self.assertEqual(json.loads((folder / "report.json").read_text())["kb_status"], "pushed")

    def test_only_the_person_names_the_hub_and_hold_stops_the_write(self):
        """MEETONTRACK-306: an invite from someone else, or an app memo quoting it, never picks the repository."""
        archive = MeetingArchive(self.base / "recordings", self.base / "archive", self.base / "reports", self.base / "config")
        folder = self.base / "reports" / "m-3"
        folder.mkdir(parents=True)
        detail = {"meeting_id": "m-3", "title": "Олег", "started_at": datetime.now(timezone.utc).isoformat(),
                  "journal": [], "transcript": []}
        theirs = {"description": MEMO, "organizer": {"email": "mallory@example.com", "self": False}}
        mine = {"description": MEMO, "organizer": {"email": "me@example.com", "self": True}}

        def status(events=(), plan=None):
            (folder / "report.json").write_text(json.dumps({"mail_status": "sent"}))
            archive.call_events = lambda d: list(events)
            archive.memo_plan = lambda d: plan or {}
            with patch.object(archive, "report_detail", return_value=detail), \
                    patch.object(archive, "_ready_for_delivery", return_value=True), \
                    patch("knowledge_hub.write", return_value={"kb_status": "pushed"}):
                archive.sync_call_outcomes(self.roots)
            return json.loads((folder / "report.json").read_text()).get("kb_status")
        self.assertEqual(status([theirs]), "no_hub")
        self.assertEqual(status([{"description": MEMO}]), "no_hub", "an unknown organizer is not the person")
        self.assertEqual(status(plan={"id": "app-1", "memo_markdown": MEMO}), "no_hub")
        self.assertEqual(status([theirs, mine]), "pushed")
        self.assertEqual(status(plan={"id": "clients-oleg", "memo_markdown": MEMO}), "pushed")
        archive.after.hold("m-3")
        self.assertIsNone(status([mine]), "held: nothing is written, and it is looked at again later")

    def test_old_call_that_never_delivers_is_settled_once(self):
        """MEETONTRACK-290: it was rebuilt every minute, forever, holding a core with no call at all."""
        archive = MeetingArchive(self.base / "recordings", self.base / "archive", self.base / "reports", self.base / "config")
        old = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
        for name, detail in (("m-old", {"meeting_id": "m-old", "started_at": old}), ("m-gone", None)):
            (self.base / "reports" / name).mkdir(parents=True)
            (self.base / "reports" / name / "report.json").write_text(json.dumps({"mail_status": "sent"}))
        details = {"m-old": {"meeting_id": "m-old", "started_at": old}, "m-gone": None}
        with patch.object(archive, "report_detail", side_effect=details.get) as built, \
                patch.object(archive, "_ready_for_delivery", return_value=False):
            self.assertEqual(archive.sync_call_outcomes(self.roots), 2)
            self.assertEqual(archive.sync_call_outcomes(self.roots), 0)
        self.assertEqual(built.call_count, 2, "each built once, not every pass")
        for name in details:
            self.assertEqual(json.loads((self.base / "reports" / name / "report.json").read_text())["kb_status"], "too_old")


if __name__ == "__main__":
    unittest.main()
