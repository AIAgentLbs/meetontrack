import io
import os
import re
import secrets
import sqlite3
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from unittest.mock import patch

from moto import mock_aws

import service
import test_service


@mock_aws
class TeamTest(unittest.TestCase):
    application = test_service.CloudTest.application
    login = test_service.CloudTest.login
    put = test_service.CloudTest.put
    count = test_service.CloudTest.count
    address = "person@example.invalid"

    def setUp(self):
        self.enterContext(patch.dict(os.environ, STRIPE_SECRET_KEY=secrets.token_hex(), SPEECH_URL=""))
        self.enterContext(patch("billing.stripe.StripeClient"))
        test_service.CloudTest.setUp(self)
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.owner, self.auth, self.workspace = self.login("owner@example.invalid")
        self.plan(2)

    def plan(self, seats, name="team", status="active"):
        with self.db:
            self.db.execute("""UPDATE billing SET plan=?,status=?,seats=?,trial_start=NULL,
                until=?,subscription='sub',customer='customer',checked=? WHERE workspace=?""",
                (name, status, seats, int(time.time()) + 30 * 86400, int(time.time()), self.workspace))

    def invite(self, email=address):
        with redirect_stdout(io.StringIO()) as log:
            result = self.owner.post("/members/invite", data=dict(email=email))
        self.assertEqual(result.status_code, 302)
        link = log.getvalue().strip()
        self.assertIn("/invite?token=", link)
        return link.split("=")[-1]

    def join(self, email=address, client=None):
        client = client or self.app.test_client()
        token = self.invite(email)
        self.assertEqual(client.post("/invite", data=dict(token=token)).status_code, 302)
        return client

    def app_token(self, client):
        token = re.search(rb"<code>(.*?)</code>", client.post("/app-token").data)[1].decode()
        return {"Authorization": "Bearer " + token}

    def test_reserved_seat_confirmation_and_roles(self):
        page = self.owner.get("/members").data
        for text in (b'href="/members"', b"Seats used 1 of 2", b"owner@example.invalid", b"Invite"):
            self.assertIn(text, page)
        self.assertNotIn(b"/switch-workspace", page)
        self.assertEqual(self.owner.post("/members/invite", data=dict(email="bad")).status_code, 400)
        now = int(time.time())
        token = self.invite(" Person@Example.Invalid ")
        key, expires = self.db.execute("SELECT hash,expires FROM invitations").fetchone()
        self.assertEqual(key, service.digest(token))
        self.assertAlmostEqual(expires - now, 7 * 86400, delta=3)
        page = self.owner.get("/members").data
        for text in (b"Seats used 2 of 2", b"Pending invitations", self.address.encode(), b"Withdraw",
                     b"No seats are available.", b'action="/billing/portal"'):
            self.assertIn(text, page)
        portal = self.app.extensions["stripe"].billing_portal.sessions.create
        portal.return_value.url = "https://portal.example.invalid/"
        self.assertIn(b"portal.example.invalid", self.owner.post("/billing/portal",
                      data=dict(workspace=self.workspace)).data)
        for email in (self.address, "another@example.invalid"):
            self.assertEqual(self.owner.post("/members/invite", data=dict(email=email)).status_code, 409)
        form = dict(token=token)
        member = self.app.test_client()
        self.assertIn(b"Join as person@example.invalid", member.get("/invite", query_string=form).data)
        self.assertEqual(self.owner.post("/invite", data=form).status_code, 403)
        self.assertEqual(member.post("/invite", data=dict(form, email="other@example.invalid")).status_code, 403)
        self.assertEqual(member.post("/invite", data=form).status_code, 302)
        self.assertEqual(member.post("/invite", data=form).status_code, 410)
        account = member.get("/api/account", headers=self.app_token(member)).json
        self.assertEqual((account["workspace"], account["email"]), (self.workspace, self.address))
        self.assertIn(b"No pending invitations.", self.owner.get("/members").data)
        page = member.get("/members").data
        self.assertIn(b"Leave workspace", page)
        for text in (b"Invite", b"Remove", b"Manage or cancel subscription", b"/switch-workspace"):
            self.assertNotIn(text, page)
        for action in ("invite", "remove", "withdraw"):
            self.assertEqual(member.post("/members/" + action, data=dict(email=self.address)).status_code, 403)

    def test_mail_failure_releases_seat_and_recipient(self):
        app = self.application(CLOUD_URL="https://cloud.example.invalid", DEV_LOGIN="0")
        client = app.test_client()
        client.set_cookie("cloud", self.owner.get_cookie("cloud").value)
        form = dict(email=self.address)
        with patch("device.smtplib.SMTP_SSL") as smtp, patch.dict(os.environ, SMTP_HOST="h", SMTP_FROM="c@example.invalid",
                                                                  SMTP_USER="u", SMTP_PASSWORD="p"), self.app.app_context():
            service.device.send_link(self.address, "https://c.example.invalid/invite?token=x", inviter="owner@example.invalid")
            mail = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
            self.assertIn("owner@example.invalid invited you", mail["Subject"])
            self.assertIn("/invite?token=x", mail.get_content())
            self.assertIn("https://meetontrack.com/privacy.html", mail.get_content())
        with patch("device.send_link", side_effect=OSError):
            self.assertEqual(client.post("/members/invite", data=form).status_code, 503)
        self.assertIn(b"Seats used 1 of 2", client.get("/members").data)
        with patch.dict(os.environ, SMTP_FROM="mail@example.invalid", SMTP_HOST="example.invalid",
                        SMTP_USER="", SMTP_PASSWORD=""), patch("device.smtplib.SMTP_SSL") as smtp:
            self.assertEqual(client.post("/members/invite", data=form).status_code, 302)
            message, = smtp.return_value.__enter__.return_value.send_message.call_args.args
            self.assertEqual(message["To"], self.address)
            self.assertIn("7 days", message.get_content())
            self.assertIn("https://cloud.example.invalid/invite?token=", message.get_content())
            self.assertEqual(client.post("/login", data=form).status_code, 429)

    def test_withdraw_expire_and_race_for_last_seat(self):
        token = self.invite()
        self.assertEqual(self.owner.post("/members/withdraw", data=dict(email=self.address)).status_code, 302)
        guest = self.app.test_client()
        self.assertEqual(guest.post("/invite", data=dict(token=token)).status_code, 410)
        token = self.invite("expired@example.invalid")
        with self.db:
            self.db.execute("UPDATE invitations SET expires=0")
        self.assertEqual(guest.post("/invite", data=dict(token=token)).status_code, 410)
        self.assertNotIn(b"expired@example.invalid", self.owner.get("/members").data)
        with patch("time.time", return_value=time.time() + 61):
            self.maintenance()
        self.assertEqual(self.db.execute("SELECT count(*) FROM invitations").fetchone(), (0,))

        def reserve(i):
            client = self.app.test_client()
            client.set_cookie("cloud", self.owner.get_cookie("cloud").value)
            return client.post("/members/invite", data=dict(email=f"p{i}@example.invalid")).status_code

        with ThreadPoolExecutor(2) as pool, patch("device.deliver", return_value=None):
            self.assertEqual(sorted(pool.map(reserve, range(2))), [302, 409])
        self.assertEqual(self.db.execute("SELECT count(*) FROM invitations").fetchone(), (1,))

    def test_downgrade_and_inactive_plan(self):
        self.plan(3)
        member = self.join()
        token = self.invite("second@example.invalid")
        guest = self.app.test_client()
        self.plan(3, status="unpaid")
        self.assertEqual(guest.post("/invite", data=dict(token=token)).status_code, 403)
        self.plan(2)
        self.assertEqual(guest.post("/invite", data=dict(token=token)).status_code, 409)
        self.plan(3)
        self.assertEqual(guest.post("/invite", data=dict(token=token)).status_code, 302)
        for seats, name in ((2, "team"), (1, "personal")):
            self.plan(seats, name)
            page = self.owner.get("/members").data
            self.assertIn(b"Nobody has been removed.", page)
            self.assertIn(b"Manage or cancel subscription", page)
            self.assertIn(b'href="/members"', member.get("/").data)
            self.assertIn(self.address.encode(), guest.get("/members").data)
            self.assertIn(self.owner.post("/members/invite", data=dict(email="new@example.invalid")).status_code,
                          (403, 409))

    def test_switch_and_connect_existing_account(self):
        person, original, own = self.login(self.address)
        self.assertNotIn(b'href="/members"', person.get("/account").data)
        self.assertEqual(person.post("/members/invite", data=dict(email="new@example.invalid")).status_code, 403)
        self.assertEqual(self.put(person, original, title="Personal notes").status_code, 201)
        self.assertEqual(person.post("/meetings/call/private", data=dict(private=1)).status_code, 302)
        with patch("time.time", return_value=time.time() + 61):
            self.join(client=person)
        self.assertNotIn(b"Personal notes", person.get("/").data)
        self.assertIn(b"/switch-workspace", person.get("/account").data)
        device = person.post("/api/device", json=dict(computer="Office")).json
        code = device["user_code"]
        page = person.get("/connect", query_string=dict(code=code)).data
        self.assertIn(b"Workspace <bdi>owner@example.invalid", page)
        self.assertIn(f'value="{own}">Switch to'.encode(), page)
        self.assertIn(f'name="code" value="{code}"'.encode(), page)
        result = person.post("/switch-workspace", data=dict(workspace=own, code=code))
        self.assertEqual(result.location, "/connect?code=" + code)
        self.assertIn(f'type="hidden" name="workspace" value="{own}"'.encode(), person.get(result.location).data)
        self.assertIn(b"Personal notes", person.get("/").data)
        decision = dict(code=code, decision="connect")
        self.assertEqual(person.post("/connect", data=dict(decision, workspace=self.workspace)).status_code, 403)
        self.assertEqual(person.post("/connect", data=dict(decision, workspace=own)).status_code, 200)
        self.assertEqual(person.post("/switch-workspace", data=dict(workspace=self.workspace)).status_code, 302)
        poll = person.post("/api/device/token", json=dict(device_code=device["device_code"]))
        connected = {"Authorization": "Bearer " + poll.json["token"]}
        for headers in (original, connected):
            self.assertEqual(person.get("/api/account", headers=headers).json["workspace"], own)
        team_token = self.app_token(person)
        self.assertEqual(person.get("/api/account", headers=team_token).json["workspace"], self.workspace)
        self.assertEqual(self.put(person, team_token, title="Team notes").status_code, 201)
        self.assertEqual(person.post("/meetings/call/delete", data=dict(workspace=own)).status_code, 403)
        self.assertEqual(person.post("/meetings/call/private", data=dict(private=1)).status_code, 302)
        self.assertEqual(self.owner.post("/members/remove", data=dict(email=self.address)).status_code, 302)
        self.assertEqual(person.get("/members").status_code, 303)
        self.assertEqual(person.get("/api/account", headers=connected).json["workspace"], own)
        self.assertEqual(self.db.execute("SELECT workspace,title,private FROM meetings").fetchall(),
                         [(own, "Personal notes", 1)])
        self.assertEqual(self.count(), 1)

    def test_private_files_search_replacement_and_removal(self):
        member = self.join()
        auth = self.app_token(member)
        self.assertEqual(self.put(member, auth, title="Hidden", text="Confidential", audio=b"sample").status_code, 201)
        path = "/meetings/call"
        self.assertNotIn(b'name="private"', self.owner.get(path).data)
        self.assertEqual(self.owner.post(path + "/private", data=dict(private=1)).status_code, 404)
        self.assertIn(b'name="private"', member.get(path).data)
        self.assertEqual(member.post(path + "/private", data=dict(private=1)).status_code, 302)
        checksum = service.digest("updated")
        self.assertTrue(self.put(member, auth, title="Hidden", text="Confidential", digest=checksum).json["replaced"])
        self.assertIn(b"checked", member.get(path).data)
        self.assertIn(b"Hidden", member.get("/meetings?q=confidential").data)
        self.assertEqual(member.get("/files/call/transcript.txt").data, b"Confidential")
        for url in ("/", "/meetings", "/meetings?q=confidential"):
            self.assertNotIn(b"Hidden", self.owner.get(url).data)
        for url in (path, "/files/call/transcript.txt", "/files/call/audio-0.wav"):
            self.assertEqual(self.owner.get(url).status_code, 404)
        self.assertEqual(self.owner.post(path + "/delete").status_code, 404)
        for digest in (checksum, service.digest("overwrite")):
            self.assertEqual(self.put(self.owner, self.auth, digest=digest).status_code, 404)
        self.assertEqual(member.post(path + "/private").status_code, 302)
        self.assertIn(b"Hidden", self.owner.get("/").data)
        self.assertEqual(member.post(path + "/private", data=dict(private=1)).status_code, 302)
        self.assertEqual(self.put(member, auth, "shared").status_code, 201)
        self.assertIn(b"Shared meetings stay.", self.owner.get("/members").data)
        with patch("time.time", return_value=time.time() + 61):
            other, other_auth, _ = self.login(self.address)
        self.assertEqual(self.owner.post("/members/remove", data=dict(email=self.address)).status_code, 302)
        for client, headers in ((member, auth), (other, other_auth)):
            self.assertEqual(client.get("/members").status_code, 303)
            self.assertEqual(client.get("/api/account", headers=headers).status_code, 401)
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.owner.get("/files/shared/transcript.txt").data, b"Hello")
        self.assertEqual(self.db.execute("SELECT mid FROM search").fetchall(), [("shared",)])

    def test_only_uploader_or_owner_deletes(self):
        member = self.join()
        for client, headers, mid in ((self.owner, self.auth, "a"), (member, self.app_token(member), "b"),
                                     (member, self.app_token(member), "c")):
            self.assertEqual(self.put(client, headers, mid).status_code, 201)
        self.assertNotIn(b"/delete", member.get("/meetings/a").data)
        for client, mid, status in ((member, "a", 403), (member, "b", 302), (self.owner, "c", 302)):
            self.assertEqual(client.post(f"/meetings/{mid}/delete").status_code, status)
        self.assertEqual(self.count(), 1)

    def test_deleted_private_meeting_stays_deleted_across_retries_and_rebuilds(self):
        member = self.join()
        auth = self.app_token(member)
        first, changed = service.digest("first"), service.digest("changed")
        self.assertEqual(self.put(member, auth, audio=b"sound", digest=first).status_code, 201)
        self.assertEqual(member.post("/meetings/call/private", data=dict(private=1)).status_code, 302)
        self.assertEqual(self.put(member, auth, audio=b"sound", digest=changed).status_code, 200)
        self.assertEqual(self.owner.get("/files/call/audio-0.wav").status_code, 404)
        self.assertEqual(member.post("/meetings/call/delete").status_code, 302)
        for checksum in (first, changed, service.digest("rebuilt")):
            self.assertEqual(self.put(member, auth, audio=b"sound", digest=checksum).status_code, 410)
        self.assertEqual(self.put(self.owner, self.auth).status_code, 410)
        self.assertEqual(self.count(), 0)
        for name in ("transcript.txt", "audio-0.wav"):
            self.assertEqual(self.owner.get("/files/call/" + name).status_code, 404)
        self.assertEqual(self.db.execute("SELECT * FROM deleted_meetings").fetchall(), [(self.workspace, "call")])
        other, headers, _ = self.login("another@example.invalid")
        self.assertEqual(self.put(other, headers).status_code, 201)
        self.assertEqual(self.owner.post("/delete-account", data=dict(owned=self.workspace)).status_code, 302)
        self.assertFalse(self.db.execute("SELECT * FROM deleted_meetings").fetchall())

    def test_leave_and_last_owner(self):
        member = self.join()
        self.assertEqual(self.owner.post("/members/leave").status_code, 409)
        self.assertEqual(self.owner.post("/members/remove", data=dict(email="owner@example.invalid")).status_code, 409)
        auth = self.app_token(member)
        self.assertEqual(member.post("/members/leave").status_code, 302)
        self.assertEqual(member.get("/api/account", headers=auth).status_code, 401)
        self.assertIn(b"Seats used 1 of 2", self.owner.get("/members").data)

    def test_account_deletion_keeps_shared_files(self):
        member = self.join()
        auth = self.app_token(member)
        self.assertEqual(self.put(member, auth, "shared").status_code, 201)
        self.assertEqual(self.put(member, auth).status_code, 201)
        self.assertEqual(member.post("/meetings/call/private", data=dict(private=1)).status_code, 302)
        self.assertEqual(member.post("/delete-account").status_code, 302)
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.db.execute("SELECT mid FROM search").fetchall(), [("shared",)])
        self.assertNotIn(b'name="private"', self.owner.get("/meetings/shared").data)
        self.assertEqual(self.owner.post("/meetings/shared/private", data=dict(private=1)).status_code, 404)
        self.assertEqual(self.owner.get("/files/shared/transcript.txt").data, b"Hello")

    def test_privacy_change_during_replacement(self):
        member = self.join()
        self.assertEqual(self.put(member, self.app_token(member)).status_code, 201)
        store = service.store

        def make_private(*args):
            store(*args)
            with self.app.app_context():
                self.assertEqual(member.post("/meetings/call/private", data=dict(private=1)).status_code, 302)

        with patch("service.store", side_effect=make_private):
            result = self.put(self.owner, self.auth, text="Different", digest=service.digest("different"))
        self.assertEqual(result.status_code, 409)
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.owner.get("/meetings/call").status_code, 404)
        self.assertEqual(member.get("/files/call/transcript.txt").data, b"Hello")

    def test_member_cannot_target_another_workspace(self):
        member = self.join()
        auth = self.app_token(member)
        other, headers, workspace = self.login("elsewhere@example.invalid")
        self.assertEqual(self.put(other, headers, "elsewhere", title="Other notes", text="Needle").status_code, 201)
        form = dict(workspace=workspace, email="elsewhere@example.invalid")
        for path, query in (("/", ""), ("/meetings", ""), ("/meetings", "needle"), ("/members", "")):
            reply = member.get(path, query_string=dict(form, q=query))
            self.assertEqual(reply.status_code, 200)
            self.assertNotIn(b"Other notes", reply.data)
            self.assertNotIn(b"elsewhere@example.invalid", reply.data)
        for path in ("/meetings/elsewhere", "/files/elsewhere/transcript.txt"):
            self.assertEqual(member.get(path, query_string=form).status_code, 404)
        for action in ("delete", "private"):
            path = "/meetings/elsewhere/" + action
            self.assertEqual(member.post(path, data=dict(private=1)).status_code, 404)
            self.assertEqual(member.post(path, data=dict(form, private=1)).status_code, 403)
        for path in ("/switch-workspace", "/members/remove", "/members/invite", "/members/withdraw"):
            self.assertEqual(member.post(path, data=form).status_code, 403)
        self.assertEqual(self.put(member, auth, "elsewhere", workspace=workspace, text="Here").status_code, 201)
        self.assertEqual(member.get("/files/elsewhere/transcript.txt").data, b"Here")
        self.assertEqual(other.get("/files/elsewhere/transcript.txt").data, b"Needle")
        self.assertIn(b"Other notes", other.get("/meetings?q=needle").data)
        self.assertNotIn(b"checked", other.get("/meetings/elsewhere").data)


if __name__ == "__main__":
    unittest.main()
