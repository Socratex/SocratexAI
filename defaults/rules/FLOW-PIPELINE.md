---
type: rules
title: Flow pipeline
description: The gated working pipeline for non-trivial tasks - one rule per step, every step a switch behind the master switch.
updated: 2026-12-20
---

<!-- rule: flow.master switch title="Flow: run the pipeline on non-trivial tasks" -->
# 🧭 Flow (master switch)
- On: a non-trivial task goes through the steps below in order. Each step has its own rule (listed in the on-demand index): read it when you reach the step. A step that is switched off is not listed: skip it. Small tasks follow the `small tasks` setting in the Flow settings line.
- Pipeline: documentation inject, translator, PRE-INTENTION survey, INTENTION, task split, design checks, PRE-SPEC survey, SPEC, PRE-PLAN survey, PLAN, swarm check, implementation, automated tests, manual tests, review checks, acceptance tests, criteria check, post-implementation review, documentation update, SUMMARY.
- Steps 1-5 and the SUMMARY run once per intention; steps 6-19 run once per task of that intention.
- Files: INTENTION, SPEC, PLAN, SUMMARY live where the project's Flow settings line says (default `docs/tasks/`). Give a short summary in chat each time a file is written.
- Flow wins over the flow table steps `spec`, `plan` and `plan_check` while it is on. The owner can also ask for Flow by hand (`/sox flow`).
- A step that writes a file but is off: the next step reads the content from the conversation.
- Parallel inside a phase: checks that do not depend on each other and only read (design checks 6a-6f, review checks 15a-15d, the test suite next to the static tools in step 13) run at the same time, one subagent per check, in one batch. Give each a full brief (goal, paths, result format, at most 20 lines back). Merge the results yourself and check them before going on. Steps that depend on each other, write files or wait for the owner run in order.

<!-- rule: flow.documentation-inject switch requires=flow.master title="1. Documentation inject" -->
## 📚 1. Documentation inject
- Read the project's documentation channels (see the Flow settings line): skills, folders, commands. Nothing configured: say so in one line and go on.
- Also load the short project facts (PROJECT.md, INDEX.json).
- Bring in only what the task needs, not whole documents.

<!-- rule: flow.translator switch requires=flow.master title="2. Translator" -->
## 🗣️ 2. Translator
- Rewrite what the operator wrote into a precise brief: correct terms, the real intent, nothing added.
- Show the brief and wait for a yes or a correction. Work from the confirmed brief.

<!-- rule: flow.pre-intention-survey switch requires=flow.master title="3. PRE-INTENTION survey" -->
## ❓ 3. PRE-INTENTION survey
- Read what the repo and the ledger answer first; ask only the rest.
- Ask as many questions as the problem needs, each with a recommended default. Many questions or a vague intention: go section by section, not in one wall.
- End when the problem is one clear sentence.

<!-- rule: flow.intention-file switch requires=flow.master title="4. INTENTION file" -->
## 📄 4. INTENTION file
- Write INTENTION: the problem, what must be true afterwards, answered questions, out of scope.
- Summarize it in chat in a few lines.

<!-- rule: flow.task-split switch requires=flow.master title="5. Task split" -->
## 🪓 5. Task split
- The intention is more than one change: split it into tasks. One task = one change that can be specified, built and reviewed alone.
- The group INTENTION lists its tasks under `## Tasks`. Every task gets its own folder with a unit INTENTION that names the group (`parent:`).
- One task only: skip the split, but still write the unit INTENTION in the task folder next to the one in `_intentions/` (which lists that one task).

<!-- rule: flow.design-borrowed switch requires=flow.master title="6a. Design: borrowed over invented" -->
## ♻️ 6a. Design: borrowed over invented
- For each part look for a library, framework feature, known pattern or an existing project tool before a custom solution.
- Table: part, borrowed option (source, fit, cost to adopt), custom option (cost to build and keep). Mark each part borrow, adapt or build.

<!-- rule: flow.design-roi switch requires=flow.master title="6b. Design: ROI, better version now" -->
## 📈 6b. Design: ROI, better version now
- Write it well the first time when a modest extra step avoids an expensive retrofit. Name the cheapest prerequisite the request implies.
- Do not build for hypothetical needs.

<!-- rule: flow.design-refactor switch requires=flow.master title="6c. Design: refactor what is around" -->
## 🧹 6c. Design: refactor what is around
- Something broken or confusing next to the change: fix it in the same task when it is small and safe. Larger: list it as a separate task, do not smuggle it in.

<!-- rule: flow.design-research switch requires=flow.master title="6d. Design: research gate" -->
## 🔬 6d. Design: research gate
- Ask whether a tool, script or check should be improved along the way. List the candidates with cost; improve only what the owner agrees to.

<!-- rule: flow.design-performance switch requires=flow.master title="6e. Design: known performance drops" -->
## ⚡ 6e. Design: known performance drops
- Short research: which classic performance drops exist in this area (for example per-item queries instead of batch operations in an ORM, a path search per enemy in a swarm). Design around them and write the chosen ones into the SPEC.

