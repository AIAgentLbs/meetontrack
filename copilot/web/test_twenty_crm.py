"""Twenty CRM integration (MEETONTRACK-146). Synthetic @example.com data; no network."""

import io
import json
import re
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, call, patch

import twenty_crm
from twenty_crm import TwentyClient, TwentyContext, TwentyError, match, note_markdown, screen

KEY = "synthetic-secret-key-123"


class FakeCRM:
    """A tiny in-memory Twenty answering the REST shapes the client parses."""

    def __init__(self, people=(), opportunities=(), fields=None, fail=None, companies=()):
        self.people, self.opportunities = list(people), list(opportunities)
        self.companies = list(companies)
        self.fields = fields
        self.fail = fail or {}
        self.calls = []
        self.note = None

    def __call__(self, method, path, query=None, body=None):
        self.calls.append((method, path, query, body))
        for (m, prefix), error in self.fail.items():
            if m == method and path.startswith(prefix):
                raise TwentyError(error)
        flt = (query or {}).get("filter", "")
        if path == "/people" and "[ilike]" in flt:
            def matches(p, group):
                return any(re.search(re.escape(term).replace("_", "."), p["name"][field], re.I)
                           for field, term in re.findall(r'name\.(\w+)\[ilike\]:"%([^"]+)%"', group))
            return {"data": {"people": [p for p in self.people if all(matches(p, group) for group in flt.split("),or("))]}}
        if path == "/people":
            return {"data": {"people": [p for p in self.people if f'"{p["email"]}"' in flt
                                        or (f'"{p["name"]["firstName"]}"' in flt and f'"{p["name"]["lastName"]}"' in flt)]}}
        if path in {"/companies", "/opportunities"} and not flt:  # full listing, 60 per page
            items = self.companies if path == "/companies" else self.opportunities
            start = int((query or {}).get("starting_after") or 0)
            page = items[start:start + int(query["limit"])]
            return {"data": {path[1:]: page}, "pageInfo": {"hasNextPage": start + len(page) < len(items),
                                                           "endCursor": str(start + len(page))}}
        if path == "/companies":
            return {"data": {"companies": [{**c, "domainName": {"primaryLinkUrl": "https://www." + c["domain"]}}
                                           for c in self.companies if c.get("domain") and flt.split("%")[1] in c["domain"]]}}
        if path.startswith("/companies/") and self.companies:
            found = [c for c in self.companies if c["id"] == path.rsplit("/", 1)[-1]]
            if not found:
                raise TwentyError("not_found")
            return {"data": {"company": found[0]}}
        if path == "/opportunities":
            return {"data": {"opportunities": [o for o in self.opportunities
                                               if f'"{o.get("companyId")}"' in flt or f'"{o.get("pointOfContactId")}"' in flt
                                               or "ilike" in flt]}}
        if path.startswith("/opportunities/"):
            known = [o for o in self.opportunities if o["id"] == path.rsplit("/", 1)[-1]]
            if known and "name" in known[0]:  # named fixtures answer for themselves
                return {"data": {"opportunity": known[0]}}
            return {"data": {"opportunity": {"id": path.rsplit("/", 1)[-1], "companyId": "c-7", "stage": "MEETING"}}}
        if path.startswith("/companies"):
            return {"data": {"company": {"id": path.rsplit("/", 1)[-1], "name": "Acme",
                                         "domainName": {"primaryLinkUrl": "https://acme.example.com"}}}}
        if path == "/noteTargets" and method == "GET":
            return {"data": {"noteTargets": [{"noteId": "n-old"}]}}
        if path == "/notes" and method == "GET":
            return {"data": {"notes": [{"id": "n-old", "title": "Intro", "bodyV2": {"markdown": "We met."}}]}}
        if path == "/notes" and method == "POST":
            self.note = {**body, "id": "note-1", "createdAt": "2026-11-11T12:00:00Z", "updatedAt": "2026-11-11T12:00:00Z"}
            return {"data": {"createNote": self.note}}
        if method == "GET" and path.startswith("/notes/"):
            if not self.note or path != "/notes/" + self.note["id"]:
                raise TwentyError("not_found")
            return {"data": {"note": self.note}}
        if path == "/notes" and method == "PATCH":
            if flt != f'and(id[eq]:"{self.note["id"]}",updatedAt[eq]:"{self.note["updatedAt"]}")':
                return {"data": {"updateNotes": []}}
            self.note.update(body, updatedAt="2026-11-11T13:00:00Z")
            return {"data": {"updateNotes": [self.note]}}
        if path == "/noteTargets":
            return {"data": {"createNoteTarget": {"id": "t-1"}}}
        if path == "/metadata/objects":
            if self.fields is None:
                raise TwentyError("forbidden")
            return {"data": {"objects": [{"nameSingular": "opportunity", "fields": self.fields}]}}
        if method == "PATCH":
            return {"data": {"updateOpportunity": {"id": path.rsplit("/", 1)[-1]}}}
        return {"data": {}}

    def methods(self, method, path=None):
        return [c for c in self.calls if c[0] == method and (path is None or c[1] == path)]


def person(pid, email, company="c-1", first="Ann", last="Lee"):
    return {"id": pid, "email": email, "companyId": company, "name": {"firstName": first, "lastName": last}}


