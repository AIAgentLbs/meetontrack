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

Open [the account](http://127.0.0.1:18727), enter an email and follow the link printed by the web container. Confirm sign-in, then choose **Get app sign-in token**. Development logs contain active links for 15 minutes. Keep the instance and logs private. Compose binds only to loopback and stores SQLite metadata and MinIO objects in separate named volumes. For persistent use, provision the three values once through a secret manager and reuse them across restarts. Losing the encryption key loses access to the objects.

In desktop Settings → MeetOnTrack Cloud, enter the server URL, sign in by email in the browser, paste the app token and connect. Turn on sync explicitly. The app stores the token in Keychain or Windows DPAPI. The shared config holds the server, account, workspace, switch and opt-in time. Connecting resets sync to off. Tokens expire after 90 days.

Only meetings ending after opt-in are eligible. Once a final report is ready, the desktop app uploads the existing HTML report, transcript, available audio and screenshots. A continuous recording split into logical meetings stays local to avoid sharing unrelated audio. The library shows upload status. Rebuild a report to retry a failed upload while sync is on. Turning sync off stops future uploads. It does not recall an upload already in flight.

## Upload from a shell

In Bash, in a folder with the sample files, paste the app token at the prompt.

```sh
read -rs -p 'App token: ' token
printf 'Authorization: Bearer %s\n' "$token" | curl --fail-with-body -H @- \
  -F 'title=Demo call' -F 'index.html=@index.html' \
  -F 'transcript.txt=@transcript.txt' -F 'audio-0.m4a=@audio.m4a' \
  -F 'assets/frame-01.jpg=@screenshot.jpg' \
  http://127.0.0.1:18727/api/meetings/demo-1
unset token
```

`GET /api/account` with the same bearer token returns email and workspace. The service derives the workspace from the authenticated membership. The multipart field names above are the object names. Send at least one file. Use standalone HTML with embedded images, UTF-8 text, numbered JPEG screenshots and numbered audio files (m4a, wav, mp3, caf, flac or ogg). Meeting IDs start with an ASCII letter, digit or underscore and may also contain dots and hyphens, up to 200 characters. The first upload returns 201. Repeating an ID in the same workspace returns 200 and keeps the first copy. A full workspace returns 413.

Refresh the account to open the meeting. Deleting a meeting removes its objects for every member. Deleting an account revokes its sessions and removes its memberships. It also deletes every workspace where the user was the last owner, including its meetings and integrations. Other owners' workspaces and local files remain intact.

## Persistent deployment

Run the web image with persistent encrypted storage mounted at `/data`, behind HTTPS. Set `CLOUD_URL` to the external origin, disable `DEV_LOGIN`, and supply `SMTP_HOST`, `SMTP_PORT` (implicit TLS, default 465), `SMTP_FROM`, `SMTP_USER` and `SMTP_PASSWORD`. Exclude verification query strings and authorization headers from logs. Limit login requests at the proxy and allow long uploads. Provide temporary space for multipart uploads.

Set `S3_ENDPOINT`, `S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and optionally `AWS_DEFAULT_REGION`. Use a private, dedicated, **unversioned** bucket without object locks, with default server-side encryption enabled and incomplete multipart uploads set to expire. Grant listing, reading, writing, multipart upload and deletion. Leave `INIT_BUCKET` unset for an existing bucket. Local Compose sets it to create the bucket and enable AES256 encryption using MinIO's KMS key. Protect and back up the SQLite volume and bucket together.

`QUOTA_BYTES` sets the default for new workspaces (50,000,000,000 bytes). Change an existing workspace's `workspaces.quota` in SQLite to override it. Quota counts file bytes. This single-instance MVP serializes writes during S3 operations. After an interrupted upload, check for orphaned objects before restoring service. Workspace administration, invitations, billing and transcription are separate work.

## Test

From the repository root in a Python 3.12 virtual environment, run the following. The service tests use Moto and need no bucket credentials.

```sh
python -m pip install -r cloud/requirements.txt 'moto[s3]==5.2.7'
python cloud/test_service.py
(cd copilot/web && python -m unittest test_cloud_sync)
```
