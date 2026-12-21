---
type: doc
title: SocratexDev advisor profile
description: The owner's personal advisor profile: principles, biases, eval scores, rule and results; raw data is gitignored
updated: 2026-12-15
---

# SocratexDev profile

Personal profile of the `advisor` module (generic tools: `../setup/`).
- `PRINCIPLES.json`, `BIASES.json`, `EVALS.json`, `RULE.json`: the decider's inputs and scores (abstract, no raw text).
- `docs/PHASE1-RESULTS.md`, `docs/PHASE2-RESULTS.md`: results of the extraction and blind-eval phases.
- Raw data (decision events, chunks, tags, eval cases) is NOT in this folder. It lives in `local/advisor/SocratexDev/data/` (SocratexAI root, gitignored, never commit it).
- Map: `INDEX.json`.

Point the tools at the data, then run them from this folder (or set `ADVISOR_PROFILE` to it). From the SocratexAI root:
```
export ADVISOR_DATA="$PWD/local/advisor/SocratexDev/data"
```
```
python3 ../setup/tools/ingest.py status
python3 ../setup/tools/score_rule.py
```
