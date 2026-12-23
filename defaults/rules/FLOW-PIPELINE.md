---
type: rules
title: Flow pipeline
description: The gated working pipeline for non-trivial tasks - one rule per step, every step a switch behind the master switch.
updated: 2026-12-20
---

<!-- rule: flow.master
master: true
title: 🧭 Flow pipeline
description: When on, every non-trivial task goes through the steps below in order.
section: flow.mode
covers: ["Big tasks go through fixed steps", "Order of all the steps", "Once per goal or once per task", "Where the files are saved", "What happens when a step is off", "Which checks may run in parallel"]
switch: true
-->
# 🧭 Flow (master switch)
- On: a non-trivial task goes through the steps below in order. Each step has its own rule (listed in the on-demand index): read it when you reach the step. A step that is switched off is not listed: skip it. Small tasks follow the `small tasks` setting in the Flow settings line.
- Pipeline: documentation inject, translator, PRE-INTENTION survey, INTENTION, task split, design checks, PRE-SPEC survey, SPEC, PRE-PLAN survey, PLAN, swarm check, implementation, automated tests, manual tests, review checks, acceptance tests, criteria check, post-implementation review, documentation update, SUMMARY.
- Steps 1-5 and the SUMMARY run once per intention; steps 6-19 run once per task of that intention.
- Files: INTENTION, SPEC, PLAN, SUMMARY live where the project's Flow settings line says (default `docs/tasks/`). Give a short summary in chat each time a file is written.
- Flow wins over the flow table steps `spec`, `plan` and `plan_check` while it is on. The owner can also ask for Flow by hand (`/sox flow`).
- A step that writes a file but is off: the next step reads the content from the conversation.
- Parallel inside a phase: checks that do not depend on each other and only read (design checks 6a-6f, review checks 15a-15d, the test suite next to the static tools in step 13) run at the same time, one subagent per check, in one batch. Give each a full brief (goal, paths, result format, at most 20 lines back). Merge the results yourself and check them before going on. Steps that depend on each other, write files or wait for the owner run in order.

<!-- rule: flow.documentation-inject
title: 📚 1. Documentation inject
description: Read the documentation sources set for the project. If none are set, say so and go on.
section: flow.intake
covers: ["Read the project's documentation sources", "Load short project facts", "Only what the task needs"]
switch: true
requires: ["flow.master"]
-->
## 📚 1. Documentation inject
- Read the project's documentation channels (see the Flow settings line): skills, folders, commands. Nothing configured: say so in one line and go on.
- Also load the short project facts (PROJECT.md, INDEX.json).
- Bring in only what the task needs, not whole documents.

<!-- rule: flow.translator
title: 🔤 2. Translator
description: Rewrite your words with correct terms and the real goal, adding nothing.
section: flow.intake
covers: ["Rewrite your request as a precise brief", "Wait for your yes or correction"]
switch: true
requires: ["flow.master"]
-->
## 🗣️ 2. Translator
- Rewrite what the operator wrote into a precise brief: correct terms, the real intent, nothing added.
- Show the brief and wait for a yes or a correction. Work from the confirmed brief.

<!-- rule: flow.pre-intention-survey
title: ❓ 3. Pre-intention survey
description: Look in the repo and ledger first, then ask only what is still unknown.
section: flow.intake
covers: ["Check the repository before asking", "Questions with recommended answers", "Ends with the problem in one sentence"]
switch: true
requires: ["flow.master"]
-->
## ❓ 3. PRE-INTENTION survey
- Read what the repo and the ledger answer first; ask only the rest.
- Ask as many questions as the problem needs, each with a recommended default. Many questions or a vague intention: go section by section, not in one wall.
- End when the problem is one clear sentence.

