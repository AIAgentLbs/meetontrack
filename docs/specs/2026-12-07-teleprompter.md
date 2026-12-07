# Teleprompter mode: architecture (2026-12-07, v2)

Status: proposal, not started. Tracker: MEETONTRACK-234. Related: MEETONTRACK-195
(slow live hints), MEETONTRACK-150 (review checklists per call type),
MEETONTRACK-197 (who is on the call). Inputs: the owner's request, a map of the
live-call code, a market scan (kept in the private website repository), a
brainstorm with Claude Fable 5.2, and latency measurements on the owner's Mac.

v2 (owner, 2026-12-07): every phrase is **generated** live from the current call
and the general context. v1's pre-compiled phrase bank with local selection is
dropped.

## The request

A third live surface next to the Board and the Transcript. During the call it
shows short, literal phrases to say now, not a script: a good seller listens
more than talks. Phrases follow the call's priorities, what is being discussed,
and whether the conversation is stuck, drifting, going well or somewhere
unexpected. It also decides which context matters at the moment.

## Where the 160 s went (measured 2026-12-07)

197 live-analysis runs in the owner's Codex logs (gpt-6.2-sol, medium effort,
priority tier):

- The model is not the bottleneck: one analysis took 14 s median, 32 s p90,
  with one tool call (a repository read) median.
