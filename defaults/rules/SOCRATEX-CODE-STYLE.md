---
type: rules
title: SocratexCodeStyle (optional, explicit role-named code)
description: Opt-in code style for object-oriented backends where a reader must see what a call does and whether it reads or writes; names say the role, no domain metaphors.
updated: 2026-12-12
---

# 🧱 SocratexCodeStyle

<!-- rule: socratex-code-style.intro -->
OPTIONAL. Not part of the core rules. It applies only to a project that enabled the extension `socratex-code-style` (`sox ext enable socratex-code-style` in the project config layer) or whose own rules name it. Where it conflicts with `CODE-STYLE.md` ("names expose business meaning"), this document wins for that project; the project's own rules still win over both.

Origin: owner decisions from a backend code review (2026-12-09). The rules are language-independent: names are written as in the language (`createOrder`, `create_order`), the rule is about the words. Everything specific to one language (role suffix lists, analyser tools, refactor tooling notes) lives in its preset, `modules/standards/presets/<lang>.json`. PHP is the first preset, C# with Unity the next.

<!-- rule: socratex-code-style.what-readable-means -->
## 👁️ What readable means (the idea behind every rule below)
Code is readable when a glance at a name or a path, without opening the file, answers four questions:
1. **What kind of thing is it?** Service, handler, data, validator... (the suffix and the folder say it; a bare noun is data).
2. **Does it read or write?** The verb and the class name show it; no writing hidden behind a neutral word.
3. **Who starts it and what does it depend on?** A person or a message/schedule (service vs handler); dependencies (clock, repositories, validators) are visible in the constructor, not reached through statics or globals.
4. **Where does it happen?** The call that does the work is the call you read; no forwarding layer, no metaphor to translate.

Preferences that follow from it (use them for any case the rules below do not cover):
- **One way to do each thing.** Same shape everywhere (one refusal object, one clock, one role per folder) beats the locally best trick. Pay in more files or a large one-off move to get uniformity.
- **Long and plain beats short and clever.** `findOrderDetailsById` over `of` or `leave`. A name may be long; it may not be vague.
- **Explicit costs a little, ceremony costs a lot.** Accept a one-line constructor dependency (`Clock`); reject machinery that only adds indirection (command objects, executors, wrappers, base classes).
- **Model only what exists.** No stand-in families for things not built, delete dead code, merge two names for one concept.
- **Structure is not behaviour.** Tests describe what the system does and must survive a full reshuffle of classes and folders.
- **A named box inside a class is not hidden code**: where the language has traits, partial classes or mixins, they group methods so you see the groups; the class stays one class for callers and the IDE.

<!-- rule: socratex-code-style.principle -->
## 🎯 Principle
- Explicit over elegant. A reader sees what a call does and whether it reads or writes, without opening the class.
- Domain language lives in data and docs, not in the names of behaviour. A business term is fine as the object of a verb (`cancelOrder`), not as the verb or as a metaphor (`leave`, `record`, `Journal`, `Trail`, `Receipt`).