<!-- rule: flow.intention-file
writes_file: true
title: 🎯 4. Intention file
description: An INTENTION file: the problem, the wanted result, your answers and what is left out.
section: flow.intake
covers: ["The problem and the goal", "Answered questions and what is out of scope", "Short summary in chat"]
switch: true
requires: ["flow.master"]
-->
## 📄 4. INTENTION file
- Write INTENTION: the problem, what must be true afterwards, answered questions, out of scope.
- Summarize it in chat in a few lines.

<!-- rule: flow.task-split
title: ✂️ 5. Task split
description: One task is one change that can be built and reviewed alone.
section: flow.intake
covers: ["Split a goal into single changes", "A folder and goal file per task", "Still write both files for one task"]
switch: true
requires: ["flow.master"]
-->
## 🪓 5. Task split
- The intention is more than one change: split it into tasks. One task = one change that can be specified, built and reviewed alone.
- The group INTENTION lists its tasks under `## Tasks`. Every task gets its own folder with a unit INTENTION that names the group (`parent:`).
- One task only: skip the split, but still write the unit INTENTION in the task folder next to the one in `_intentions/` (which lists that one task).

<!-- rule: flow.design-borrowed
title: 🧩 6a. Borrow first
description: Look for a library, framework feature, known pattern or project tool first.
section: flow.design
covers: ["Look for existing solutions first", "Table comparing borrowed and custom"]
switch: true
requires: ["flow.master"]
-->
## ♻️ 6a. Design: borrowed over invented
- For each part look for a library, framework feature, known pattern or an existing project tool before a custom solution.
- Table: part, borrowed option (source, fit, cost to adopt), custom option (cost to build and keep). Mark each part borrow, adapt or build.

<!-- rule: flow.design-roi
title: 📈 6b. ROI check
description: Do a small extra step now if adding it later would be expensive (return on effort).
section: flow.design
covers: ["Do it well now if cheap enough", "Nothing for imaginary future needs"]
switch: true
requires: ["flow.master"]
-->
## 📈 6b. Design: ROI, better version now
- Write it well the first time when a modest extra step avoids an expensive retrofit. Name the cheapest prerequisite the request implies.
- Do not build for hypothetical needs.

<!-- rule: flow.design-refactor
title: 🧹 6c. Nearby refactor
description: Fix small safe problems next to the change. List bigger ones as separate tasks.
section: flow.design
covers: ["Fix small broken things nearby", "List bigger ones separately"]
switch: true
requires: ["flow.master"]
-->
## 🧹 6c. Design: refactor what is around
- Something broken or confusing next to the change: fix it in the same task when it is small and safe. Larger: list it as a separate task, do not smuggle it in.

<!-- rule: flow.design-research
title: 🛠️ 6d. Tool improvements
description: List tools or scripts worth improving, with cost. You pick which.
section: flow.design
covers: ["Should a tool or check improve too", "You choose what gets improved"]
switch: true
requires: ["flow.master"]
-->
## 🔬 6d. Design: research gate
- Ask whether a tool, script or check should be improved along the way. List the candidates with cost; improve only what the owner agrees to.

<!-- rule: flow.design-performance
title: 🐢 6e. Performance traps
description: Find the usual causes of slowness in this area, such as one query per item.
section: flow.design
covers: ["Typical slowdowns in this area", "Choose which ones to prevent"]
switch: true
requires: ["flow.master"]
-->
## ⚡ 6e. Design: known performance drops
- Short research: which classic performance drops exist in this area (for example per-item queries instead of batch operations in an ORM, a path search per enemy in a swarm). Design around them and write the chosen ones into the SPEC.

<!-- rule: flow.design-careful
title: 🛡️ 6f. Production safety
description: For risky commands, plan a test run, a backup and your yes first.
section: flow.design
covers: ["What touches production or data", "Dry run, backup and your yes first"]
switch: true
requires: ["flow.master"]
-->
## 🛡️ 6f. Design: careful with production and commands
- Name what touches production, data or irreversible commands. For those, plan a dry run, a backup and an explicit owner yes before running.