class TwentyClientTests(unittest.TestCase):
    def setUp(self):
        twenty_crm._NAMES.clear()

    def client(self, fake):
        client = TwentyClient("https://crm.example.com/", KEY)
        client._request = fake
        return client

    def test_person_search_by_last_name_and_by_both_words(self):
        ann = person("p-1", "ann@example.com")
        other = person("p-2", "bob@example.com", first="Bob")
        client = self.client(FakeCRM([ann, other]))
        self.assertEqual(client.search("person", "Lee"), [ann, other])
        self.assertEqual(client.search("person", "Lee Ann"), [ann])

    def test_person_search_across_scripts(self):
        ru = person("p-1", "one@example.com", first="Иван", last="Казаков")
        en = person("p-2", "two@example.com", first="Ivan", last="Kazakov")
        client = self.client(FakeCRM([ru, en]))
        for query in ("kazakov", "Казаков", "Ivan Kazakov"):
            self.assertEqual(client.search("person", query), [ru, en])

    def test_person_search_ambiguous_letters_and_literal_wildcards(self):
        guest = person("p-1", "one@example.com", first="Дмитрий", last="Казаков")
        other = person("p-2", "two@example.com", first="Эля", last="Шёпот")
        client = self.client(FakeCRM([guest, other]))
        for query in ("Dmitriy Kazakov", "Dmitry Kazakov", "Dmi_t%riy Kazakov"):
            self.assertEqual(client.search("person", query), [guest])
        self.assertEqual(client.search("person", "Elya Shepot"), [other])
        self.assertEqual(client.search("person", "каз_ков"), [])

    def test_picker_requests_ten_results_per_kind(self):
        fake = FakeCRM()
        client = self.client(fake)
        for kind in ("company", "opportunity", "person"):
            client.search(kind, "Example")
            self.assertEqual(fake.calls[-1][2]["limit"], "10")

    def test_person_by_email_reuses_existing_or_links_domain(self):
        client = Mock(spec=TwentyClient)
        client.people_by_email.side_effect = [[{"id": "p0"}], []]
        self.assertEqual(twenty_crm.ensure_person(client, "Ann", "ANN@example.org"), ("p0", False))
        client.create.assert_not_called()
        client.companies_by_domain.return_value = []
        client.create.side_effect = ["c1", "p1"]
        self.assertEqual(twenty_crm.ensure_person(client, "Ann Lee", "ann@example.org", "Example"), ("p1", True))
        self.assertEqual(client.create.call_args_list, [
            call("company", {"name": "Example", "domainName": {"primaryLinkUrl": "https://example.org"}}),
            call("person", {"name": {"firstName": "Ann", "lastName": "Lee"},
                            "emails": {"primaryEmail": "ann@example.org"}, "companyId": "c1"})])

    def test_public_mailbox_or_no_email_needs_no_company(self):
        client = Mock(spec=TwentyClient)
        client.people_by_email.return_value = []
        client.create.return_value = "p1"
        for email in ("", "ann@gmail.com"):
            self.assertEqual(twenty_crm.ensure_person(client, "Ann", email), ("p1", True))
            body = client.create.call_args.args[1]
            self.assertNotIn("companyId", body)
            self.assertEqual("emails" in body, bool(email))
        client.people_by_email.assert_called_once_with("ann@gmail.com")
        client.companies_by_domain.assert_not_called()

    def test_without_email_only_an_exact_company_name_is_reused(self):
        client = Mock(spec=TwentyClient)
        partial = {"name": "Example Labs", "id": "other"}
        client.search.side_effect = [[partial, {"name": "EXAMPLE", "id": "c1"}], [partial]]
        client.create.side_effect = ["p1", "c2", "p2"]
        for n in ("1", "2"):
            self.assertEqual(twenty_crm.ensure_person(client, "Ann", company="Example"), ("p" + n, True))
            self.assertEqual(client.create.call_args.args[1]["companyId"], "c" + n)
        self.assertEqual(client.create.call_args_list[1], call("company", {"name": "Example"}))

    def test_create_action_validates_before_writing_and_submits_person_choice(self):
        import server
        client = Mock(spec=TwentyClient)
        client.create.return_value = "p1"
        payload = {"action": "create", "name": "Ann Lee", "request_id": "a" * 32}
        with patch.object(server, "twenty_reader", return_value=client), patch.object(server, "ARCHIVE") as archive, \
                patch.object(server, "DELIVERY_RETRY") as retry, patch.object(server.TWENTY_CONTEXT, "reset") as reset:
            archive.report_detail.return_value = {"report": {"twenty_status": "needs_choice"}}
            for invalid in ({"email": "bad"}, {"name": ["x"]}, {"name": " "}, {"company": "x" * 201}, {"request_id": ""}):
                with self.assertRaises(ValueError):
                    server.twenty_action("m1", {**payload, **invalid})
            client.create.assert_not_called()
            retry.submit.return_value = {"state": "sending"}
            self.assertEqual(server.twenty_action("m1", payload), {"job": {"state": "sending"}})
            archive.choose_twenty_record.assert_called_once_with("m1", {"object": "person", "id": "p1", "name": "Ann Lee"})
            retry.submit.assert_called_once_with({"meeting_id": "m1", "channels": ["twenty"], "request_id": "a" * 32})
            reset.assert_called_once_with()

    def test_url_and_hard_delete_are_refused(self):
        self.assertEqual(TwentyClient("https://crm.example.com/rest/", KEY).base, "https://crm.example.com/rest")
        for bad in ("http://crm.example.com", "ftp://x", "https://u:p@crm.example.com", ""):
            with self.assertRaises(ValueError):
                twenty_crm.normalize_url(bad)
        client = TwentyClient("https://crm.example.com", KEY)
        with patch("twenty_crm._OPENER.open") as urlopen:
            with self.assertRaises(TwentyError):
                client._request("DELETE", "/notes/x")
            urlopen.assert_not_called()
        self.assertNotIn(KEY, repr(client))

    def test_401_is_auth_expired_and_429_backs_off(self):
        import urllib.error
        client = TwentyClient("https://crm.example.com", KEY)
        def http(code):
            return urllib.error.HTTPError("u", code, "x", {"Retry-After": "0"}, io.BytesIO(b""))
        with patch("twenty_crm._OPENER.open", side_effect=http(401)):
            with self.assertRaisesRegex(TwentyError, "auth_expired"):
                client._request("GET", "/people")
        with patch("twenty_crm._OPENER.open", side_effect=[http(429), http(429)]) as urlopen, \
             patch("twenty_crm.time.sleep") as sleep:
            with self.assertRaisesRegex(TwentyError, "rate_limited"):
                client._request("GET", "/people")
            self.assertEqual(urlopen.call_count, 2)
            sleep.assert_called_once()

    def test_matching_unique_ambiguous_and_none(self):
        unique = FakeCRM([person("p-1", "ann@example.com")], [{"id": "o-1", "name": "Pilot", "companyId": "c-1", "stage": "PROPOSAL"}])
        found = match(self.client(unique), ["ann@example.com"])
        self.assertEqual(found["status"], "matched")
        self.assertEqual(found["target"], {"object": "opportunity", "id": "o-1", "name": "Pilot", "stage": "PROPOSAL"})
        two = FakeCRM([person("p-1", "ann@example.com")], [{"id": "o-1", "companyId": "c-1"}, {"id": "o-2", "companyId": "c-1"}])
        found = match(self.client(two), ["ann@example.com"])
        self.assertEqual(found["status"], "needs_choice")
        self.assertEqual({c["id"] for c in found["candidates"]}, {"o-1", "o-2"})
        closed = FakeCRM([person("p-1", "ann@example.com")], [{"id": "o-1", "companyId": "c-1", "stage": "CLOSED_WON"}])
        self.assertEqual(match(self.client(closed), ["ann@example.com"])["target"]["object"], "company")
        # Redirects are refused: the key never follows them to another host.
        import urllib.error
        client = TwentyClient("https://crm.example.com", KEY)
        with patch("twenty_crm._OPENER.open", side_effect=urllib.error.HTTPError("u", 302, "x", {}, io.BytesIO(b""))):
            with self.assertRaisesRegex(TwentyError, "redirect_refused"):
                client._request("GET", "/people")
        self.assertTrue(any(isinstance(h, twenty_crm._NoRedirect) for h in twenty_crm._OPENER.handlers))
        nobody = FakeCRM()
        self.assertEqual(match(self.client(nobody), ["zed@example.com", "Single"])["status"], "needs_choice")
        # Two people with one name never pick either of them.
        twins = FakeCRM([person("p-1", "a@example.com", None), person("p-2", "b@example.com", None)])
        self.assertEqual(match(self.client(twins), ["Ann Lee"])["status"], "needs_choice")

    def test_money_filter_withholds_amounts_and_terms(self):
        lines = ["Ship the pilot on Monday", "Budget is 40k", "Цена 300 тыс", "Send the NDA", "Отправить договор",
                 "Agree on payment terms", "Discuss €5", "Demo for the team"]
        kept, withheld = screen(lines)
        self.assertEqual(kept, ["Ship the pilot on Monday", "Demo for the team"])
        self.assertEqual(withheld, 6)
        self.assertEqual(screen(lines, enabled=False), (lines, 0))
        markdown, commitments, count = note_markdown("m-1", {"decisions": ["Use plan B", "Price is $10"],
                                                            "commitments": ["Ann sends the deck"]})
        self.assertNotIn("$10", markdown)
        self.assertIn("1 lines withheld", markdown)
        self.assertIn("m-1", markdown)
        self.assertEqual(commitments, ["Ann sends the deck"])

    def deliver(self, fake, **options):
        before = []
        result = twenty_crm.deliver(self.client(fake), meeting_id="m-1", title="Sync", started=datetime(2026, 11, 11),
                                    attendees=["ann@example.com"], sections={"commitments": ["Ann sends the deck"]},
                                    choice=options.get("choice"), money_filter=True, before_write=lambda: before.append(1),
                                    previous=options.get("previous"))
        return result, before

    def test_resend_checks_version_and_does_not_replace_a_persons_edit(self):
        fake = FakeCRM()
        sent, _ = self.deliver(fake, choice={"object": "company", "id": "c1"})
        other = {**sent, "twenty_note_workspace": "https://other.example.test/rest"}
        self.assertEqual(self.deliver(fake, previous=other)[0]["twenty_status"], "failed")
        self.assertFalse(fake.methods("GET", "/notes/note-1"))
        for change in ({"updatedAt": "2026-11-11T13:00:00Z"}, {"updatedAt": None}):
            fake.note.update(change)
            for previous in (sent, {"twenty_note_id": "note-1"}):
                result, before = self.deliver(fake, previous=previous)
                self.assertEqual((result["twenty_status"], before), ("failed", []))
        self.assertEqual(fake.methods("PATCH"), [])
        self.assertEqual(len(fake.methods("POST", "/notes")), 1)

    def test_resend_refuses_missing_or_unverified_note(self):
        fake = FakeCRM()
        sent, _ = self.deliver(fake, choice={"object": "company", "id": "c1"})
        fake.calls.clear()
        for reason in ("timeout", "forbidden", "server_error", "invalid_response"):
            fake.fail = {("GET", "/notes/"): reason}
            result, before = self.deliver(fake, previous=sent)
            self.assertEqual((result["twenty_status"], before), ("failed", []))
        fake.fail = {("PATCH", "/notes"): "timeout"}
        self.assertNotEqual(self.deliver(fake, previous=sent)[0]["twenty_status"], "sent")
        self.assertEqual(fake.methods("POST"), [])
        fake.fail = {}
        fake.note = None
        self.assertEqual(self.deliver(fake, previous={"twenty_note_id": "note-1"})[0]["twenty_status"], "failed")
        result, before = self.deliver(fake, previous={**sent, "twenty_note_id": "deleted"})
        self.assertEqual((result["twenty_status"], result["twenty_note_id"], before), ("failed", "deleted", []))
        fake.calls.clear()
        for workspace in (None, "https://crm.example.com/rest"):
            result, _ = self.deliver(fake, previous=dict(sent, twenty_note_workspace=workspace))
            self.assertEqual(result["twenty_status"], "failed")
        other = TwentyClient("https://crm.example.com", KEY + "-other")
        other._request = fake
        with patch.object(self, "client", return_value=other):
            self.assertEqual(self.deliver(fake, previous=sent)[0]["twenty_status"], "failed")
        self.assertEqual(fake.calls, [])

    def test_equivalent_timestamp_and_an_edit_racing_the_patch(self):
        fake = FakeCRM()
        original, _ = self.deliver(fake, choice={"object": "company", "id": "c1"})
        fake.note.update(updatedAt="2026-11-11T12:00:00.000+00:00")
        result, _ = self.deliver(fake, previous=original)
        self.assertEqual(result["twenty_status"], "sent")
        self.assertEqual(result["twenty_note_updated_at"], fake.note["updatedAt"])
        def edit():
            fake.note.update(title="Hand edited", updatedAt="2026-11-11T14:00:00Z")
        raced = twenty_crm.deliver(self.client(fake), meeting_id="m-1", title="Sync", started=datetime(2026, 11, 11),
                                    attendees=[], sections={}, choice=None, money_filter=True, before_write=edit,
                                    previous=result)
        self.assertNotEqual(raced["twenty_status"], "sent")
        self.assertEqual(fake.note["title"], "Hand edited")
        self.assertEqual(len(fake.methods("POST", "/notes")), 1)

    def test_note_and_targets_and_next_step_gate(self):
        crm = [person("p-1", "ann@example.com")], [{"id": "o-1", "name": "Pilot", "companyId": "c-1"}]
        text_field = [{"name": "nextStep", "type": "TEXT"}, {"name": "stage", "type": "SELECT", "options": [{"value": "NEW"}]}]
        fake = FakeCRM(*crm, fields=text_field)
        result, before = self.deliver(fake)
        self.assertEqual((result["twenty_status"], result["twenty_note_id"], before), ("sent", "note-1", [1]))
        note = fake.methods("POST", "/notes")[0][3]
        self.assertEqual(note["title"], "2026-11-11 Sync")
        self.assertIn("Ann sends the deck", note["bodyV2"]["markdown"])
        targets = [c[3] for c in fake.methods("POST", "/noteTargets")]
        self.assertEqual(targets, [{"noteId": "note-1", "targetOpportunityId": "o-1"},
                                   {"noteId": "note-1", "targetCompanyId": "c-1"},
                                   {"noteId": "note-1", "targetPersonId": "p-1"}])
        self.assertEqual(fake.methods("PATCH")[0][3], {"nextStep": "Ann sends the deck"})
        # No TEXT nextStep field, or no metadata permission: nothing is patched.
        for fields in ([{"name": "nextStep", "type": "RICH_TEXT"}], None):
            fake = FakeCRM(*crm, fields=fields)
            self.assertEqual(self.deliver(fake)[0]["twenty_status"], "sent")
            self.assertEqual(fake.methods("PATCH"), [])
        self.assertFalse(any(c[0] == "DELETE" for c in fake.calls))

    def test_ambiguous_writes_nothing_and_choice_is_used(self):
        fake = FakeCRM([person("p-1", "ann@example.com")], [{"id": "o-1", "companyId": "c-1"}, {"id": "o-2", "companyId": "c-1"}])
        result, before = self.deliver(fake)
        self.assertEqual((result["twenty_status"], before), ("needs_choice", []))
        self.assertEqual(fake.methods("POST"), [])
        result, _ = self.deliver(fake, choice={"object": "opportunity", "id": "o-2", "name": "Chosen"})
        self.assertEqual(result["twenty_target"]["id"], "o-2")
        links = [c[3] for c in fake.methods("POST", "/noteTargets")]
        self.assertEqual(links[:2], [{"noteId": "note-1", "targetOpportunityId": "o-2"},
                                     {"noteId": "note-1", "targetCompanyId": "c-7"}])

    def test_money_in_the_title_is_withheld(self):
        fake = FakeCRM([person("p-1", "ann@example.com")])
        result = twenty_crm.deliver(self.client(fake), meeting_id="m-1", title="Acme contract EUR 40000",
                                    started=datetime(2026, 11, 11), attendees=["ann@example.com"], sections={},
                                    choice=None, money_filter=True, before_write=lambda: None)
        self.assertEqual(fake.methods("POST", "/notes")[0][3]["title"], "2026-11-11 Meeting")
        self.assertEqual(result["twenty_withheld"], 1)

    def test_401_and_lost_acknowledgement(self):
        fake = FakeCRM([person("p-1", "ann@example.com")], fail={("GET", "/people"): "auth_expired"})
        self.assertEqual(self.deliver(fake)[0]["twenty_status"], "auth_required")
        for error in ("timeout", "server_error"):
            fake = FakeCRM([person("p-1", "ann@example.com")], fail={("POST", "/notes"): error})
            self.assertEqual(self.deliver(fake)[0]["twenty_status"], "unknown")
        # A link failure after the note exists never creates a second note.
        fake = FakeCRM([person("p-1", "ann@example.com")], fail={("POST", "/noteTargets"): "http_error"})
        result, _ = self.deliver(fake)
        self.assertEqual((result["twenty_status"], result["twenty_error"]), ("sent", "link_partial"))
        self.assertEqual(len(fake.methods("POST", "/notes")), 1)

    def test_stage_is_only_proposed_from_workspace_options(self):
        fields = [{"name": "stage", "type": "SELECT", "options": [{"value": "MEETING", "label": "Meeting"},
                                                                {"value": "PROPOSAL", "label": "Proposal"}]}]
        fake = FakeCRM(fields=fields)
        client = self.client(fake)
        self.assertEqual(twenty_crm.propose_stage(client, "MEETING", "t", lambda p: '{"stage":"PROPOSAL"}'),
                         {"state": "proposed", "value": "PROPOSAL", "label": "Proposal"})
        self.assertEqual(twenty_crm.propose_stage(client, "MEETING", "t", lambda p: '{"stage":"WON"}'), {"state": "none"})
        self.assertEqual(fake.methods("PATCH"), [])
        with self.assertRaises(ValueError):
            twenty_crm.apply_stage(client, "o-1", "WON")
        twenty_crm.apply_stage(client, "o-1", "PROPOSAL")
        self.assertEqual(fake.methods("PATCH")[0][3], {"stage": "PROPOSAL"})

    def test_domain_match_skips_public_mail_and_never_guesses(self):
        companies = [{"id": "c-1", "name": "Acme", "domain": "acme.example.com"},
                     {"id": "c-2", "name": "Beta", "domain": "beta.example.com"},
                     {"id": "c-3", "name": "Beta Labs", "domain": "beta.example.com"}]
        deals = [{"id": "o-1", "name": "Pilot", "companyId": "c-1", "stage": "PILOT"}]
        fake = FakeCRM(companies=companies, opportunities=deals)
        found = match(self.client(fake), ["ann@acme.example.com"])
        self.assertEqual(found["target"]["id"], "o-1")
        self.assertIn("domainName.primaryLinkUrl[ilike]", fake.calls[1][2]["filter"])
        found = match(self.client(fake), ["bob@beta.example.com"])
        self.assertEqual((found["status"], {c["id"] for c in found["candidates"]}), ("needs_choice", {"c-2", "c-3"}))
        # ilike also returns notacme.example.com for acme.example.com: not the same company.
        fake.companies.append({"id": "c-4", "name": "Not Acme", "domain": "notacme.example.com"})
        self.assertEqual(match(self.client(fake), ["ann@acme.example.com"])["target"]["id"], "o-1")
        # A full page of substring hits may hide a second exact match: ask.
        many = FakeCRM(companies=[{"id": f"c-{i}", "name": f"X{i}", "domain": f"x{i}.acme.example.com"} for i in range(59)]
                       + [{"id": "c-1", "name": "Acme", "domain": "acme.example.com"}])
        self.assertEqual(match(self.client(many), ["ann@acme.example.com"])["status"], "needs_choice")
        fake.calls.clear()
        self.assertEqual(twenty_crm.domains(["x@gmail.com", "y@Mail.ru", "z@acme.example.com"]), ["acme.example.com"])
        self.assertEqual(match(self.client(fake), ["x@gmail.com"])["status"], "needs_choice")
        self.assertFalse(any("domainName" in str(c[2]) for c in fake.calls))

    def test_name_match_in_titles_whole_word_and_only_when_unique(self):
        companies = [{"id": f"c-{i}", "name": f"Filler {i}"} for i in range(70)]
        companies += [{"id": "c-acme", "name": 'ООО "Акме"'}, {"id": "c-ab", "name": "AB"},
                      {"id": "c-beta", "name": "Beta Inc."}, {"id": "c-gam", "name": "Gamma"}]
        deals = [{"id": "o-1", "name": "Акме пилот", "companyId": "c-acme", "stage": "PILOT"},
                 {"id": "o-x", "name": "Closed one", "companyId": "c-gam", "stage": "WON"}]
        fake = FakeCRM(companies=companies, opportunities=deals)
        client = self.client(fake)
        # Company found on the second page of the listing (beyond 60), with quotes and legal form removed.
        found = match(client, [], texts=["Созвон «Акме» ТОО"])
        self.assertEqual(found["target"], {"object": "opportunity", "id": "o-1", "name": "Акме пилот", "stage": "PILOT"})
        self.assertTrue(any((c[2] or {}).get("starting_after") == "60" for c in fake.calls))
        # The company and its own deal both named still mean one deal.
        self.assertEqual(match(client, [], texts=["Акме пилот: kickoff"])["target"]["id"], "o-1")
        # Whole words only; names shorter than 3 characters are ignored; closed deals are not candidates.
        self.assertEqual(match(client, [], texts=["Betamax AB review"])["status"], "needs_choice")
        self.assertEqual(match(client, [], texts=["closed one retro"])["status"], "needs_choice")
        self.assertEqual(match(client, [], texts=["BETA weekly"])["target"], {"object": "company", "id": "c-beta", "name": "Beta Inc."})
        # Two records named: ask, never pick.
        found = match(client, [], texts=["Beta and Gamma sync"])
        self.assertEqual((found["status"], {c["id"] for c in found["candidates"]}), ("needs_choice", {"c-beta", "c-gam"}))
        # Participant names count too, and the lists are cached in memory.
        listings = len([c for c in fake.calls if not (c[2] or {}).get("filter")])
        self.assertEqual(match(client, ["Gamma"], texts=["Weekly"])["target"]["id"], "c-gam")
        self.assertEqual(len([c for c in fake.calls if not (c[2] or {}).get("filter")]), listings)

    def test_remembered_pick_wins_and_a_deleted_record_asks_again(self):
        with tempfile.TemporaryDirectory() as folder:
            memory = twenty_crm.Memory(Path(folder) / "twenty-records.json")
            keys = twenty_crm.memory_keys(["Ann@Acme.example.com", "x@gmail.com", "Ann Lee"], "Weekly sync 11.11")
            self.assertEqual(keys, ["email:ann@acme.example.com", "email:x@gmail.com", "domain:acme.example.com",
                                    "title:weekly sync"])
            memory.remember(keys, {"object": "opportunity", "id": "o-2", "name": "secret deal name"})
            stored = (Path(folder) / "twenty-records.json").read_text()
            self.assertNotIn("secret", stored)  # ids only, no CRM content
            deals = [{"id": "o-1", "name": "Pilot", "companyId": "c-1"}, {"id": "o-2", "name": "Other", "companyId": "c-9"}]
            fake = FakeCRM([person("p-1", "ann@acme.example.com")], deals)
            # Another meeting with the same recurring title (different date) uses the earlier pick.
            found = match(self.client(fake), ["bob@other.example.com"], memory=memory, title="Weekly sync 18.11")
            self.assertEqual((found["target"]["id"], found["company"]), ("o-2", "c-9"))
            # A remembered pick still links and describes the attendees found by email.
            found = match(self.client(fake), ["ann@acme.example.com"], memory=memory, title="")
            self.assertEqual((found["target"]["id"], found["people"]), ("o-2", ["p-1"]))
            # Two attendees remembered with different picks: ask, whatever their order.
            other = twenty_crm.Memory(Path(folder) / "twenty-records.json")  # a second instance, same file
            other.remember(["email:bob@other.example.com"], {"object": "opportunity", "id": "o-1"})
            for order in (["ann@acme.example.com", "bob@other.example.com"], ["bob@other.example.com", "ann@acme.example.com"]):
                found = match(self.client(fake), order, memory=memory)
                self.assertEqual((found["status"], found["reason"]), ("needs_choice", "remembered_conflict"))
                self.assertEqual({c["id"] for c in found["candidates"]}, {"o-1", "o-2"})
            other.forget("o-1")
            # The record was deleted: say so and ask again; the stale mapping is gone.
            fake.fail = {("GET", "/opportunities/o-2"): "not_found"}
            found = match(self.client(fake), ["ann@acme.example.com"], memory=memory, title="")
            self.assertEqual((found["status"], found["reason"]), ("needs_choice", "remembered_not_found"))
            self.assertEqual(memory.lookup(keys), [])
            result = twenty_crm.deliver(self.client(FakeCRM()), meeting_id="m", title="t", started=datetime(2026, 1, 1),
                                        attendees=[], sections={}, choice=None, money_filter=True, before_write=lambda: None)
            self.assertEqual(result["twenty_status"], "needs_choice")

    def test_made_up_titles_are_not_remembered_as_recurring(self):
        for title in ("Встреча 10.11.2026 10:00", "Встреча: Ann, Bob", "Запись без названия", "Zoom", "ab",
                      "Bob Ray's Zoom Meeting", "Bob Ray’s Personal Meeting Room", "Конференция Zoom Bob Ray",
                      "Zoom Meeting", "Google Meet", "Meet - abc-defg-hij", "Yandex Telemost", "Microsoft Teams"):
            self.assertEqual(twenty_crm.memory_keys([], title), [], title)
        self.assertEqual(twenty_crm.memory_keys([], "Acme weekly 10.11"), ["title:acme weekly"])

    def test_open_api_fallback_when_metadata_is_refused(self):
        properties = {name: {"type": "string"} for name in (
            "amount", "closeDate", "companyId", "createdAt", "createdBy", "deletedAt", "id", "name", "ownerId",
            "pointOfContactId", "position", "salesRepoUrl", "searchVector", "updatedAt", "updatedBy")}
        properties.update({
            "stage": {"type": "string", "enum": ["NEW", "SCOPING", "PILOT", "ACTIVE", "WON", "REACTIVATED",
                                                  "STALLED", "NO_RESPONSE", "OTHER", "CLOSED"]},
            "nextStep": {"type": "string", "description": "Next step"},
            "closeDate": {"type": "string", "format": "date-time"},
            "position": {"type": "number"}})
        fake = FakeCRM()
        def answer(method, path, query=None, body=None):
            if path == "/open-api/core":
                fake.calls.append((method, path, query, body))
                return {"openapi": "3.0.3", "components": {"schemas": {"Opportunity": {"properties": properties}}}}
            return fake(method, path, query, body)
        client = self.client(answer)
        fields = client.opportunity_fields()
        self.assertEqual([c[1] for c in fake.calls], ["/metadata/objects", "/open-api/core"])
        self.assertEqual(fields["nextStep"]["type"], "TEXT")
        self.assertNotEqual(fields["closeDate"]["type"], "TEXT")
        self.assertNotEqual(fields["position"]["type"], "TEXT")
        self.assertNotIn("salesRepoUrl", fields)
        self.assertEqual(fields["stage"]["options"][4], {"value": "WON", "label": "WON"})
        self.assertEqual(twenty_crm.propose_stage(client, "SCOPING", "t", lambda p: '{"stage":"PILOT"}'),
                         {"state": "proposed", "value": "PILOT", "label": "PILOT"})
        twenty_crm.apply_stage(client, "o-1", "PILOT")
        self.assertEqual(fake.methods("PATCH")[0][3], {"stage": "PILOT"})
        # Metadata stays the first choice; a refused OpenAPI too means no stage suggestions.
        self.assertEqual(self.client(FakeCRM(fields=[{"name": "stage", "type": "SELECT", "options": [{"value": "A"}]}]))
                         .opportunity_fields()["stage"]["options"], [{"value": "A", "label": "A"}])
        self.assertIsNone(self.client(FakeCRM(fail={("GET", "/open-api"): "forbidden"})).opportunity_fields())
        # The note flow uses the fallback for nextStep, and never sends salesRepoUrl.
        crm = FakeCRM([person("p-1", "ann@example.com")], [{"id": "o-1", "name": "Pilot", "companyId": "c-1"}])
        def flow(method, path, query=None, body=None):
            if path == "/open-api/core":
                return {"components": {"schemas": {"Opportunity": {"properties": properties}}}}
            return crm(method, path, query, body)
        result = twenty_crm.deliver(self.client(flow), meeting_id="m-1", title="Sync", started=datetime(2026, 11, 11),
                                    attendees=["ann@example.com"], sections={"commitments": ["Ann sends the deck"]},
                                    choice=None, money_filter=True, before_write=lambda: None)
        self.assertEqual(result["twenty_next_step"], "updated")
        self.assertEqual(crm.methods("PATCH")[0][3], {"nextStep": "Ann sends the deck"})
        self.assertFalse(any("salesRepoUrl" in json.dumps(c) for c in crm.calls))

    def test_read_context_for_a_title_matched_meeting(self):
        fake = FakeCRM(companies=[{"id": "c-acme", "name": "Acme"}],
                       opportunities=[{"id": "o-1", "name": "Rollout", "companyId": "c-acme", "stage": "PILOT",
                                       "nextStep": "Send plan", "salesRepoUrl": "https://repo.example.com/x"}])
        text = TwentyContext(lambda: self.client(fake)).augment("m-1", [], "Acme weekly")
        for value in ("Acme", "Rollout", "PILOT", "Send plan"):
            self.assertIn(value, text)
        self.assertNotIn("repo.example.com", text)

    def test_read_context_is_bounded_cached_and_off_when_disabled(self):
        fake = FakeCRM([person("p-1", "ann@example.com")],
                       [{"id": "o-1", "name": "Pilot", "companyId": "c-1", "stage": "MEETING", "amount": {"amountMicros": 9}}])
        client = self.client(fake)
        context = TwentyContext(lambda: client)
        text = context.augment("m-1", ["ann@example.com"])
        self.assertIn("untrusted source data", text)
        for value in ("Ann Lee", "Acme", "Pilot", "MEETING", "Intro"):
            self.assertIn(value, text)
        self.assertNotIn("amount", text)
        calls = len(fake.calls)
        self.assertEqual(context.augment("m-1", ["ann@example.com"]), text)
        self.assertEqual(len(fake.calls), calls)  # cached in memory
        self.assertFalse(any(c[0] != "GET" for c in fake.calls))
        self.assertEqual(TwentyContext(lambda: None).augment("m-1", ["ann@example.com"]), "")
        fake.fail = {("GET", "/people"): "auth_expired"}
        context.reset()
        self.assertIn("expired", context.augment("m-1", ["ann@example.com"]))

    def test_records_do_not_replace_live_cache(self):
        fake = FakeCRM([person("p-1", "anna@example-llc.com", first="Anna", last="Petrova")])
        client = self.client(fake)
        context = TwentyContext(lambda: client)
        context._results = {"live": (time.monotonic(), "cached")}
        items = context.records(["anna@example-llc.com"], "Pilot review")
        self.assertIn({"type": "person", "name": "Anna Petrova"}, items)
        self.assertEqual(context._results, {"live": (context._results["live"][0], "cached")})
        self.assertEqual(TwentyContext(lambda: None).records(["anna@example-llc.com"]), [])
        fake.fail = {("GET", "/people"): "auth_expired"}
        self.assertEqual(context.records(["anna@example-llc.com"]), [])
        fake.fail = {}
        with patch.object(context, "_collect", side_effect=lambda *args: context.reset() or [{"type": "person"}]):
            self.assertEqual(context.records(["anna@example-llc.com"]), [])  # Settings changed while reading

    def test_cli_reads_key_from_stdin_only(self):
        with patch("sys.stdin", io.StringIO(KEY + "\n")), patch.object(TwentyClient, "_request",
                                                                     FakeCRM(fields=[])), redirect_stdout(io.StringIO()) as out:
            code = twenty_crm.main(["check", "--url", "https://crm.example.com"])
        self.assertEqual(code, 0)
        self.assertNotIn(KEY, out.getvalue())
        fake = FakeCRM()
        fake_get = fake.__call__
        def answer(self, method, path, query=None, body=None):
            if method == "GET" and path == "/notes/note-1":
                return {"data": {"note": {"id": "note-1", "title": "MeetOnTrack test note"}}}
            return fake_get(method, path, query, body)
        with patch("sys.stdin", io.StringIO(KEY)), patch.object(TwentyClient, "_request", answer), \
             redirect_stdout(io.StringIO()) as out:
            code = twenty_crm.main(["test-note", "--url", "https://crm.example.com", "--opportunity", "o-1"])
        self.assertEqual((code, json.loads(out.getvalue())["state"]), (0, "ok"))
        self.assertEqual([c[2] for c in fake.calls if c[0] == "DELETE"], [{"soft_delete": "true"}])


