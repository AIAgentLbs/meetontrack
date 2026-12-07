# Teleprompter mode: architecture (2026-12-07)

Status: proposal, not started. Tracker: MEETONTRACK-234. Related: MEETONTRACK-195 (slow live hints), MEETONTRACK-150
(review checklists per call type), MEETONTRACK-197 (who is on the call).
Inputs: the owner's request, a map of the live-call code, a market scan (kept in
the private website repository), and a brainstorm with Claude Fable 5.2.

## The request

A third live surface next to the Board and the Transcript. During the call it
shows short, literal phrases to say now, not a script: a good seller listens
more than talks. Phrases follow the call's priorities, what is being discussed,
and whether the conversation is stuck, drifting, going well or somewhere
unexpected. It also decides which context matters at the moment.

## Why the current live hints cannot become this

- One analysis task makes every live hint, at most every 90 s (15 s with a
  pending question), with two planner calls (up to 30 s each) before the answer.
  On a real call, replies to the other side's questions came 45-380 s late,
  median about 160 s (MEETONTRACK-195).
- Every AI call spawns a CLI process; nothing streams. The UI polls every 2.5 s,
  the server re-reads the live file every second, live blocks end after about
  2 s without a word. That is 3-5.5 s of plumbing before any model runs.
- The memo has order but no priorities, no outcomes and no done-criteria.
- The Call view already has the right slot (`#call-slot`, one "say this now"
  line with a ranking in `call.js` `hintCandidates`/`pickHint`).

## Market

Contact-center tools (Balto, Dialpad, Verint, Observe.AI) and sales tools
(Avoma, Kaia, Trellus) mostly show cards written in advance and fired by
keywords. Gong alerts live on behaviour (let the prospect talk), not wording. Literal phrases are rare. Interview copilots generate whole answers
and draw complaints about lag and irrelevance. Nobody documents detecting a
stuck, drifting or unexpected conversation; per-call goals and the user's own
context live are almost absent. No vendor publishes latency. This is where
MeetOnTrack can be different: per-call outcomes, the user's own documents, CRM
and past calls, local by default.

## Architecture

### 1. Before the call: compile, do not improvise

When the memo is bound (at the latest at call start), the chosen AI compiles:

- **Outcomes**: 3-5 per call, each `must` or `nice`, with a done-criterion and
  a share of the time. This replaces "order is priority" in the memo.
- **Phrase bank**: 60-120 short phrases in the call's language(s): 2-3 wordings
  per open question, grounded answers to the 10-20 most likely questions and
  objections (each with its source snippet), bridges back to each outcome,
  summaries, next-step asks, clarifying questions for surprises. Wording follows
  the user's own past transcripts.
- **Can-offer list**: what the user may commit to (from the memo or a playbook).
  Live phrases never promise anything outside it.
- **Local index**: BM25 (plus local embeddings if the owner accepts them, see
  Decisions) over the memo sources, CRM records of the attendees and past calls
  with them. Built once, queried in under 100 ms.

Playbooks per call type (discovery, demo, follow-up; MEETONTRACK-150) give the
outcome skeleton; users can add their own.

### 2. During the call: select first, generate only on a miss

- **Event bus instead of polling**: live segments (provisional and final) go
  through an in-memory bus; the UI gets them and every teleprompter change over
  Server-Sent Events.
- **End-of-turn detector** on the system channel: 500-700 ms of silence after
  their speech, separate from the 2 s block rule.
- **Turn understanding**: each of their turns gets an act (question, objection,
  pain, buying signal, stall, small talk) and a slot (price, timeline,
  authority, competitor, security, ...) from a small local classifier
  (prototypes over a bilingual lexicon, embeddings later). Final text only.
- **Selection**: act + slot + the outcome tracker pick a bank phrase or a fact
  card in under 100 ms, while they are still talking once the intent is stable
  (about 6 s into their turn), so the user reads while listening.
- **Generation fallback**: on a bank miss for a direct question or an
  unexpected turn, one call to the chosen AI with the stable prefix (outcomes,
  can-offer list) plus their last turn, about 200 words of state and the
  retrieved snippets, streamed. Until it arrives the slot shows a banked
  clarifying question ("Расскажите, что изменилось?").
- **Slow lane** (the existing analysis, kept): plan updates, fact checks,
  Google and local search with planners, re-compiling part of the bank when a
  new topic appears. Never on the hot path.

### 3. Conversation state and signals

Detection keys on plan progress and extracted slots, not on topic similarity
of noisy ASR. Rules for all signals: final segments only, two or more
independent kinds of evidence, hysteresis, a 5-minute cooldown per signal,
tuned on replay to at most one false alarm per 30 minutes. A signal shows as a
quiet chip; the phrase changes only at a turn boundary.

| Signal | Fires when | Shows |
|---|---|---|
| Stuck | no outcome progress and no new slot (number, date, name, commitment) for 4+ min, plus one of: the same objection twice, their last four turns under 12 words median, two silences over 4 s after the user spoke | a short summary and an open question, or a next-step ask |
| Drift | 3+ min off every outcome, and less than 4 min left per open must-outcome; not in the first 3-5 min, not while they describe their pain | a bridge to the top open outcome |
| Unexpected turn | bank miss, and a new entity or a contradiction of a memo assumption ("budget frozen", "we signed with X"); confirmed by one AI call | a clarifying question at once, then a re-planned phrase |
| Opportunity | budget, timeline, decision-maker, quantified pain, "how would this work for us" (bilingual lexicon plus prototypes) | one deepening question, or the close on a buying signal |
| Wrap-up | less than 5 min left in the calendar slot and no next step agreed | the next-step ask |

