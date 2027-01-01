# MeetOnTrack remaining work

Tracker: open items mirror the private `MEETONTRACK` project (migrated 2026-10-21);
each carries its `MEETONTRACK-N` number. Add and close work there first.

Audit updated 2026-10-19. Source tests, installed Mac hotfixes, candidate packages
and accepted public releases are different milestones. This file mirrors the
tracker; closed source fixes below are not proof of both-platform release.
Latest installed delivery/OAuth evidence:
[2026-10-19 acceptance](releases/2026-10-19-delivery-acceptance.md).
Public Mac/Windows 0.1.10 packages and remaining hardware gates:
[distribution acceptance](releases/2026-10-19-public-distribution.md).
2026-10-20: public 0.1.11 Mac/Windows pre-releases (per-task AI choice):
[0.1.11 distribution acceptance](releases/2026-10-20-0.1.11-distribution.md).
2026-10-21: public 0.1.12 Mac/Windows pre-releases (one AI choice, Mac speech choice):
[0.1.12 distribution acceptance](releases/2026-10-21-0.1.12-distribution.md).

- [ ] [MEETONTRACK-279](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-279/) (urgent, released in 0.1.51, Review): the live window lost the server during a call because abandoned `/api/state` polls piled up.
  Accepted when the window works on a real call with the owner's usual Chrome tabs open. Same call: 3 screenshots instead of 130-330, and screenshot times still to be checked against the audio track.
- [x] MEETONTRACK-280 (released in 0.1.51, Review): a stopped system-audio tap is rebuilt in about
  3 s, not about 20 s, and every gap is padded so later speech and screenshots keep their time. Live check on a call open.
- [ ] MEETONTRACK-282 (released in 0.1.52, in Review): the silence stop is set in seconds, "Stop when there is no sound, sec", 300 by default.
- [x] MEETONTRACK-283 (released in 0.1.51, Review): a call that starts right after another gets its own
  recording. Windows has no calendar input, so it does not split a recording there.
- [x] MEETONTRACK-284 (released in 0.1.51, Review): recordings made with a 96 kHz microphone are compressed.
- [x] MEETONTRACK-287 (released in 0.1.51, Review): checking one report rebuilt every past call and
  delayed the send; `_continuous_chain` now builds only calls within a day.
- [x] MEETONTRACK-288 (P2, Review): the Pillow advisory without a fix is excepted in `osv-scanner.toml` until 2027-03-23; remove it once Pillow ships a fix.
- [ ] MEETONTRACK-289 (released in 0.1.52, in Review, P0): tags sit on the pin commit; release-tag-pins passed on the 0.1.52 tags.
- [ ] MEETONTRACK-290 (released in 0.1.54, in Review, P1: idle polls reuse meeting headers and archive frames; first fix released in 0.1.52): idle CPU was the Python server rebuilding 29 old undeliverable reports every minute (134f6d2); post-call work keeps low priority (8cb5844). Verify on the owner's Mac after the update to 0.1.54.
- [ ] MEETONTRACK-291 (released in 0.1.52, in Review, P1): "No CRM" closes the CRM reminder; nothing found in the CRM still alerts.
- [ ] MEETONTRACK-294 (released in 0.1.53, in Review, P1): the CRM record picker also searches people (Latin/Cyrillic), tidy picker layout.
- [ ] MEETONTRACK-295 (released in 0.1.53, in Review, P1): "Create in CRM" adds the person from the report and attaches the call; search shows 10 per kind.
- [ ] MEETONTRACK-296 (released in 0.1.53, in Review, P0): Zoom 1:1 report lists the two people; Review after the 2026-12-25 report is rebuilt on the owner's Mac.
- [ ] MEETONTRACK-297 (released in 0.1.54, in Review, P1): Past calls covers the After view instead of opening under it.
- [ ] MEETONTRACK-298 (released in 0.1.54, in Review, P1): default Zoom/Meet/Teams/Telemost titles become "Zoom: names - owner"; they no longer give a CRM memory key.
- [ ] MEETONTRACK-203 (merged, Ready to deploy, P0): a two-minute countdown with Keep recording before every automatic stop; on a real Mac still check the panel over a full-screen call and two calls in a row.
- [ ] MEETONTRACK-202 (merged, Ready to deploy, P1): recordings with no speech are hidden and never ask for delivery; a new one goes to Trash only when both tracks are proven empty. Check on the owner's Mac after the release.
- [ ] MEETONTRACK-205 (merged, Ready to deploy, P1): the memo on Home opens in its own dialog; setup warnings take at most a third of the window.
- [ ] MEETONTRACK-292 (ships no release, in Review, P2): CI reruns itself up to four times when no macOS runner is free; the preferences browser test waits for the language save.
- [ ] [MEETONTRACK-300](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-300/) (P2, Review, released in 0.1.55): a failed Drive upload leaves no reason in the report or the log; keep the last error per channel.
- [ ] MEETONTRACK-281 (merged, Ready to deploy, P1): partial pictures are cleaned up, a confirmed call window keeps its picture when the AI check runs out of time, dropped pictures are counted by reason. Check on a real Mac call.
- [ ] MEETONTRACK-285 (merged, Ready to deploy, P1): a picture of another browser tab is dropped before the AI sees it; a speaker needs a participant tile or a name known from this call. Check on a real Mac call.
- [ ] MEETONTRACK-195 (merged, Ready to deploy, P1): live hints from the first minute when the recording has a call link, a guest or a calendar event with guests; the prepared memo binds by the event time. Check on a real Mac call.
- [ ] MEETONTRACK-302 (merged, Ready to deploy, P1): call preparation files are found without ripgrep. Check on a computer that never had it.
- [ ] MEETONTRACK-286 (P2): false English phrases on the microphone track of a Russian call.
- [ ] [MEETONTRACK-161](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-161/) (shipped in v0.1.34 on 2026-11-22, in Review): Home screen: today's and tomorrow's calendar meetings, each with 2-3 lines of its memo and sources; honest empty states (calendar not connected, no meetings, memo not ready).
  Design: [call flow redesign](superpowers/specs/2026-11-20-call-flow-redesign-design.md). Accepted at 30/40 or more on the Impeccable critique.
- [ ] [MEETONTRACK-162](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-162/) (shipped in v0.1.34 on 2026-11-22, in Review): Call screen: one feed with a single large hint, a heartbeat for both sides of the call, short-lived hints with a history drawer, a 'question heard' state, transcript behind a toggle, undo on ending the call.
  Design: [call flow redesign](superpowers/specs/2026-11-20-call-flow-redesign-design.md). Accepted at 30/40 or more on the Impeccable critique.
- [ ] [MEETONTRACK-163](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-163/) (shipped in v0.1.34 on 2026-11-22, in Review): After-call screen: the four-column board with an editable summary and next steps, recipients shown per channel before sending, a check against the memo, calendar attendees written into the report.
  Design: [call flow redesign](superpowers/specs/2026-11-20-call-flow-redesign-design.md). Accepted at 30/40 or more on the Impeccable critique.
- [ ] [MEETONTRACK-164](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-164/) (shipped in v0.1.34 on 2026-11-22, in Review): The app prepares the pre-call memo itself, ahead of time, for today's and tomorrow's meetings with external participants, with the chosen AI; a button only rebuilds it.
  Design: [call flow redesign](superpowers/specs/2026-11-20-call-flow-redesign-design.md).
- [ ] [MEETONTRACK-165](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-165/) (shipped in v0.1.34 on 2026-11-22, in Review): Calm the app chrome: at most three top-bar controls plus a menu, panels as overlays, one call status, regrouped settings, tab order and border contrast fixed (five P1 findings of the 0.1.32 audit).
  Design: [call flow redesign](superpowers/specs/2026-11-20-call-flow-redesign-design.md). Accepted at 30/40 or more on the Impeccable critique.
