"""Paid launch rehearsal (MEETONTRACK-315, MEETONTRACK-270). All sockets are loopback."""
import base64
import json
import logging
import multiprocessing
import os
import secrets
import socketserver
import sqlite3
import ssl
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing, redirect_stderr
from email import message_from_bytes, policy
from functools import partial
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

import boto3
import requests
import stripe
from flask import Flask, request
from werkzeug.serving import make_server, make_ssl_devcert

import service

EMAIL = "owner@example.invalid"
HOST = "127.0.0.1"


def serve(database, cert, port, ready):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server(HOST, port, None, threaded=True, ssl_context=cert)
    os.environ["CLOUD_URL"] = f"https://localhost:{server.server_port}"
    # Only the SDK's API address changes. Requests, parsing and signature checks are real.
    stripe.ca_bundle_path = cert[0]
    stripe.StripeClient = partial(stripe.StripeClient, base_addresses={"api": os.environ["STUB_URL"]})
    server.app = service.create_app(database)
    ready.send(server.server_port)
    server.serve_forever()


class Mailbox(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"220 localhost\r\n")
        for line in self.rfile:
            command = line.split()[0].upper()
            if command == b"DATA":
                self.wfile.write(b"354 Go ahead\r\n")
                data = bytearray()
                for part in self.rfile:
                    if part == b".\r\n":
                        break
                    data.extend(part)
                self.server.message = message_from_bytes(bytes(data), policy=policy.default)
            if command == b"QUIT":
                self.wfile.write(b"221 Bye\r\n")
                return
            self.wfile.write({b"EHLO": b"250-localhost\r\n250 AUTH PLAIN\r\n",
                              b"AUTH": b"235 OK\r\n"}.get(command, b"250 OK\r\n"))


