---
name: verify
description: Check a change in MeetOnTrack (Python local server and web UI, macOS Capture app, Windows recorder, cloud service) end to end before calling it done - run the tests of the changed files, start the local server on test data, use the changed screen or endpoint like a user, try to break it, report what ran. Use after any code change in this repo, before opening or merging a PR, and when asked to verify, check or test a change.
---

# Verify a change in MeetOnTrack

Done means: every step below ran on this change and the report lists its output. A step that cannot run is
reported with its error (last 30 lines), never skipped silently. Test data only: a disposable `HOME`, the repo's
fixtures, no real recordings, no mail, Telegram, Drive or CRM sends, no install on Mike's Mac while it records.
Standard: https://git.aiagentlbs.com/aiagentlbs/shipitfold/-/tree/main/standards/verify

## 1. Build and test the changed files

The devserver CPU is shared: changed files only, `nice -n 10`. Full suites, the Swift build and the Windows
package run in CI (`.github/workflows/ci.yml`, `capture.yml`, `windows-candidate.yml`).

```bash
cd copilot/web
nice -n 10 python3 -m unittest -v test_<module>      # every test_*.py that covers a module you touched
nice -n 10 python3 server.py --self-test             # prints "meeting-copilot self-test: ok"
python3 -m py_compile <changed .py files>
# cloud/ changed:
nice -n 10 python3 cloud/test_service.py             # needs cloud/requirements.txt and moto[s3]
# web UI (*.js, index.html) changed: the browser test of that screen, then all of them if it passes
NODE_PATH=$(npm root -g) nice -n 10 node scripts/test-<screen>-ui.cjs
nice -n 10 scripts/run-ui-tests.sh                   # every browser test, one retry for a CPU-load timeout
```

The browser tests check a running clock and AI timeouts. When the devserver load average is above its 12 cores
(`uptime`), they fail on `the clock runs` or a timeout message: that is load, not your change. Then read the CI
`ui` job of your branch instead: `gh run view <run id> --json jobs -q '.jobs[]|[.name,.conclusion]|@tsv'`.
`test_ai_providers` skips 3 tests on Linux (agy sign-in and recorder tasks exist only on macOS and Windows).

Swift (`capture/`) and Windows (`windows/`) do not build on the devserver: push the branch and read the
`swift-build` job of the Capture workflow / the `windows-candidate` job, or build on the Mac (`swift build --package-path capture`).

## 2. Start the local server on test data

```bash
H=$(mktemp -d); C=$H/.config/meeting-copilot; mkdir -p $C
cp copilot/config/SESSION.md $C/
cp copilot/web/fixture_shared_config.json $C/config.json
E='{"repositories": [], "repository_count": 0, "search_roots": []}'; echo "$E" > $C/repos.json; echo "$E" > $C/active-repos.json
HOME=$H nohup nice -n 10 python3 copilot/web/server.py --port 8799 --no-open > $H/server.out 2>&1 &
```

- Up when: `$H/server.out` says `MeetOnTrack: http://127.0.0.1:8799` and
  `curl -s 127.0.0.1:8799/api/health` returns `{"ok": true, "service": "meeting-copilot", ...}`.
- Without the three files it exits with `Meeting copilot configuration is incomplete`.
- Test data: `copilot/web/fixture_*.json`, synthetic people and calls in `scripts/home-fixtures.cjs`,
  `scripts/call-fixtures.cjs`, `scripts/after-fixtures.cjs`. Never copy Mike's `~/.config/meeting-copilot`.
- Stop: `pkill -f "server.py --port 8799"`.

## 3. Use it like a user

| Area | Do | Correct result |
|---|---|---|
| Home, agenda (`home.js`) | open http://127.0.0.1:8799/, or `node scripts/test-home-ui.cjs` | the page loads with no console error; agenda and empty state read correctly in EN and RU |
| Live call (`call.js`, `/api/state`) | `node scripts/test-call-ui.cjs` | transcript, questions and notes render from the call fixtures |
| After the call, memo (`after.js`, `/api/after`) | `node scripts/test-after-ui.cjs` | memo, commitments and the send/hold buttons match the after fixtures |
| Library, archive (`/api/archive`) | `curl -s 127.0.0.1:8799/api/archive` | `{"ok": true, "meetings": [...], "delivery": {...}}` |
| Delivery (mail, Drive, Telegram, CRM) | `python3 -m unittest -v test_delivery test_delivery_health test_delivery_retry` | sends are mocked; state moves pending -> sent, or failed with a plain reason |
| Settings, AI choice | `curl -s 127.0.0.1:8799/api/ai/options` | options come from what is installed; with nothing chosen: `"state": "unavailable", "reason": "Unknown AI provider"`, never a default model |
| Speech choice (`/api/stt/options`) | on the Mac only: it asks the Capture recorder | engines and models the recorder reports; on Linux it answers `cannot run the recorder`, which is expected |
| MCP server (`mcp_server.py`) | `python3 -m unittest -v test_mcp_server` | read-only tools answer from the archive |
| Recording to memo on a real call | only on the Mac after installing a candidate: `python3 scripts/release-gate-after-call.py` | every step PASS; MANUAL steps are Mike's |

UI change: screenshot the changed screen at 1440 px and 390 px wide (the `test-*-ui.cjs` files show how).

## 4. Try to break it

- Long and silent audio: a call over 2 hours, 5+ minutes of silence (`silence_stop_seconds`), a recording
  under 45 s (`test_short_recordings`), a call that ends and the next one starts within 5 minutes
  (`test_meeting_boundaries`).
- Another language: RU and EN interface (the `test-*-ui.cjs` files render both), speech in a language other
  than the configured one (`scripts/check-language-switching.sh`, Mac only: it needs `say` and `swift`),
  unicode and emoji in titles and names.
- A failing transcription or AI API: no key, 401, timeout, empty answer (`test_stt`, `test_ai_providers`,
  `test_plain_errors`); the user sees a plain reason and a retry, never a stuck spinner.
- Delivery: send twice (no second mail), a channel that fails then recovers, an old call that never delivers
  (`test_call_outcomes`: settled once, not rebuilt every minute).
- Cancel or reload halfway: stop a recording, reload the page during a live call, restart the server mid-report.
- Config written by an older version, and another component's keys in `config.json` preserved
  (`fixture_ai_choice_migration.json`, `test_interface_preferences`).
- CPU while idle: the server must not hold a core with no recording (`py-spy` or a SIGUSR1 faulthandler dump).

## 5. Report

```
Verified: <step> - <command> -> <key output line or screenshot path>
Not verified: <step> - <why>
Broken: <what failed, how to reproduce>
```
