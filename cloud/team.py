"""Workspace membership and invitations (MEETONTRACK-277)."""
import secrets
import time

from flask import abort, g, redirect, render_template, request, url_for

import billing
import device
import speech
from plans import billing_enabled, entitlement

SCHEMA = """
CREATE TABLE IF NOT EXISTS invitations(
  workspace TEXT REFERENCES workspaces ON DELETE CASCADE,
  email TEXT NOT NULL, hash TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL,
  PRIMARY KEY(workspace,email));
CREATE INDEX IF NOT EXISTS members_by_workspace ON members(workspace,role);
CREATE TRIGGER IF NOT EXISTS remove_private_meetings BEFORE DELETE ON members BEGIN
  INSERT INTO uploads(prefix,expires) SELECT prefix,0 FROM meetings
    WHERE workspace=old.workspace AND uploader=old.email AND private=1;
  DELETE FROM meetings WHERE workspace=old.workspace AND uploader=old.email AND private=1;
  UPDATE meetings SET uploader=NULL WHERE workspace=old.workspace AND uploader=old.email;
END;
"""


def roster(workspace):
    members = g.db.execute("SELECT email,role FROM members WHERE workspace=? ORDER BY role DESC,email",
                           (workspace,)).fetchall()
    pending = [email for email, in g.db.execute("""SELECT email FROM invitations
        WHERE workspace=? AND expires>? ORDER BY email""", (workspace, time.time()))]
    plan = entitlement(g.db, workspace)["plan"]
    return members, pending, plan


def check_seat(workspace, email):
    members, pending, plan = roster(workspace)
    if plan["name"] != "team" or not plan["active"]:
        abort(403, description="Invitations need an active Team plan.")
    if email in pending or any(address == email for address, _ in members):
        abort(409, description="This email already has a seat.")
    if len(members) + len(pending) >= plan["seats"]:
        abort(409, description="No seats are available.")


def register(app, url, dev, session, require, sign_in, cleanup):
    @app.context_processor
    def navigation():
        hosted = dict(hosted=billing_enabled())
        if "db" not in g or not request.cookies.get("cloud"):
            return hosted
        user = g.web_user if "web_user" in g else session()
        if not user:
            return hosted
        email, workspace = user
        choices = dict(g.db.execute("""SELECT m.workspace,min(o.email) FROM members m JOIN members o
            ON o.workspace=m.workspace AND o.role='owner' WHERE m.email=? GROUP BY m.workspace
            ORDER BY min(o.email)""", (email,)))
        multiple = g.db.execute("SELECT 1 FROM members WHERE workspace=? AND email<>?",
                                (workspace, email)).fetchone()
        show = multiple or (billing_enabled() and entitlement(g.db, workspace)["plan"]["name"] == "team")
        return dict(hosted, current_workspace=workspace, workspaces=choices, show_members=show)

    @app.post("/switch-workspace")
    def switch_workspace():
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            email, _ = session() or abort(401)
            workspace = request.form["workspace"]
            if not g.db.execute("SELECT 1 FROM members WHERE email=? AND workspace=?", (email, workspace)).fetchone():
                abort(403)
            g.db.execute("UPDATE sessions SET workspace=? WHERE hash=? AND kind='web'",
                         (workspace, device.digest(request.cookies["cloud"])))
        code = request.form.get("code")
        return redirect(url_for("connect_device", code=code) if code else "/")

    @app.get("/members")
    def members():
        email, workspace = require()
        people, pending, plan = roster(workspace)
        owners = [address for address, role in people if role == "owner"]
        return render_template("members.html", people=people, owner=email in owners, email=email,
                               last_owner=owners[0] if len(owners) == 1 else None,
                               pending=pending, plan=plan, used=len(people) + len(pending))

    def owner_workspace():
        email, workspace = require()
        if not billing.is_owner(email, workspace):
            abort(403)
        return workspace

    @app.post("/members/invite")
    def invite():
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            workspace = owner_workspace()
            owner, _ = session()
            email = device.email_address()
            check_seat(workspace, email)
            attempt = device.limit("invite", device.INVITE_PER_IP, device.digest(email))
            token = secrets.token_urlsafe(32)
            now = int(time.time())
            g.db.execute("DELETE FROM invitations WHERE workspace=? AND expires<=?", (workspace, now))
            g.db.execute("INSERT INTO invitations VALUES(?,?,?,?)",
                         (workspace, email, device.digest(token), now + 7 * 86400))
        return device.deliver(url, dev, email, token, attempt, inviter=owner) or redirect("/members")

    @app.post("/members/withdraw")
    def withdraw():
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            if not g.db.execute("DELETE FROM invitations WHERE workspace=? AND email=?",
                                (owner_workspace(), device.email_address())).rowcount:
                abort(404)
        return redirect("/members")

    @app.route("/invite", methods=["GET", "POST"])
    def join():
        with g.db:
            confirm = request.method == "POST"
            if confirm:
                g.db.execute("BEGIN IMMEDIATE")
            token = (request.form if confirm else request.args)["token"]
            key = device.digest(token)
            row = g.db.execute("""SELECT email,workspace FROM invitations WHERE hash=? AND expires>?""",
                               (key, time.time())).fetchone()
            if not row:
                abort(410, description="This invitation is no longer valid.")
            email, workspace = row
            user = session()
            if (user and user[0] != email) or request.form.get("email", email) != email:
                abort(403, description="Sign out and open the invitation with the invited email.")
            if not confirm:
                owner, = g.db.execute("SELECT min(email) FROM members WHERE workspace=? AND role='owner'",
                                      (workspace,)).fetchone()
                return render_template("members.html", invitation=token, email=email, invited_by=owner)
            g.db.execute("DELETE FROM invitations WHERE hash=?", (key,))
            check_seat(workspace, email)
            g.db.execute("INSERT OR IGNORE INTO users VALUES(?)", (email,))
            g.db.execute("INSERT INTO members VALUES(?,?,'member')", (email, workspace))
            return sign_in(email, workspace)

    @app.post("/members/leave", defaults={"leave": True})
    @app.post("/members/remove")
    def remove(leave=False):
        with g.db:
            g.db.execute("BEGIN IMMEDIATE")
            email, workspace = require()
            if not leave and not billing.is_owner(email, workspace):
                abort(403)
            target = email if leave else device.email_address()
            if not g.db.execute("SELECT 1 FROM members WHERE workspace=? AND role='owner' AND email<>?",
                                (workspace, target)).fetchone():
                abort(409, description="The last owner cannot leave.")
            if not g.db.execute("DELETE FROM members WHERE workspace=? AND email=?", (workspace, target)).rowcount:
                abort(404)
            speech.cancel(g.db, workspace, target)
        cleanup()
        return redirect("/" if target == email else "/members")