<!-- rule: flow.pre-spec-survey
title: ❓ 7. Pre-spec survey
description: Show a SPEC draft and ask again about every part you do not accept.
section: flow.spec
covers: ["Draft spec and summary", "Ask again on anything not accepted"]
switch: true
requires: ["flow.master"]
-->
## ❓ 7. PRE-SPEC survey
- Propose a SPEC draft and summarize it. Anything the owner does not fully accept: another survey round on exactly that, in sections when there are many points.
- Repeat until the owner accepts the SPEC.

<!-- rule: flow.spec-file
writes_file: true
title: 📝 8. Spec file
description: A SPEC file: goal, what is left out, decisions, acceptance criteria and phases.
section: flow.spec
covers: ["Goal and out of scope", "Decisions and acceptance criteria", "Edge cases, checks and phases"]
switch: true
requires: ["flow.master"]
-->
## 📄 8. SPEC file
- Write SPEC (the `spec` skill format): goal, out of scope, decisions, acceptance criteria, edge cases, verification, phases with scope and what each must not touch.
- Summarize it in chat.

<!-- rule: flow.pre-plan-survey
title: ❓ 9. Pre-plan survey
description: Only where the spec leaves a real choice.
section: flow.spec
covers: ["Order, risks and first step", "Only where there is a real choice"]
switch: true
requires: ["flow.master"]
-->
## ❓ 9. PRE-PLAN survey
- Ask about order, risks and what to touch first, only where the SPEC leaves a real choice.

<!-- rule: flow.plan-file
writes_file: true
title: 🗺️ 10. Plan file
description: A PLAN file from the accepted spec, with the tests of each phase listed first.
section: flow.spec
covers: ["Tests listed before the code steps", "Files and check for each step"]
switch: true
requires: ["flow.master"]
-->
## 📄 10. PLAN file
- Write PLAN from the accepted SPEC. Tests first (TDD): list the tests of each phase before the implementation steps.
- Each step names files, what it must not touch and its check. Summarize it in chat.

<!-- rule: flow.swarm-check
title: 🐝 11. Swarm check
description: Plan steps that do not share files go to separate agents at the same time.
section: flow.spec
covers: ["Find steps that do not depend on each other", "Run them in parallel and check results"]
switch: true
requires: ["flow.master"]
-->
## 🐝 11. Swarm check
- Before implementing, mark which PLAN steps do not depend on each other and do not touch the same files. Those run in parallel in separate agents; dependent steps run in order.
- Merge the results yourself and check them before reporting.

<!-- rule: flow.implementation
title: 🔨 12. Implementation
description: Tests first, checks pass, then one commit per phase.
section: flow.build
covers: ["One phase at a time, tests first", "One commit per phase", "No workarounds for surprises"]
switch: true
requires: ["flow.master"]
-->
## 🔨 12. Implementation
- One phase at a time, tests first. A phase is done only when its checks pass. One commit per phase, own paths only.
- Something unexpected: stop, fix the cause or amend the SPEC with the owner; no workaround.

<!-- rule: flow.auto-tests
title: 🧪 13. Automated tests
description: Run them in parallel and fix failures before going on.
section: flow.build
covers: ["The test suite", "Linters, type checks and analyzers"]
switch: true
requires: ["flow.master"]
-->
## 🤖 13. Automated tests and static tools
- Run the test suite and the static tools of the project (linters, type checks, analyzers). They do not depend on each other: run them in parallel. Fix before going on.

<!-- rule: flow.manual-tests
title: 👆 14. Manual tests
description: The agent tries it, then gives you a list of what to click and expect.
section: flow.build
covers: ["The agent tries the real flow", "A click list for you", "Waits for your result"]
switch: true
requires: ["flow.master"]
-->
## 🖱️ 14. Manual tests
- Do your own check of the real flow. Then give the owner a list: what to click and what to expect. The owner clicks through alone.
- Wait for the owner's result before the long QA steps.

