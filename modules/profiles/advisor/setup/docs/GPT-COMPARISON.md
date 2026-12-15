---
type: comparison
title: GPT's description vs docs/PROPOSAL.md
description: What GPT's write-up adds, what we already have, what we reject
updated: 2026-12-14
---

# GPT write-up vs our proposal

Source: the owner's paste of a GPT answer (2026-12-14). Verdict per item: adopt, have, or reject.

## Brain

| Topic | GPT | Our proposal | Verdict |
|-------|-----|--------------|---------|
| Core loop | decision, prediction, rationale, uncertainty, approval, feedback, extraction | same | have |
| Descriptive vs normative model | keep apart how the owner decides vs how he wants to decide; add `BIASES` | not separated (only an "echo chamber" risk) | adopt: principles get a `kind` (descriptive or normative), plus a biases list |
| Feedback | approve, correct, reject | hit or miss | adopt: three outcomes, correction text is the richest signal |
| Output | decision, alignment, rationale, conflicting principle, status | prediction, confidence, why, what flips it | adopt: add the conflicting principle |
| Success metric | agreement with the owner's independent decisions on unseen problems | 85% per topic over 20+ decisions | adopt both: a held-out eval set (`EVALS`) is the honest test |
| File layout | 9 files, decisions and feedback inside the repo | principles plus gitignored `data/` | partly: see below |
| Extraction from the archive | not done yet, rules come from part of the history | extractor design with cheap tiers | have (ours is the real plan) |
| Autonomy ladder, evidence threshold, counter-examples, decay | missing | present | keep ours |

### File layout decision

- Adopt: `PRINCIPLES.json` (source of truth, scripts update evidence counts; `principles.md` becomes generated), `BIASES.json`, `EVALS.json`, `AGENT.md` (the decider role).
- Merge into principles: `HEURISTICS`, `PREFERENCES`, `TRADEOFFS` (a principle already has a heuristic; tensions are a field). Split later only if the file gets too big.
- `DECISIONS.jsonl` and `FEEDBACK.jsonl` stay in gitignored `data/`: raw text can hold company data, even in a private repo.

## Observer

| Topic | GPT | Our proposal | Verdict |
|-------|-----|--------------|---------|
| Pipeline | collect, detect change, analyze, registries, notify | crawler, triage, inbox, ping | have |
| Event types and reactions | table: decision, requirement change, contradiction, task, priority, question, noise | triage "relevant or not" only | adopt: use the table as the triage classes |
| Provenance | every fact links to its source | not stated | adopt |
| File watcher instead of 15-minute poll | yes, for local files | timer | adopt: inotify watcher with a slow timer as a safety net |
| Microsoft Graph (change notifications, transcripts) | suggested | injected JS | note: Graph is sturdier but needs tenant permission (likely admin consent); keep JS as fallback, ask IT before relying on it |
| Private AI risk | flagged | flagged, neutral ping via ntfy | have |
| GPT push triggers | not confirmed for custom scripts | not used | agree: unconfirmed, do not depend on it |

## Ecosystem map

Observer (perception), documents (declarative memory), Brain (reasoning and preferences), SocratexAI (execution), Nexus (attention routing), owner (control).
- Adopt as vocabulary in the index.
- Nexus is only a name for the notification layer for now; do not build before Observer works.

## What stays unchanged

- Start with Brain, advisory only (L0).
- Raw data never committed; Observer proposes, never sends.
