---
type: report
title: Phase 2 results, first blind evaluation
description: Decider vs always-Recommended baseline on the held-out events
updated: 2026-12-14
---

# Phase 2: first blind evaluation

- 104 deduplicated eval cases: 67 with a picked option, 37 free-text answers, 0 defers detected.
- Decider accuracy on picked: 0.776. Baseline (always Recommended): 0.761. No real gain.
- Owner rejected Recommended in 16 cases; the decider got 1 of them.
- Free-text answers (36% of cases) are almost never predicted (3 of 37).
- Confidence is roughly ordered (high 0.89, medium 0.72) but low is tiny (5 cases).

## Why it is flat
- Anchoring: the decider copies the Recommended marker.
- Free text and defer are not modelled as outcomes the decider should expect.
- Context leaks: assistant context sometimes holds an earlier decision.
- Too few rejections (16) to learn from.

## Next
1. Hide the Recommended marker in a second run, to measure the principles alone.
2. Strip decisions from assistant context, or drop cases where it leaks.
3. Teach AGENT.md when free text or defer is likely (side branches, unclear topics).
4. Target the 16 rejected cases: which principle would have flipped them.

## Run 2: principles alone (no Recommended marker, no context, shuffled options)
- Decider on picked: 0.701 (47/67). Baseline Recommended: 0.761.
- Rejected-Recommended cases: 4 of 16 right (run 1: 1 of 16).
- Free text: 4 of 37 found, precision 4 of 5. Defer: still none detected in the data.
- Reading: the Recommended marker carries real information the principles do not. Principles add a little where the owner rejects it, but lose elsewhere.
- Next: combine both signals (principles may override Recommended only when a specific principle applies with high confidence); add free-text and defer cues to AGENT.md; per-context breakdown.

## Breakdown (tools/breakdown_eval.py, aggregates in data/eval/breakdown.json)
- Tooling (about 10 cases): decider and baseline both 100%. No room to gain, no loss.
- Product code (about 38): decider 26 vs baseline 28 in run 2; it rescues 3 rejections, loses more.
- Process (about 15): both 50%; run 2 rescues 1 rejection.
- Communication and UI: too few cases (1-3) to say anything.
- Overrides of Recommended in run 2: 12 in total, 4 right, 8 wrong. By confidence: low 3 of 6 right, medium 1 of 5, high 0 of 1.
- Reading: overriding Recommended is a coin flip at best. A rule "override only with high confidence" would almost never fire here. The gain, if any, is in product code and process, not tooling.
- Next: do not build the combine rule on this sample. Grow the eval set first (more sessions, the second account) and test the same rule on the training split with a cross-check.
