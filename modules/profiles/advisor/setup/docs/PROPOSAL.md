---
type: proposal
title: Advisor module (Brain and Observer) - first proposal
description: How to semi-automate the owner's decisions (Brain) and information intake (Observer)
updated: 2026-12-14
---

# Advisor module: Brain + Observer

Originally a separate private project (SocratexBrain), now the optional `advisor` module of SocratexAI (`modules/profiles/advisor/`). Generic tools live in `setup/`, the owner's data and principles in a profile folder (`SocratexDev/`). SocratexAI may later get a thin hook that calls the decider.

## Problem

- Claude keeps asking the owner for decisions that follow his own stable principles.
- Information from Teams arrives by hand (copy, export) and AI finds out late.
- Goal: fewer interruptions, faster reaction, same quality of decisions.

## Part 1: Brain (decision model)

### Data (measured 2026-12-14)

- Session archive `~/.claude/projects`: 35 projects, 1113 session files, 1.7 GB, since 2026-10-27 (about 7 weeks).
- Enough for a first principles list. Not enough for statistics per topic; expect many "n=1-3" principles at first.

### Pipeline (cheap first, expensive last)

1. Extract (script, no LLM): scan the session files and pull out only decision events:
   - question Claude asked (AskUserQuestion options included) and the owner's answer
   - owner corrections ("no", "stop", "not like that", interrupts)
   - owner redirects of approach (problem first, borrow before inventing, and so on)
   Output: local `data/decisions.jsonl`, never committed (raw text may hold company data).
2. Classify (haiku): tag each event with topic (architecture, process, scope, tooling, communication, risk), the chosen option, and the stated or implied reason.
3. Synthesize (opus, once, then incrementally): cluster tags into principles.
   Each principle has: statement, scope (global or per domain), evidence count, counter-examples, confidence.
   Output: `principles.md`, general wording only, no company names, no secrets. This file is the only thing committed besides code.
4. Decider role (agent definition, read-only): input is a question and its options; output is:
   - principles that apply (with ids)
   - predicted choice, confidence, and why
   - what would flip the answer (the counter-example that matters)
   - it never decides; it explains how the owner would likely decide.

### Use in a session

- Before `AskUserQuestion`, the router calls the decider with the question and options.
- Reply to the owner: the question, plus one line "Brain says: X (confidence), because Y". The owner still answers.
- Later, optional autonomy ladder (owner opts in per level):
  - L0 advise only (start here)
  - L1 pre-select the predicted option as the recommended default
  - L2 proceed alone when the action is reversible, low risk and confidence is high; report afterwards

### Self-improvement loop

- Every time the owner answers a question the decider saw, log prediction vs actual (`data/outcomes.jsonl`).
- Weekly job: hit rate overall and per topic; every miss becomes a candidate edit to a principle (add counter-example, narrow scope, lower confidence).
- Candidate edits are shown to the owner in one form and applied only on his yes (same pattern as skill-reflect).

### Cross-check with GPT's diagram (2026-12-14)

Same loop as above: decision required -> Brain -> predicted decision + rationale/trade-offs + uncertainty -> human approval -> feedback registry -> pattern extraction (with historical conversations) -> principles -> back to Brain.

Mapping:
- Predicted decision, rationale, trade-offs = decider output.
- Feedback registry = `data/outcomes.jsonl`.
- Pattern extraction = synthesize step; historical conversations = extract step.

Two things taken from it:
- Uncertainty is its own output, not just a number. Low confidence or a missing principle means "ask the owner, no prediction", and that gap is logged as a candidate principle.
- Approval is feedback too: a confirmed prediction raises confidence, not only a miss changes anything.

### Risks

- Echo chamber: the model reinforces past habits, including bad ones. Mitigation: counter-examples are first-class, a "drift review" each month, and the decider must name the strongest argument against its prediction.
- Corrected-once is not a principle: require evidence count of at least 2 before a principle is "active"; single events stay "candidate".
- Privacy: raw data local only and gitignored; principles abstracted before commit.
- Context drift: principles carry a "last confirmed" date; stale ones decay.

## Part 2: Observer (information intake)

### Shape

```
Teams (wrapper + injected JS)  ->  dump to folders (per chat, per meeting, raw + text)
        |
cron/systemd timer, every 15 min  ->  crawler: hash new or changed files
        |
cheap triage (haiku): relevant? which ticket/spec/decision does it touch?
        |
event written to inbox + AI trigger: "information X appeared, see path"
        |
notification to phone (only when triage says it matters)
```