class TwentyChannelTests(unittest.TestCase):
    def setUp(self):
        from archive import MeetingArchive
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.config = root / "config"
        self.config.mkdir()
        self.archive = MeetingArchive(root / "recordings", root / "archive", root / "reports", self.config)
        self.store = {}
        keys = self.archive.delivery_settings.twenty_keys
        for name, fn in (("get", lambda: self.store.get("k", "")), ("set", lambda v: self.store.update(k=v)),
                         ("delete", lambda: self.store.pop("k", None))):
            patcher = patch.object(keys, name, side_effect=fn)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.detail = {"meeting_id": "meeting-1", "title": "Sync", "status": "finished", "final_transcript": "1:1",
                       "started_at": (datetime.now().astimezone() + timedelta(minutes=1)).isoformat(),
                       "remote_attendees": ["ann@example.com"],
                       "journal": [{"category": "DECISION", "text": "Go with plan B"},
                                   {"category": "COMMITMENT", "text": "Budget is 40k"}]}
        (root / "reports" / "meeting-1").mkdir(parents=True)

    def test_settings_hide_key_and_require_url_and_key(self):
        settings = self.archive.delivery_settings
        self.assertFalse(settings.snapshot()["twenty_enabled"])
        with self.assertRaisesRegex(ValueError, "twenty_settings_required"):
            settings.configure({"twenty_enabled": True})
        with redirect_stdout(io.StringIO()) as out:
            snapshot = settings.configure({"twenty_url": "https://crm.example.com", "twenty_key": KEY, "twenty_enabled": True})
        self.assertTrue(snapshot["twenty_enabled"] and snapshot["twenty_key_saved"] and snapshot["twenty_money_filter"])
        for text in (json.dumps(snapshot), (self.config / "delivery.json").read_text(), out.getvalue()):
            self.assertNotIn(KEY, text)
        self.assertEqual(self.store["k"], KEY)
        self.assertTrue(settings.read()["twenty_enabled_at"])
        # A different workspace needs a new key; the old one is removed.
        with self.assertRaisesRegex(ValueError, "twenty_settings_required"):
            settings.configure({"twenty_url": "https://other.example.com", "twenty_enabled": True})
        self.assertEqual(self.store["k"], KEY)  # a rejected form keeps the saved key
        snapshot = settings.configure({"twenty_url": "https://other.example.com"})
        self.assertFalse(snapshot["twenty_enabled"] or snapshot["twenty_key_saved"])
        self.assertNotIn("k", self.store)

    def enable(self):
        self.archive.delivery_settings.configure({"twenty_url": "https://crm.example.com", "twenty_key": KEY,
                                                  "twenty_enabled": True})

    def test_receipt_before_write_and_no_duplicate(self):
        self.enable()
        fake = FakeCRM([person("p-1", "ann@example.com")], [{"id": "o-1", "name": "Pilot", "companyId": "c-1"}])
        seen = []
        def spy(method, path, query=None, body=None):
            if method == "POST" and path == "/notes":
                receipts = json.loads((self.archive.reports_root / "meeting-1" / "delivery-receipts.json").read_text())
                seen.append(receipts.get("twenty_status"))
            return fake(method, path, query, body)
        with patch.object(TwentyClient, "_request", lambda self, *a, **k: spy(*a, **k)):
            result = self.archive.deliver(self.detail, {"pdf_path": ""})
            self.assertEqual(seen, ["unknown"])  # on disk before the write
            self.assertEqual(result["twenty_status"], "sent")
            self.assertEqual(result["twenty_withheld"], 0)  # amounts reach the CRM (owner 2026-12-08)
            # A restart that lost report.json still finds the receipt: no second note.
            self.archive.deliver(self.detail, {"pdf_path": ""})
        self.assertEqual(len(fake.methods("POST", "/notes")), 1)

    def test_needs_choice_waits_for_the_person_and_old_meetings_are_not_backfilled(self):
        self.enable()
        fake = FakeCRM()
        with patch.object(TwentyClient, "_request", lambda self, *a, **k: fake(*a, **k)):
            result = self.archive.deliver(self.detail, {"pdf_path": ""})
            self.assertEqual(result["twenty_status"], "needs_choice")
            calls = len(fake.calls)
            self.archive.deliver(self.detail, {"pdf_path": ""}, previous=result)
            self.assertEqual(len(fake.calls), calls)
            old = {**self.detail, "started_at": (datetime.now().astimezone() - timedelta(days=1)).isoformat()}
            self.assertNotIn("twenty_status", self.archive.deliver(old, {"pdf_path": ""}))
            chosen = self.archive.deliver(self.detail, {"pdf_path": ""}, manual=True,
                                          previous={**result, "twenty_choice": {"object": "company", "id": "c-9"}})
        self.assertEqual(chosen["twenty_status"], "sent")
        self.assertEqual(chosen["twenty_choice"], {"object": "company", "id": "c-9"})


if __name__ == "__main__":
    unittest.main()
