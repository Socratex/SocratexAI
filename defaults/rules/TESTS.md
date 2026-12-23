---
type: rules
title: Tests we do not write
description: Which tests are never written and which are deleted on sight; keep only real business logic, flows and contracts.
updated: 2026-12-08
---

# 🧪 Tests we do not write

<!-- rule: tests.intro
title: 🧪 Test value
description: A test must protect a process or rule. A copy of the code only costs time.
section: code.tests
covers: ["Tests protect a real rule or contract", "Delete tests that mirror code"]
-->
A test earns its place only when it protects a real process, a rule or a contract. A test that only mirrors the implementation is a cost, not a safety net: it breaks on every refactor and proves nothing.
If you wrote one anyway (or find one), delete it.

<!-- rule: tests.what-stays
title: ✅ Tests to keep
description: Business flows, limits, money calculations and permissions.
section: code.tests
covers: ["Business flows and rules", "Contracts with other systems", "Data migrations", "Safety guards", "Edge cases of pure logic"]
-->
## ✅ What stays
- Business flows and rules: create, approve, cancel, expiry, retry, idempotency, limits, money maths, permissions per route.
- Contracts with other systems: request and response shapes, status codes, error codes, event handling.
- Data migrations: what is mapped, what is refused, rerun safety.
- Safety guards that block a real mistake (for example "production refuses the fake").
- Pure logic with edge cases (validation, parsing, calculation, state machines).

<!-- rule: tests.what-we-do-not
title: ❌ Banned tests
description: Looks of the screen: layout, colours, icons, tooltips. Delete them if found.
section: code.tests
covers: ["UI looks and texts", "Mirrors of code and config", "Framework behaviour and test tools", "Duplicates and real clock tests"]
-->
## ❌ What we do not write (delete if found)
- **Appearance (UI "what you see")**: markup, layout, colours, styles, order of icons, empty states, loading dots, tooltips, which button is drawn or disabled.
- **Texts and translations**: label wording, message text, error text. Assert the code, field or shape, never the sentence. Exception: a text that is a machine marker another component parses.
- **Mirrors of implementation**: column lists, table and index names, prefixes, rollback of a migration, "the class has this property", DTO and getter/setter plumbing, "the array has these keys" when no consumer depends on it.
- **Container and config wiring**: "this interface is bound to that class", "default config value is X", "the switch is off by default".
- **Stubs and placeholders**: tests that only prove a not-yet-built port answers "not connected". Write the real flow test when the port is built.
- **Framework behaviour**: routing, sessions, validation messages, collection helpers, console output formatting.
- **Tests of test tools and fakes**: the fake's own ids, its switches, the Gherkin runner's parser, toy fixtures. Test the shared contract the fake and the real adapter both obey instead.
- **Duplicates**: the same rule asserted in a unit test, a feature test and a scenario. Keep the one closest to the business statement.
- **Infrastructure telemetry** (request ids, log context, timing): only when the owner names it as a requirement.
- **Real clock**: a test that passes today and fails another day. Pin the clock and derive every date from it.

<!-- rule: tests.quick-check-before-writing
title: 🔎 Pre-test check
description: If no business rule breaks when it fails, do not write it.
section: code.tests
covers: ["What breaks if it fails", "Does it survive a refactor", "Does it check wording or colour"]
-->
## 🔎 Quick check before writing a test
1. Which business rule or contract breaks if this test fails? None -> do not write it.
2. Would it still pass after a harmless refactor? If it fails on a rename or a reordering, it is a mirror.
3. Does it assert a sentence, a colour or a position? Replace it with a code, a value or a shape, or drop it.

<!-- rule: tests.cleanup
title: 🧹 Test cleanup
description: Mark each test keep, rewrite or drop, with a reason.
section: code.tests
covers: ["Mark each test keep, rewrite or drop"]
-->
## 🧹 Cleanup
When reviewing a suite, list each test as KEEP, REWRITE or DROP with a one-line reason, drop the mirrors, and keep decided-but-unbuilt rules as tagged red-first tests outside the default run.
