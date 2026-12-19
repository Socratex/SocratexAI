---
name: staged-delivery
description: Work profile for non-trivial work in seven stages - survey and discussion, borrowed-over-invented analysis, approach analysis, phased SPEC.md, iterative implementation, check of the result against the spec, functional review. Use on /sox staged-delivery or when the owner wants the full, gated way of working.
---

# 🧭 Staged delivery (work profile)

One fixed order. Each stage ends with a result the next stage needs; stages 3 and 4 end with an owner decision.
Never skip ahead: a missing result sends you back to its stage.

## Stages
1. **Survey and discussion**
   - Read what the repo and the ledger already answer; do not ask about those.
   - Restate the problem first (what hurts, what must be true afterwards), then ask the open questions in one form (Claude: `AskUserQuestion`, at most 4, recommendation first).
   - Discuss the answers in short rounds until the problem is one clear sentence.
   - Result: problem statement plus answered questions.
2. **Borrowed over invented**
   - For each part of the solution search existing patterns, framework or engine features, project tools and `sox ledger find` before building anything (`defaults/rules/ROI.md`).
   - Table: part, borrowed option (source, fit, cost to adopt), custom option (cost to build and keep). Name the cost of every custom part.
   - Result: parts marked borrow, adapt or build, each with the reason.
3. **Approach analysis**
   - Two or three approaches at most, trade-offs in one line each, one recommendation (`planner` subagent when the design is hard).
   - Risks and what would make the recommendation wrong.
   - Result: the chosen approach. **Owner decision** here, nothing is written before it.
4. **Spec with phases**
   - Run `/sox spec` with the chosen approach as input; the result is `SPEC.md`.
   - The spec is split into phases. Every phase has: scope, acceptance criteria that can be checked, how each is verified, and what it must not touch.
   - Result: approved `SPEC.md`. **Owner decision** here.
5. **Iterative implementation**
   - One phase at a time, in spec order (`implementer` subagent for clear phases; you integrate).
   - A phase is done only when its checks pass and its acceptance criteria have evidence. Then commit own paths only, one commit per phase, and start the next.
   - Something unexpected: stop, fix the cause or amend the spec with the owner; do not work around it.
6. **Check against the spec**
   - Walk `SPEC.md` criterion by criterion and write the evidence next to each (command output, test name, observed behaviour). A criterion without evidence is not met.
   - Mismatches go back to stage 5 (or to the owner if the spec was wrong).
7. **Review of implementation and result**
   - Code review of the whole diff by the `reviewer` subagent (`defaults/rules/REVIEW.md`).
   - Functional review: run the real flow as a user would and compare with the intent from stage 1, not only with the tests.
   - Result: verdict, defects fixed or listed, and what could be more deterministic.

## Report
Reply in UCE. After each stage give one line: stage name, result, next stage. Stages 3 and 4 end with one ❓ question.

## Not for
Typos, small fixes and one-off scripts: act directly (`defaults/rules/TASK-GATING.md`).
