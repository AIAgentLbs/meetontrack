# Report storage and delivery

Settings → Report storage and delivery controls email, Google Drive and the
existing Telegram connection independently. New installations are local-only;
existing explicitly configured destinations retain their previous behavior.
Connecting an account does not enable delivery. Context-search permissions are
separate from report delivery. Disabling a channel stops future sends and pending
retries, not a request already accepted by its provider. Delivery requires a
final transcript and waits at least two minutes after the call. Automatic
delivery normally waits another 30 seconds once the report is ready or edited.

## Email and Google

Email can use Gmail or SMTP. The recipient is separate from the sender account.
Email and Telegram attach the PDF or, if unavailable, a single HTML file.
Drive waits for the PDF and uploads it with the HTML, report images and
available transcript text (up to 4,000 lines). SMTP requires TLS or
STARTTLS, an explicit username, sender and a provider-supported password or app
password. New installations suggest SMTP in the form without enabling email;
existing Gmail configurations retain their provider. Passwords are stored in
macOS Keychain or user-bound Windows DPAPI, never delivery.json, browser storage,
logs or Git. “Check SMTP” tests an in-memory draft without saving consent,
routing or credentials, and without sending a message. Save is explicit.

Google uses the user's imported Desktop OAuth client and an explicitly verified
account. Existing selected, identity-checked `gws-personal` and `gws-work` profiles
remain supported separately; new users do not need either CLI or a profile registry.
There is no ambient `gws`/`gog` fallback. Disconnect removes MeetOnTrack's local
OAuth tokens (retaining the client for reconnect), or detaches a legacy profile
without logging other applications out. It does not revoke the grant at Google;
users can also remove it in their Google account. Selecting another account disables its
delivery channels; explicitly saving enabled channels grants delivery consent.
Connection checks preserve unsaved form fields.

**Owner decision, 2026-10-19:** do not create a shared MeetOnTrack Google Cloud
project or OAuth application. Google is optional bring-your-own configuration:
each user owns their project, OAuth client and account authorization. SMTP does
not require Google Cloud. Local reports are the default, not a degraded mode.

### SMTP setup

1. Open Settings → Report storage and delivery; choose SMTP.
2. Enter the server, port and TLS/STARTTLS mode from your mail provider, your
   username, sender address and SMTP password or app password.
3. Check SMTP without sending email. This does not save credentials or opt in.
4. Enter the report recipient, enable automatic email and save. Leave the email
   toggle off to keep reports local. Drive is not required for PDF attachments.