### 4. Pacing: listen more than talk

- Empty by default: nothing in the first 2 minutes, nothing while the user
  speaks, nothing while outcomes progress and the user's talk share is under 40%.
- At most one unprompted phrase per 45 s and on no more than about 30% of the
  user's turns; their direct questions are exempt.
- Monologue guard: after 45 s of the user talking, or over 60% talk share in
  3 minutes, only "Пауза. Вопрос."
- At most 12 words, one clause, spoken register, 2-3 key words in bold. Answers
  are fact cards ("3 недели · пилот · 2 инженера"), not sentences.
- A phrase stays until the user's next turn ends, 40 s at most; it fades, is
  never replaced within 3 s of appearing, and the slot goes blank on any
  pipeline failure so a stale phrase never shows.
- Display modes: **Prompter** (the literal phrase) and **Navigator** (the
  current outcome plus a 3-5 word cue, the phrase on a hotkey). Hotkeys: what
  now, dismiss, I'm stuck.

### 5. Surfaces

- First: the existing `#call-slot`, larger, with the "why" chip.
- Then: a separate floating window on the Mac (always on top, directly under
  the camera, one line, no animation), excluded from screen sharing so it never
  shows when the user shares the screen. Windows later.

### 6. Output contract

`{move: ask|answer|bridge|redirect|summarize|close|pause, say (<= 12 words),
cue (<= 5 words), why (<= 6 words), outcome, signal, source, ttl_s}`.
A deterministic check requires every number, price and date in `say` to appear
in its `source` snippet; otherwise the phrase becomes "Уточню и пришлю
письменно". Commitments come only from the can-offer list.

### 7. Latency budget (estimates until the replay harness measures them)

| Step | Time |
|---|---|
| End-of-turn detection | 0.5-0.7 s |
| ASR finalising the last words | 0.2-1 s |
| State, classification, retrieval | 20-80 ms |
| UI push over SSE | < 50 ms |
| Bank hit, total | 0.7-1.2 s after they stop, or shown during their turn |
| Generated via API with prompt cache, streamed | 1.5-3 s (p95 about 3 s+) |
| Generated via a warm CLI session | 3-6 s |
| Generated with a CLI process per call | 5-15 s: not usable |

### 8. Learning

- Used, paraphrased or ignored: the user's next microphone turn is compared
  with the phrase.
- After the call the report shows prompts shown and used, and the talk ratio.
- Reviewed calls (the call-review base) and the owner's corrections improve the
  playbooks and the bank wording.

## Privacy

The bank path is local: the transcript stays on the device. The generation
fallback sends one of their turns plus about 200 words of state and the
retrieved snippets to the chosen AI, not a continuous tail. A per-call "local
only" switch turns generation off; an indicator shows when a cloud call ran.

## Decisions for the owner

1. **Provider rule.** Keep "one AI choice for every task": the chosen AI
   compiles before the call and handles the rare fallback over its fastest
   transport. The app measures its p50 at call start; above 3 s, answers stay
   fact cards. No "fast model" exception unless generated answers under 2 s on
   a CLI provider are required.
2. **Local embeddings** on the hot path: treat the embedding model like the
   speech model (infrastructure, chosen in settings), or stay with BM25 and a
   lexicon only.
3. **Default mode**: Prompter (literal phrase, as asked) or Navigator (cue,
   phrase on hotkey, less reading off the screen).

## First slice (1-2 weeks)

1. Event bus and SSE for the Call view.
2. Pre-call compile of outcomes, bank and can-offer list for one call type.
3. Their direct question -> bank or local index -> fact card in `#call-slot`
   (replaces the slow reply path of MEETONTRACK-195 part 3).
4. When their turn ran over 20 s and nothing is pending: the next open
   outcome's question.
5. The "what now" hotkey.
6. Replay harness and a latency log.

Not in the slice: signals, the floating window, the learning loop.

## Evaluation

- **Replay harness**: stored live segments with their original timestamps
  through the pipeline at 1x and 10x; every trigger, signal, phrase and latency
  logged.
- **Labels**: the owner marks "wanted a prompt here" and signal moments on 5-10
  recorded calls.
- **Metrics**: useful-prompt precision >= 60% on blind review, recall of the
  labelled moments, false alarms per 30 min per signal, prompts per 10 min
  (<= 4), latency p50 and p95, bank hit rate, grounding (every number matches
  its source), and similarity between the phrase and what the user actually
  said within 60 s on good calls. An AI judge records its model beside each
  verdict.

## Risks

- Invented facts, prices and promises: the grounding check and the can-offer
  list above.
- The other side notices reading: gaze shifts and delayed answers; the pacing
  rules, the camera placement and Navigator mode are the mitigation.
- Over-reliance: frequency caps, the post-call prompt summary, a blank slot on
  failure.
- RU/EN code-switching ASR errors: names from the CRM as vocabulary hints;
  never trigger on provisional text.
