"""Flask requests with the real Stripe SDK and a mock HTTP transport."""
import io
import json
import os
import secrets
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import stripe

import test_service
from service import create_app


class BillingTest(unittest.TestCase):
    login = test_service.CloudTest.login

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = temp.name + "/cloud.db"
        self.secret = secrets.token_hex()
        self.now = int(time.time())
        self.enterContext(patch.dict(os.environ, CLOUD_URL="https://cloud.example.invalid", DEV_LOGIN="1",
            S3_BUCKET="meetings", INIT_BUCKET="0", QUOTA_BYTES="50000000000",
            STRIPE_SECRET_KEY=secrets.token_hex(), STRIPE_WEBHOOK_SECRET=self.secret,
            STRIPE_PORTAL_CONFIGURATION_ID="portal", STRIPE_PRICE_PERSONAL_MONTH="monthly",
            STRIPE_PRICE_PERSONAL_YEAR="yearly", STRIPE_PRICE_TEAM_MONTH="team_month",
            STRIPE_PRICE_TEAM_YEAR="team_year"))
        self.s3 = self.enterContext(patch("service.boto3.client")).return_value
        self.http = self.enterContext(patch.object(stripe.RequestsClient, "request", side_effect=self.respond))
        self.subs, self.invoices, self.open = [], [], []
        self.requests = []
        self.restart()
        self.client, self.auth, self.workspace = self.login("owner@example.invalid")

    def restart(self):
        self.app = create_app(self.path)
        self.app.testing = True

    def respond(self, method, url, headers, post_data=None):
        path = urlsplit(url).path
        params = dict(parse_qs(post_data or urlsplit(url).query))
        self.requests.append((method, path, params))
        if path == "/v1/customers":
            data = {"object": "customer", "id": "cus_one"}
        elif path == "/v1/checkout/sessions" and method == "post":
            data = {"object": "checkout.session", "url": "https://checkout.example.invalid/"}
        elif path == "/v1/billing_portal/sessions":
            data = {"object": "billing_portal.session", "url": "https://portal.example.invalid/"}
        elif path.endswith("/expire"):
            data = {"object": "checkout.session", "status": "expired"}
        elif method == "delete":
            data = {"object": "subscription", "status": "canceled"}
        else:
            self.assertEqual(params["customer"], ["cus_one"])
            rows = {"/v1/subscriptions": self.subs, "/v1/invoices": self.invoices,
                    "/v1/checkout/sessions": self.open}[path]
            data = {"object": "list", "url": path, "has_more": False, "data": rows}
        return json.dumps(data).encode(), 200, {}

    def account(self):
        return self.client.get("/api/account", headers=self.auth).json

    def checkout(self, plan="personal", interval="month", seats=1, agree="yes"):
        return self.client.post("/billing/checkout", data=dict(plan=plan, interval=interval, seats=seats, agree=agree))

    def purchase(self):
        self.assertIn(b"checkout.example.invalid", self.checkout().data)
        self.item = dict(price={"id": "monthly"}, quantity=1, current_period_end=self.now+86400)
        self.sub = dict(object="subscription", id="sub_one", customer="cus_one", status="active",
                        start_date=self.now, items={"data": [self.item]}, cancel_at_period_end=False, cancel_at=None)
        self.subs.append(self.sub)

    def event(self, kind="customer.subscription.updated", secret=None):
        body = json.dumps({"object": "event", "id": "evt_repeat", "type": kind, "extra": " "*70000,
                           "data": {"object": {"customer": "cus_one", "status": "canceled", "id": "sub_old"}}})
        signature = stripe.WebhookSignature.generate_signature_header(body, secret or self.secret)
        return self.client.post("/stripe/webhook", data=body, content_type="application/json",
                                headers={"Stripe-Signature": signature}).status_code

    def test_trial_expiry_and_no_repeat(self):
        account = self.account()
        start = account["usage"]["period_start"]
        self.assertEqual(account["plan"]["name"], "trial")
        self.assertEqual(account["plan"]["until"], start + 14*86400)
        self.assertEqual(account["limits"]["transcription_seconds"], 10800)
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO speech_jobs(id,workspace,seconds,created) VALUES('call',?,3600,?)",
                       (self.workspace, start))
            db.execute("INSERT INTO meetings(workspace,id,title,files,size,prefix) VALUES(?,'a','Notes','[\"transcript.txt\"]',5,?)", (self.workspace, self.workspace + "/a/"))
        self.assertEqual(self.account()["usage"]["transcription_seconds"], 3600)
        self.assertIn(b"1 of 3 hours", self.client.get("/account").data)
        with patch("time.time", return_value=account["plan"]["until"]):
            self.assertEqual(self.account()["features"], {"sync": False, "transcription": False})
            denied = self.client.post("/api/meetings/a", headers=self.auth,
                                      data={"index.html": (io.BytesIO(b"notes"), "index.html")})
            self.assertEqual((denied.status_code, denied.json["error"]), (402, "plan_inactive"))
            # The original web session expires before the trial.
            web, _, _ = self.login("owner@example.invalid")
            self.assertIn(b"Notes", web.get("/").data)
            self.s3.head_object.return_value = {"Metadata": {}, "ContentLength": 5}
            self.s3.get_object.return_value = {"Body": self.s3.body, "ContentLength": 5}
            self.s3.body.iter_chunks.return_value = [b"notes"]
            self.assertEqual(web.get("/files/a/transcript.txt").data, b"notes")
            self.assertEqual(web.post("/meetings/a/delete").status_code, 302)
            self.assertEqual(web.post("/delete-account", data={"owned": self.workspace}).status_code, 302)
        with patch("time.time", return_value=account["plan"]["until"] + 120):
            self.client, self.auth, _ = self.login("OWNER@example.invalid")
            self.assertEqual(self.account()["plan"]["name"], "none")
            self.assertFalse(self.account()["plan"]["active"])
        self.http.assert_not_called()

    def test_checkout_return_and_invoices(self):
        self.assertIn(b"meetontrack.com/terms.html", self.app.test_client().get("/").data)
        self.purchase()
        params = self.requests[-1][2]
        for field, value in {"mode": "subscription", "customer": "cus_one",
                             "line_items[0][price]": "monthly", "automatic_tax[enabled]": "true",
                             "tax_id_collection[enabled]": "true", "allow_promotion_codes": "false", "adaptive_pricing[enabled]": "false",
                             "billing_address_collection": "required", "customer_update[name]": "auto",
                             "customer_update[address]": "auto"}.items():
            self.assertEqual(params[field], [value])
        self.assertRegex(params["subscription_data[metadata][terms_accepted_at]"][0], r"^\d{4}-\d\d-\d\dT")
        count = len(self.requests)
        self.assertEqual(self.checkout(agree="").status_code, 400)
        self.assertEqual(len(self.requests), count)
        self.invoices.append(dict(object="invoice", created=self.now, amount_due=1900, currency="usd",
                                  hosted_invoice_url="https://invoice.example.invalid/", status="paid"))
        self.assertEqual(params["success_url"], [os.environ["CLOUD_URL"] + "/account?billing=return"])
        page = self.client.get("/account?billing=return")
        for text in (b"Personal", b"Renews on", b"19.00 USD", b"Paid", b"invoice.example.invalid", b"Manage or cancel subscription"):
            self.assertIn(text, page.data)
        self.assertNotIn(b"/billing/checkout", page.data)
        self.assertEqual(self.account()["limits"]["transcription_seconds"], 72000)
        self.assertIn(b"portal.example.invalid", self.client.post("/billing/portal").data)
        self.assertEqual(self.requests[-1][2]["configuration"], ["portal"])

    def test_webhook_order_plan_change_and_end(self):
        self.purchase()
        self.assertEqual(self.event(secret="wrong"), 400)
        self.assertEqual(self.account()["plan"]["name"], "trial")
        self.http.side_effect = stripe.APIConnectionError("offline")
        with self.assertLogs(self.app.logger):
            self.assertEqual(self.event(), 503)
        self.http.side_effect = self.respond
        self.assertEqual(self.event(), 204)
        self.assertEqual(self.account()["plan"]["name"], "personal")
        self.item.update(price={"id": "team_year"}, quantity=3)
        for event in ("customer.subscription.updated", "customer.subscription.deleted", "checkout.session.completed"):
            self.assertEqual(self.event(event), 204)
            self.assertEqual(self.account()["plan"]["name"], "team")
        self.assertEqual(self.account()["limits"], dict(storage_bytes=150000000000, transcription_seconds=216000))
        end = self.item["current_period_end"]
        with patch("time.time", return_value=end):
            self.assertTrue(self.account()["features"]["sync"])
            self.assertEqual(self.account()["plan"]["until"], end + 86400)
        with patch("time.time", return_value=end + 86400):
            self.assertFalse(self.account()["features"]["sync"])
        self.sub.update(cancel_at_period_end=True)
        self.assertEqual(self.event(), 204)
        self.assertIn(b"Cancels on", self.client.get("/account").data)
        self.assertTrue(self.account()["plan"]["active"])
        with patch("time.time", return_value=self.item["current_period_end"]):
            self.assertFalse(self.account()["features"]["sync"])
        self.subs.clear()
        self.assertEqual(self.event("customer.subscription.deleted"), 204)
        self.assertEqual(self.event("customer.subscription.created"), 204)
        self.assertEqual(self.account()["plan"]["status"], "canceled")
        self.assertFalse(self.account()["plan"]["active"])

    def test_payment_retry(self):
        self.purchase()
        self.sub.update(status="past_due", latest_invoice={"next_payment_attempt": self.now+600})
        self.assertEqual(self.event("invoice.payment_failed"), 204)
        self.assertTrue(self.account()["features"]["transcription"])
        page = self.client.get("/account").data
        self.assertIn(b"Payment failed", page)
        self.assertIn(b"/billing/portal", page)
        with patch("time.time", return_value=self.now+600+86400):  # one day of grace
            self.assertFalse(self.account()["features"]["sync"])
        self.sub["latest_invoice"]["next_payment_attempt"] = None
        self.assertEqual(self.event("invoice.updated"), 204)
        self.assertFalse(self.account()["plan"]["active"])
        self.sub.update(status="unpaid")
        self.assertEqual(self.event(), 204)
        self.assertFalse(self.account()["features"]["transcription"])
        self.sub.update(status="active")
        self.assertEqual(self.event("invoice.paid"), 204)
        self.assertTrue(self.account()["plan"]["active"])

    def test_incomplete_preserves_trial_and_stripe_trialing_grants_access(self):
        trial = self.account()["plan"]
        self.purchase()
        self.sub.update(status="incomplete")
        self.assertEqual(self.event("customer.subscription.created"), 204)
        self.assertEqual(self.account()["plan"], trial)
        self.sub.update(status="trialing")
        self.assertEqual(self.event(), 204)
        self.assertEqual(self.account()["plan"]["name"], "personal")
        self.assertTrue(self.account()["plan"]["active"])
        self.sub.update(status="paused")
        self.assertEqual(self.event(), 204)
        self.assertFalse(self.account()["plan"]["active"])

    def test_repeat_and_parallel_checkout(self):
        self.purchase()
        self.assertIn(b"portal.example.invalid", self.checkout().data)
        self.assertEqual([path for method, path, _ in self.requests if method == "post"],
                         ["/v1/customers", "/v1/checkout/sessions", "/v1/billing_portal/sessions"])
        self.subs.append(dict(self.sub, id="sub_other"))
        with self.assertLogs(self.app.logger, level="ERROR") as logged:
            self.assertEqual(self.event(), 204)
        self.assertIn("sub_other", logged.output[0])

    def test_team_validation_and_customer_reuse(self):
        self.assertEqual(self.checkout("team").status_code, 400)
        self.assertEqual(self.checkout("personal", seats=2).status_code, 400)
        self.assertEqual(self.checkout(interval="week").status_code, 400)
        self.http.assert_not_called()
        page = self.checkout("team", "year", 2)
        self.assertIn("form-action 'self'", page.headers["Content-Security-Policy"])
        self.assertIn(b'http-equiv="refresh"', page.data)
        self.assertEqual(self.requests[-1][2]["line_items[0][price]"], ["team_year"])
        self.assertEqual(self.requests[-1][2]["line_items[0][quantity]"], ["2"])
        self.open.append({"id": "old"})
        self.assertEqual(self.checkout().status_code, 200)
        paths = [path for _, path, _ in self.requests]
        self.assertIn("/v1/checkout/sessions/old/expire", paths)
        self.assertEqual(paths.count("/v1/customers"), 1)
        del os.environ["STRIPE_PRICE_TEAM_YEAR"]
        self.restart()
        other, _, _ = self.login("other@example.invalid")
        self.assertNotIn(b"Choose Team", other.get("/account").data)
        self.assertEqual(other.post("/billing/checkout", data=dict(plan="team", interval="month", seats=2, agree="yes")).status_code, 400)

    def test_member(self):
        self.purchase()
        self.assertEqual(self.event(), 204)
        email = "member@example.invalid"
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO users VALUES(?)", (email,))
            db.execute("INSERT INTO members VALUES(?,?,'member')", (email, self.workspace))
        self.http.reset_mock()
        member, _, _ = self.login(email)
        page = member.get("/account?billing=return").data
        self.assertIn(b"Personal", page)
        self.assertNotIn(b"/billing/", page)
        for path in ("/billing/checkout", "/billing/portal"):
            self.assertEqual(member.post(path).status_code, 403)
        self.assertEqual(member.post("/delete-account").status_code, 302)
        self.http.assert_not_called()

    def test_delete_down_then_cancel(self):
        self.purchase()
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO meetings(workspace,id,title,files,size,prefix) VALUES(?,'a','Notes','[]',1,?)", (self.workspace, self.workspace + "/a/"))
        data = {"owned": self.workspace}
        def fail_cancel(method, *args, **kwargs):
            if method == "delete":
                raise stripe.APIConnectionError("offline")
            return self.respond(method, *args, **kwargs)

        self.http.side_effect = fail_cancel
        with self.assertLogs(self.app.logger):
            response = self.client.post("/delete-account", data=data)
        self.assertEqual(response.status_code, 503)
        self.assertIn(b"try again", response.data)
        self.s3.get_paginator.assert_not_called()
        self.assertEqual(self.account()["usage"]["storage_bytes"], 1)
        self.http.side_effect = self.respond
        self.assertEqual(self.client.post("/delete-account", data=data).status_code, 302)
        self.assertEqual(self.requests[-1][:2], ("delete", "/v1/subscriptions/sub_one"))
        self.assertEqual(self.client.get("/api/account", headers=self.auth).status_code, 401)
        self.assertEqual(self.event(), 204)

    def test_self_hosted_and_existing_workspace(self):
        key = os.environ.pop("STRIPE_SECRET_KEY")
        self.restart()
        self.client, self.auth, self.workspace = self.login("existing@example.invalid")
        self.assertEqual(self.account()["plan"]["name"], "self_hosted")
        self.assertNotIn(b"/billing/", self.client.get("/account").data)
        self.assertEqual(self.checkout().status_code, 404)
        os.environ["STRIPE_SECRET_KEY"] = key
        self.restart()
        app = self.app.test_client()
        first = app.get("/api/account", headers=self.auth).json["plan"]
        self.assertEqual(first["name"], "trial")
        with patch("time.time", return_value=self.now+3600):
            self.restart()
            self.assertEqual(self.app.test_client().get("/api/account", headers=self.auth).json["plan"], first)
        self.http.assert_not_called()


if __name__ == "__main__":
    unittest.main()