<!-- rule: socratex-code-style.names -->
## 🏷️ Names
- **A class name ends in its role**: the name says the class DOES work (it is not data). A role is a word ending in `er`/`or` or a listed extra role (`Service`, `Repository`, `Client`, `Policy`, `Command`, `Factory`...). Data exceptions, framework suffixes and the guard regex: `SOCRATEX-NAMING.md`. A new extra role needs a one-line reason in the project glossary.
- **A bare noun is plain data** (DTO, value object, enum): fields and reading its own fields, nothing else. A noun that is really a service gets the suffix.
- **Methods are explicit: verb + object**, and they show read or write: write `save`, `insert`, `update`, `delete`, `send`; read `find`, `get`, `load`, `list`, `count`, `exists`. No word is banned for being a word; a name is rejected when it does not say what happens, in the place it is read. Typical weak names: a metaphor (`leave` reads as "go away", not "write a journal entry"), a vague verb alone (`apply`, `process`, `run`, `handle` with no object), a verb that reads like a noun (`record`; use `save`). Fix by naming the act and its object (`saveJournalEntry`, `handlePaymentEvent`, `runInvoiceBatch`). Names a framework requires (a console command's `handle`, `__invoke`) stay. Named constructors `of` / `for` are not used (a plain constructor or a descriptive factory name instead). The static check is a rough net for the weak names above; the review is the real test.
- Named constructors describe the source: `fromRequest`, `fromRow`, `fromString`.
- **Variables, properties and parameters follow the same grammar.** A plain noun is data, a plural noun is a group of data, a role noun is something that does work. An object that holds behaviour is named by what it does in THIS class, ending in its role word, singular: a short qualifier plus the role (`jsonMapper` for a `ServiceAnswerJsonMapper` inside a controller, `holdEndCalculator`, `readRepository`). Not the whole class name when the context already says it, not a bare plural (`answers` for a mapper reads as a list of answers), not a metaphor (`journal`, `store`, `flow`, `calendar`, `transport`). The qualifier is the shortest word that keeps the name unique inside the class and says the job; two dependencies of one class get distinct qualifiers. A plural name is only for a real collection of data. A guard test checks constructor properties and parameters: type ends in a role suffix, name must end with that role word.
- `Handler` only for entry points driven from outside (message, schedule, job): `handlePaymentEvent`. `Service` for everything a person triggers: `createOrder`.

<!-- rule: socratex-code-style.structure -->
## 🧩 Structure
- **No empty wrappers.** A class that only forwards one call is deleted.
- **A write is a plain service method**, one per operation (`OrderService.createOrder(draft, actor)`). The service owns the transaction and calls repositories with explicit names. No command objects, no shared change executor, no base class.
- **A growing service is split into smaller services by area**, each named for its job (about 200 lines is the signal). Never one fat service and never a base class to share code.
- **Reads and writes of one table are two classes**: `XReadRepository` (find, list) and `XWriteRepository` (lock, insert, update). A big one is organised with named boxes by area (details, list, status...) once it passes about 200 lines, using the language's own means (traits, partial classes); a box is still part of that class, so callers and the IDE see one `repo.findOrderDetailsById()`. Tables that are only ever written (logs, change records) get a `Writer`.
- **Interfaces for boundaries**: a class that talks to a database or another system keeps an interface (and an in-memory fake where tests use one). In-process classes get no interface.
- **A boundary that is not built yet is built as its final structure**: the real class with its real role name and signatures (`ShippingRateClient.findRatesByParcel`), no interface until a second implementation is needed, and the body says "not implemented" in a way that shouts: a thrown `NotImplementedException` when callers would otherwise get wrong data, or an empty/safe answer with a `// FIXME: not implemented yet: <how it will work>` comment when the caller already handles that answer. It shouts in the IDE (the marker is greppable) or at runtime if something depends on it. Never a parallel stand-in family (`NotImplemented*`, `Demo*`, `Fixed*`, `No*`, `NotConnected*`) and no config switches: we do not build structures to show that something is missing.
- **Pure rule classes** are split by job: `Validator` (input problems), `Calculator` (numbers, derived values), `Policy` (yes/no and next-move decisions). Called from services they are **injected instances**; static only for helpers that a data class or a constant needs.
- **Time**: one shared `Clock` class, injected by constructor wherever time is read; no direct `now()` in services, handlers or repositories.
- **Money**: an immutable `Money` value object with named constructors, used inside calculators; the unit (cents, pence) and decimals are static configuration of that class, not in its name. Data classes keep plain string/int fields.
- **Refusals**: a service call that can say "no" returns one shared answer object (`ServiceAnswer.ok(value)` / `ServiceAnswer.refused(ErrorCode.X)`). No refusal unions, no per-feature refusal enums, no exceptions for ordinary refusals. A result with several real states (paid, retry, needs review) stays an enum inside its result object, named `...Status`.
- **Data classes are split by direction**: `Dto/Input` (request data), `Dto/View` (what screens and the API return), `Dto/Row` (database rows), `Dto/Domain` (internal values). The suffix still says the kind.

<!-- rule: socratex-code-style.layout -->
## 📁 Layout
- **Vertical slices by feature, role folders inside**: `<Module>/<Slice>/{Controller,Service,Handler,Repository/Read,Repository/Write,Writer,Validator,Calculator,Policy,Dto,Command,Provider,Middleware}/`. Role folders are the welcome, often required, order inside a slice; a folder never replaces the name. The class name is complete without its path (noun + role, see SOCRATEX-NAMING), the suffix says what the class does, and data classes are named just as plainly. When a role folder exists, the class suffix must match it (`Handler/PaymentEventHandler`). The guard test checks mainly that every class name is complete (no bare role word, no missing suffix), and only secondarily the folder.
- Classes used by several slices live in `<Module>/Shared/<Role>/`.
- With the optional `socratex-architecture` extension the four layers (`Application`, `Domain`, `Infrastructure`, `View`) sit above these role folders and replace the `Repository/Read|Write` split (`defaults/rules/SOCRATEX-ARCHITECTURE.md`).
- Commands, providers and middleware live in their slice and are registered in the bootstrap lists.

<!-- rule: socratex-code-style.formatting -->
## 🧱 Formatting (module `formatting`)
Owner goals (2026-12-14): as explicit and deterministic as possible, the smallest possible diff for any change, and easy for an AI to read. Language-independent; the language preset says which tool enforces which line.
- **One way to write each construct.** The formatter's output is the file; no hand layout.
- **Smallest diff.** A change touches only the lines it changes. A multi-line list (arguments, parameters, initializers, array items) holds ONE element per line, with a trailing separator where the language allows it, so adding an element is a one-line diff. No column alignment, no padding to line things up, no reflow of untouched lines. Imports are sorted, one per line. One type per file, file named for the type.
- **Wrapping is by structure, not width.** A list that does not fit one line, or has several elements, goes one element per line; never fill a line to a width limit.
- **Explicit types.** A local variable carries its type wherever the language lets you write it (no inferred-type declarations such as `var`); allowed only where the type cannot be written (anonymous or compiler-generated types).
- **Blocks.** Control-flow bodies (`if`, `for`, `foreach`, `while`) always have braces or the language's delimiter, one statement per line. Expression-bodied members (`=>`) are allowed for one-line getters and delegates; anything with two statements is a block.
- **Plain layout for readers.** No clever formatting; line breaks follow the structure of the code.
Enforcement: the language formatter for what it can do, checkers for the rest (the preset lists them); the review is the real test.

<!-- rule: socratex-code-style.comments -->
## 💬 Comments
- Every comment is UCE (see `defaults/STYLE.md`), without emoji: telegraphic, no fluff, line breaks.
- One thought per line. A new thought is a new line. No run-on paragraphs.
- Short plain words. Subject, verb, thing.
- No filler ("it should be noted that", "in order to", "therefore"), no hedging, no linking words of argument.
- A side note goes in short parentheses.
- A comment says WHY (a decision, a trap, a rule the code cannot say, a contract with another system). It never repeats what the code says.
- No plan or question ids as the only explanation: say the rule in plain words. An id may stay only as a pointer to a decision document, next to what the decision is.
- Long business explanation lives in a document; the comment keeps one line and a pointer.
- No commented-out code. A TODO or FIXME carries its reason.
- Applies to docblocks and to inline comments.

Example:
```text
// Bad: Order, every time (so a repeated call is safe and an unknown outcome is always read before it is retried):
// Good:
// Same order every call.
// Repeat is safe.
// Unknown outcome is read before any retry.
```

<!-- rule: socratex-code-style.tests -->
## 🧪 Tests
- Tests describe features and behaviour, not classes. They do not mirror the slice layout and do not depend on the architecture.
- Architecture guard tests (suffix equals role folder, banned method names, no forwarding classes) are the only structural tests; keep them in their own folder.

<!-- rule: socratex-code-style.applying-it-to-existing -->
## 🔁 Applying it to existing code (refactor)
- No behaviour change: names, folders and call shapes move; logic does not. A deliberate logic fix is named in its commit body.
- Write the target style down first, settle every real choice with the owner as short code variants side by side, then cut the work into chunks that do not touch the same files.
- Use deterministic tools (semantic rename, `ast-grep`, a move script) instead of hand edits; after every chunk run the project's tests, static analysis and formatter, and grep for leftover old names.
- Stored strings (database names, event names, API paths, permission names, journal action values) never change.
- Refactor tooling is language-specific: it is recorded in the language preset (`refactor_tooling`), tested per language. General shape: a semantic rename tool where one works, `ast-grep` for rename by name (check same-named members on other classes first), a small move script for classes (namespace or package, file, name, every reference in code, strings, comments and docs). After each step: formatter on touched files only, build or autoload check, static analysis, grep for leftovers.
- Settling choices works best as one doubt at a time with short code variants side by side taken from the real code (the owner decides faster from code than from rules), each decision written down at once as a precedent.
- Long refactors: target-style document, then a class map (every class: target place, new name, action), then chunks one session each, run in order, each committed and gated, one squash at the end (only unpushed commits).