class OperatorTest(unittest.TestCase):
    def test_check_reports_names_only_without_opening_services(self):
        env = dict(CLOUD_URL="http://bad.invalid", DEV_LOGIN="1", CLOUD_ENCRYPTION_KEY="invalid",
                   SMTP_PORT="65536", STRIPE_PRICE_TEAM_YEAR="fixture", SPEECH_URL="https://[",
                   S3_ENDPOINT="malformed", SPEECH_ENGINE="unknown", SMTP_PASSWORD="fixture")
        with patch.dict(os.environ, env, clear=True), patch.object(sys, "argv", ["service.py", "check"]), \
                patch("socket.getaddrinfo", side_effect=AssertionError), self.assertRaises(SystemExit) as failure:
            service.main()
        self.assertEqual(set(str(failure.exception).splitlines()), set("""
            CLOUD_URL DEV_LOGIN CLOUD_ENCRYPTION_KEY SMTP_PORT SMTP_HOST SMTP_USER SMTP_FROM
            S3_ENDPOINT S3_BUCKET AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY STRIPE_SECRET_KEY
            STRIPE_WEBHOOK_SECRET STRIPE_PORTAL_CONFIGURATION_ID STRIPE_PRICE_PERSONAL_MONTH
            STRIPE_PRICE_PERSONAL_YEAR STRIPE_PRICE_TEAM_MONTH SPEECH_ENGINE SPEECH_URL SPEECH_MODEL SPEECH_KEY
        """.split()))

    def test_restore_upgrades_legacy_copy(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        live, source = root / "live", root / "backup"
        with closing(sqlite3.connect(source)) as db, db:
            db.executescript(service.SCHEMA.split("CREATE TABLE IF NOT EXISTS uploads")[0] + service.billing.SCHEMA)
            db.execute("INSERT INTO workspaces VALUES('w',100)")
            db.execute("INSERT INTO meetings VALUES('w','call','Legacy','[]',0)")
            db.execute("""CREATE TABLE speech_remote(id TEXT PRIMARY KEY, remote TEXT NOT NULL UNIQUE,
                created INTEGER NOT NULL, settled INTEGER DEFAULT 0, collected INTEGER DEFAULT 0)""")
            db.execute("INSERT INTO speech_remote(id,remote,created) VALUES('job','remote',1)")
        payloads = root / "live.speech"
        payloads.mkdir()
        (payloads / "remote.fields").write_text("{}")
        original = source.read_bytes()
        with patch.object(sys, "argv", ["service.py", "restore", str(source)]):
            service.main(live)
        self.assertEqual(source.read_bytes(), original)
        with closing(sqlite3.connect(live)) as db:
            self.assertEqual(db.execute("SELECT prefix,private FROM meetings").fetchone(), ("w/call/", 0))
            self.assertEqual(db.execute("SELECT mid FROM search WHERE search MATCH 'Legacy'").fetchall(), [("call",)])
            self.assertEqual(db.execute("SELECT engine FROM speech_remote").fetchone(), ("elevenlabs",))
            db.execute("SELECT checked FROM billing")

    def test_restore_already_upgraded_in_different_column_order(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        live, source = root / "live", root / "backup"
        with closing(sqlite3.connect(source)) as db, db:
            db.executescript(service.SCHEMA)
            db.execute('ALTER TABLE meetings ADD COLUMN "seconds" INTEGER')
            service.initialize(db)
            db.execute("INSERT INTO workspaces VALUES('w',100)")
            db.execute("INSERT INTO meetings(workspace,id,title,files,size,seconds) VALUES('w','call','Old','[]',0,42)")
        with patch.object(sys, "argv", ["service.py", "restore", str(source)]):
            service.main(live)
        with closing(sqlite3.connect(live)) as db:
            self.assertEqual(db.execute("SELECT id,seconds FROM meetings").fetchone(), ("call", 42))

    def test_failed_restore_preserves_live_database(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        live, source = root / "live", root / "backup"
        live.write_bytes(b"keep")
        with patch.object(sys, "argv", ["service.py", "restore", str(source), "--force"]):
            for schema in (None, "VACUUM", "CREATE TABLE users(email TEXT PRIMARY KEY)",
                           service.SCHEMA + "ALTER TABLE meetings DROP COLUMN files",
                           service.SCHEMA + "INSERT INTO members VALUES('missing','w','owner')"):
                source.write_bytes(b"corrupt" if schema is None else b"")
                if schema:
                    with closing(sqlite3.connect(source)) as db:
                        db.executescript(schema)
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as failure:
                    service.main(live)
                self.assertEqual(failure.exception.code, 2)
                self.assertEqual(live.read_bytes(), b"keep")


class Rehearsal(unittest.TestCase):
    def background(self, server):
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def providers(self):
        import test_billing

        app = Flask(__name__)
        self.requests, self.subs, self.invoices, self.open = [], [], [], []
        self.collected = threading.Event()

        @app.route("/v1/<path:path>", methods=["GET", "POST", "DELETE"])
        def billing(path):
            return test_billing.BillingTest.respond(
                self, request.method.lower(), request.url, request.headers, request.get_data(as_text=True))

        @app.post("/v2/upload")
        def upload():
            self.assertEqual(request.headers["Authorization"], os.environ["SPEECH_KEY"])
            self.assertEqual(request.data, b"sample audio")
            return dict(upload_url="remote-audio")

        @app.post("/v2/transcript")
        def submit():
            self.assertEqual(request.json, dict(audio_url="remote-audio", speech_models=[os.environ["SPEECH_MODEL"]]))
            return dict(id="remote-job")

        @app.route("/v2/transcript/remote-job", methods=["GET", "DELETE"])
        def transcript():
            if request.method == "DELETE":
                self.collected.set()
                return "", 204
            return dict(status="completed", text="Transcribed sample", audio_duration=360)

        port = self.background(make_server(HOST, 0, app, ssl_context=self.cert))
        return f"https://localhost:{port}"

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.database = root / "cloud.sqlite"
        self.config = root / "config.json"
        self.config.write_text("{}")
        self.cert = make_ssl_devcert(str(root / "tls"), host="localhost")
        self.enterContext(patch.object(logging.getLogger("werkzeug"), "level", logging.ERROR))
        self.enterContext(patch.dict(os.environ, clear=True, HOME=str(root), SSL_CERT_FILE=self.cert[0],
            REQUESTS_CA_BUNDLE=self.cert[0], AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test",
            S3_BUCKET="meetings", DEV_LOGIN="0", CLOUD_ENCRYPTION_KEY=base64.b64encode(os.urandom(32)).decode(),
            SMTP_HOST="localhost", SMTP_USER="test", SMTP_PASSWORD="test", SMTP_FROM="cloud@example.invalid",
            SPEECH_KEY=secrets.token_hex(), SPEECH_MODEL="fixture", STRIPE_SECRET_KEY=secrets.token_hex(),
            STRIPE_WEBHOOK_SECRET=secrets.token_hex(), STRIPE_PORTAL_CONFIGURATION_ID="portal",
            STRIPE_PRICE_PERSONAL_MONTH="monthly", STRIPE_PRICE_PERSONAL_YEAR="yearly",
            STRIPE_PRICE_TEAM_MONTH="team_month", STRIPE_PRICE_TEAM_YEAR="team_year"))
        self.mail = socketserver.TCPServer((HOST, 0), Mailbox)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(*self.cert)
        self.mail.socket = tls.wrap_socket(self.mail.socket, server_side=True)
        os.environ["SMTP_PORT"] = str(self.background(self.mail))
        # CI installs moto[s3]. Its server imports the optional browser CORS extension.
        with patch.dict(sys.modules, flask_cors=Mock()):
            from moto.server import create_backend_app, MotoRequestHandler
            s3 = create_backend_app("s3")
        port = self.background(make_server(HOST, 0, s3, request_handler=MotoRequestHandler))
        os.environ["S3_ENDPOINT"] = f"http://{HOST}:{port}"
        storage = boto3.Session().resource("s3", endpoint_url=os.environ["S3_ENDPOINT"], region_name="us-east-1")
        self.bucket = storage.Bucket(os.environ["S3_BUCKET"])
        self.bucket.create()
        os.environ["STUB_URL"] = self.providers()
        os.environ["SPEECH_URL"] = os.environ["STUB_URL"] + "/v2"
        self.start()

    def start(self, port=0):
        ctx = multiprocessing.get_context("spawn")
        ready, sender = ctx.Pipe(False)
        process = ctx.Process(target=serve, args=(self.database, self.cert, port, sender))
        process.start()
        self.process = process
        self.addCleanup(process.join, 5)
        self.addCleanup(process.terminate)
        sender.close()
        with ready:
            self.assertTrue(ready.poll(45), "Service did not start")
            self.port = ready.recv()
        self.url = os.environ["CLOUD_URL"] = f"https://localhost:{self.port}"
        self.browser = self.enterContext(requests.Session())
        self.assertEqual(self.web("/health").json(), {"ok": True})

    def web(self, path, status=200, **kwargs):
        method = "POST" if "data" in kwargs or "json" in kwargs else "GET"
        response = self.browser.request(method, self.url + path, timeout=10, allow_redirects=False, **kwargs)
        self.assertEqual(response.status_code, status, path)
        return response

    def sign_in(self, code=""):
        self.assertIn("Check your email", self.web("/login", data=dict(email=EMAIL, code=code)).text)
        self.assertEqual(self.mail.message["To"], EMAIL)
        link = self.mail.message.get_content().splitlines()[-1]
        self.assertTrue(link.startswith(self.url + "/verify?token="))
        self.assertIn("Confirm sign-in", self.web(link[len(self.url):]).text)
        redirect = self.web("/verify", 302, data=dict(token=link.split("=")[1]))
        self.assertEqual(redirect.headers["Location"], "/connect?code=" + code if code else "/")
        return self.web(redirect.headers["Location"]).text

    def webhook(self, kind, obj, valid=True):
        body = json.dumps(dict(object="event", id="evt_test", type=kind, data=dict(object=obj)))
        signature = stripe.WebhookSignature.generate_signature_header(body, os.environ["STRIPE_WEBHOOK_SECRET"])
        self.web("/stripe/webhook", 204 if valid else 400, data=body if valid else body + " ",
                 headers={"Content-Type": "application/json", "Stripe-Signature": signature})

    def status(self, name, enabled):
        self.desktop.refresh()
        status = json.loads(self.config.read_text())["cloud_status"]
        self.assertEqual(status["plan"]["name"], name)
        self.assertEqual(status["features"], dict(sync=enabled, transcription=enabled))
        if not enabled:
            self.assertEqual(status["reason"], "plan_inactive")
        return status

    def command(self, *args, error=None):
        with patch.object(sys, "argv", ["service.py", *map(str, args)]), redirect_stderr(StringIO()) as log:
            if error:
                with self.assertRaises(SystemExit):
                    service.main(self.database)
                self.assertIn(error, log.getvalue())
            else:
                service.main(self.database)

    def test_paid_cloud(self):
        web = Path(__file__).resolve().parents[1] / "copilot/web"
        with patch.object(sys, "path", sys.path + [str(web)]):
            import cloud_sync

        self.command("check")
        self.desktop = cloud_sync.Cloud(self.config, None, {"platform": "macos"})
        device = self.desktop.begin(dict(url=self.url, id="attempt"))
        self.assertEqual(self.desktop.poll("attempt")["state"], "pending")
        code = device["user_code"]
        self.assertIn("Email a sign-in link", self.web(device["verify_url"].removeprefix(self.url)).text)
        confirmation = self.sign_in(code)
        self.assertIn("Connect the app", confirmation)
        self.assertIn(code, confirmation)
        self.assertIn("Connected", self.web("/connect", data=dict(code=code, decision="connect")).text)
        self.assertEqual(self.desktop.poll("attempt")["state"], "connected")
        account = cloud_sync.interface_preferences(self.config)["cloud_account"]
        self.assertEqual(account["email"], EMAIL)
        token = cloud_sync.bound_token(self.config, account)
        auth = {"Authorization": "Bearer " + token}
        self.status("trial", True)
        # Age the trial and the one-minute mail throttle without sleeping.
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE billing SET trial_start=1")
            db.execute("UPDATE attempts SET at=1")
        self.status("none", False)
        files = {"title": "Launch ✓".encode(), "transcript.txt": b"Check zeppelins", "index.html": b"<p>Report</p>"}
        fields = dict(files, digest=cloud_sync.digest(files)).items()
        self.assertEqual(cloud_sync.upload(self.url, token, "call", fields), 402)
        self.assertFalse(list(self.bucket.objects.all()))
        offers = self.web("/account").text
        self.assertIn("No active plan", offers)
        self.assertIn("Choose Personal", offers)
        checkout = self.web("/billing/checkout", data=dict(plan="personal", interval="month", agree="yes"))
        self.assertIn("checkout.example.invalid", checkout.text)
        self.assertEqual(self.requests[-1][2]["line_items[0][price]"], ["monthly"])
        now = int(time.time())
        item = dict(price={"id": "monthly"}, quantity=1, current_period_start=now, current_period_end=now+86400)
        sub = dict(object="subscription", id="sub_one", customer="cus_one", status="active", start_date=now,
                   items={"data": [item]}, cancel_at_period_end=False, cancel_at=None)
        self.subs.append(sub)
        session = dict(object="checkout.session", customer="cus_one")
        self.webhook("checkout.session.completed", session, valid=False)
        self.status("none", False)
        self.webhook("checkout.session.completed", session)
        self.status("personal", True)
        self.assertEqual(cloud_sync.upload(self.url, token, "call", fields), 201)
        objects = list(self.bucket.objects.all())
        self.assertEqual(len(objects), 2)
        for obj in objects:
            stored = obj.get()
            with closing(stored["Body"]) as body:
                self.assertIn("key-id", stored["Metadata"])
                self.assertNotIn(files[obj.key.split("/")[-1]], body.read())
        self.assertIn("Launch ✓", self.web("/meetings?q=zeppelins").text)
        self.assertIn("/files/call/index.html", self.web("/meetings/call").text)
        self.assertEqual(self.web("/files/call/index.html").content, files["index.html"])

        handle = self.web("/stt/v2/upload", data=b"sample audio", headers=auth).json()["upload_url"]
        job = self.web("/stt/v2/transcript", json=dict(audio_url=handle), headers=auth).json()
        self.assertEqual(job["status"], "queued")
        reply = self.web("/stt/v2/transcript/" + job["id"], headers=auth)
        self.assertEqual(reply.json(), dict(status="completed", text="Transcribed sample", audio_duration=360))
        self.assertTrue(self.collected.wait(3))
        invoice = dict(object="invoice", id="in_one", created=now, amount_due=1, amount_paid=1, currency="usd",
                       hosted_invoice_url=self.url + "/invoice", status="paid",
                       parent={"subscription_details": {"subscription": "sub_one"}})
        self.invoices.append(invoice)
        page = self.web("/account").text
        size = len(files["index.html"]) + len(files["transcript.txt"])
        for text in ("Personal", f"Storage used {size} Bytes", "Transcription used 0.1 of", "Invoices",
                     f'href="{invoice["hosted_invoice_url"]}"', "Manage or cancel subscription"):
            self.assertIn(text, page)

        backup = self.database.with_suffix(".backup")
        self.command("backup", backup)
        self.command("restore", backup, "--force", error="Stop the service")
        self.process.terminate()
        self.process.join(5)
        self.command("restore", backup, error="--force")
        self.database.unlink()
        self.command("restore", backup)
        self.start(self.port)
        self.assertIn("Launch ✓", self.sign_in())
        self.assertIn("Launch ✓", self.web("/meetings?q=zeppelins").text)
        self.assertEqual(self.web("/files/call/transcript.txt").content, files["transcript.txt"])
        self.assertEqual(self.status("personal", True)["usage"]["transcription_seconds"], 360)

        self.assertIn("portal.example.invalid", self.web("/billing/portal", data={}).text)
        item.update(price={"id": "team_month"}, quantity=2)
        self.webhook("customer.subscription.updated", sub)
        self.status("team", True)
        self.assertIn("2 seats", self.web("/account").text)
        sub.update(cancel_at_period_end=True, latest_invoice=invoice)
        self.webhook("customer.subscription.updated", sub)
        self.assertIn("Cancels on", self.web("/account").text)
        self.status("team", True)
        self.charge = dict(object="charge", id="ch_one", customer="cus_one", payment_intent="pi_one", refunded=True)
        self.payment = dict(object="invoice_payment", invoice=invoice, amount_paid=1, status="paid")
        self.webhook("charge.refunded", self.charge)
        self.assertFalse(self.subs)
        self.status("none", False)
        self.assertIn("No active plan", self.web("/account").text)
        self.assertEqual(cloud_sync.upload(self.url, token, "next", fields), 402)
        self.assertEqual(self.web("/stt/v2/upload", 402, data=b"audio", headers=auth).json()["error"], "plan_inactive")
        self.web("/delete-account", 302, data=dict(owned=account["workspace"]))
        self.assertIn("Sign in", self.web("/").text)
        self.assertFalse(list(self.bucket.objects.all()))
        self.assertEqual(cloud_sync.request(self.url, "/api/account", token=token)[0], 401)


if __name__ == "__main__":
    unittest.main()