- Crawler is deterministic (file hashes, state file); the LLM only sees new content.
- Events are attached to the ticket memory (`local/tickets/<TICKET>/`) when a ticket id is found.
- Observer proposes, never sends: no replies, no Jira writes without the owner.

### Phone notification: recommendation

- Idea was GPT on the private account. Concern: company chat content would leave the company context into a private account. That is a policy risk, not only a technical one.
- Recommended: send only a neutral ping ("3 new items, 1 important", no content) through ntfy or a Telegram bot. Content stays on the machine and is read there.
- If GPT is still wanted: feed it the neutral summary only, never raw chat text.
- Owner should check company policy on automated export of Teams content before this runs unattended.

### Fragility

- The injected JS depends on the Teams web DOM, which changes without warning. Needs a health check (no new data for N hours on a busy chat = alarm) and selectors in one config file.

## More automation (ranked by value for effort)

1. Meeting to action items: transcript to decisions, tasks and spec deltas as drafts (Jira text, SPEC update). Owner approves.
2. Morning digest: what changed overnight per ticket, from Observer events.
3. Contradiction watch: new information that conflicts with a recorded decision or spec gets flagged with both sides.
4. Draft replies in the owner's style (Brain principles plus a style profile). Drafts only.
5. Decision log as a by-product: every decision (with reason) saved automatically where specs live, so the archive improves itself.
6. PR and CI triage summary: what needs the owner, what is noise.
7. Question batching: Claude collects open questions during long work and asks them once, pre-answered by the decider.

## Phases

1. Extractor plus decision events file; read a sample by hand to check the signal. (small)
2. First `principles.md` and the decider agent, advisory only (L0). (medium)
3. Outcome logging and weekly review loop. (small)
4. Observer: crawler on the existing Teams dumps, inbox events, neutral phone ping. (medium)
5. Triage plus ticket attachment, morning digest. (medium)
6. Autonomy ladder L1/L2 once hit rate justifies it (suggested bar: 85% on a topic over at least 20 decisions).

## Open decisions (recommended default first)

1. Phone channel: ntfy with neutral ping (default) / Telegram bot / GPT private.
2. Autonomy: stay at L0 until the numbers exist (default) / L1 from the start.
3. Language of `principles.md`: English (default, matches repo rule) / Polish.
4. Where the hook lives: thin rule in SocratexAI that calls the Brain decider (default) / full copy in SocratexAI (originally rejected as private; since the module move, the profile data stays gitignored instead).
5. Start with Brain (default, no external dependency) / start with Observer.

## Decisions taken (2026-12-14, with the owner)

1. Order: Brain first, Observer after the decider works.
2. Archive scope: all projects, processed locally. Raw events stay in gitignored `data/`; only abstract principles are committed.
3. Extra sources are added later without rework: copy sessions from another device or account into `data/sources/<name>/` (or drop export zips in Downloads) and rerun the extractor; sessions are deduplicated by session id.
4. Eval set: the last 14 days of decisions are held out (`split: eval`); principles are built from older events only.
5. Autonomy: L0, advise only.
6. Final product (how the owner sees it): one line appended to the end of every Claude question, in the form `SocratexBrain: let's do A because B` (confidence and the strongest counter-argument stay in the longer decider output, shown on request).

## Step-by-step data intake and rule tuning (2026-12-14, owner request)
- Data comes in batches: `tools/ingest.py --source NAME --device ID` (device is a free label such as laptop or account2). Only sessions not seen before are taken (dedupe by session id).
- `data/ingest_ledger.json` records every batch: id, source, device, dates, counts, state (pending-eval, promoted).
- Loop: a new batch is first a blind test of the current rule version, then `ingest.py promote --batch bNNN` moves it to training, then the next rule version is proposed. The 14-day holdout never gets promoted.
- `RULE.json` holds versioned rule parameters and a score history per batch; `tools/score_rule.py` scores a version on eval predictions.
- Rule v0 = Recommended by default, principles override only with high confidence in product-code and process, never in tooling. It equals the baseline for now (50 of 67 vs 51 of 67); it improves only as batches add evidence.
- `extract_decisions.py` refuses to run once a ledger exists (use `--force` to overwrite; that drops batch and device fields).