- Runs came every 1-5 minutes: the app starts the analysis at most every 90 s
  (15 s only when the other side's line ends with "?"), one at a time, shared
  with the user's own questions, after two planner calls that pick search words.
- Every run resumes the same thread, so the input grows through the call: 43k
  tokens at the start of a call, 263k at its end. Each later run re-reads the
  whole call.

Benchmarks on the same Mac, same model, low effort, a 13 KB prompt (goal,
CRM and document excerpts, last exchange) asking for one phrase:

| Path | Time to the phrase |
|---|---|
| `codex exec` per request (a new process) | 6.2-6.3 s, of which about 6 s is process start: a one-word answer takes as long |
| `codex app-server`, warm thread, first request with the full context | first token 4.1 s, done 4.7 s |
| `codex app-server`, same thread, next requests (only the new lines) | first token 1.1-1.2 s, done 1.5-1.7 s |

So a generated phrase with full context in about 1.5 s is reachable with the
owner's own provider and model, without a second model.

## Market

Contact-center tools (Balto, Dialpad, Verint, Observe.AI) and sales tools
(Avoma, Kaia, Trellus) mostly show cards written in advance and fired by
keywords. Gong alerts live on behaviour (let the prospect talk) and has a live
tips beta for Zoom. Literal phrases are rare. Interview copilots generate whole
answers and draw complaints about lag and irrelevance. Nobody documents
detecting a stuck, drifting or unexpected conversation; per-call goals and the
user's own context live are almost absent. The difference to build: generated
phrases grounded in the call's goals, the user's documents, CRM and past calls,
fast, local by default except the AI the user chose.

## Architecture

### 1. One warm AI session per call

- At call start (memo bound, or the recording started) the server opens a
  long-lived session with the chosen provider (Codex: `codex app-server`
  thread; Claude Code: a persistent `stream-json` input session; Ollama:
  HTTP with keep-alive) and sends the **context pack** as the first message.
  This takes about 4-5 s and happens while greetings are exchanged.
- Each teleprompter request then sends only what changed: new final transcript
  lines since the last request, the state cues (below) and the trigger. The
  provider's prompt cache keeps the pack and earlier lines; the phrase arrives
  in about 1.5 s, streamed.
- The session has no tools on this path (no repository reads, no web) and runs
  at low reasoning effort. Its own worker: never queued behind the analysis or
  the user's chat.
- Double buffer: when the pack changes materially, or the thread passes a size
  limit (for example 60k tokens), a fresh session is warmed in the background
  with the updated pack and a summary of the call so far, then swapped in.
- A provider without a long-lived mode falls back to one process per request;
  the app measures the latency at call start and says so.

### 2. Context manager (the slow lane, in the background)

Decides what context matters now and keeps the pack current:

- **At call start**: the memo's goal, its questions and risks turned into 3-5
  outcomes (`must`/`nice`, a done-criterion), what the user may commit to
  (can-offer list), the attendees' CRM records and last contact, the most
  relevant document excerpts, and the style of the user's own past calls.
- **During the call** (every 60-90 s and on a new topic): the existing analysis
  with its planners finds documents, mail and CRM facts for the topics now
  discussed and for questions the other side raised; the new excerpts go into
  the session as a context update (small) or into the next pack (large).
- **Rolling call state**: outcomes covered and open, facts learned (numbers,
  dates, names, commitments), objections heard, open threads. Kept by the
  analysis and sent with each request in a few lines.

### 3. Triggers

- End of their turn: 500-700 ms of silence on the system channel after their
  speech (a detector separate from the 2 s block rule). Not only questions.
- Speculative: once their turn has run about 6 s and the intent is stable, a
  request on the partial text; refreshed at the end of the turn, shown only if
  still valid. The user reads while listening.
- A signal (below), and the user's hotkey ("what now", "I'm stuck").
- Never while the user speaks; at most one unprompted phrase per 45 s (their
  direct questions are exempt).

### 4. What the model decides, and what code decides

The model writes the phrase and judges the conversation: each answer carries
`state` (on track, stuck, drifting, unexpected turn, opportunity, wrap-up) and
the outcome it serves. Code supplies cues it can measure exactly and the model
cannot: talk share of the last 3 and 10 minutes, the user's current monologue
length, silences, minutes left in the calendar slot, minutes since an outcome
last moved. Code also filters: a `state` other than on track needs a matching
cue (for example "stuck" needs no outcome progress for 4+ minutes), with a
5-minute cooldown per state, so one noisy judgement does not flip the screen.

### 5. Output contract and grounding

`{move: ask|answer|bridge|redirect|summarize|close|pause, say (<= 15 words),
cue (<= 5 words), why (<= 6 words), state, outcome, source, show: true|false}`.
`show: false` is the right answer most of the time ("listen"). A deterministic
check requires every number, price and date in `say` to appear in the pack, the
transcript or a cited excerpt; otherwise the phrase becomes "Уточню и пришлю
письменно". Commitments come only from the can-offer list. The prompt asks for
one question at a time (the benchmark phrases bundled three).

### 6. Pacing: listen more than talk

- Empty by default: nothing while the user speaks, nothing while outcomes
  progress and the user's talk share is under 40%.
- Monologue guard: after 45 s of the user talking, or over 60% talk share in
  3 minutes, only "Пауза. Вопрос."
- One clause, spoken register, 2-3 key words in bold. A phrase stays until the
  user's next turn ends, 40 s at most; never replaced within 3 s of appearing;
  the slot goes blank on any failure so a stale phrase never shows.
- Modes: **Prompter** (the phrase, default as asked) and **Navigator** (the
  outcome and a 3-5 word cue; the phrase on a hotkey).

### 7. Transport to the screen

An in-memory event bus and Server-Sent Events for the Call view instead of the
2.5 s poll, so a streamed phrase appears word by word. First surface: the
existing `#call-slot` (larger, with the "why" chip). Then a floating window on
the Mac under the camera, excluded from screen sharing.

### 8. Latency budget

| Step | Time |
|---|---|
| End-of-turn detection | 0.5-0.7 s |
| Final ASR of the last words | 0.2-1 s |
| Request with the new lines to the warm session | first token about 1.1 s, phrase about 1.5 s (measured, Codex) |
| Push to the screen | < 0.1 s |
| **End of their turn to the phrase** | **about 2.5-3.5 s**; with the speculative request, often at the end of their turn |

Against today: 45-380 s, median about 160 s.

### 9. Learning

Used, paraphrased or ignored (the user's next turn compared with the phrase);
after the call the report shows prompts shown and used and the talk ratio;
reviewed calls and the owner's corrections improve the prompts and playbooks
per call type (MEETONTRACK-150).

## Privacy

During the call the chosen AI receives the context pack once, then each new
transcript line as it is said. This is more than today (excerpts every few
minutes). The Call view shows that the teleprompter is on; a per-call switch
turns it off. Audio never leaves the device unless a cloud speech engine is
chosen.

## Decisions for the owner

1. **Reasoning effort for live tasks.** The provider and model stay the user's
   one choice. The teleprompter runs at low effort (the measurement above);
   medium adds about 2-3 s. Accept "live tasks use low effort of the chosen
   model", or make it a setting.
2. **Default mode**: Prompter (as asked) with Navigator as a switch.
3. **Codex app-server is marked experimental** in codex 0.172. Accept it as the
   Codex transport (falls back to one process per request if it breaks).

## First slice (1-2 weeks)

1. Warm session adapter for Codex (`app-server`), with the per-request
   fallback; latency logged per request.
2. Context pack at call start from the memo, CRM and attendees; outcomes and
   can-offer list from the memo.
3. End-of-turn detector on the system channel; request with the new lines;
   streamed phrase in `#call-slot` over SSE; pacing and grounding rules.
4. Their direct questions answered first (replaces the slow reply path of
   MEETONTRACK-195 part 3).
5. Replay harness: recorded calls fed with their original timing, every
   phrase and latency logged, for the owner to mark useful or not.

Then: states and cues, the floating window, Claude Code and Ollama warm
adapters, the learning loop.

## Evaluation

Replay of 5-10 recorded calls; the owner marks "wanted a prompt here" and
judges each phrase. Metrics: useful-phrase share >= 60%, recall of marked
moments, prompts per 10 minutes (<= 4), latency p50 and p95 from the end of
their turn, grounding (every number matches a source), false state alarms per
30 minutes. An AI judge records its model beside each verdict.

## Risks

- Invented facts, prices and promises: the grounding check and the can-offer
  list.
- The other side notices reading: pacing, camera placement, Navigator mode.
- Over-reliance: frequency caps, the post-call summary, a blank slot on failure.
- `codex app-server` is experimental; the per-request fallback keeps it working
  at about 6 s.
- RU/EN code-switching ASR errors: CRM names as vocabulary hints; requests only
  on final text, except the speculative one, which is re-checked.