- [ ] [MEETONTRACK-167](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-167/): `server.py --self-test` fails with real user settings: the self-test stand-in AI does not accept `planning=` when Google context is on.
- [ ] [MEETONTRACK-168](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-168/): Live-call memo binding, rare edge cases in `copilot/web/call_plan.py` (alias-only file swap, rescheduled start, calls across midnight, a prep file attached to the neighbouring meeting with the same contact).
- [ ] [MEETONTRACK-171](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-171/): Do not record and call status: edge cases after the redesign reviews.
- [ ] [MEETONTRACK-172](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-172/): `test_call_plan` fails outside European time zones.
- [ ] [MEETONTRACK-173](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-173/): Do not record: recorder-owned skip by event under the start lock, then re-enable (off since R35, `server.SKIP_RECORDING_ENABLED`).
- [ ] [MEETONTRACK-174](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-174/): Home: memo citations, goal links, first-use Google guide focus (last Codex pass on the Home polish, R40).
- [ ] [MEETONTRACK-178](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-178/) (Review, released in 0.1.55): After view: Send now on a report held past the 3-day delivery window does nothing and shows no reason.
- [ ] [MEETONTRACK-179](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-179/): After view: the "How recipients will see it" read-only preview of the outgoing report (spec, deferred from plan 4).
- [ ] [MEETONTRACK-196](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-196/) (Review, released in 0.1.55, 2026-12-30): a product named on a call gets its official site, bare words on the screen no longer become links, private names stay out of the search. Check on a real call with a real AI.
- [ ] [MEETONTRACK-180](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-180/) (Review, released in 0.1.55, 2026-12-30): After delivery: participants.json with a 90-day backfill, CRM note update on Send again, and a 1-minute first retry.
- [ ] [MEETONTRACK-190](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-190/) (Review, released in 0.1.55, 2026-12-30): after-call reliability gaps from the 189 package, branch meetontrack-190-after-call.
- [ ] [MEETONTRACK-326](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-326/) (Review, released in 0.1.55): call window screenshots were never saved on the Mac in the 0.1.55 candidate.
- [ ] [MEETONTRACK-324](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-324/): Past calls shows "no summary yet" for a call whose sent report has one; it should fall back to the report summary.
- [ ] [MEETONTRACK-323](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-323/): Home still says the report will be sent after a short automatic recording was discarded.
- [ ] [MEETONTRACK-322](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-322/) (Review, released in 0.1.55): a short automatic recording the recorder discarded no longer raises a red delivery alert.
- [ ] [MEETONTRACK-321](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-321/): a misheard phrase in live text became a false service link in the report.
- [ ] [MEETONTRACK-320](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-320/) (Review, released in 0.1.55): names seen only in the highlighted tile beside a shared screen were dropped (regression after 0.1.54); a tile that recurs on three frames is a person again.
- [ ] [MEETONTRACK-319](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-319/) (Backlog, low): a far-end recording problem that covered only part of a merged call shows no warning; needs a new string (owner's OK).
- [ ] [MEETONTRACK-181](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-181/): Remove code the new After screen left unreachable (status filters, Preparation tab, tab bars, transcript Hide/Show, Swap panels), plus the memo check that shows "waiting" on old calls that never become ready.
- [ ] [MEETONTRACK-182](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-182/): After view: residual P2/P3 from the last review round (pending edits on a meeting switch, typing pause and the archive lock, Hold while queued, legacy first-send time, Telegram destination label, resend error scope).
- [ ] [MEETONTRACK-183](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-183/) (shipped in v0.1.35 on 2026-11-23, in Review): Home reads the calendar through the app's own Google sign-in instead of the gws default profile.
- [ ] [MEETONTRACK-184](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-184/): Home calendar sign-in states and token edge cases left after 183 (gws hint without sign-in, 401 not cleared, slow token refresh paths). copilot/web/calendar_meetings.py, google_oauth.py.
- [ ] [MEETONTRACK-186](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-186/) (shipped in v0.1.36 on 2026-11-23, in Review): Home calendar reads through the chosen gws profile (gws-<profile>) instead of bare gws; on the owner's Mac 0.1.36 answers calendar_state "connected".
- [ ] [MEETONTRACK-187](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-187/): UI script `copilot/web/test_meeting_boundary_ui.cjs` fails: the Call view hides the transcript (and its boundary note) behind the Transcript toggle; open the panel in the test before checking.
- [ ] [MEETONTRACK-214](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-214/) (merged 2026-12-04, PR 8; shipped in v0.1.41 on 2026-12-04, in Review): Local MCP server (read-only by default, second switch for changes) so Claude Code, Codex and Cursor can list, search and read meetings, transcripts and reports.
- [ ] [MEETONTRACK-215](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-215/) (merged 2026-12-04, PR 8; shipped in v0.1.41 on 2026-12-04, in Review): Ask across the whole meeting archive, every fact with a numbered source linked to the meeting and moment.
- [ ] [MEETONTRACK-216](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-216/): macOS Accessibility call reader: live speaker names from Zoom, Teams and Meet, call-window-gone as an end-of-call signal, browser tab title as a start signal.
- [ ] [MEETONTRACK-224](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-224/) (merged 2026-12-04, PR 8; shipped in v0.1.41 on 2026-12-04, in Review): A call left 'paused' when the next call starts at once never gets its final transcript or report.
- [ ] [MEETONTRACK-225](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-225/) (merged 2026-12-04, PR 8; shipped in v0.1.41 on 2026-12-04, in Review): Gmail bounces a report PDF as a virus (false positive) after accepting the send. Another recipient gets nothing, so the mail goes out again without the PDF, with the Drive links. Mail to the account itself is left alone.
- [ ] [MEETONTRACK-226](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-226/) (in Review, fixed by MEETONTRACK-280 in 0.1.51): Capture: a tap whose first buffer layout cannot be copied never counts as started, so recovery cannot rebuild it (Codex review of PR #8; SystemAudioRecorder.installIOProc).
- [ ] [MEETONTRACK-228](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-228/) (Review, released in 0.1.55, 2026-12-29): a real Mac sleep or the call app quitting ends an automatic recording; transcription starts after wake. Not built: far-end quiet by recognised words, and the meeting window gone (MEETONTRACK-216). Check sleep, wake and quit on a real Mac.
- [ ] [MEETONTRACK-235](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-235/) (shipped in 0.1.43 on 2026-12-08, in Review, high): Settings on Windows: Google search Connect now asks for the read permission, AI model and speech recognition at the top of Settings, CRM money switch and filter removed (6a9a24d).
- [ ] [MEETONTRACK-135](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-135/) (shipped in 0.1.43 on 2026-12-08, in Review, medium): Telegram through the user's own bot (54af89e); verify with a real bot after the release.
- [ ] [MEETONTRACK-236](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-236/) (shipped in 0.1.43 on 2026-12-08, in Review, urgent): Mac capture at 2-3 cores after each call; LocalVQE echo removal now on 1 thread (36ac58f), about a third of the CPU and faster; the previous call's processing runs at background priority while a new call records (2f3e6a4, 38b5ec0); hidden window polls every 15 s, delivery health parses only changed reports (60e7835). Open: Parakeet ASR after a call overlaps the next call; python server CPU right after a call not profiled in idle.
- [ ] [MEETONTRACK-237](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-237/) (shipped in 0.1.43 on 2026-12-08, in Review, high): back-to-back calls held every report until the last call ended (2.5 h on 2026-12-08); a live capture now holds only a call it may continue (began within 90 s of its end). archive.py.
- [ ] [MEETONTRACK-238](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-238/) (shipped in 0.1.43 on 2026-12-08, in Review, high): report opens with the recorder's summary.md when the live journal is empty; a moved/deleted chosen repository is no longer offered to the AI; screen-read products and services are marked "Показано на экране".
- [ ] [MEETONTRACK-241](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-241/) (shipped in 0.1.44 on 2026-12-08, in Review, high): report email subject was the window title ("Claude Code"); now names, short gist, date and time, and the body opens with the call requisites (82935da).
- [ ] [MEETONTRACK-204](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-204/) (shipped in 0.1.45 on 2026-12-09, in Review, high): CRM note finds its record from the call event guest and the internal event CRM links (4b4c372, 499d1b7); old needs_choice calls are matched again once.
- [ ] [MEETONTRACK-242](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-242/) (released in 0.1.46, in Review, urgent): call outcome into the client hub the memo or calendar names (499d1b7, 0.1.45); a7763d0 re-checks no_hub hourly. The Oleg outcome was written and pushed on 2026-12-10.
- [ ] [MEETONTRACK-7](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-7/) (released in 0.1.47, in Review, high): API-key AI providers over the OpenAI-compatible API: OpenAI, Anthropic, Gemini, DeepSeek, Kimi, Grok, Mistral, Qwen, GLM, MiniMax, Groq, OpenRouter; models from each /models with the key, key in Keychain/DPAPI. Follow-up [MEETONTRACK-252](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-252/) (released in 0.1.48, in Review, high): the Mac recorder tasks (summary, speaker names) through them via POST /api/ai/recorder; Windows recorder still unavailable.
- [ ] [MEETONTRACK-251](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-251/) (merged, Review, released in 0.1.55, P1): a live turn ends after 1.2 s of real silence instead of 13 s, so the teleprompter hears the question in time. Measure on a real Mac: delay from speech to the final line, CPU, memory, queue drops, echo without headphones.
- [ ] [MEETONTRACK-303](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-303/) (merged, Review, released in 0.1.55, P2): unused Python, JS, translations, styles and two retired deployment scripts removed; no change in behaviour.
- [ ] [MEETONTRACK-185](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-185/) (merged, Review, released in 0.1.55, P1): a recording start is bounded; without one of the two audio permissions the other side is still recorded, late system audio joins the recording.
- [ ] [MEETONTRACK-307](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-307/) (merged, Review, released in 0.1.55, P1): Codex calls never use the apps connected to the person's ChatGPT account; on Windows also no shell and no web search.
- [ ] [MEETONTRACK-308](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-308/) (merged, Review, released in 0.1.55, P2): recording folders on the Mac are readable only by their owner; existing ones are closed at the first start.
- [ ] [MEETONTRACK-309](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-309/) (merged, Review, released in 0.1.55, P2): hub writes ignore repository hooks, a call title with a leading dash reaches Telegram, web pages of other sites get no answer from the local API.
- [ ] [MEETONTRACK-304](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-304/) (merged, in Review, P2): README, docs, PRIVACY.md and INSTALL.md checked against the code and corrected.
- [ ] [MEETONTRACK-306](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-306/) (merged, Review, released in 0.1.55, P1): only the person's own events and memo files name the client file for a call outcome; a report on hold is not written.
- [ ] [MEETONTRACK-253](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-253/) (released in 0.1.47, in Review, medium): fixes from a Windows user report: rename retry (WinError 5), malformed transcript lines skipped up to 5 %, gws hint on Windows; docs/INTEGRATIONS.md.
- [ ] [MEETONTRACK-254](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-254/) (released in 0.1.48, in Review, high): Windows cloud transcription failure falls back to local silently, no progress or stuck warning (ProcessingCoordinator.RunPlanAsync).
- [ ] [MEETONTRACK-255](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-255/) (released in 0.1.48, in Review, medium): custom OpenAI-compatible provider by base URL.
- [ ] [MEETONTRACK-256](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-256/) (released in 0.1.48, in Review, low): knowledge hub switch to commit without push.
- [ ] [MEETONTRACK-257](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-257/) (released in 0.1.48, in Review, medium): lite scope, transcript.txt next to the Drive report and "report copies" wording; full folder copy with audio deferred.
- [ ] [MEETONTRACK-258](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-258/) (released in 0.1.48, in Review, urgent): Mac final transcript failed as "truncated" when 44.1 kHz audio resampled one frame short; fix 2ac0323, two meetings re-run.
- [ ] [MEETONTRACK-259](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-259/) (Review, released in 0.1.55, 2026-12-30): Windows recorder summary and speaker names with API-key providers through /api/ai/recorder (Mac done in 252).
- [ ] [MEETONTRACK-270](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-270/) (Backlog, high; price decided by Mike: $19/month per seat, $190/year (two months free), site repo docs/gtm/2026-12-19-cloud-pricing.md; 272 backend MVP merged cc0fd5f, test instance https://cloud-staging.meetontrack.com (Coolify, Contabo bucket; Ready to deploy until a real Mac meeting shows in the web account), follow-ups MEETONTRACK-278): MeetOnTrack Cloud, optional paid cloud next to the open-source app (owner 2026-12-19): storage of video, transcripts, screenshots and reports; web account; cloud transcription for subscribers; Twenty in the account; inexpensive subscription. Children: 271 pricing, 272 backend MVP, 273 cloud speech engine, 274 Twenty in the account, 275 billing and compliance, 276 site pricing page (site repo), 277 Team plan for companies with one shared sales knowledge base, $25/month or $250/year per seat, min 2 seats (workspace model built in 272). Decisions (Mike 2026-12-19): backend in this public repo under `cloud/`, self-hostable; payments through Stripe directly (Stripe Tax, VAT on us); no customer region assumed (global product), hosted where cheapest, storage region is a setting.
  - 2026-12-29, first paid version (branch `cloud-launch`), Ready to deploy unless noted: [270](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-270/) sign-in from the app settings and the web account; [273](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-273/) metered cloud transcription (needs a provider key, a real transcription is not verified); [275](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-275/) subscription, invoices, plan change, cancellation (checked in the Stripe sandbox, live keys and tax registrations are open); [278](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-278/) one process, 100k meetings, encryption at rest; [314](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-314/) usage statistics with a switch.
  - [277](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-277/) (Ready to deploy): invitations, members and private meetings for Team, sold together with Personal.
  - [317](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-317/) (Ready to deploy, 2026-12-29): fixes of the pre-launch review: deleted meetings stay deleted, audio survives a text update, the plan follows Stripe without webhooks, refunds end it, a second transcription engine.
  - [316](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-316/) (Backlog): software items of the legal review: a recording notice before automatic recording starts, a withdrawal form in the account, renewal reminders, expiry of the trial email hash.
  - At launch: `CLOUD_LAUNCHED = true` in `copilot/web/app.js`, then a new app version. Until then the section opens only with `#cloud` or an existing account.
- [ ] [MEETONTRACK-260](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-260/) (Review, released in 0.1.55, 2026-12-30): Windows cloud transcription timeout falls back to local; test the AssemblyAI upload retry (254 follow-up).
- [ ] [MEETONTRACK-261](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-261/) (Review, released in 0.1.49, high): reports named the far end «Собеседник 1» and the owner «microphone» although the transcript had names; fixed in transcript_line and fact_check.with_speakers, ships in the next build.
- [ ] [MEETONTRACK-262](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-262/) (Review, released in 0.1.49, high): names from the Meet tile and the invite, not speech; booked-call organizer is the guest, owner's send-as aliases are not; the recorder never asks the AI about "me".
- [ ] [MEETONTRACK-267](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-267/) (Review, released in 0.1.50, high): preparation file sections (memo, script, questions, objections, preflight) are labelled by the AI in the background and cached per file revision; whole-word heading match is the fallback.
- [ ] [MEETONTRACK-266](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-266/) (Review, released in 0.1.49, high): Call screen Memo panel with a focused memo (goal first, bold kept, dates and names marked, long paragraphs folded); the teleprompter switch moved into the Script panel.
- [ ] [MEETONTRACK-265](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-265/) (Review, released in 0.1.49, high): Script tab. The memo writer adds a word-for-word call script (pitch: the owner talks; sales, discovery, intro: the other side talks), the owner's own script comes from the preparation file; each step is checked against the owner's microphone lines live and after the call.
- [ ] [MEETONTRACK-264](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-264/) (Review, released in 0.1.49, high): CI runs every browser UI test through scripts/run-ui-tests.sh (job `ui`); release acceptance never ran them and 0.1.48 shipped a broken RU string. Flaky under load, pass on retry: test-call-ui countdown and clock, test-heard-retry-ui, test-home-ui, test-library-ui report alert.
- [ ] [MEETONTRACK-263](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-263/) (Backlog, high): CRM match through the Telegram chat holding the call invite; the record picker searches people and e-mail.
- [ ] [MEETONTRACK-250](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-250/) (released in 0.1.47, in Review, urgent): Windows Codex model list showed only old models because the first `codex` on PATH (an old npm shim) was used; now every PATH copy and the Codex desktop app CLI are candidates, newest wins (c5b146a).
- [ ] [MEETONTRACK-249](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-249/) (released in 0.1.46, in Review, high): small and medium windows: Home, Past calls and the narrow board scroll; checked with scripts/check_layout.py at six sizes.
- [ ] [MEETONTRACK-243](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-243/) (released in 0.1.46, in Review, high): mail subject and header in local time, not UTC (regression of 241).
- [ ] [MEETONTRACK-244](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-244/) (merged, Review, released in 0.1.55, P1): the whole Zoom chat panel is kept, with authors and times, and the summary, memo check and fact check can cite it. Check on a real Zoom call.
- [ ] [MEETONTRACK-245](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-245/) (merged, Review, released in 0.1.55, P1): lines said while the far-side track was lost carry the neutral label instead of a guest's name; in Zoom speaker view the main tile names its own turn. Check on a real Zoom call.
- [ ] [MEETONTRACK-246](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-246/) (Review, released in 0.1.49, high): the owner's name from Settings, filled once from the Gmail send-as names and changeable; never from speech recognition.
- [MEETONTRACK-247](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-247/) (Review, released in 0.1.55, 2026-12-29): talks and webinars: theses and Q&A in the summary, dominant speaker named.
- [ ] [MEETONTRACK-248](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-248/) (Review, released in 0.1.55, medium): fact check looks for the answer in the next ~10 minutes before 'not answered'.
- [MEETONTRACK-208](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-208/) updated 2026-12-10 with roster noise from the same talk (OCR variants, slide titles as people). Review, released in 0.1.55, 2026-12-29.
- [ ] [MEETONTRACK-240](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-240/) (Review, released in 0.1.50, low, e61588c + 0754cff SIGINT root cause: stack dump on slow exit, free port, 60 s for one test, LocalVQE tests skip): release checks flaky at 0.1.43 and 0.1.49: bundled server slow to exit in check_macos_candidate (fixed port 43987), installer test 30 s timeout under load, fresh-clone swift test lacks LocalVQE in .build/localvqe.
- [ ] [MEETONTRACK-239](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-239/) (Review, released in 0.1.55, 2026-12-29): `glossary` in config.json corrects listed mishearings and goes into the prompts; no screen yet.
- [ ] [MEETONTRACK-318](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-318/) (In Progress: recorder summaries merged 2026-12-30, the Settings screen waits for the owner's strings): glossary Settings screen (strings wait for the owner), summaries the Mac and Windows recorders make themselves, engine word lists.
- [ ] Flaky on a loaded devserver (2026-12-08): test_fact_check test_page_text_is_linear_on_hostile_markup took 12.6 s against a 3 s limit on a clean tree; test_analysis_rebuild test_a_recording_pauses_the_rebuild_between_chunks_and_it_resumes fails about 1 run in 3. Check whether the hostile-markup parse is really linear, then loosen the timing or fix it.
- [ ] [MEETONTRACK-194](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-194/) (released in 0.1.51, Review, high): readable incoming questions, owner's answer, after-call check; merged b69e8c0, ships in the next release; UI strings approved by Mike 2026-12-20, needs a real-call check.
- [ ] [MEETONTRACK-229](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-229/) (In Progress, urgent): listings batch 1 (open-source, alternatives, MCP directories); tracker meetontrack-website docs/gtm/listings.csv. Part of MEETONTRACK-177. 2026-12-19: awesome-mcp-servers PR https://github.com/punkpeye/awesome-mcp-servers/pull/23742 (README links Glama, c71c55b).
- [ ] [MEETONTRACK-177](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-177/) (Ready to deploy, urgent): funnel analysis meetontrack-website docs/gtm/2026-12-19-funnel-analysis.md; growth steps 229, 268, 269 in the daily report.
- [ ] [MEETONTRACK-268](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-268/) (Backlog, high): SEO audit fixes on meetontrack.com (alt text in comparison tables, one H1, meta descriptions, Organization/WebSite schema).
- [ ] [MEETONTRACK-269](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-269/) (Backlog, high): SMM posts and one technical article for GitHub stars and visitors.
- [ ] Release tag v0.1.50 sits on 0754cff, not on the pin commit 6e7c40e, so install.sh at the tag pins v0.1.49 and the daily report flags it (comment on MEETONTRACK-61). Move the tag after Mike's OK; tag the pin commit in future releases.
  - 2026-12-07: Glama MCP live, https://glama.ai/mcp/servers/AIAgentLbs/meetontrack. Shows in Glama search only after the server is claimed and a Dockerfile passes Glama's checks; the MCP server needs the running app, so the check likely needs a stub mode. Then the awesome-mcp-servers PR.
- [ ] [MEETONTRACK-233](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-233/) (Review): MCP server in the Official MCP Registry as io.github.AIAgentLbs/meetontrack (MCPB on release mcp-v1.0.0, `mcp/`, `scripts/build-mcpb.sh`, workflow mcp-registry). Live 2026-12-07.
- [ ] [MEETONTRACK-197](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-197/) (released in 0.1.51, Review, urgent): far-end names. Done 2026-12-07: recorder speakers.json names reach the final transcript, report and Twenty match (2fd7862, released in 0.1.42 on 2026-12-07). Shipped in 0.1.43 on 2026-12-08: calendar invitees as candidate participants, one invitee + one far voice names it (ccaca17); a Zoom web room title "<name>'s Personal Meeting Room" names the one far voice (2f3e6a4). Meet one-to-one covered by MEETONTRACK-262. 2026-12-19: Zoom tile chips name the one far voice, roster "аккаунт Zoom", Twenty match (939d020), not released; verify on a real Zoom call.
- [ ] [MEETONTRACK-234](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-234/) (shipped in 0.1.43 on 2026-12-08, off by default, in Review, high): teleprompter, phrases generated live from the call and the general context in a warm AI session per call (measured: phrase in about 1.5 s with codex app-server vs 160 s median today). Spec `docs/specs/2026-12-07-teleprompter.md` v2; owner decisions: low effort for live tasks, default mode, experimental app-server.
  - 2026-12-08 first slice in main, not released (5a3227a, 2decedb, 453d45c, 1da8401): warm Codex app-server session with the per-request fallback, `ai.live_effort` (default low) in Getting started, end-of-turn trigger, pacing, grounding, phrase first in the Call slot, per-call switch, `teleprompter_replay.py`. Replay of 15 min of a real call on the owner's Mac: phrase p50 1.79 s, p95 2.49 s, 7 shown. Open: pause detection from channel activity (not transcript finalization), SSE streaming, enforced monologue guard, can-offer list for promises, write deadline on the app-server pipe, the switch surviving a server restart, Claude Code and Ollama warm adapters.
- [ ] [MEETONTRACK-230](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-230/) (In Progress): call review base from the owner's own calls, checklist per call type, human corrections kept; private storage only.
- [ ] [MEETONTRACK-231](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-231/) (Backlog): call-review pilot with one sales team for 30 days (MEETONTRACK-227).
- [ ] [MEETONTRACK-232](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-232/) (Backlog): reliability gate before the pilot: share of calls with both tracks complete on a reference set.
- [ ] [MEETONTRACK-217](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-217/): Speech robustness: one-time speed check of the installed model (live vs after the meeting), per-track language lock, engine fallback, system-sound blips on the far-end track.
- [ ] [MEETONTRACK-222](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-222/): Python suite: three tests (native chooser, agy sign-in, PDF error text) assume macOS or Windows and fail on a Linux host.
- [ ] [MEETONTRACK-223](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-223/): test_fact_check hostile-markup test uses a wall-clock bound and fails under load.
- [ ] [MEETONTRACK-218](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-218/) (merged 2026-12-04, PR 8; shipped in v0.1.41 on 2026-12-04, in Review): Respell the final transcript against attendees', memo and CRM contact names.
- [ ] [MEETONTRACK-219](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-219/) (Markdown copy shipped in v0.1.41 on 2026-12-04; importing an existing recording still open): Markdown copy of each meeting to a chosen folder, import an existing recording on Mac, backup ZIP with add-only import.
- [ ] [MEETONTRACK-220](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-220/) (merged 2026-12-04, PR 8; shipped in v0.1.41 on 2026-12-04, in Review): Summary prompt: the user's notes steer the summary without being copied; next steps as "Name: what, by when"; no invented names.
- [x] MEETONTRACK-1 (done and verified, closed 2026-11-14): `scripts/check-note-ui.cjs` fails at 0.1.11 and identically at the 0.1.10
  source (`ae27f2b`): `#note-help` shows `--:--` where the test expects the
  fixture's elapsed time `02:44`. Decide whether the hint must render the call
  time before the first state poll (product fix) or the test must wait for it
  (test fix); then run it in release checks. Not run in CI today.
  Test fix in release/0.1.15: the script now serves every page script (the
  state poll failed silently without `updates.js`), keeps the main screen up
  with recording audio, and drops the removed `#analysis-help` checks. Passes;
  close after release.
- [x] [MEETONTRACK-160](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-160/) (shipped in v0.1.33, closed 2026-11-20):
  `/api/state` took ~30 s with ~6.8k stored frames (regression from MEETONTRACK-91, shipped in 0.1.31). Zoom speaker
  snapping now runs once per meeting and speaker, only for the current meeting on the poll path, with cached
  `archive_items`. Packaged 0.1.33 server on 6,779 frames: 0.23-0.39 s (0.1.32: 18-25 s).
- [x] [MEETONTRACK-159](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-159/) (shipped in v0.1.33, closed 2026-11-20): call memo
  before and after the call: `*-prep.md` plans dated by `call_date:`, `date:` or name, full memo in the plan payload,
  `GET /api/agenda`, library `drive_links` and bound memo, plain rendering. The visual rebuild of the three screens
  was not part of this issue or release.
- [ ] [MEETONTRACK-154](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-154/): 0.1.31 review leftovers (P2, Codex round 2):
  Windows legacy `speaker_names.backend="none"` comes back after enabling naming and saving
  (`AppSettingsStore.cs` ~92) and its migration is case-sensitive (~93); a stale assistant window
  is reused by title after a port change (`meeting-copilot.ps1` ~143, `AmanuRuntime.cs` ~545);
  `untrusted_git` blanks worktree-level git-lfs commands while `filter.lfs.required` stays, so
  status on a touched LFS file fails (server.py ~306 and both refresh-repos.py). Details in Plane.
- [ ] [MEETONTRACK-127](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-127/): Local API has no per-install token. Design in Plane: 0600
  `~/.config/meeting-copilot/api-token`, `X-MeetOnTrack-Token` on `/api/*`, `/?t=` swapped for an
  HttpOnly SameSite=Strict cookie; callers LocalServer.swift, AmanuRuntime.cs,
  copilot/bin/meeting-copilot, meeting-copilot.ps1. Needs an adversarial review.
- [x] [MEETONTRACK-151](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-151/) (shipped in v0.1.31, closed 2026-11-14): speech-to-text
  failures show a readable reason instead of a generic error (`TranscriptionFailure` is LocalizedError).
- [x] [MEETONTRACK-152](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-152/) (shipped in v0.1.31, closed 2026-11-14): tests no longer reach
  the keychain (`delivery_settings.py` in-memory store under unittest/pytest).
- [x] [MEETONTRACK-153](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-153/) (shipped in v0.1.31, closed 2026-11-14): Ollama summary chunking
  counts CJK tokens (`LLMBackend` measure, `Summarizer.produce`).
- [x] MEETONTRACK-128, MEETONTRACK-129 (shipped in v0.1.31, closed 2026-11-14): fact-check sends
  private excerpts only to a no-web call; repository reading disables repo-defined git filters,
  fsmonitor and submodule inspection.
- [ ] [MEETONTRACK-150](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-150/): Call QA. Score
  every call against a per-team script-stage checklist (passed/missed/weak with quote and
  timestamp), daily per-manager summary, structured promise tracking (owner, due, status; today
  COMMITMENT items are free text), anonymised buyer profiles per period, later AI role-play.
- [ ] [MEETONTRACK-149](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-149/): Twenty CRM follow-ups
  after 0.1.30 (deferred Codex P2 from 146): (a) when every `/noteTargets` link fails the note stays
  `sent` with `twenty_error: link_partial`; make it actionable and retry only the missing links, never a
  new note (`twenty_crm.deliver`); (b) read context for a person without `companyId` lists only the
  person; add person-linked deals (`pointOfContactId`) and person notes (`TwentyContext._collect`);
  (c) paging past 60 records is verified only on fakes; confirm on the first real call (62 companies).
- [x] [MEETONTRACK-148](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-148/) (shipped in v0.1.31, closed 2026-11-14): installer test
  `test_one_install_at_a_time` times out at 30 s on Homebrew Python 3.15 or under load: with `sleep`
  mocked it starts Python up to ~600 times, so it measures interpreter start-up. Seen in the 0.1.30
  release (app repo and website). Patch the lock probe in the test so it does not spawn Python per loop.
- [x] MEETONTRACK-85 (done and verified, closed 2026-11-14): `copilot/web/test_meeting_boundary_ui.cjs` times out
  (`locator.waitFor` 3 s, line 45) at 0.1.12 and identically at 0.1.11 (`effb7a2`).
  Not in the release script set. Find whether the fixture or the UI changed,
  fix it, then add it to the release checks.

Scope: end-user software only. Website/domain, analytics, SEO, comparisons,
keyword/trademark research and promotion are tracked exclusively in
`AIAgentLbs/meetontrack-website`, root `SITE_TODO.md` (local sibling checkout:
`../meetontrack-website/SITE_TODO.md` from this repository root). See `AGENTS.md`.
The 2026-10-19 file migration is complete: 37 website files moved with verified
hashes, Pages removed, and the Windows installer relocated to
`scripts/windows/install.ps1` with packaging/CI references updated.

## One macOS recorder source (2026-10-20)

- [x] MEETONTRACK-2: One repository (owner decision 2026-11-04): the Windows
  recorder moved into `windows/` with its history (from `meetontrack-recorder`
  `50e7448`); `windows-candidate.yml` builds, packages and accepts it from here
  ([run 41826469696](https://github.com/AIAgentLbs/meetontrack/actions/runs/41826469696));
  `meetontrack-recorder` archived with a pointer. `capture/` remains the Mac source.
- [x] MEETONTRACK-110 (done and verified, closed 2026-11-14): `windows/tests/test_workflow_safety.py:7` targets the upstream
  `windows-beta.yml`, which was not moved; both tests fail. Rewrite them for
  `windows-candidate.yml` and run them there, or delete them.
- [x] MEETONTRACK-111 (done and verified, closed 2026-11-14): Pin the .NET SDK (`windows/global.json`). With `10.0.x` the
  rebuilt recorder bundles runtime 10.0.14 instead of 0.1.18's 10.0.13: same files,
  different bytes, so a rebuild of one commit is not reproducible.
- [x] MEETONTRACK-112 (done and verified, closed 2026-11-14): `windows/BETA.md:94` links to a hardware checklist that exists
  only upstream; link gsamat/amanu's copy or our own.
- [ ] MEETONTRACK-113: Windows counterpart of MEETONTRACK-109: the recorder runs the
  local service itself and shows the UI in its own window.
- [x] MEETONTRACK-114 (shipped in v0.1.21, Mac, closed 2026-11-04): Processes the web service starts (AI CLIs, headless Chrome,
  helpers) survive when the app stops the service (`LocalServer.swift`, `server.py`).
  Start the service in its own process group and signal the group on stop.
  Fixed on main 2026-11-04; closes on release. (`server.py` leads its group and terminates it on shutdown; the app
  kills the group after stop, a hang or a crash; tests in `test_parent_watch.py`, `LocalServerTests`.)
- [x] MEETONTRACK-115 (done and verified, closed 2026-11-14): `copilot/web/test_ai_providers.py` has 5 failures and 2 errors
  under the bundled Python 3.12 runtime (also on baseline). Fix them and run the web
  suite with the packaged runtime in the candidate check.
- [x] MEETONTRACK-116 (shipped in v0.1.21, Mac, closed 2026-11-04): `LocalServer.swift` adopts any server on port 43121 that
  reports the bundle's version (another user's, or one started by hand). Pass a
  per-launch nonce to the child and adopt only a server that echoes it.
  Fixed on main 2026-11-04; closes on release. (`MEETONTRACK_INSTANCE`, echoed as `instance` by `/api/health`.) A foreign
  server on the port is not adopted; the window then waits and `server.log` shows the
  bind failure, it does not name the conflict.
- [x] MEETONTRACK-124 (shipped in v0.1.22, Mac, closed 2026-11-08): AI sign-in CLIs run in their own session (`ai_providers.py` `_spawn`), so an open
  sign-in outlives the app-run service on quit. Track them and stop each group on server shutdown.
  Fixed on main 2026-11-05; closes on release.
- [x] MEETONTRACK-126 (shipped in v0.1.22, Mac, closed 2026-11-08): worker threads start before `own_process_group()` in `server.py` `main()`, so a helper
  (printing browser, AI CLI) spawned in that first moment escapes shutdown cleanup. Create the group right after
  bind, before any worker (with `--exit-with-parent`); extend `test_parent_watch.py`. Found by the 0.1.21 release review.
  Fixed on main 2026-11-05; closes on release.
- [x] MEETONTRACK-125 (shipped in v0.1.22, Mac, closed 2026-11-08): `install.sh` rewrites `config.json` to drop the retired analytics key before the
  new app is proven; a rolled-back install keeps the rewritten file. Move the migration after the commit
  point or add config.json to the rollback set.
  Fixed on main 2026-11-05; closes on release.
- [x] MEETONTRACK-130 (shipped in v0.1.22, Mac, closed 2026-11-08): a server on port 43121 that is not the app's own child left the Mac window waiting.
  The app now resolves it itself (`LocalServer.swift`): a stale MeetOnTrack service is stopped and the port
  taken over; any other program is left alone and the service runs on a free port, recorded in
  `~/.local/share/meeting-copilot/server-port` for `install.sh` and `meeting-copilot`, which check that it
  answers. A service of this user that will not stop is never run beside (it shares the archive); then, or
  if the service cannot start at all, the window asks to restart the Mac. The Windows runner and the operator deploy
  scripts still assume 43121. Fixed on main 2026-11-05; closes on release.
- [x] MEETONTRACK-130 follow-up (shipped in v0.1.22 with 130; Codex P2, 2026-11-07): a hung server started by hand from a checkout
  (`python3 web/server.py`, any folder name) was not recognised, so the app could run a second server beside it.
  `LocalServer.isAssistantServer` now resolves the script against the listener's working directory and accepts
  a `web/server.py` with `ai_providers.py` beside it. Fixed on main 2026-11-08; closes on release with 130.
- [x] MEETONTRACK-131 (shipped in v0.1.31, closed 2026-11-14): Windows still binds the assistant to port 43121 only: another program on it stops the
  web assistant (`scripts/windows/meeting-copilot.ps1`), and the tray/settings links and operator deploy scripts
  (`scripts/deploy-*.py`) assume 43121. Resolve it like the Mac (`LocalServer.swift`, MEETONTRACK-130): stop a stale
  own service, leave a foreign program alone and use a free port recorded in `server-port`. Split out of 130 at the
  0.1.22 release.
- [x] MEETONTRACK-133 (shipped in windows-v0.1.23, closed 2026-11-09; fixed on main 4d98451): Windows opened a new browser tab without an icon on each
  launch. The launcher and tray now reuse one assistant window (Edge app window), the page has the website icon.
- [x] MEETONTRACK-134 (shipped in windows-v0.1.23, closed 2026-11-09; fixed on main 88f10ec): a terminal flashed on Windows every few minutes because
  console helpers (codex.cmd app-server) started from pythonw got their own window. `hidden_consoles.py` hides them in Popen.
- [x] MEETONTRACK-140 (shipped in v0.1.25 / windows-v0.1.25, closed 2026-11-09; fixed on main 36c1d53): since windows-v0.1.23 the assistant opened
  as an Edge app window, so Google sign-in and other links opened in Edge, not the default browser where the user is
  signed in. `AmanuRuntime.OpenAssistant` and `scripts/windows/meeting-copilot.ps1` now open an app window of the default
  https browser when it is Chromium (`AppWindowBrowser.FromOpenCommand`), a plain tab of any other default browser, and
  Edge only when the default can't be read.
- [x] MEETONTRACK-132 (shipped in v0.1.26, closed 2026-11-10; fixed on main f851e0e): when the Mac app quits, its server
  ended with "Fatal Python error: _enter_buffered_busy: could not acquire lock for <stdin> at interpreter shutdown" in
  `server.log` (0.1.21 quits on the owner's Mac, 2026-11-08). Cause: `watch_parent()` parked a daemon thread in
  `sys.stdin.buffer.read()`, which holds the buffered object's lock; a server stopped by a signal while the app still
  held the pipe aborted at shutdown. It now reads fd 0 with `os.read`; `test_parent_watch.py` asserts a clean exit.
- [x] MEETONTRACK-109 (shipped in v0.1.21, Mac, closed 2026-11-04): One MeetOnTrack app with its own window: Python and the web
  payload inside the bundle, the app runs the local service itself (no launchd
  agent) and shows the UI in a WKWebView window instead of a browser tab. Signed,
  notarized DMG is out of scope: no Apple Developer account for now (owner
  2026-11-04), revisit when users complain about installation.

- [x] [MEETONTRACK-156](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-156/) (shipped in v0.1.32, closed 2026-11-18): the native Mac
  app shows an available update: menu bar item "Version X available - Install", one banner per version, and an Install
  button in Settings next to the offer (Mac and Windows). Its open Codex P3 moved to MEETONTRACK-157.
- [ ] [MEETONTRACK-157](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-157/): an older failed server install job can hide a local
  failed install of a newer version in the Mac menu bar notice (`ReleaseOffer.swift` ~30), so the menu stays
  "available" instead of Try again. Let a server job count only for the offered version; add a ReleaseOfferTests case.

- [x] [MEETONTRACK-155](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-155/) (shipped in v0.1.32, closed 2026-11-18): macOS asked
  for Screen & System Audio Recording after every update because the app was signed ad hoc (designated requirement =
  cdhash). Release builds now sign with one self-signed certificate from Vault through `scripts/with-signing-identity.sh`;
  the requirement (`capture/Packaging/designated-requirement.txt`) is identifier plus certificate leaf and is checked by
  `check_macos_candidate.py`. Persistence across two signed versions on a real Mac is still to be observed.

## One settings store and vocabulary across Mac, Windows and web (owner rule 2026-10-20)

- [ ] MEETONTRACK-3: All components already share `~/.config/meeting-copilot/config.json`, but
  the vocabulary diverges: the Mac app writes `transcription.engine = "parakeet"`
  while `scripts/windows/install.ps1:67` and the C# recorder use
  `engine = "local"` + `local_engine = "parakeet"`; Python reads only
  `interface_language` and `live_transcription.enabled`. Define one schema
  (`docs/config.schema.json`), migrate both vocabularies to it, and make every
  writer preserve keys it does not own (verify Swift `Config.update` and C#
  `AppSettingsStore`). Settings UIs on all platforms show the same values.

## No hardcoded providers, models or modes: AI and speech-to-text (owner rule 2026-10-20)

- [x] Phase 1 (2026-10-20): Python provider layer `copilot/web/ai_providers.py`
  (Codex app-server, Claude Code initialize, Antigravity `agy models`, Ollama
  HTTP), per-purpose choice in the shared `config.json` `ai` section
  (`docs/config.schema.json`), settings panel and per-choice Check AI in Getting
  started, all five Codex call sites routed through the layer, model ids removed
  from Python/JS/HTML and the Windows launcher message. Spec:
  `docs/specs/2026-10-20-no-hardcoded-models.md`.
- [x] MEETONTRACK-4 (obsolete, superseded by later releases, closed 2026-11-12): Release 0.1.11 with phase 1 (packaging, both platforms).
- [x] Review round 2 (2026-10-20): file boundary enforced (Claude Code
  `--restricted` + `--add-dir` per selected root, Read/Grep/Glob only, screenshot
  read from a folder holding only a copy; Codex permissions profile via
  `-c default_permissions` + `permissions.<id>.filesystem`, run from the realpath
  binary), per-invocation ticket (choice + executable identity), discovery cache
  keyed by binary and sign-in, hard deadlines and bounded buffers, structured
  needs_choice/unavailable for translation and screenshots, per-purpose Check AI.
- [x] Antigravity is listed with its models but unavailable for every purpose
  (`permission_mode: always-proceed`, read-only/no-tools not enforceable). Reopen
  when agy offers a read-only/no-tools mode and stdin input
  (`ai_providers.AntigravityAdapter`, `capture/.../Summary/AIChoice.swift`).
  2026-10-28: the web app runs agy with HOME set to its own folder holding strict
  settings (headless denies files and writes, commands denied, web pages only for
  web calls) and the prompt on stdin (`--input-format stream-json`). The Swift
  recorder still refuses it, so summaries and speaker names show unavailable.
- [x] Shared config writers (Python `ai_providers._file_lock`/`AISettings`,
  Swift `ConfigFile.swift`): `flock` on `config.json.lock` across
  read-modify-replace, malformed file blocks saves, 0600 temp + fsync + rename.
  Cross-process test in `test_ai_providers.py` (Python writer vs native-style
  `flock` writer).
- [x] Phase 2 (2026-10-20): Swift summary and speaker naming read
  `ai.purposes.summary` / `ai.purposes.speaker_names`; no model defaults, no
  fallback order; `--model` (+ effort/speed when chosen) passed to Codex, Claude
  and Ollama; one-time migration from `summary.backend/model/openai_model/
  ollama_model` only when present in the file (provider + model, effort and speed
  left for the person).
- [x] Single AI choice (owner decision 2026-10-21, supersedes the per-task
  choice of phases 1-2): `ai.choice` is the one choice for every task; Python
  writes it and carries `ai.purposes` (or the legacy summary backends) over once
  (`ai_providers.migrated_choice`, Swift mirror `AIChoice.stored`, shared cases
  in `copilot/web/fixture_ai_choice_migration.json`). Task capability checks
  stay per task; Check AI shares one probe per kind (text, image, files).
- [ ] MEETONTRACK-5: Codex 0.153.2 (Homebrew) ignores the `:slash_tmp` deny and lets writes land
  under the temp dir when cwd is there; reads outside the roots are denied. Our
  workdir lives in `~/.cache/meeting-copilot/ai-workdir`, so not reachable today.
  Re-verify on every new Codex version with `codex sandbox -P`.
- [x] MEETONTRACK-6 (shipped in v0.1.31, closed 2026-11-14): The Claude Code boundary relies on `--restricted` (Claude Code 2.1.304).
  Add a version check or a Check AI escape probe so an older CLI without it is
  reported unavailable rather than run unrestricted.
- [x] Review round 3 (2026-10-20): Setup summary cards and the legacy summary/
  naming entries in Settings > Advanced removed; Getting started is the only place
  the AI is chosen (`SettingsSchema.legacyAIKeys` stay known for the migration).
  Ollama summaries size `num_ctx` and chunks from the model's reported
  `<arch>.context_length` and refuse a prompt that does not fit; CLI install
  locations come from one list, `copilot/web/tool_locations.json`, mirrored by
  `Tooling.listedLocations` (equality test); Ollama thinking without levels is
  unavailable; the panel shows the check snapshot of the saved choice.
- [x] Review round 4 (2026-10-20): live analysis gets HEAD, status and diff stat
  of each selected repository from the app (`server.git_metadata`), since git
  cannot start inside the read-only Codex profile; the profile is not widened.
  Swift `Tooling` picks the newest `--version` with the `MEETING_COPILOT_<TOOL>`
  override first and re-picks when a candidate file changes (same rule as
  `first_run.pick_codex`). Python Ollama sends `num_ctx`, drops whole old turns
  of chat history to fit and rejects a prompt that cannot fit; models without
  `completion` or without a reported context length are unavailable. Summary
  merges are reduced in batches until they fit. Saving one purpose keeps the
  other purposes' drafts.
- [x] Review round 5 (2026-10-20): Codex isolation flags go on every call
  without repositories, resumed turns included. Claude identity (discovery,
  readiness and session keys) includes the signed-in account from
  `.claude.json` and a hash of env credentials. Ollama keeps a session's first
  prompt (the session rules) as a system message that trimming and the
  40-message cap never drop. A legacy `summary.backend: "none"` is migrated
  once to `summary.enabled: false`. The `ai` subtree is known to the Settings
  window, so it is not reported as unread.
- [ ] MEETONTRACK-7: Bring back the Anthropic and OpenAI API-key summary backends as discovered
  providers (owner decision 2026-10-20: left out of phase 2). They need an adapter
  in `copilot/web/ai_providers.py` and `capture/.../Summary/LLMBackend.swift` that
  lists models from the provider's models endpoint with the user's key, never a
  fixed model; `SummaryKeyProbe` in `Setup/SetupSelection.swift` already checks
  keys.
- [ ] MEETONTRACK-68: Groq as an optional cloud provider (FluidVoice parity, owner 2026-10-21):
  speech through Groq's hosted Whisper API next to the AssemblyAI/OpenAI engines, and AI tasks
  through a Groq key with the API-key providers of MEETONTRACK-7. Models are read from Groq's
  models endpoint, never hardcoded. The UI says what is sent to Groq.
- [x] MEETONTRACK-8 (shipped in v0.1.31, closed 2026-11-14): Ollama context sizing counts one character as at least one token
  (`LLMBackend.ollamaInputLimit`, Python `OllamaAdapter.fit`; images are not
  counted) and keeps a fixed 4096-token reply allowance.
  Use the tokenizer (or `prompt_eval_count`) if CJK transcripts get cut or long
  answers are truncated.
- [ ] MEETONTRACK-9: Check AI for `summary` and `speaker_names` probes through the Python
  adapters, not the Swift invocation in `Summary/LLMBackend.swift`; the argv
  can drift. Add a shared argv fixture both sides test against.
- [x] MEETONTRACK-10, MEETONTRACK-12: Phase 3 (speech-to-text on the Mac, 2026-10-21,
  branch `feat/stt-user-choice`): one `stt.choice` {engine, model, language}
  chosen in Getting started (or adopted from the one model the installer
  downloaded); options discovered from FluidAudio,
  Hugging Face listings and the providers (`stt-options`), downloads only on
  request (`stt-download`), sessions deferred (no attempt consumed) until the
  choice is ready; live and final use the same model. Also covers
  MEETONTRACK-39 (labelled sizes), MEETONTRACK-40 (one active model) and
  MEETONTRACK-45 (reuse of models already on this Mac). Spec section "Phase 3".
- [ ] MEETONTRACK-69: Phase 4 (Windows speech): the C# recorder implements `meetontrack.stt-options/1`,
  `stt-download` and `stt-check` (spec "Phase 3"), reads `stt.choice`, and drops its
  built-in `gpt-4o-transcribe-diarize` default; `install.ps1` stops pinning speech
  models; the launcher check reads the same choice.
  Until then the web server never runs the recorder for speech on Windows
  (`stt.WINDOWS`, 0.1.12). Windows must implement `stt-options --json`, and the
  recorder must reject unknown arguments instead of launching the GUI: in
  `windows/src/Amanu.App/App.xaml.cs` `Main` only `record <x>` and `--live-worker`
  are handled, so any other arguments start the full WPF app (found 2026-10-21).
- [x] MEETONTRACK-80 (shipped in v0.1.31, closed 2026-11-14): Windows recorder config.json save drops other writers' keys; fix in
  `windows/` (read-modify-write under config.json.lock).
- [x] MEETONTRACK-81 (shipped in v0.1.31, closed 2026-11-14): Windows in-app updates do nothing: releases carry no Velopack update files.
- [ ] MEETONTRACK-82: Windows recorder hardcodes AI/speech providers and models (file:line list in tracker).
- [x] MEETONTRACK-83 (shipped in v0.1.31, closed 2026-11-14): Windows recorder labels speakers Me/Participant 1; use You/Others, drop speaker_names.backend.
- [x] MEETONTRACK-84 (shipped; closed in Plane 2026-11-04): Windows AI check and questions fail with AI_FAILED, [WinError 5] Access is denied
  in the archive folder (0.1.11, owner check 2026-10-21); reproduce on 0.1.12 and fix.
  Fixed in main c65a93b (an elevated mkdir(0o700) left owner-only ACLs); ships in the next Windows build.
- [x] MEETONTRACK-91 (shipped in v0.1.31, closed 2026-11-14): Zoom tile names mixing Cyrillic and Latin are misread by OCR ("Катя из Kumar&Solo" -> "ат umar&Sol" on 2026-10-22) and the garbled name reaches the transcript; re-OCR the highlighted label crop at higher scale with ru+en and snap to the full label seen in other frames (capture zoom-frame-inspector, copilot/web/server.py _speaker_from_frame).
- [x] MEETONTRACK-92 (shipped; closed in Plane 2026-11-04): An unreadable or undated report status said "Не читается состояние отчета. Проверьте локальный архив" with no action.
  Fixed in release/0.1.15 (`archive.py` `repair_report_states`): rebuilt from the report folder, or one "create the report again" button; close after release.
- [x] MEETONTRACK-93 (shipped in v0.1.31, closed 2026-11-14): 0.1.15 review leftovers (P2): a repaired report whose PDF is older than the 3-day window and was never
  tracked is skipped as historical, so no Send again is offered (`archive.py` `repair_report_states`, exempt `state_repaired_at`);
  a resend still sending after the 5-minute poll shows "Could not send" (`app.js` `resendReport`, show "may not have arrived").
- [x] MEETONTRACK-99 (shipped; closed in Plane 2026-11-04): Rebuilt reports of old meetings showed old delivery failures as new problems (0.1.16, 9AE490BB:
  email failed 2026-10-16, Telegram sent; the MEETONTRACK-94 rebuild re-dated the report and raised a fresh "email failed").
  Fixed on fix/meetontrack-on-request-delivery: a rebuild that sends nothing keeps the earlier outcome and its dates; the
  retry window runs from the first send (`delivery_started_at`); on-request reports are judged as expired (`delivery_health.py`),
  so the polluted issue clears on the next check after start.
- [x] MEETONTRACK-98 (shipped; closed in Plane 2026-11-04): Report PDFs of long meetings failed on 0.1.16: Chrome got a fixed 20 s to print (`archive.py` `_print_pdf`)
  and `finalize_history` retried every minute. Fixed on fix/meetontrack-pdf-print-timeout: wait for Chrome to exit (180 s cap);
  print outside the archive lock (one job per report folder, chunks of one call share it; re-print if the meeting changed); a
  failed report shows in the library and the delivery pill with "Create the report again" and retries itself every 30 minutes;
  Chrome profiles removed after exit and on start. Left (P2): sending (mail, Telegram, Drive upload) still holds the archive
  lock on purpose so settings and the Google profile cannot change mid-send; a slow Drive upload still stalls the library.
- [x] MEETONTRACK-94 (shipped in v0.1.19 / windows-v0.1.19, closed 2026-11-04): A meeting followed right away by another call kept its 44 live segments instead of the recorder's
  406-segment final transcript, got no report and showed only "Recording needs attention" (2026-10-22, 0.1.14):
  the final transcript was read only while that meeting owned the single live file (`archive.py` `finalize_history`).
  Owner rule 2026-11-04, fixed on main (closes when released): a report is built and sent only from the recorder's
  final transcript of every chunk of the call (`archive.py` `_ready_for_delivery`, the one gate of the automatic send,
  the 15-minute retry and "Send again"), after a rebuild of lost analysis (max 2 h). No timeout falls back to live
  text: a call without its final transcript an hour after it ended shows "waiting for the final transcript" in the
  library and the delivery header and is sent once the transcript arrives. Split meetings now import their part of
  the final transcript; speakers corrected on live text carry over to it (MEETONTRACK-117).
- [x] MEETONTRACK-117 (shipped in v0.1.19 / windows-v0.1.19, closed 2026-11-04): speakers corrected on the preliminary transcript before `transcript.json` arrives kept the final
  transcript from being applied, so that report was never sent (`archive.py` `import_final_transcript`).
  Fixed on main 2026-11-04 (closes when released): the final transcript is always imported and the corrections carry
  over by time overlap on the same channel, per line and then per final voice (`speaker_edits.py` `carry_corrections`);
  a correction the final cannot place keeps the final's own label and the meeting shows "check the speakers"
  (`speaker_review`). The report is then sent once, from the final transcript.
- [x] MEETONTRACK-119 (shipped in v0.1.20 / windows-v0.1.20, closed 2026-11-04): remaining edge cases of carrying speaker corrections to the final transcript (MEETONTRACK-117
  review P2s): a final line with the same start but a longer span keeps a correction by timestamp
  (`archive.py` `_drops_corrections`); split meetings are not guarded before import; a small corrected overlap that loses
  to uncorrected text is not flagged; `speaker_review` names are dropped by `SpeakerEdits._write` or a revised final;
  the corrected import skips `translation_en` preservation. Approach: keep corrected spans until the import consumes them.
  Fixed on main 2026-11-04 (tests in `test_speaker_carry_edges.py`); closes on release.
- [x] MEETONTRACK-121 (shipped in v0.1.21 / windows-v0.1.21, closed 2026-11-04): two P2s left by the MEETONTRACK-119 review: a split meeting whose boundary moved can still
  copy a correction by start time onto a merged line (`archive.py` `sync_transcript` annotation), and a flagged line
  whose start shifts in a revised final loses its review entry (`_still_to_review`). Approach: move such corrections
  into `corrected_live`; remap flagged spans by overlap. Fixed on main 2026-11-04; closes on release.
- [x] MEETONTRACK-122 (shipped in v0.1.21 / windows-v0.1.21, closed 2026-11-04): a restart between the email and the Telegram send can send the email again
  (`archive.py` `deliver` writes `delivery-receipts.json` only at the end; pre-existing). Approach: persist each
  channel as "unknown" before its send and its receipt right after it, as `delivery_retry.py` does.
  Fixed on main 2026-11-04; closes on release.
- [x] MEETONTRACK-123 (shipped in v0.1.21 / windows-v0.1.21, closed 2026-11-04): the report PDF used only the first browser found; Chrome that cannot print
  sent the HTML fallback although Edge or Chromium could print (`archive.py` `_print_pdf`). Now every
  installed browser is tried in order before the HTML fallback. Fixed on main 2026-11-04; closes on release.
- [ ] MEETONTRACK-135: Telegram delivery has no in-app setup and cannot work on Windows (no telethon in the
  bundled Python; it relies on a Telethon env file from a developer checkout). Proposed: in-app "Connect Telegram" via a bot.
- [x] MEETONTRACK-136 (shipped in v0.1.24 / windows-v0.1.24, closed 2026-11-09; fixed on main 8f1587a): Windows calls never got their final transcript or report: the recorder writes `transcript.json`
  with a UTF-8 byte order mark (.NET `Encoding.UTF8`, `TranscriptDocument.cs`) and `canonical_transcript.py` failed on it
  silently. The web service now reads `utf-8-sig`; the recorder writes no BOM; existing meetings import on the first
  pass after start. Fixed on main 2026-11-09; closes on the Windows release.
- [x] MEETONTRACK-137 (shipped in v0.1.24 / windows-v0.1.24, closed 2026-11-09; fixed on main d3ab7fb, c6882e2): an automatic recording ran 4.8 h on Windows (2026-11-08): Chrome kept the mic after the call and room
  noise defeated the both-tracks silence stop. Now an automatic recording stops after `silence_stop_minutes` with no call
  audio (`stop_reason` "no-call-audio"; `AutoRecordPolicy.cs`, `AutoRecordController.swift`), and backstop stops stand down
  until the call app lets go of the mic on Mac too. Fixed on main 2026-11-09; closes on the Mac and Windows release.
- [x] MEETONTRACK-141 (shipped in v0.1.26 / windows-v0.1.26, closed 2026-11-10): turning on email/Drive delivery showed `retry_overdue` for meetings from before the channel was
  enabled (Windows 2026-11-09); `delivery_health.py` now applies the same `<channel>_enabled_at` boundary as
  `Archive.deliver`. Fixed on main 2026-11-09 (0c56cce, f7041cf); closes on the next release.
- [x] MEETONTRACK-142 (closed 2026-11-10, verified with v0.1.28): one-click in-app update. The header notice "Version X available" has an Install button that runs the
  official installer of exactly that release from its GitHub tag (detached, log `update.log`); during a recording it is
  scheduled and starts after the call; Mac quits Capture with a normal quit Apple Event (a recording keeps it running and nothing is installed), installs and reopens the window. Settings keeps the
  manual command as a fallback (`release_updates.py`, `updates.js`, [updates](UPDATES.md)). Shipped in v0.1.26 / windows-v0.1.26 (2026-11-10);
  Verified 2026-11-10: Mac 0.1.26->0.1.28 (waited for a Meet call, then ~21 s) and Windows 0.1.27->0.1.28 (~25 s).
  0.1.26/0.1.27 failed on Mac because BSD pgrep skips ancestors; fixed in 03d0bf5 (`pgrep -af`, install.sh self-heal).
- [x] MEETONTRACK-146 (closed 2026-11-11, shipped in v0.1.30): optional Twenty CRM integration (read context
  before calls, one note per meeting after, record choice, one-click stage proposal, money/terms filter;
  `copilot/web/twenty_crm.py`, docs/DELIVERY.md). Live check on the dogfood CRM passed; connected on Mike's
  Mac and Windows after the update. Follow-ups in MEETONTRACK-149.
- [x] MEETONTRACK-145 (closed 2026-11-11, shipped in v0.1.29): an auto-recorded Meet call in Chrome (Mac 0.1.26, 2026-11-10) was named after Chrome's audio
  helper, cut mid-word: "Google Chrome Helper (Ap" in the folder, library and archive. `AudioProcesses.displayName` now
  names a helper after its outermost `.app` ("Google Chrome") or drops " Helper (…)"; folder names cut at a word
  boundary; the web treats any "<X> Helper" title as generic and prefers the window title. Existing recordings keep
  their names. Fixed on main 2026-11-11; closes on the next Mac release.
- [x] MEETONTRACK-144 (closed 2026-11-11, shipped in windows-v0.1.29, fix 8d547a8): each Windows update or install opened
  another assistant window and showed the recorder window. The launcher reuses the open assistant window by title, the
  recorder starts with `--background` (tray only), and instantly saved switches no longer block the page reload.
- [x] MEETONTRACK-143 (closed 2026-11-11, shipped in v0.1.29): in-app update hardening, deferred P2 review findings from 142 (2026-11-09): (a) `install.sh` opens the new app before its readiness check and a failed
  check rolls back with SIGTERM/SIGKILL without asking about a recording that the new app may have started; fix with a
  Capture-side "quit when idle" (as `record quit-when-idle` on Windows) used by both rollback and the updater. (b) No
  cross-process install lock: if the old service restarts mid-install (Windows), a second install can overlap and the
  slower, older one can win `current.json`; hold a lock and recheck the installed version before committing.
  (c) Any local process can forge `Origin` and trigger the offered official release; a per-launch token from the app
  would close it. (d) A persisted live status `recording` left by a Capture crash keeps an update scheduled until the
  next recording ends; gate on the live marker plus status freshness. (e) A scheduled (after-call) update lives only in
  memory and is lost if the service restarts during the call; persist it in `updates.json` and revalidate.
  Fixed on main 2026-11-11 (closes on the next release): (a) rollback quits the new app by Apple Event and keeps it
  (and its files) when it stays running; (b) `install.sh` pid-symlink lock and `install.ps1` file lock, both refuse to
  replace a newer installed version; (d) the live status counts only while the file is fresh (5 min), on the server and in
  `install.ps1`; (e) `updates.json` `scheduled`, restored only while the same release is on offer. (c) declined: every
  token the page can fetch over HTTP a local process can fetch too, and Windows opens the page in the user's browser, so
  no out-of-band channel exists there; the forged request can only start the offered, tag-pinned, SHA-verified release,
  never during a recording. Revisit if the page moves into an app-owned web view on both platforms.
- [x] MEETONTRACK-138 (shipped in v0.1.26, closed 2026-11-10): Mac treats a call app's open output stream as a possible capture failure (`RecordingSession.swift`
  `callCaptureSuspect`), so a browser holding a silent output stream after the call blocks the no-call-audio stop and the
  recording runs to the duration ceiling. Now only a stalled call-track file suppresses the stop indefinitely; open
  output alone defers it by one more `silence_stop_minutes` window (20 min at the default), after which "no-call-audio"
  fires. Fixed on main 2026-11-09; closes on the next Mac release. Confirm with a Meet tab left open after a call.
- [x] MEETONTRACK-139 (shipped in windows-v0.1.26, closed 2026-11-10; fixed on main 9d54091): Windows final transcription of
  2026.11.08-1734 found `mic.wav` locked by another process (`transcribe.log`). Holder: the recorder's own
  `TrackWriter`. NAudio throws `ArgumentException` when a WAV would pass 4 GB; the drain caught only I/O errors and
  died, `Dispose` rethrew from `drain.Wait` before closing the file, and the stop went on to queue the session with
  the writer still open until the app quit. The drain now survives any write error, `Dispose` always closes the file,
  and `DisposeCaptureAsync` disposes every track whatever failed before it (`TrackWriterTests`).
- [x] MEETONTRACK-118 (shipped in v0.1.31, closed 2026-11-14): a final transcript that never arrives stops being flagged after the 3-day delivery window
  (`archive.py` `_final_wait`, `delivery_health`), and a late final makes the report on request only.
- [ ] MEETONTRACK-89 (merged 2026-12-04, PR 8; shipped in v0.1.41 on 2026-12-04, in Review): Mac call-audio capture fades to silence during Chrome calls (39 of 53 min lost on 2026-10-21);
  watchdog fix ee2e6cf limits it; live A/B against an output-clocked aggregate on the next real call.
- [x] MEETONTRACK-86 (shipped; closed in Plane 2026-11-04): Windows: Codex sandbox refusal shows only as a generic AI failure.
- [x] MEETONTRACK-87 (shipped; closed in Plane 2026-11-04): Windows: frame relevance check fails with "model answered, but not as asked".
- [x] MEETONTRACK-88 (shipped; closed in Plane 2026-11-04): Recorder quit-when-idle command, so an upgrade can replace an old capture at once.
- [x] MEETONTRACK-90 (shipped; closed in Plane 2026-11-04): Live fact-check strip on the dashboard (branch feat/live-fact-check): claims ride the
  live analysis, verdicts need a source the app itself opened, else yellow; web search only via ai.choice.
  Codex P2 follow-ups fixed on the branch (2026-10-22): rows show the speaker the annotated transcript shows now
  (corrections included), and one wall-clock deadline per fetch shuts down a source that trickles headers or body.
  Open until the branch is merged and released.
  2026-10-22 owner request: moved into Call overview as a fourth column (strip and its grid row removed).
- [x] MEETONTRACK-96 (shipped; closed in Plane 2026-11-04): Chat tab shows only the owner's questions, notes and the answers to him; auto-analysis
  (and raw SIGNAL_UPDATE/protocol lines) never reach it, also for stored meetings (filtered on read, data kept).
  The separate Meeting chat tab is removed; call-chat capture still feeds Call overview and Links and services.
  Done on branch worktree-agent-a427cf01f1e72ae19; open until merged and released.
- [x] MEETONTRACK-97 (shipped; closed in Plane 2026-11-04): Call overview status counters are filter toggles saved as `call_overview_statuses` in the
  shared config.json. Done on branch worktree-agent-a427cf01f1e72ae19; open until merged and released.
- [x] MEETONTRACK-70 (done and verified, closed 2026-11-14): LocalVQE echo-cancellation model (`liblocalvqe`, echo removal before
  transcription) is still a fixed model; offer it through discovery like the speech
  models or record why it is an adapter constant.
- [ ] MEETONTRACK-71: transcribe.cpp (whisper.cpp family) as a second local Mac adapter in
  `stt-options`, so local choices are not FluidAudio-only.
- [x] MEETONTRACK-72 (shipped in v0.1.31, closed 2026-11-14): Cloud speech pricing: no prices in the UI; link each cloud engine to the
  provider's own pricing page (`source_url`-style field in `stt-options`).
- [ ] MEETONTRACK-73: Speech engines offered by FluidAudio but not yet adapted: Sortformer speaker
  models, `StreamingModelVariant` (Parakeet EOU) streaming, Parakeet int4 encoder
  precision; cloud live adapters (AssemblyAI streaming, OpenAI realtime). Each is
  missing from `stt-options` until an adapter exists.
- [ ] MEETONTRACK-74: Model reuse scans only `~/Library/Application Support/FluidAudio/Models` and
  `~/.cache/fluidaudio/Models` (`STTReuse.roots`); sandboxed FluidAudio apps keep
  models in their own containers, which are not read. Add a container root only
  with a user-granted folder.
- [ ] MEETONTRACK-75: Verify against the real services once: AssemblyAI `speech_models` +
  `speech_model_used` and OpenAI transcription models through `stt-check` with a
  real key (not exercised in tests).
- [x] MEETONTRACK-76 (shipped in v0.1.31, closed 2026-11-14): Live transcription follows a speech choice changed during a recording
  (codex 2026-10-21, P2): `MeetingCopilot.resumeAfterConfigChange` resumes only
  final transcription; `LiveTranscriptionCoordinator` resolves the choice at
  recording start or a toggle, and its watchdog does not retry `unavailable`.
  Restart the enabled live pipeline when the choice or its readiness changes.
- [x] MEETONTRACK-77 (shipped in v0.1.31, closed 2026-11-14): Parakeet live backpressure (codex 2026-10-21, P2):
  `ParakeetLiveRecognizer.process` only enqueues into FluidAudio's unbounded
  `streamAudio` queue, so the coordinator's backlog limit and stalled-decoder
  recovery never see a slow decoder. Await decoding or bound the queue and
  report real progress (`LiveRecognizer.swift`, `ponytail:` comment).
- [x] MEETONTRACK-78 (shipped in v0.1.31, closed 2026-11-14): Replace a rejected cloud API key (codex 2026-10-21, P2): `speech.js`
  hides the key field once a key file exists (`has_key: true`), so a mistyped
  key that the provider rejects (OpenAI 401 listing error) cannot be replaced.
  Keep the field when the listing reports an authentication error, or validate
  the key on save.
- [x] MEETONTRACK-79 (shipped in v0.1.31, closed 2026-11-14): Keep typed API key during polling (codex 2026-10-21, P2): while a download
  or re-transcription runs, `speech.js` `refreshState()` rebuilds the whole
  choice form every 1.5 s and drops the key being typed. Update progress
  separately or keep the mounted form.
- [ ] MEETONTRACK-11: Phase 4 (Windows): `scripts/windows/install.ps1:67-68` writes a new
  `config.json` with pinned engine/backends and no lock or ACL; `:80-85` does a
  read-modify-write without `config.json.lock`; `:96-98` pins speech models.
  `scripts/windows/meeting-copilot.ps1:16-26` looks only for Codex. C#
  `AppSettingsStore` (not in this repository) must take `config.json.lock` with
  `FileStream.Lock(0,1)` (same byte as Python `msvcrt.locking`), refuse
  malformed files and restrict the file ACL to the user (the Windows equivalent of
  0600, open on the Python side too).

## Friendly-user release gate — 2026-10-19

- [x] Corrected first-install entry: installer waits for the local assistant's
  health response and opens the browser automatically; no second terminal command.
  13 installer tests and 370 Swift tests passed. Native assistant action remains
  available idle/recording/paused; clicked successfully in the installed Mac UI.
- [x] Public 0.1.10 Mac/Windows packages passed exact archive and fresh/repeat
  installation checks. Both public archives were downloaded without credentials
  and match the pinned SHA-256 values. See the distribution acceptance above.
- [ ] MEETONTRACK-13: Complete real-device two-sided audio/permissions/reconnect testing on both
  platforms and a clean Mac. The physical Windows host was offline at the final
  release check. Local Office retrieval and new-account Google onboarding remain
  distinct open requirements; do not call the technical beta a stable release.

## Meeting library follow-up

- MEETONTRACK-14: Verify the new history drawer, filesystem-opening actions and explicit summary
  editor on packaged Windows and physical mobile devices. Current browser
  acceptance uses Chromium emulated viewports on macOS, not those devices.
- MEETONTRACK-15: Add explicitly opt-in, reviewable account-wide summary preferences separately
  from one-meeting correction requests. Current correction instructions apply
  only to the selected meeting; never silently promote them to a global rule.
- [x] MEETONTRACK-16 (shipped in v0.1.16, closed 2026-11-12): Migrate legacy report branding to MeetOnTrack without changing automatic report
  delivery signatures or resending previously delivered reports. Existing PDF/HTML
  exports retain their original branding until an intentional migration/rebuild.
- [x] MEETONTRACK-95 (shipped; closed in Plane 2026-11-04): Links and services: one card per URL (SERVICE and LINK merged, OCR
  one-character variants such as forms/torms merged) and no links to the call itself
  (Zoom, Meet, Teams, Telemost and similar). Source fix 2026-10-22 in
  `copilot/web/journal_links.py`, applied on create and on read without rewriting
  stored data; close after release.

## MeetOnTrack updates and distribution

- [x] MEETONTRACK-100 (shipped; closed in Plane 2026-11-04): Every Mac `install.sh` run left `Meeting Copilot Capture.backup-*.app`
  in /Applications (10 extra "Meeting Copilot" in Launchpad on the owner's Mac) plus
  `{python,web}.backup-*` in the share dir. Source fix 2026-10-26: backups live only in the
  installer temp dir until commit, and the next install moves old leftovers to the Trash.
  Close after the next public Mac package ships it.
- [x] MEETONTRACK-101 (shipped; closed in Plane 2026-11-04): A provider 429 (Codex "exceeded retry limit, last status: 429") was shown
  as "The AI account limit is reached" while the weekly limit was about 1% used. Source fix
  2026-10-26: throttling maps to AI_BUSY ("busy, not your plan limit"), AI_LIMIT only for real
  usage-limit/quota text (`copilot/web/first_run.py`). Close after the next release ships it.
- [x] MEETONTRACK-102 (shipped; closed in Plane 2026-11-04): Report utterance and frame times were UTC while the header was local
  (12:59 vs 11:59 on 2026-10-26). Source fix 2026-10-26 in `archive.py` and
  `meeting_boundaries.py`. Close after the next release ships it.
- [x] MEETONTRACK-103 (shipped; closed in Plane 2026-11-04): Two consecutive Telemost calls (goodbyes, 86 s audio gap, new person)
  were recorded as one meeting, one report and one email. Source fix 2026-10-26: while recording,
  the server starts a new logical meeting at the end of a far-end audio gap of at least 75 s
  with no transcribed speech in it, RU/EN goodbyes in the 60 s before it and speech after it
  (`call_change_gap` in `meeting_boundaries.py`). Close after the next release ships it.
- [x] MEETONTRACK-104 (shipped; closed in Plane 2026-11-04): Speaker roster named a participant "Sure" from the English word when AI
  naming was unavailable. Common words must never become names. Source fix 2026-10-26:
  "I am X"/"I'm X" counts as a self-introduction only when X is written capitalised
  (`spoken_name` in `server.py`), and the roster's "имя звучит в разговоре" hint matches
  the name case-sensitively (`archive.py`). Close after the next release ships it.
- [x] MEETONTRACK-105 (shipped; closed in Plane 2026-11-04): Codex lost its sign-in (`token_revoked`, 2026-10-28) and the banner
  showed raw "workspace routing discovery unauthorized (401)". Source fix: "Sign in to
  <tool>" buttons for Codex, Claude Code and Antigravity (`POST /api/ai/sign-in`) and
  Antigravity enabled with an isolated strict agy home (commits c54397b, 337ebd9).
  Close after the next release ships it.
- [x] MEETONTRACK-107 (shipped; closed in Plane 2026-11-04): analysis lost when the AI fails mid-meeting; rebuild endpoint + auto-retry
  (commit c499d54; review fixes d44c72e, 842c84d, aa861a7). Close after release.
  Open P2s from the 2026-11-02 re-review: a rebuild started with the button does not pause
  when a recording starts (`analysis_rebuild.py` `start()` passes no busy predicate), and
  `done` records saved before aa861a7 carry no transcript signature, so a later transcript
  change does not reoffer the rebuild. Pass the recording predicate through `start()`;
  treat a missing signature as stale once a current one is available.
- [x] MEETONTRACK-106 (shipped in v0.1.31, closed 2026-11-14): The Mac recorder still refuses Antigravity
  (`capture/.../Summary/AIChoice.swift`), so summaries and speaker names are unavailable
  with that choice. Add a Swift backend with the same isolation; check the Windows recorder.
- [x] MEETONTRACK-108 (shipped in v0.1.31, closed 2026-11-14): On macOS the Antigravity sign-in runs as `open -a Terminal agy`;
  `SignIns` tracks `open`, so an abandoned sign-in leaves agy waiting in Terminal
  (`AntigravityAdapter.sign_in_command`, `ai_providers.py`). Launch agy through a wrapper that
  records its own PID and stop only that PID after the window; never touch other Terminal sessions.
- Deferred by owner (2026-10-19): automatic installation is not required for the
  current release. Current acceptance is a working newer-version indicator,
  release notes and a copyable platform-specific update command. No automatic
  execution or interruption of a call. See `docs/UPDATES.md`.
- MEETONTRACK-18: Future work, not a current release blocker: automatic installation of
- [ ] [MEETONTRACK-188](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-188/) (shipped in v0.1.38 on 2026-11-24, in Review): a memo e-mail sent to your own address is marked unread in the inbox (gmail.modify relabel after the send).
- [ ] [MEETONTRACK-189](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-189/) (shipped in v0.1.38 on 2026-11-24, in Review): after-call chain reliability. Audit: docs/superpowers/specs/2026-11-23-after-call-reliability-audit.md. Not yet run on a release: scripts/release-gate-after-call.py (needs manual permission steps).
- [ ] [MEETONTRACK-191](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-191/) (shipped in v0.1.38 on 2026-11-24, in Review): no false red not-recording bar after a deliberate stop while the calendar event still runs.
- [ ] [MEETONTRACK-200](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-200/) (shipped in v0.1.39 on 2026-11-25, in Review): an unplanned call is not named after a solo calendar entry at the same hour; zoom.com join links count as call links.
- [ ] [MEETONTRACK-201](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-201/) (shipped in v0.1.40 on 2026-11-27, in Review): a memo answer with no supported goal is `nothing_found`, not a failure. Left open there: Home wording when sources exist but support no goal; empty-text sources still cost an AI run; a real failure is retried once and never again before the call; a talk or webinar gets no app-written memo.
- [ ] [MEETONTRACK-206](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-206/) (merged 2026-11-26, PR 3; shipped in v0.1.40 on 2026-11-27, in Review): a self-introduction on a diarized voice that carries several people no longer renames all its lines once a second voice appears (`MeetingFrames.annotate`, shared-voice detection). Left open from review (P2): shared turns still drop `voice_id`, so the single-voice backfill and `_retain_live_voices()` on final import lose it (keep the ID, group display by a separate field); a shared turn with no frame falls into `base_speaker()`'s default `remote-1` group instead of unassigned; a shared turn can take a frame captured while a different voice was talking; the user's own tile seen twice over remote audio can split a real voice when there are no microphone-only frames. Same meeting, separate causes, need own issues: OCR variants of one name (trailing dot/dash, stray letter, one-letter typo, leading slash) listed as separate participants (`snap_zoom_speakers` merges only fragments); 225 microphone lines in the system-audio-lost stretch shown as the unassigned placeholder (`capture-channel-loss` rule); report header main speaker "not determined".
- [ ] [MEETONTRACK-207](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-207/) (merged 2026-11-27, PR 4; shipped in v0.1.40 on 2026-11-27, in Review): a call-audio tap that goes silent mid-call no longer ends the recording as `no-call-audio` while the call app holds the mic, plays output and live recognition still hears you (bounded at 6 silence windows); microphone lines keep the local label through a `system-audio-lost` stretch (stored `capture-channel-loss` marks cleared on read); the live transcript header shows since when no call audio arrives, also in Call. Open (review P2): without live recognition the old two-window stop still applies (no word evidence at capture level); speaker playback leaking into the mic during a dropout is now labelled as you; the header warning keys off live-transcript status, not `recording_health.capture`, and a 45 s meter-only gap (far end muted) shows the same text; why the Chrome process tap returned silence while Chrome kept playing is not established.
  the complete Capture + web + Python product, not just release notifications.
  Migrate Mac's split payload into the Sparkle update unit and Windows ZIP installs
  into the owned Velopack channel; retain recordings/settings and provide rollback.
  Validate exact N-to-N+1 packages, busy-call deferral and interrupted updates on
  both OSes before changing the public website promise. See `docs/UPDATES.md`.
  Current gaps: complete-product updater packaging/signature verification and
  cross-version acceptance are unfinished; Windows SSH returned no host key
  despite Tailscale online. No valid Mac Developer ID identity was found, but
  Apple enrollment is not a prerequisite for Ed25519-signed update archives.
- [MEETONTRACK-208](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-208/): Participant roster lists one person several times from OCR variants of a tile name (edge punctuation, one-letter typos, leading slash); report header says the main speaker is not determined. Affects CRM matching. Normalise tile names before they enter the roster; fixture with invented names. Review, released in 0.1.55, 2026-12-29.
- [ ] [MEETONTRACK-209](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-209/) (merged 2026-12-04, PR 8; shipped in v0.1.41 on 2026-12-04, in Review): Call audio goes silent when a browser call shares the screen with computer sound (root cause found 2026-11-27: Chrome's audio process starts capturing system output and macOS hands the app-scoped tap silence; rebuilds do not help). Next: owner runs the 15-minute test in the issue; then fall back to whole-system capture (~1 day) or add a screen-capture audio path with a new permission (~2-3 days). Until then the warning should tell users to untick "Share sound". Owner 2026-12-07: widening to all system audio stays automatic, no prompt; default scope stays the call app.
- [ ] [MEETONTRACK-210](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-210/) (merged 2026-12-04, PR 8; shipped in v0.1.41 on 2026-12-04, in Review): Call-audio capture rebuilt 56 times in 100 minutes and overran its real-time audio thread, breaking up the far-side track even without screen sharing. Move work off the audio callback, add backoff to silence-triggered rebuilds, count rebuilds and overruns in meta.json.
- [ ] [MEETONTRACK-211](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-211/) (Review, shipped since 0.1.41): Menu bar "Reports wait for your action" opens the home page instead of the report whose CRM choice or sign-in is pending. Open that meeting's report and name it in the line. Shipped in PR #5; follow-ups from its review: a CRM link can race a Past-calls search still loading and lose to its result; refreshing an already-open report clears unsaved feedback typed in it; a Settings draft is lost when Settings is reopened after a CRM alert hid it; a capture warning click does not dismiss an open report view.
- [ ] [MEETONTRACK-212](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-212/) (Review, shipped since 0.1.41): Home calendar shows free (transparent) events without a call link as calls; read transparency/eventType/conferenceData in calendar_meetings.py and drop them.
- [ ] [MEETONTRACK-213](https://tasks.aiagentlbs.com/sg/browse/MEETONTRACK-213/) (Review, shipped since 0.1.41): "Nothing found" for a new contact ends pre-call prep; write a memo from the invite, offer adding the contact only where one is connected (CRM and/or a knowledge-base folder in its own layout, both in one action; neither = no button), pick up the prep job's memo. Follow-ups from review of PR #6: persist outstanding contact additions across reloads; missing Twenty credential for an unchanged workspace should fail CRM only, not 409; bound per-file/aggregate reads in contact-card dedupe; apply folder exclusions in existing-card lookup; prioritise whole-address hits before the 12-hit cap; regenerate the invite fallback from the latest search outcome.
- [x] 0.1.10 public Mac archive contains release identity and embedded runtime;
  anonymous downloaded bytes passed exact manifest/fresh/repeat acceptance.
- [x] Published Mac/Windows packages contain the M icon and release checker.
  Both platform/channel choices recognize the actual public 0.1.10 release feed.
  Existing old installs without the checker require one manual update first.
  Signing/appcast validation belongs to deferred automatic-installer work.

## Multilingual recognition acceptance

- MEETONTRACK-19: Validate multilingual switching on real, consented test audio with accents,
  background noise and overlap, beyond the synthetic EN/RU/ES acceptance.
  See `docs/ASR_LANGUAGES.md`; do not promise universal code-switch accuracy.
- MEETONTRACK-20: Reconcile AI-generated call-map items when a final transcript replaces an
  erroneous live version: supersede unsupported generated items with provenance,
  preserve manual notes/status edits and retain an audit trail. Do not blindly
  delete the journal or infer that refreshing the transcript fixes old analysis.
- [x] MEETONTRACK-21 (documented in capture/README.md, closed 2026-11-14): Repair or document the local CLT 6.3.2 test-toolchain discovery failure
  (`cmath`, Testing framework and TestingInterop paths). The language acceptance
  script provides explicit process-local paths; do not change the system SDK
  or install another toolchain as part of an active-call repair.

## Existing UI accessibility warnings

- [x] MEETONTRACK-22 (shipped in v0.1.31, closed 2026-11-14): Verify the existing muted-text contrast and dialog content padding in
  `copilot/web/styles.css` with actual light/dark UI screenshots and computed
  styles. The Impeccable scan during removal of AI chat reset flagged these
  unrelated areas; they were not changed in that scoped task. Adjust verified
  failures without altering the recording or meeting-context workflows.
  The 2026-10-19 bounded detector pass also flagged 10px company/language controls
  and small functional labels. Include these in the same accessibility acceptance.

## Continuous recording meeting boundaries

- Completed and installed on Mac 2026-10-13: Start new meeting from now without
  restarting Capture. Persist independent logical meeting intervals over the
  original audio; isolate transcript, AI jobs/context, journal, screenshots,
  chat, reports and history. Prevent archive continuous-chain merging across
  explicit boundaries and keep recovery targeting the physical recording ID.
  Reviewed implementation and synthetic restart/routing tests:
  [2026-10-13 continuous meeting boundary specification](superpowers/specs/2026-10-13-continuous-meeting-boundary-design.md).
  [Implementation plan](superpowers/plans/2026-10-13-continuous-meeting-boundary.md).
  161 Python tests and browser cancellation/retry/conflict/history checks pass.
  Capture was not restarted. No actual boundary was applied to the owner's call.
- MEETONTRACK-24: Add bounded audio export for logical meeting intervals. Current history shows
  the original recording range; split-meeting external reports omit whole audio
  intentionally to prevent disclosure of adjacent meetings. Implement range
  export from original tracks, test exact bounds and report attachment isolation.

## Windows beta acceptance gaps

- [x] MEETONTRACK-120 (shipped in v0.1.20 / windows-v0.1.20, closed 2026-11-04): Windows never makes the PDF meeting report, so no report is emailed,
  uploaded or sent to Telegram (found by the 0.1.19 notes review). `archive.py` `_print_pdf`
  looks for Chrome only at its macOS path. Find Chrome or Edge on Windows (Program Files,
  LocalAppData, App Paths), print with the same headless flags, add a path-lookup test.
  The windows-v0.1.19 notes state the limit.
  Fixed on main 2026-11-04: Chrome then Edge at standard places and App Paths; without a PDF the report goes out
  as one HTML file with a visible, retried problem; Windows CI prints with Chrome and with Edge. Closes on release.
- MEETONTRACK-25: Keep the full Python suite platform-aware: three security tests currently
  assume POSIX mode 0600, and a recorder test assumes POSIX path spelling.
  Windows ACL checks must replace, not silently skip, the security assertions.
- MEETONTRACK-26: Optional screen OCR/active-tile detection requires Pillow and NumPy, not
  shipped in the minimal embedded Python package. Do not claim that feature
  works on Windows until dependencies and an actual UI test are included.
- MEETONTRACK-27: Add packaged-application audio and recognition-resume smoke testing to the
  release gate, in addition to native unit tests and installer fixture tests.
- MEETONTRACK-28: Verify extended real-call reconnects and report/PDF/delivery parity before
  promoting the unsigned Windows technical beta to a stable release.
- MEETONTRACK-29: Windows signed distribution and automatic-install acceptance remain future
  work; verify release notifications and manual update instructions now.
- [x] MEETONTRACK-65 (shipped; closed in Plane 2026-11-04): Upgrade can keep serving the previous version (found 2026-10-21 while fixing
  the macOS LaunchAgent restart race). `scripts/windows/install.ps1` never stops
  the running web server, and `meeting-copilot.ps1` reuses any healthy server on
  port 43121, so the old `versions\<old>\web\server.py` keeps running after an
  update until logoff. Its health check also accepts `ok: true` from an
  unrelated service. Proposed: stop only our own server (match the process
  command line to `MeetingCopilot\versions\*\web\server.py`), wait for the port
  to be free, start the new one, and require `service == 'meeting-copilot'`.

## Repository meeting history

Requested: after a meeting ends, identify the relevant selected GitHub/GitLab
repository and save a concise meeting history there.

Do not copy the same meeting to every active repository. The current fallback
scope means "search all selected repositories", not "publish to all". Some
meetings have no matching project alias; some projects map to multiple repos.

Acceptance criteria:

- MEETONTRACK-30: Use the meeting's explicit project/repository choice first. Automatic routing
  is allowed only for one unambiguous project and explicitly permitted private
  destination repositories. Otherwise show a pending routing choice.
- MEETONTRACK-31: Save a reviewed, project-specific brief under `docs/meetings/` with meeting ID,
  date, decisions, actions and links to the local full report. Never publish raw
  audio, screenshots, transcripts, chat, credentials or a report containing
  unrelated client details.
- Keep private deal economics out of repositories other than the allowlisted
  financial repositories. Do not infer or distribute private amounts.
- MEETONTRACK-33: Make writes idempotent by meeting ID, show per-repository status in meeting
  history, and verify the remote GitHub/GitLab revision after push. Never claim
  completion from local Git state alone.
- Owner confirmed on 2026-09-25: automatic writes are permitted only to
  verified private repositories for an unambiguous project; ambiguous meetings
  stay pending for selection. Recheck current GitHub/GitLab authentication rather
  than relying on the historical missing-credentials observation. Unattended
  publication remains off until private visibility and real push/readback pass.
- MEETONTRACK-35: Evaluate [Laya](https://github.com/NandhaKishorM/laya) as an optional local
  candidate scorer for one or more repos. It must not independently authorize
  publication: validate on labelled meeting-to-repo examples, calibrate the
  multilingual model, then apply the private-repo and ambiguity gates above.

## Google delivery

- [x] 2026-10-19: diagnosed the rejected attachment outside the Google CLI cwd;
  fixed attachment/upload subprocess cwd, installed the fix on Mac, and verified
  the owner-authorized resend through Gmail Sent and Inbox. Safe reason codes,
  durable delivery receipts and explicit per-channel retry controls are added.
  Do not backfill other historical reports without duplicate checks and approval.

- [x] 2026-10-19: added delivery settings, independent channel consent, named
  Google profile selection/connect/disconnect/check, SMTP/TLS, recipient and
  Drive folder controls. SMTP draft checks do not save consent or routing;
  account checks retain drafts. Local reports work without integrations. See
  [DELIVERY.md](DELIVERY.md) for tests and exact acceptance boundaries.

- [x] 2026-10-19 source implementation: import the user's Desktop OAuth JSON in
  Settings; protected OS store, native PKCE/loopback login, expected-account check,
  refresh, disconnect, Gmail/Drive delivery and read-only context adapters.
  No shared product Cloud project, external connector or profile registry required.
  Import/connect do not opt in to delivery or context search. See DELIVERY.md.
  Installed and read back on Mac; native Keychain JSON roundtrip passed with a
  disposable item. Settings reads no longer wait behind the archive delivery
  lock; edits return an actionable busy response. Concurrency regressions added.
- [ ] MEETONTRACK-36: Finish real new-account OAuth acceptance: use a user's own Desktop client
  to consent, check identity/scopes, refresh, send an authorized test report, upload
  to the chosen folder, search enabled sources and disconnect on clean Mac and
  Windows. Automated protocol tests and synthetic Chrome/API import do not prove
  provider consent or Windows DPAPI. Never bundle owner credentials.
- [ ] MEETONTRACK-37: Verify SMTP against an owner-approved test account and exercise native
  Keychain/Windows DPAPI credential roundtrips on both OSes. Current SMTP protocol
  and consent checks are automated; real SMTP delivery and Windows runtime are
  not established by those tests.
- [x] 2026-10-19: repaired Telegram interpreter selection and bundled hash-locked
  pure-Python Telethon dependencies for both packagers; Mac authorization checked
  without sending. Unknown outcomes no longer trigger an automatic duplicate.
- [ ] MEETONTRACK-38: Verify Telegram from both exact installed packages with explicit test-send
  authorization, including Windows dependency loading. Do not silently use another
  account/session or mark an unacknowledged report as sent.

The application retries unsent reports and shows recent failures in the UI.
Gmail/Drive use either the selected native own-client OAuth connection or a named,
identity-checked legacy wrapper; missing `gog` authorization is not a failure.
A completed report from 2026-09-25
was uploaded and delivered through this path, including Telegram and Drive
links. Automatic retries are limited to the most recent three days; older
pending reports need a duplicate check against Sent mail before any backfill.

## First-run acceptance gaps (feedback reviewed 2026-10-16)

These are product requirements derived from installation feedback and screenshots,
not reproduced runtime failures. Private chat messages and screenshots are not
stored in this repository. Verify the public installed package as well as source.

- [ ] MEETONTRACK-39: Simplify the first-run path in the native setup: explain the outcome,
  show only missing required steps, and move optional
  cloud providers, file locations and advanced choices into settings. Distinguish
  local transcription costs from optional AI-provider charges. Validate with a
  first-time user who has not received instructions from the developer.
  Owner rule 2026-10-21: the fewest clicks, no confirmations. A speech model the
  installer downloaded counts as chosen. Auto-record is on by default and lives in
  Settings. Interface language: confirmed at first launch, preselected Russian when macOS's
  first language is Russian and English otherwise, changeable in Settings (owner
  correction 2026-11-04; the web UI uses the same default until config.json has one). Never ask how to split speakers:
  label by channel, then use the existing live diarizer and post-call speaker naming.
- [ ] MEETONTRACK-67: One-time in-app showcase at first launch, before setup: what
  MeetOnTrack does differently (live answers from your files with sources, both sides
  recorded locally, your own AI). Scripted, synthetic, skippable, replayable from
  Settings. Separate from the short real test recording at the end of setup.
- [ ] MEETONTRACK-40: Make live meeting assistance reachable after setup. The reviewed capture
  screen has live transcription disabled and a separate final transcription model;
  explain this distinction and make the required live path explicit. After either
  completion or "Later", open a clear status/start screen with the exact remaining
  prerequisite and a working action, rather than leaving the app undiscoverable.
- [ ] MEETONTRACK-41: Unify MeetOnTrack branding across the shipped native app, menu-bar icon,
  language picker, menu actions, settings and web assistant. Review all installed
  entry points. On 2026-10-19 Swift UI/branding tests and Windows UI source use
  MeetOnTrack; the installed Mac display name was verified. Old upstream names
  remain only in compatibility identifiers/paths and mandatory attribution, not
  product labels. Windows installed UI/icon acceptance is still unverified.
  Use plain location labels such as "top menu bar on your Mac" and expose a clear
  action to open the assistant, including when the menu bar is crowded.
  2026-10-19: M-and-dot icon built and installed on Mac; owner confirmed Dock
  and menu-bar icons changed. Mac bundle and native views share one renderer;
  legacy icon entry point delegates to it. Windows generator changed in the
  native capture repository, but real Windows build/tray/taskbar acceptance and
  both updated public packages are distributed as 0.1.10. Real Windows
  tray/taskbar acceptance is still open; hosted native/package checks passed.
- [ ] MEETONTRACK-42: Add a discoverable context-connection walkthrough: show supported sources,
  connected/searchable status and a sample grounded answer. Explain repositories,
  local documents and Google sources individually; do not imply that spreadsheet
  or document ingestion exists merely because repository search works.
- [ ] MEETONTRACK-43: Complete release acceptance for connected sources (`docs/CONTEXT_SOURCES.md`):
  folder/Drive implementation and synthetic API/LLM/handler regressions are in source;
  verify native folder selection on Windows and rendered controls in Mike's Chrome,
  then include them in the tested public package. Later Mac Chrome checks do not
  substitute for Windows selection or clean installed-package acceptance.
- [ ] MEETONTRACK-44: Extend folder retrieval beyond UTF-8 text/CSV/code to PDF and Office documents
  with bounded, read-only extractors (OfficeCLI for supported Office operations).
  Keep formats explicit in `getting-started.js`; never imply binary ingestion works
  because a directory can be connected. Add cancellation for slow network mounts
  before claiming the cooperative search time budget is a hard deadline.
- [ ] MEETONTRACK-45: Check installed models and actual provider readiness before requesting
  downloads or reporting "ready". An executable/version response alone does not
  prove successful authenticated inference or available quota. Show download size,
  disk use and reusable-model compatibility; offer a short functional check.
- [ ] MEETONTRACK-46: Expose AI authentication, quota and provider failures in the main assistant
  with a recovery action, while keeping capture state independent. Test missing
  subscription, expired authentication, exhausted quota and network failures;
  preserve queued work and prevent a silently empty assistant.
- [ ] MEETONTRACK-47: Add packaged recording-state regression tests for repeated Start clicks,
  actual audio progress, prolonged silence and end-of-call detection. Feedback
  describes an older upstream recording-silence incident, not a verified failure
  of this build. Require idempotent Start, visible failure/health feedback, bounded
  resource growth and recovery without discarding valid quiet meeting intervals.
- [ ] MEETONTRACK-48: Test packaged Mac and Windows capture with wired/Bluetooth headphones,
  reconnects, and input/output device switching during a call. Verify both local
  and remote audio tracks plus transcription continuity; one successful personal
  call is not evidence for every supported device transition.
- [ ] MEETONTRACK-49: Verify the end-user installer and documented first-run path from launch
  through context selection, recording and a useful answer. Evaluate a direct
  downloadable installer after packaging/signing acceptance. Website placement
  and promotional demos belong to the website backlog, not this release gate.

## AI provider layer: Codex review round 5 leftovers (2026-10-20, P2)

- [x] MEETONTRACK-50 (shipped in v0.1.31, closed 2026-11-14): Ollama live chat pins the whole first prompt (transcript, question,
  excerpts) as the system message, so trimming cannot reclaim it and valid
  continuations are rejected on small contexts (`copilot/web/ai_providers.py`
  ~603). Split immutable session rules from meeting content; let old
  snapshots be trimmed.
- [x] MEETONTRACK-51 (shipped in v0.1.31, closed 2026-11-14): `live_translation.py` ~84: a status change to `needs_choice` /
  `unavailable` does not bump `revision`, so `AnnotationCache.snapshot()`
  keeps serving the old empty `translation_state`. Bump revision on status
  change.
- [x] MEETONTRACK-52 (shipped in v0.1.31, closed 2026-11-14): `live_translation.py` ~77: an English/Russian/undetected segment clears
  `needs_choice` while foreign segments still wait for a translation choice.
  Keep the status while unresolved jobs need a choice.

## Live translation: no-op "EN:" lines on Russian speech (found 2026-10-21)

- [x] MEETONTRACK-64 (shipped in v0.1.31, closed 2026-11-14): Short Russian phrases are misdetected by `detect-speech-language` as
  `bg`/`kk` with confidence 1.0, so `live_translation.py` `_work` sends them for
  translation; the prompt says "keep Russian words as Russian", the model returns
  the Russian text unchanged, and the segment gets `translation_en` equal to its
  own text. The UI and the report (`archive.py` ~1751) then show a duplicate
  "EN:" line. Seen on meeting 51FE8DC8 (2026-10-20): 4 such segments. Proposed:
  store no translation when the result equals the source text (case/space
  normalized), and consider skipping Cyrillic-only text detected as bg/kk/uk
  when the meeting language is Russian. Since 2026-10-21 `sync_transcript` keeps
  archived translations across restarts, so previously stored no-op lines stay
  until the text changes or a cleanup pass drops them.
