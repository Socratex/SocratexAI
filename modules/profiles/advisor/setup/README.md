---
type: doc
title: Advisor setup (generic system)
description: Generic tools, tests, decider role and design docs of the advisor module; a profile folder holds the personal data
updated: 2026-12-15
---

# Advisor setup

Generic part of the `advisor` module: semi-automation of one person's decisions (Brain) and information intake (Observer).
It contains no personal data. Personal principles, rules and raw data live in a profile folder (example: `../SocratexDev/`).

## Pipeline
1. `tools/ingest.py` (or `extract_decisions.py`): session archives -> `<profile>/data/decisions.jsonl` (no LLM, counts only on stdout).
2. `tools/select_informative.py`: informative train events -> `data/chunks/` for tagging (done by agents).
3. Principles are clustered from the tags into `PRINCIPLES.json` and reviewed with the owner; habits go to `BIASES.json`.
4. `tools/build_eval.py`: held-out events -> blind eval cases plus a hidden key in `data/eval/`.
5. The decider role (`AGENT.md`) predicts blind; `score_eval.py` and `breakdown_eval.py` score and slice the result.
6. `RULE.json` combines the assistant's Recommended option with principle overrides; `score_rule.py` scores a rule version.
7. New data comes in batches (`ingest.py`): predict blind first, then `ingest.py promote`, then tune the rule.

Design: `docs/PROPOSAL.md`; comparison with an outside write-up: `docs/GPT-COMPARISON.md`.

## Profile dir
- Rule, principle and eval-score files resolve against the profile dir: env var `ADVISOR_PROFILE` if set, else the current working directory.
- Raw data resolves against the data dir: env var `ADVISOR_DATA` if set, else `<profile dir>/data`.
- The owner's data dir lives outside `modules/`, in `local/advisor/<profile>/data` (gitignored).
- Explicit CLI flags keep working as before (a relative flag value is relative to the current directory).

## New profile
1. Create a folder, for example `modules/profiles/advisor/<Name>/`.
2. Copy `templates/*.json` into it (`PRINCIPLES.json`, `BIASES.json`, `EVALS.json`, `RULE.json`) and fill them in.
3. Keep raw data out of git: point `ADVISOR_DATA` at a gitignored folder (for example `local/advisor/<Name>/data`); root `.gitignore` also ignores `modules/profiles/advisor/*/data/` as a safety net.
4. Run the tools from the profile folder, or set `ADVISOR_PROFILE` (and `ADVISOR_DATA`).

## Run
```
ADVISOR_PROFILE=<profile dir> ADVISOR_DATA=<data dir> python3 tools/ingest.py status
cd <profile dir> && ADVISOR_DATA=<data dir> python3 <setup>/tools/score_rule.py
python3 -m unittest discover -s tests
```
Tests use synthetic fixtures only; they do not need any profile data.
