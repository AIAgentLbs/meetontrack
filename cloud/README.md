# MeetOnTrack Cloud

Optional storage for finished meetings (MEETONTRACK-272). The desktop app works without an account. Sign-in creates a private workspace with one owner. Meetings, quota and integration references belong to the workspace. The membership role is either owner or member. Each provider has at most one integration per workspace.

## Self-host locally

From `cloud/`, use Docker Compose. For a disposable development instance, generate fresh keys in the shell.

```sh
export AWS_ACCESS_KEY_ID=$(openssl rand -hex 10)
export AWS_SECRET_ACCESS_KEY=$(openssl rand -hex 24)
export MINIO_KMS_SECRET_KEY="local:$(openssl rand -base64 32)"
docker compose up --build
```

Open [the account](http://127.0.0.1:18727), enter an email and follow the link printed by the web container. Development logs contain sign-in links valid for 15 minutes and Team invitations valid for 7 days. Keep the instance and logs private. Compose binds only to loopback and stores SQLite metadata and MinIO objects in separate named volumes. For persistent use, provision the three values once through a secret manager and reuse them across restarts. Losing the MinIO key loses access to the objects.

## Team members

On an active Team plan, open **Members** to invite someone by email. Each member, including the owner, and each pending invitation takes one seat. The recipient opens the link and confirms the invited address. The link works once and expires in 7 days. **Withdraw** frees the seat immediately. If a downgrade leaves too few seats, everyone keeps access. Withdraw excess invitations, remove members or use **Manage or cancel subscription** to add seats before anyone else joins.

Joining keeps your existing workspaces. When you belong to several, use **Switch to** in the account or on the computer confirmation page. The owner's email identifies each workspace. Switching changes only the current web session. New app tokens stay with the workspace shown when you connect.

Meetings start shared. Only the uploader can select **Private** and **Save** on a meeting. Only they can then see it, search it or open its files. Replacing the files preserves privacy. Older meetings without an uploader are shared. Private files still count toward workspace storage.

Leaving or being removed ends your web sessions and app tokens for that workspace and deletes your private meetings there. Shared meetings stay. The last owner cannot leave or be removed. Deleting your account also deletes your private meetings in any workspace that remains.

## Sign in from the desktop app

In Settings → MeetOnTrack Cloud, enter the server URL and sign in. The app opens `/connect`. Follow the email link, even in a different browser, and confirm sign-in. Check the computer name and code against the app in front of you before choosing **Connect**. A code lasts 15 minutes and works once. Older clients can still use **Get app sign-in token** in the account and paste the token into Settings. Manage access at [Connected computers](http://127.0.0.1:18727/computers) on your server. It shows the last use in UTC, updated at most once per day. App tokens expire after 90 days of inactivity. Disconnecting revokes just that token.

Turn on sync explicitly. The app stores the token in Keychain or Windows DPAPI. The shared config holds the server, account, workspace, switch and opt-in time. Connecting resets sync to off.

Only meetings ending after opt-in are eligible. Once a final report is ready, the desktop app uploads the existing HTML report, transcript, available audio and screenshots. A continuous recording split into logical meetings stays local to avoid sharing unrelated audio. The library shows upload status. Rebuild a report to retry a failed upload while sync is on. Turning sync off stops future uploads. It does not recall an upload already in flight.

## Upload from a shell

In Bash, in a folder with the sample files, paste the app token at the prompt.

```sh
read -rs -p 'App token: ' token
digest=$(cat index.html transcript.txt audio.m4a screenshot.jpg | sha256sum | cut -d' ' -f1)
printf 'Authorization: Bearer %s\n' "$token" | curl --fail-with-body -H @- \
  -F "digest=$digest" -F 'started_at=2026-01-15T10:00:00Z' -F 'seconds=1800' \
  -F 'title=Demo call' -F 'index.html=@index.html' \
  -F 'transcript.txt=@transcript.txt' -F 'audio-0.m4a=@audio.m4a' \
  -F 'assets/frame-01.jpg=@screenshot.jpg' \
  http://127.0.0.1:18727/api/meetings/demo-1
unset token
```

`GET /api/account` with the same bearer token returns email, workspace, plan, features, limits and usage as described in [API.md](API.md). The service derives the workspace from the authenticated membership. The multipart field names above are the object names. Send at least one file. Use standalone HTML with embedded images, UTF-8 text, numbered JPEG screenshots and numbered audio files (m4a, wav, mp3, caf, flac or ogg). Meeting IDs start with an ASCII letter, digit or underscore and may also contain dots and hyphens, up to 200 characters. Send `Content-Length` and a hex SHA-256 `digest` of the content. The app chooses the input to the digest. Include any metadata changes you want to trigger a replacement. Optional `started_at` accepts Unix seconds or an ISO timestamp. Optional `seconds` is the duration. The first upload returns 201. An unchanged digest returns 200. A changed digest returns 200 with `replaced: true` after the new files are ready. Older uploads without a digest keep the first copy.

An inactive sync plan returns 402 `plan_inactive`. On 413 `storage_full`, retry once without audio. Files in an upload without audio may total up to 100,000,000 bytes even when the workspace is full. A concurrent upload to the same workspace returns 409 `upload_busy`. Retry after the first finishes.

Open [Meetings](http://127.0.0.1:18727/meetings) on your server to search titles and transcripts by word. Dates use UTC. Results show the newest meetings first, 50 per page. Existing titles are indexed on upgrade. Existing transcripts enter the index when the meeting is replaced. Deleting a meeting removes its objects for every member. Only the person who uploaded it or an owner can delete it. Deleting an account revokes its sessions and removes its memberships. It also deletes every workspace where the user was the last owner, including its meetings and integrations. Other owners' workspaces and local files remain intact.

## Persistent deployment

Use a single host with SQLite FTS5, persistent encrypted storage at `/data` and HTTPS. The database, including the transcript search index, and temporary files need disk encryption. One upload may take 2 GB. Uploads in progress may use 10 GB of temporary files together, more are answered 503 `busy`. The files disappear with the process. Set `CLOUD_URL` to the external origin, disable `DEV_LOGIN`, and supply `SMTP_HOST`, `SMTP_PORT` (implicit TLS, default 465), `SMTP_FROM`, `SMTP_USER` and `SMTP_PASSWORD`. Exclude query strings and authorization headers from logs. Allow long uploads and forward the content length.

Set `TRUSTED_PROXIES` to the exact number of trusted forwarding proxies. The default 0 ignores forwarded addresses. Restrict direct access to the service when trusting proxies. Each proxy must append the actual peer to `X-Forwarded-For`. The service allows one email per recipient per minute, 10 sign-in mail attempts per client address per hour, 100 sign-in attempts per hour overall and 50 invitations per client address per hour. Failed delivery releases the recipient immediately. Each client address gets 30 device codes, 30 connect requests and 30 invalid token polls per hour.

Set `S3_ENDPOINT`, `S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and optionally `AWS_DEFAULT_REGION`. Use a private, dedicated, **unversioned** bucket without object locks. Set incomplete multipart uploads to expire. Grant listing, reading, writing, multipart upload and deletion. Leave `INIT_BUCKET` unset for an existing bucket. Local Compose sets it to create the bucket and enable AES256 encryption with MinIO's KMS key.

**For storage without server encryption**, set `CLOUD_ENCRYPTION_KEY` before accepting uploads.

Generate a 32 byte random key once, encoded as base64, and store it in a secret manager. The service encrypts each file in authenticated 1 MiB AES-GCM chunks before upload. For rotation, supply comma separated keys with the new key first. Each object records its key ID. Keep old keys until every object and backup using them has expired or been replaced. **Losing a key makes those files permanently unreadable.** Omitting the setting writes plaintext. Older plaintext files remain readable and are encrypted only on replacement.

`QUOTA_BYTES` sets the default for new workspaces (50,000,000,000 bytes). Quota counts original file bytes. A replacement gets credit for its old files. Storage transfers run outside SQLite write transactions. Interrupted reservations expire in one hour. The next ordinary request runs cleanup, checked once per minute. Failed deletions stay queued for retry.

Monitor `GET /health` for HTTP 200 and `{"ok":true}`. It checks SQLite without authentication. Run `python service.py backup /path/to/backup.sqlite` nightly in the container with a writable backup mount. It takes an online snapshot of `/data/cloud.sqlite` and atomically replaces the destination. Protect and back up the bucket and keys separately. Coordinate snapshots with writes paused if an exact match is required.

`python service.py stats` prints UTC weeks starting on Monday, counts by event and distinct active workspaces. Events older than 13 months are removed on startup, ingestion, stats and backup. Account deletion removes that account's events even in shared workspaces.

## Optional cloud transcription

Set `SPEECH_URL` (HTTPS), `SPEECH_KEY` and `SPEECH_MODEL`. Without all three the service answers 503 `not_configured`. The model is your choice, there is no default. Audio leaves your server for that provider.

* An AssemblyAI v2 compatible service needs nothing more.
* For ElevenLabs set `SPEECH_ENGINE=elevenlabs` and the address that ends in `/v1`. The service needs `ffmpeg`, which the image includes. Each channel is sent and billed as a separate file. If one channel fails permanently, the service skips the remaining queued channels. The 3 GB temporary storage limit includes the expanded FLAC files. If ElevenLabs omits the duration, usage counts the longest channel including silence.

The service requests deletion after collection, workspace deletion or within a day, and retries until confirmed. If an ElevenLabs response is lost, the job fails without an automatic resubmission. The provider may have charged for the request and retained a transcript the service cannot delete without its ID. Check the data use setting of the account before accepting other people's recordings.

Changing `SPEECH_ENGINE` affects new jobs. Until old jobs and deletions finish, keep the previous provider's URL and key available as `ASSEMBLYAI_URL` and `ASSEMBLYAI_KEY` or `ELEVENLABS_URL` and `ELEVENLABS_KEY`.

## Optional Stripe billing

Leave `STRIPE_SECRET_KEY` unset for self-hosting. The web service hides billing and enables both features. Setting the key starts billing on the next service start. Existing workspaces start their trial then. New workspaces start at first confirmed sign-in. A trial lasts 14 days without a card and includes three hours of transcription in total. Deleting the workspace leaves only a hash of the normalized trial email in the trial register.

Personal costs USD 19 monthly or 190 yearly. Team costs USD 25 monthly or 250 yearly per seat with a minimum of two. Prices exclude VAT. The workspace pools the storage quota (50 GB by default) and 20 transcription hours per paid seat. Hours reset at the start of each UTC calendar month, including on yearly plans. Trial use is separate.

### Test mode setup

Use a separate test database and Stripe sandbox. Configure Stripe Tax, including the applicable tax codes and registrations, and set failed payment retries to end in cancellation or unpaid status. Create a Personal product. With the test secret key in `STRIPE_SECRET_KEY` and the public HTTPS origin in `CLOUD_URL`, run from the repository root with the cloud dependencies installed.

```sh
python cloud/stripe_setup.py PRODUCT_ID
```

The script reuses prices by lookup key, the portal configuration by product metadata and the webhook by URL. It updates that configuration and the events for the dedicated endpoint. It creates a separate Team product because the [Stripe portal](https://docs.stripe.com/customer-management) requires separate products for plans with the same billing interval. Use `--personal-only` to omit Team from the portal and output. Live keys require `--live`.

Pass these settings to the web process through the deployment environment. The local Compose example omits them.

* `STRIPE_SECRET_KEY` and the signing secret `STRIPE_WEBHOOK_SECRET` from the Stripe Dashboard for `/stripe/webhook`. The printed endpoint ID identifies the endpoint. It cannot verify signatures.
* `STRIPE_PRICE_PERSONAL_MONTH`, `STRIPE_PRICE_PERSONAL_YEAR` and `STRIPE_PORTAL_CONFIGURATION_ID` from setup.
* For Team, both `STRIPE_PRICE_TEAM_MONTH` and `STRIPE_PRICE_TEAM_YEAR`. Keep the portal and the web process on the same price set.

Allow webhook bodies up to 4 MiB through the proxy without changes. Restart the service with all settings together. Use a fresh email to check the trial, pay through hosted Checkout with a Stripe test payment method, then check the invoice and change or cancel the plan in **Manage or cancel subscription**. Plan changes are prorated immediately. A scheduled cancellation keeps access through the paid period. A failed renewal keeps access while the [next retry](https://docs.stripe.com/billing/revenue-recovery/smart-retries) is pending. Expiry disables new uploads and transcription. Existing downloads and deletion remain available.

Only owners can manage billing and see invoices. Deleting the last owner's account expires open checkouts and cancels subscriptions immediately before deleting workspace data. Keep Stripe configured until subscriptions are closed. Stripe retains its own customer and invoice records. Investigate any `Multiple live Stripe subscriptions` error in the service log for duplicate charges.

## Paid production checklist

Run these commands from `cloud/` with the matching release. Use the test environment below for rehearsal and the service container for database commands.

1. Run `python test_rehearsal.py`. It uses disposable loopback servers and a temporary certificate. It never needs deployment credentials.
2. Provision encrypted persistent storage, HTTPS, SMTP, a private S3 bucket and the encryption key as described above. Set the speech URL, key and model. Keep `DEV_LOGIN` off.
3. Configure the Stripe products, prices, portal and signing secret as above. Subscribe `/stripe/webhook` to all events in `billing.EVENTS` — `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.payment_failed`, `invoice.paid`, `invoice.updated`, `charge.refunded`, `charge.dispute.created` and `charge.dispute.closed`.
4. Run `python service.py check` before starting each environment. It checks settings offline and exits nonzero with the names to fix. Verify mail delivery, billing, storage and transcription in staging with test credentials. Repeat the check with the production settings, start the service and verify `GET /health`.
5. Schedule `python service.py backup /backup/cloud.sqlite` and protect the matching objects and keys separately. Rehearse recovery on an isolated copy. Stop the service and all database users, run `python service.py restore /backup/cloud.sqlite`, then restart and verify sign-in, search and file access. Restore upgrades a temporary copy using the startup migrations, checks integrity, foreign keys and required columns, then atomically replaces the live database. For legacy speech jobs, put any matching payloads in the destination’s `cloud.sqlite.speech` directory before restoring. Use `--force` only to replace a non-empty offline database after preserving it. SQLite backups exclude objects, keys and queued audio.

## Test

From the repository root in a Python 3.12 virtual environment, run the following. The service tests use Moto and need no bucket credentials.

```sh
python -m pip install -r cloud/requirements.txt 'moto[s3]==5.2.7'
python cloud/test_rehearsal.py
python cloud/test_service.py
python cloud/test_team.py
python cloud/test_billing.py
(cd copilot/web && python -m unittest test_cloud_sync)
```