<!-- rule: flow.review-security
title: 🔐 15a. Security review
description: Check logins, secrets, payments, user input and public endpoints in business projects.
section: flow.review
covers: ["Auth, secrets and payments", "User input and external endpoints"]
switch: true
requires: ["flow.master"]
-->
## 🔒 15a. Review check: security
- Check auth, secrets, payments, user input and external endpoints of the diff (business projects).

<!-- rule: flow.review-performance
title: ⚡ 15b. Performance review
description: Check the change for the slow spots named in the spec and heavy work per item.
section: flow.review
covers: ["Slowdowns named in the spec", "New queries or heavy work in loops"]
switch: true
requires: ["flow.master"]
-->
## ⚡ 15b. Review check: performance
- Check the diff against the performance drops chosen in the SPEC and against new loops over queries or heavy work per item.

<!-- rule: flow.review-architecture
title: 🏛️ 15c. Architecture review
description: List every place where the change breaks the project's architecture rules.
section: flow.review
covers: ["Boundaries and ownership", "Source of truth", "Every deviation listed"]
switch: true
requires: ["flow.master"]
-->
## 🏛️ 15c. Review check: architecture parity
- Compare the diff with the project's architecture rules (boundaries, ownership, source of truth). List every deviation.

<!-- rule: flow.review-style
title: ✍️ 15d. Style review
description: List every place where the change breaks the project's style and naming rules.
section: flow.review
covers: ["Code style and naming rules", "Every deviation listed"]
switch: true
requires: ["flow.master"]
-->
## 🎨 15d. Review check: style parity
- Compare the diff with the project's code style and naming rules. List every deviation.

<!-- rule: flow.acceptance-tests
title: 🤝 16. Acceptance tests
description: Write and run tests straight from the SPEC, apart from the unit tests.
section: flow.review
covers: ["Tests written from the spec criteria", "Independent from unit tests"]
switch: true
requires: ["flow.master"]
-->
## 🧪 16. Acceptance tests from the SPEC
- Write and run acceptance tests straight from the SPEC criteria, independent of the unit tests written during the build.

<!-- rule: flow.criteria-check
title: ✅ 17. Criteria check
description: Note the evidence next to each one. No evidence means not done.
section: flow.review
covers: ["Every spec criterion with evidence"]
switch: true
requires: ["flow.master"]
-->
## ✅ 17. Criteria check
- Walk the SPEC criterion by criterion and write the evidence next to each (command output, test name, observed behaviour). No evidence means not met; go back to implementation.

<!-- rule: flow.post-review
title: 🔍 18. Final review
description: A separate reviewer reads the whole change, then the feature is used like a user would.
section: flow.review
covers: ["Code review in a separate context", "Real user test of the flow", "Verdict and defects"]
switch: true
requires: ["flow.master"]
-->
## 🔍 18. Post-implementation review
- Review the whole diff in a separate context (`reviewer` subagent). Then a functional review: run the real flow as a user would and compare with the INTENTION, not only with the tests.
- Result: verdict, defects fixed or listed.

<!-- rule: flow.documentation-update
title: 📚 19. Documentation update
description: Change only what changed in behaviour, contracts or decisions.
section: flow.close
covers: ["Update the docs read in step one", "Only real changes of behaviour"]
switch: true
requires: ["flow.master"]
-->
## 📚 19. Documentation update
- Update the documentation in the same channels step 1 read from (write or both mode). Only what changed in behaviour, contracts or decisions.

<!-- rule: flow.summary-file
writes_file: true
title: 🏁 20. Summary file
description: A SUMMARY file: what was asked, how it was done and where the proof is.
section: flow.close
covers: ["How each goal was done", "Where the evidence is"]
switch: true
requires: ["flow.master"]
-->
## 🏁 20. SUMMARY file
- Write SUMMARY for the intention: each intention, how it was realized, where the evidence is (task, commit, test). Summarize it in chat.