For Gmail SMTP, an app password requires 2-Step Verification and may be unavailable
because of account/security policies; a normal Google password is not a universal
alternative. See [Google's app-password instructions](https://support.google.com/accounts/answer/185833).

### Own Google OAuth client (advanced, optional)

1. Create/select your own Google Cloud project. Enable Gmail API for email,
   Drive API for report storage, and Gmail, Drive, Calendar, Docs and Sheets APIs
   for context search. Configure the OAuth consent screen and add your account as
   a test user if the app is in Testing.
2. Create an OAuth client with application type **Desktop app** and download its
   JSON. Web clients and service-account JSON are rejected.
3. In Settings → Report storage and delivery → Google, choose the JSON file and
   click **Import my OAuth JSON**. Maximum size: 16 KB. Import selects the own-client
   connection and disables existing Google delivery until explicitly enabled again.
4. Enter the Google email to connect. Select sending, Drive storage and/or context
   reading permissions; click **Connect Google**. Complete consent in your browser,
   selecting that exact account, then click **Check account** in MeetOnTrack.
5. Separately enable email/Drive delivery and save, or connect context search and
   choose Calendar/Gmail/Drive sources. Authorization alone enables none of these.
6. To change grants, connect again with the desired permission selection. To switch
   accounts or replace an authorized client, disconnect first. SMTP stays independent.

An ordinary API key cannot authorize access to a private mailbox or Drive.
See [Google's desktop OAuth instructions](https://developers.google.com/identity/protocols/oauth2/native-app).
Do not send credentials to the developer or commit them to Git.

Client secrets and refresh tokens use macOS Keychain / user-bound Windows DPAPI,
not a plaintext client file. The user's downloaded original remains their own
file; MeetOnTrack does not delete it. Sign-in uses a temporary IPv4 loopback listener,
state validation and PKCE; it expires after five minutes. Token exchange and
refresh go directly to Google. Wrong-account authorization is rejected. Delivery
and context use separate explicit permission groups and never fall back to an
ambient developer account. Read-only OAuth context responses are bounded to 2 MiB and
cached only in memory; changing sources clears cached results.

Gmail delivery requests send access and optional permission to modify mail.
MeetOnTrack can mark a report sent to yourself unread in your inbox.
If it detects a bounced PDF sent to others, it resends with Drive links
or an HTML attachment.

Choosing report storage requests Google's full Drive scope, because the user may
choose an existing destination folder. The UI states that permission explicitly;
the app's delivery adapter exposes only file listing, creation and update, not
deletion. See [Drive scopes](https://developers.google.com/drive/api/guides/api-specific-auth).
External apps left in Google's Testing status normally receive seven-day refresh
tokens for these scopes; reconnect when expired. See [Google token expiration](https://developers.google.com/identity/protocols/oauth2#expiration).

**Acceptance boundary:** the native client, protected-store integration, real
loopback listener, PKCE generation, adapters and rejection paths have automated
coverage. The browser settings and real local import endpoint were checked with
synthetic credentials. This is not evidence of successful Google consent on a
new real account or acceptance on a clean Windows machine. Those remain release gates.

## Twenty CRM (optional)

Settings → Report storage and delivery → Twenty CRM takes the CRM address
(`https://crm.example.com`) and an API key from Twenty (Settings → APIs &
Webhooks). The key is stored in macOS Keychain / Windows DPAPI, never in
`delivery.json` or logs. **Check** reads the people list and deal field
definitions without saving the draft.

- **Before and during a call**, enabling CRM notes also lets the AI see
  matching people, companies, open deals (stage, next step, close date) and
  up to five recent note titles and excerpts per company. Live analysis
  reuses results for up to 10 minutes.
- **After a call** (with "Add a meeting note to the CRM" on) one note per
  meeting goes to the single open deal of the matched company or person,
  otherwise to the company, otherwise to the person. The app also tries to
  link the company and up to ten matched people. The note contains the meeting ID
  and decisions, agreements and open questions, or summary points if these are
  missing. The CRM does not receive the full transcript. If the deal has a text
  field `nextStep`, it is set from the agreements.
- **Matching** starts with a manual choice, then a CRM link in the memo or
  event, then a previous choice. The app looks up people by email or full name.
  If none match, it checks company websites against attendee email domains,
  excluding public mail providers. Finally it checks meeting and calendar
  titles and participant names for a company or open deal.
- **If there is no unique match**, choose a record, create one or select
  **No CRM**. The app remembers record IDs and types by email, domain or
  meeting title in `~/.config/meeting-copilot/twenty-records.json`.
  If that record is later deleted, the report asks again.
- **Stage** suggestions can send transcript text to your chosen AI.
  The stage changes only when you accept a suggestion.
  Stages and the `nextStep` field come from the data model when the key may read
  it, otherwise from the workspace's OpenAPI schema (`/rest/open-api/core`), so a
  key without settings access still gets stage suggestions.
- **Money and contract terms** go into the note like any other line: the CRM is
  the user's own and deal amounts belong there (owner 2026-12-08; the earlier
  filter and its switch are removed).
- Like the other channels it only covers meetings that start after it is
  turned on, keeps a receipt before writing (no duplicate note after a crash)
  and never deletes CRM data. An expired or revoked key shows "The CRM key
  expired or was revoked".

For a live check, set `KEY_FILE` to the path of a key file outside the repository.
The key is read from stdin. Set `DEAL_ID` to a test deal ID for `test-note`.
It creates a note, links it to the deal, reads it back and soft-deletes it.

```sh
python3 copilot/web/twenty_crm.py check --url https://crm.example.com < "$KEY_FILE"
python3 copilot/web/twenty_crm.py probe --url https://crm.example.com --email person@example.com < "$KEY_FILE"
python3 copilot/web/twenty_crm.py test-note --url https://crm.example.com --opportunity "$DEAL_ID" < "$KEY_FILE"
```

## Manual retry

Open Past calls → select a meeting → Report → Retry email delivery (or the Drive
or Telegram equivalent). Only the selected channel runs. You need a finished meeting,
a final transcript, a current PDF or standalone HTML report and an enabled channel.
Repeating a sent or uncertain request requires confirmation. A durable request ID prevents browser
retries from duplicating a request; uncertainty is written before dispatch.
Provider acknowledgements survive report regeneration in a separate local
delivery-receipts.json file. Uncertain email and Telegram outcomes are not
auto-retried. A bot upload timeout requires confirmation. A malformed bot
reply can count as a failure and trigger another send.

Newly enabled channels do not automatically backfill old meetings. Their reports
can be sent explicitly from the library. The retry loop allows up to three
attempts within three days of the first send.

Telegram (MEETONTRACK-135) goes to the user's own bot: in @BotFather `/newbot`,
paste the token in Settings, Connect Telegram, open the bot and press Start, then
Check, confirm the name shown. The token stays in the OS credential store
(Keychain, Windows DPAPI). Bot names are public, so the recipient is paired, not
guessed: the link carries a one-time code for this install, only the private chat
that opened the bot with that code is offered, by name, and nothing is sent until
the user confirms it. After that Check never changes the recipient; a new token
starts a new pairing. Requests go only to https://api.telegram.org (an opener
with no other scheme handlers). Delivery calls the Bot API
(`telegram_bot.py`, standard library only, the same on macOS and Windows) and
sends the report with the title, date and any Drive links, even if Drive is
off. A timeout during the upload is "unknown" and not retried automatically; a
revoked token is "auth_required". The older Telethon setup (`telegram_account`
and `telegram_config` in delivery.json, `telegram_delivery.py`) still works for
installations that have it.

## Attachment regression

The Google CLI rejects an attachment or upload outside its process working
directory. Each attachment/upload invocation now runs with its file's parent as
the subprocess-local cwd. It does not change the multithreaded server's cwd.
Persisted diagnostics contain allowlisted reason codes, not raw CLI output.

## Verification

Run the synthetic Python suite from the repository:

```sh
uv run --no-project --python 3.12 --with pillow==11.3.0 --with numpy==2.3.3 \
  python -m unittest discover -s copilot/web -p 'test_*.py'
node --check copilot/web/delivery.js
node --check copilot/web/app.js
node scripts/test-delivery-ui.cjs
```

Regression coverage includes disabled channels, account changes, no backfill, attachment
cwd, durable receipts, explicit resend confirmation, repeated request IDs, draft
SMTP checks and credential non-disclosure. Live SMTP and Windows DPAPI acceptance
require an actual configured test account and Windows host; mocks are not proof
of either. Additional reproducible native/protocol acceptance:

```sh
python3 scripts/check-delivery-credentials.py
uv run --no-project --python 3.12 --with aiosmtpd==1.4.6 \
  python scripts/check-smtp-transport.py
```

On 2026-10-19 macOS Keychain passed create/read/update/delete using a separate
disposable item; production SMTP credentials were untouched. Real loopback
SMTP passed TLS and STARTTLS, authentication, PDF transport, no-send draft
checks and bad-password rejection. This exercises actual sockets, not a mocked
SMTP client, but does not prove delivery through an external mail provider.
Existing Telegram authorization was checked live without sending a message.
The native own-client JSON also passed import/reload/disconnect/forget against a
separate real macOS Keychain item; no live Google consent was involved. A runtime
check exposed settings reads waiting behind the archive's delivery network lock;
read snapshots now avoid that lock, with a concurrent slow-delivery regression.
Legacy Google login attempts expire after five minutes and disconnect reaps the
child process. Native own-client login closes its listener and session after
completion, cancellation, denial or timeout. To test actual library PKCE without
contacting Google, run the suite with `PYTHONPATH` set to the `_vendor` directory
produced by `scripts/vendor-delivery.py`; otherwise that dependency test skips.

OAuth protocol claims above were checked against Google primary documentation
and one independent Gemini-family pass on 2026-10-19; this was not a three-model
consensus. Security and runtime assertions come from source/tests, not model votes.

See [UPDATES.md](UPDATES.md) for update checks and installation.
