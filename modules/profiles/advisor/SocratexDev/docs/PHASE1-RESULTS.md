---
type: results
title: Phase 1 results (extractor, tagging, first principles)
description: What the archive showed, baseline for evaluation, seed check, data problems
updated: 2026-12-14
---

# Phase 1 results

## Pipeline run

- Extractor: 2672 events from 609 sessions (220 questions, 446 corrections, 2006 redirects, 0 plan reviews).
- Selected for tagging: 964 train events with owner content (interrupts, short texts, pastes and the eval split dropped).
- Tagged by haiku (5 agents), clustered by opus into 35 principles and 8 bias candidates: `PRINCIPLES.json`, `BIASES.json`.

## Baseline for the evaluation (important)

- Among answered questions with a picked option, the owner chose the "Recommended" option about 66-72 percent of the time.
- Plus about a third of answers are free text (no option fit).
- So "always pick Recommended" already scores about 47 percent of all answered questions. The decider must beat that, not zero.
- High-value topics (owner often rejects the recommendation): architecture (about 42 percent rejected), risk (4 of 6), process (about 31 percent), game-design style scope (merges options).
- Low-value topic: tooling (about 92 percent picked as recommended); likely rubber-stamping (bias B06).
- "Let us discuss" answers are their own outcome class (defer); the eval must score defer separately.

## Seed principles (GPT list) vs the archive

| Seed | Verdict | Absorbed by |
|------|---------|-------------|
| Borrowed > Invented | confirmed (30) | P01 |
| Constraints > Discipline | confirmed (10) | P20 |
| Evidence > Intuition | confirmed (20) | P08 |
| ROI > Perfection | partly: explicit cost reasoning is rare, he often demands complete fixes; a tension, not a rule | P06 vs P30 |
| Reversibility | confirmed (14), with counter-examples in history rewrites and deletions | P07 |
| Cognitive Compression | partly: mostly about the reader and one base place | P22, P23, P35 |
| Explicit Contracts | partly: interfaces and layering yes, types seen once | P05, P35 |
| Empiricism | partly: demo-first and measuring yes, iterate loop not stated | P08, P29 |
| Automation | confirmed (10), limited by an anti-nag preference | P20 |
| Human Ownership | confirmed (14): the line is decisions, not actions | P13 |

## Data problems to fix in the next pass

1. Duplicate owner messages inflate counts (18 repeated decision strings): deduplicate by owner text.
2. Game-design and house-design events are domain choices, not principles: tag a domain and exclude or separate them.
3. Hints are often one UI tweak, which over-weights UI taste (P26, B08).
4. `reason_stated` is sparse (134 of 698), so some real rules stay candidates (P11, P30).
5. About a third of events come from sessions that build the AI tooling itself: P04, P31, P32 may be project-specific.
6. One owner message can carry several decisions; only one is tagged.
7. Deferral answers are tagged as no signal and are hidden.
8. Evidence counts are approximate (about 20 percent).

## Next

- Phase 2: evaluation on the held-out last 14 days (698 events, `split: eval`) against the Recommended baseline.
- Dedupe, domain tag and a second tagging pass before trusting counts.
- Owner review of PRINCIPLES.json (kind, status) and BIASES.json.