<!-- rule: flow.design-careful switch requires=flow.master title="6f. Design: careful with production and commands" -->
## 🛡️ 6f. Design: careful with production and commands
- Name what touches production, data or irreversible commands. For those, plan a dry run, a backup and an explicit owner yes before running.

<!-- rule: flow.pre-spec-survey switch requires=flow.master title="7. PRE-SPEC survey" -->
## ❓ 7. PRE-SPEC survey
- Propose a SPEC draft and summarize it. Anything the owner does not fully accept: another survey round on exactly that, in sections when there are many points.
- Repeat until the owner accepts the SPEC.

<!-- rule: flow.spec-file switch requires=flow.master title="8. SPEC file" -->
## 📄 8. SPEC file
- Write SPEC (the `spec` skill format): goal, out of scope, decisions, acceptance criteria, edge cases, verification, phases with scope and what each must not touch.
- Summarize it in chat.

<!-- rule: flow.pre-plan-survey switch requires=flow.master title="9. PRE-PLAN survey" -->
## ❓ 9. PRE-PLAN survey
- Ask about order, risks and what to touch first, only where the SPEC leaves a real choice.

<!-- rule: flow.plan-file switch requires=flow.master title="10. PLAN file" -->
## 📄 10. PLAN file
- Write PLAN from the accepted SPEC. Tests first (TDD): list the tests of each phase before the implementation steps.
- Each step names files, what it must not touch and its check. Summarize it in chat.

<!-- rule: flow.swarm-check switch requires=flow.master title="11. Swarm check" -->
## 🐝 11. Swarm check
- Before implementing, mark which PLAN steps do not depend on each other and do not touch the same files. Those run in parallel in separate agents; dependent steps run in order.
- Merge the results yourself and check them before reporting.

<!-- rule: flow.implementation switch requires=flow.master title="12. Implementation" -->
## 🔨 12. Implementation
- One phase at a time, tests first. A phase is done only when its checks pass. One commit per phase, own paths only.
- Something unexpected: stop, fix the cause or amend the SPEC with the owner; no workaround.

<!-- rule: flow.auto-tests switch requires=flow.master title="13. Automated tests and static tools" -->
## 🤖 13. Automated tests and static tools
- Run the test suite and the static tools of the project (linters, type checks, analyzers). They do not depend on each other: run them in parallel. Fix before going on.

<!-- rule: flow.manual-tests switch requires=flow.master title="14. Manual tests" -->
## 🖱️ 14. Manual tests
- Do your own check of the real flow. Then give the owner a list: what to click and what to expect. The owner clicks through alone.
- Wait for the owner's result before the long QA steps.

<!-- rule: flow.review-security switch requires=flow.master title="15a. Review check: security" -->
## 🔒 15a. Review check: security
- Check auth, secrets, payments, user input and external endpoints of the diff (business projects).

<!-- rule: flow.review-performance switch requires=flow.master title="15b. Review check: performance" -->
## ⚡ 15b. Review check: performance
- Check the diff against the performance drops chosen in the SPEC and against new loops over queries or heavy work per item.

<!-- rule: flow.review-architecture switch requires=flow.master title="15c. Review check: architecture parity" -->
## 🏛️ 15c. Review check: architecture parity
- Compare the diff with the project's architecture rules (boundaries, ownership, source of truth). List every deviation.

<!-- rule: flow.review-style switch requires=flow.master title="15d. Review check: style parity" -->
## 🎨 15d. Review check: style parity
- Compare the diff with the project's code style and naming rules. List every deviation.

<!-- rule: flow.acceptance-tests switch requires=flow.master title="16. Acceptance tests from the SPEC" -->
## 🧪 16. Acceptance tests from the SPEC
- Write and run acceptance tests straight from the SPEC criteria, independent of the unit tests written during the build.

<!-- rule: flow.criteria-check switch requires=flow.master title="17. Criteria check" -->
## ✅ 17. Criteria check
- Walk the SPEC criterion by criterion and write the evidence next to each (command output, test name, observed behaviour). No evidence means not met; go back to implementation.

<!-- rule: flow.post-review switch requires=flow.master title="18. Post-implementation review" -->
## 🔍 18. Post-implementation review
- Review the whole diff in a separate context (`reviewer` subagent). Then a functional review: run the real flow as a user would and compare with the INTENTION, not only with the tests.
- Result: verdict, defects fixed or listed.

<!-- rule: flow.documentation-update switch requires=flow.master title="19. Documentation update" -->
## 📚 19. Documentation update
- Update the documentation in the same channels step 1 read from (write or both mode). Only what changed in behaviour, contracts or decisions.

<!-- rule: flow.summary-file switch requires=flow.master title="20. SUMMARY file" -->
## 🏁 20. SUMMARY file
- Write SUMMARY for the intention: each intention, how it was realized, where the evidence is (task, commit, test). Summarize it in chat.
