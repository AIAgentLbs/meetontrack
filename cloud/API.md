# Contract between the desktop app, the cloud service and billing

The desktop app works in full without an account. Everything below applies only after sign-in.
Bearer = app token in `Authorization: Bearer <token>`. Errors are JSON `{"error": "<code>"}`.

## Sign-in from the desktop app
Works when the e-mail link opens in another browser, so it needs no local callback.
1. App: `POST /api/device` `{"computer": "<name, up to 60 characters>"}` -> `{"device_code", "user_code": "ABCD-EFGH", "verify_url": "<origin>/connect?code=ABCD-EFGH", "interval": 3, "expires_in": 900}`.
2. App opens `verify_url` and shows `user_code`. The page asks to sign in first (the e-mail link keeps the code), then shows the code and the computer name and asks to connect.
3. App: `POST /api/device/token` `{"device_code"}` -> 428 `pending` | 410 `expired` | 403 `denied` | 200 `{"token"}`, once.
Device codes are stored hashed. The pasted app token stays as a fallback.
`POST /api/sign-out` (bearer) revokes this token.

## Plan status
`GET /api/account` (bearer) -> `{"email", "workspace", "plan", "features", "limits", "usage"}`
- `plan`: `name` (`self_hosted`, `none`, `trial`, `personal`, `team`), `status` (`active`, `trialing`, `past_due`, `canceled`, `none`), `active`, `seats`, `until` (Unix seconds or null), `cancel_at_period_end`.
- `features`: `sync`, `transcription` (booleans). The app follows these two, never the plan name.
- `limits`: `storage_bytes`, `transcription_seconds` (null = no limit). `usage`: the same two keys and `period_start`.
`plans.entitlement(db, workspace)` returns everything except `email` and `workspace`. It is the only place that decides access.
A feature that is off answers 402 `plan_inactive`. An ended plan never blocks reading, downloading or deleting what is stored.

## Meetings
`POST /api/meetings/<id>` (bearer, multipart, see README) with the field `digest` (SHA-256 of the content, chosen by the app).
IDs are scoped to the workspace confirmed at connection. An ID private to another uploader returns 404 `request_failed` even for the same digest.
201 new, 200 same digest, 200 with `"replaced": true` when the digest differs. The replacement takes effect once all new files are stored. It preserves privacy and keeps existing audio if the request has none.
Deleting a meeting reserves its ID in that workspace until the workspace is removed. Later uploads return 410 and the desktop stops silently.
On 413 `storage_full` the app retries once without audio, up to 100 MB. Account refresh revisits missing audio when storage permits.
One request may carry 2 GB and 4,096 multipart fields and files combined. Exceeding the byte limit returns 413. Exceeding the part limit returns 400 `invalid_request`.
409 `upload_busy` and 503 mean try again later.

## Cloud transcription
`/stt/v2/upload`, `/stt/v2/transcript`, `/stt/v2/transcript/<id>` speak the same JSON as the AssemblyAI v2 calls the desktop adapters already make, with the app token as the key. The server owner sets the provider address, key and model in the environment; the app names no model. 402 `plan_inactive`, 402 `hours_used`, 503 `not_configured`. `speech_jobs` holds the seconds used.

## Usage events
`POST /api/events` (bearer) `{"events": [{"name", "at", "code"?}], "version", "platform": "mac"|"windows"}`, up to 50 -> 204. Unknown names are dropped.
Names: `app_started`, `signed_in`, `recording_finished`, `report_ready`, `report_failed`, `sync_on`, `sync_off`, `upload_done`, `upload_failed`, `cloud_transcription_done`, `cloud_transcription_failed`, `question_asked`, `error`. `code` matches `[a-z0-9_]{1,40}`, comes from a fixed list in the app, never from a message.
Never sent: titles, names, addresses, text, audio, file paths. The app sends nothing without an account or when `usage_analytics` is false in config.json. Deleting the account deletes its events.

## Billing (web only)
`POST /billing/checkout` (`plan`, `interval`, `seats`), `POST /billing/portal`, `POST /stripe/webhook`. Active only when the Stripe settings exist, otherwise the plan is `self_hosted`.
