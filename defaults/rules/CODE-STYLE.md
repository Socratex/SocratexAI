---
type: rules
title: Code style and quality
description: Engineering standard for writing and reviewing code in any language; the project's own standard wins on conflict.
updated: 2026-11-19
---

# 🧱 Code style and quality

<!-- rule: code-style.code-as-contract
title: 📜 Code as contract
description: Use explicit types, clear ownership and visible side effects.
section: code.style
covers: ["Explicit types, ownership and side effects", "Value objects and enums over loose strings", "Avoid hidden or magic behaviour", "Contracts that tools can check", "Follow the project's own conventions"]
-->
## 📜 Code as contract
- Prefer constructions whose meaning is explicit before runtime: explicit types, ownership, state transitions and side-effect boundaries.
- Types over untyped parameters: value objects instead of primitive obsession, enums instead of magic strings or numbers, schema validation at boundaries, immutable by default (as far as the language version allows).
- Hidden semantics, implicit control flow and magic-heavy patterns are liabilities; when a flexible feature obscures the contract, choose the explicit alternative.
- Keep contracts mechanically checkable by tools and easy to navigate in the IDE.
- Follow existing project conventions first; adapt syntax, naming and layout to them.

<!-- rule: code-style.read-like-a-book
title: 📖 Read like a book
description: Constants first, then public entry points, then helpers.
section: code.style
covers: ["File order from top to bottom", "Public methods named by business intent", "Named variables for complex conditions", "One function, one job", "Easy to find where each domain lives", "Pure logic apart from input and output"]
-->
## 📖 Read like a book
- Organize top-down: constants and dependencies, public entry points, orchestration, then lower-level helpers.
- Public methods are the table of contents, named by business intent; their bodies are short sequences of calls to well-named private methods placed below them. Do not split trivial one-liners.
- Complex expressions go into named locals that say why; do not extract just to add files.
- One function, one concern, one abstraction level; extract helpers when a block mixes input, state mutation, presentation, persistence and framework plumbing.
- Keep each domain easy to find by ownership: orchestration, data truth, configuration and runtime executors each in one obvious place. No parallel ownership of the same concern.
- Names expose business meaning, not mechanism; side effects stay visible in the call flow.
- Separate pure logic from I/O, framework glue and persistence; isolate nondeterminism behind small testable interfaces.

<!-- rule: code-style.comments
title: 💬 Comments
description: Names and structure explain the code.
section: code.style
covers: ["No comments by default", "Only traps, workarounds and TODOs", "No docblocks repeating names", "The project may be stricter or looser"]
-->
## 💬 Comments
- No comments by default: the code explains itself through names and structure.
- Only quirk comments: a workaround, a hazard, a TODO or a non-obvious constraint. Very short.
- No docblocks that restate names, types or obvious behavior.
- The project decides the comment style: it may be stricter ("no comments at all, last resort only") or looser (e.g. a short business comment per main class) in its `PROJECT.md` or code-style rules; the project wins.

<!-- rule: code-style.quality-rules
title: ✅ Quality rules
description: Use guard clauses instead of deep nesting and check outside errors at the boundary.
section: code.style
covers: ["Early returns and fail fast", "Fix all errors and warnings", "Delete dead code", "Reuse before writing new code", "Smallest safe fix", "No optimizing without evidence", "No fake finished placeholders", "Safe data access queries"]
-->
## ✅ Quality rules
- Guard clauses over deep nesting; explicit branching and error handling; fail fast on invalid state; normalize external errors at boundaries.
- Syntax errors, type errors, unresolved references, linter and analyzer failures are must-fix.
- Remove dead code, unused variables and imports, redundant branches and temporary debug code when touched.
- Modern, community-proven idioms over outdated habits, but no novelty for its own sake.
- Laziness ladder: before adding code, go down these rungs and stop at the first that holds. Every added line needs a reason.
  1. Does it need to exist at all? If not, skip it (YAGNI).
  2. Is it already in this codebase? Reuse it.
  3. Does the language or framework standard library do it? Use it.
  4. Does a maintained library do it? Use it, if the dependency cost is lower than owning the code.
  5. Only then write own code, as small as the need; name the cost in one line.
  The ladder runs after the problem is understood, not instead of it.
- Better beats smaller: when it can be done better and there are sensible arguments (ownership, safety, observability, migration safety, clearer contract), do it better; name the argument in one line. Stop when it turns into overengineering. Without such an argument the smallest change that works wins.
- Surgical fix: smallest safe change in the existing area. Larger change: a clear ownership boundary instead of logic spread across unrelated files.
- No micro-optimization without evidence; but for predictable scale (hot paths, batches, mass data) choose the lightweight-by-design shape now: data-first truth, batching, pooling, bounded caches.
- Placeholders only when clearly marked and scoped; never fake-complete behavior that looks production-ready.
- Data-access code: explicit joins and aliases, qualified references, safeguards against unintended mass updates or deletes.

<!-- rule: code-style.domain-and-invariants
title: 🏛️ Domain and invariants
description: Use business names, point dependencies inward and validate input at the edges.
section: code.style
covers: ["Code mirrors the business domain", "One place per business rule", "Explicit state changes", "Derived data is never a second source", "Separate id types", "Risky work gets a check that can fail", "Record lasting decisions"]
-->
## 🏛️ Domain and invariants (owner preference)
- Code is an executable domain model: domain names, dependencies point inward, validation at the edges.
- Invariants are findable: one obvious place per rule, checked where data enters.
- Legal state transitions are explicit (a state plus allowed moves), not several independent flags that can contradict each other.
- A derived view (for performance or display) is never a second source of truth: it is rebuilt from the real data.
- Domain-specific ids instead of bare primitives where mixing them up would be a bug.
- Risky work always ships with a check that can fail (test, assertion or gate).
- Before writing new code, search for existing code that already does it (borrow before inventing). This is inference from duplication data, not a proven effect.
- A decision future work must not undo gets a short record: `defaults/templates/DECISION.md`.
