---
type: proposal
title: SocratexArchitecture and SocratexCodeStyle - comparison, configurator, static checks
description: Proposal for the owner's TODO: (1) mapping to Graca's Explicit Architecture (DDD, hexagonal, onion, clean, CQRS) and ADIV, (2) a per-project module configurator in one JSON file, (3) rules that static analysis can check. Open decisions at the end.
updated: 2026-12-14
---

# SocratexArchitecture + SocratexCodeStyle: proposal

Sources: `defaults/rules/SOCRATEX-ARCHITECTURE.md` (ADIV), `defaults/rules/SOCRATEX-CODE-STYLE.md`, `defaults/rules/SOCRATEX-NAMING.md`, extensions `modules/extensions/socratex-*.json`.
Reference: Graca's "Explicit Architecture" infographic (Google drawing, opened without sign-in) and the "Domain-Driven Hexagon" picture (sstatic). Both read as images; the article itself is only cited from the ADIV doc, not re-read here.
Status: proposal only. Nothing in the rules was changed.

## 1. Comparison with Graca (DDD, hexagonal, onion, clean, CQRS)

### What maps to what
| Graca / hexagon picture | Ours | Match |
|---|---|---|
| Application Core = Application layer + Domain layer | `Application/` + `Domain/` | same split |
| Domain layer: entities, value objects, domain services | `Domain/`: entity, value object, enum, Policy, Calculator, Factory | same; our role names are Policy / Calculator |
| Application layer: application services, command and query handlers | `Application/`: Service (person starts), Handler (message or schedule starts) | same idea, fixed split by starter |
| Ports (interfaces owned by the core) | Ports live in `Domain/` | same (Graca puts them at the core edge) |
| Secondary / driven adapters (repository, API client, queue) | `Infrastructure/` | same |
| Primary / driving adapters (HTTP controllers, CLI, event controllers, presenters) | `View/` (controllers, console commands, mappers, response data) | same; we call it View, one box for in and out |
| Dependency rule: everything points inward | Import rules 1-4 | same, stricter in two places (see below) |
| Components = bounded contexts / packages by feature | `Contexts/<Context>/`, then sub-domain | same; first split by business noun |
| Shared Kernel | `Shared/` (needs a reason) | same |
| Tools / libraries with no business meaning | `Common/` (imports nothing from the app) | same |
| DTOs at the boundary (input and output) | `Application` input data, `View/Data` response data | same, direction named in the folder |
| Dependency injection, composition root | context service provider in `Infrastructure/` | same |
| Onion rings (domain model inside, domain services, application services, outside) | two layers inside the core, no extra ring | simplified on purpose |
| Clean Architecture (entities, use cases, interface adapters, frameworks) | Domain, Application, View + Infrastructure | same idea; use case is a Service method |

### What we do differently on purpose
- **Four folders, not rings.** No separate "domain services" ring, no "application core" folder. Fewer places to argue about.
- **View is one layer for entry points and their output.** Graca separates primary adapters and presenters; we keep them together per screen or endpoint group.
- **Application may import View data and View may import Application.** Pragmatic: a service may return a response-shaped object. Pure hexagon forbids it.
- **No command, query or event bus.** CodeStyle bans command objects and shared executors: a write is one plain service method (`createOrder($draft, $actor)`). CQRS appears only as separate classes for reads and writes of one table (`XReadRepository` / `XWriteRepository`), not as a message pipeline.
- **Ports only for real boundaries.** No interface for in-process classes; an unbuilt boundary is built as its final class with a `FIXME: not implemented` body, no stand-in family.
- **Purity decides the layer of Policy / Calculator / Factory.** A class that imports only Domain is Domain; any use of Application, view data or logging makes it Application. Graca does not define this rule.
- **Explicit role names for every class** (`er` / `or` / listed roles). Graca does not touch naming.
- **No domain events, no event sourcing.** Not part of the style.

### What is missing (gaps against the references)
| Gap | Idea in the references | Suggestion |
|---|---|---|
| Domain events | entities raise events, application reacts | open: decide if we want them. If yes, an `Event` role in Domain plus a listener rule |
| Aggregates and transaction boundary | DDD: aggregate root, one repository per aggregate | missing. CodeStyle says one repository pair per table, not per aggregate |
| Anti-corruption layer | adapter translates a foreign model | only hinted ("foreign-shape formatter" in Infrastructure). Name it |
| Ubiquitous language / glossary | DDD core | glossary is per project and only for roles; business terms live in docs |
| Inbound ports (driving side) | use case interface the controller calls | none on purpose (controller calls the service directly) |
| Event and message entry points | event controllers, CLI as separate adapters | covered: console is View, message and schedule handlers are Application |
| Read models / query shortcut | queries may bypass the domain (picture: "queries can bypass domain layer") | partly: `View/Data` plus Read repository. Rule for a read path that skips Domain is not written |
| Component communication | components talk through ports or events | context-to-context edges are allow-listed, no event option |
| Primitive-obsession and invariants | value objects validate themselves | `Money` and a "bare noun is data" rule only; no general value-object rule |

Verdict: ADIV is a compact subset of Graca's model. The deliberate differences are consistent with the "explicit, no ceremony" idea of CodeStyle. The real gaps are aggregates, domain events and the read-path rule.

## 2. Modular configurator per project

### Problem
Today the switch is per document (extensions `socratex-architecture`, `socratex-code-style`): on or off for the whole document. A project cannot take "role names but not the folder layout", or "ADIV but keep my own repository folders". Parts that conflict (CodeStyle `Repository/Read|Write` folders vs ADIV) are resolved only by prose.

### Option A (recommended): `modules` block in the project config layer
One file, `.socratex/config.json` of the project (already a config layer; `sox config show` already reports the source of each value). New key `code_standard`:

Selection is per module, with a short form for the common cases. Each of `architecture` and `style` takes one of:

```json
{ "code_standard": {
    "schema": "socratex-code-standard/v1",
    "architecture": { "use": "all" },
    "style": { "use": "all", "except": ["style.comments-uce", "style.data-by-direction"] }
} }
```
- `"use": "all"` = every module of that standard.
- `"use": "all"` + `"except": [ids]` = everything but the listed modules.
- `"use": "none"` + `"only": [ids]` = only the listed modules (for a small project).
- `"use": "none"` = off (same as not enabling it).
- Dependencies are pulled in automatically (`only: ["architecture.import-rules"]` also enables `architecture.layers`) and `sox` prints what it added.
- Per-rule value changes go in `overrides` with a reason: `"overrides": { "architecture.layers.view.may_import": { "value": ["Application","Domain"], "why": "..." } }`.
- Other keys stay as before: `enforce` (guard test path, static tools) and `glossary`.

Module ids (first cut, one per heading of the documents):
architecture: `layers`, `contexts`, `ports-in-domain`, `import-rules`, `composition`, `migration`.
style: see `modules/standards/registry.json` (the authoritative list; 15+ modules incl. `naming-roles`, `naming-path-independence`, `role-folders`).

- A named preset (`profile`) may be added later as a shortcut for a stored `use` + `except` set. Owner (2026-12-14): module switches with "use all" and "all except X" are the core, not a later add-on. Step 1 of the rollout is `use` + `except`; step 2 adds `only`, `overrides` and presets.
- Each module is one heading of the existing documents, given a stable id (`architecture.import-rules`, `style.naming-roles`). The Markdown stays the human source; a JSON registry `modules/standards/registry.json` lists id, document heading, depends_on, conflicts_with, checkable (see section 3).
- `conflicts_with` makes the known clash explicit: `style.role-folders` (folders `Repository/Read|Write` and other role folders) excludes `architecture.layers`: with both on, `sox` reports the conflict and asks which side to drop. `sox` validates the file and fails on a conflict or an unknown id.
- `sox context --project` lists only the enabled modules' headings, so the agent loads less text than the two full documents (about 22 KB today).
- Without the key nothing changes: the old extension switches keep working (they become presets `adiv` and `explicit`).

### Option B: one extension per module
`socratex-style-naming`, `socratex-style-clock`, ... each its own `modules/extensions/*.json`. Reuses the existing mechanism, but about 15 extensions each add a startup line (context cost) and there is no place for conflicts or per-rule overrides. Not recommended.

### Option C: only presets
`code_standard.profile` and nothing else. Simplest; cannot express "ADIV minus one rule". A good first step, a subset of A.

### Recommendation
Option A, delivered in two steps: (1) registry plus `profile` only (C); (2) per-module toggles and overrides when a second project needs them. Mule and Stork are the first candidates (ported to Laravel and React; ADIV fits them).

Rollout cost: registry file, schema, `sox` validation and context filter. Docs get stable ids on headings. No rule text changes.

## 3. Candidates for static analysis (not built)

Tool legend: PHPStan = custom rule or extension, Deptrac / PHPArkitect / Pest arch = dependency and naming rules, AST = `ast-grep` pattern, PHPCS = a sniff, Test = project guard test (reflection or token scan), Review = needs a human.

### SocratexArchitecture
| Rule | Check | Tool | Effort |
|---|---|---|---|
| Domain imports nothing from Application / Infrastructure / View | layer dependency | Deptrac, PHPArkitect | low |
| Application does not import Infrastructure | layer dependency | Deptrac | low |
| Infrastructure imports only Domain and Common | layer dependency | Deptrac | low |
| View does not import Infrastructure | layer dependency | Deptrac | low |
| Context to context only along listed edges, only Domain / Application / View data | namespace edge list with reasons | Deptrac collectors, Test for the reasons | medium |
| Every class sits under a layer folder or Common | path vs namespace | PHPArkitect, Test | low |
| Class suffix is allowed in its layer (Service in Application, Port interface in Domain...) | suffix to layer table | PHPArkitect | low |
| Namespace equals path | PSR-4 | Composer, PHPCS | low |
| No HTTP framework classes (`Request`, `JsonResponse`) in Domain or Application | forbidden imports | Deptrac, PHPStan forbidden-classes | low |
| Domain exception does not import HTTP | forbidden imports | Deptrac | low |
| Ports are interfaces in Domain, implementation in Infrastructure same sub-domain | interface in Domain with no impl in Infrastructure | PHPStan custom rule | medium |
| Policy / Calculator / Factory in Domain imports only Domain (purity) | dependency | Deptrac (class-level collector) | medium |
| No empty folders, no role folders (`Controller/`, `Service/`) | filesystem | shell or Test | low |
| Allowlist entries are still used and carry a reason (stale check) | guard test | Test | low |
| Route path, permission and table strings unchanged by a move | baseline compare | Test (route-list baseline) | medium |
| Choice of sub-domain by business noun, Shared vs context ownership | meaning | Review | n/a |
| Whether a bound is a real boundary | meaning | Review | n/a |

### SocratexCodeStyle and SocratexNaming
| Rule | Check | Tool | Effort |
|---|---|---|---|
| Class name ends in a role word, or is data (role regex, data-exception list, framework suffixes) | regex on class name | PHPArkitect, PHPStan, Test | low |
| Class with injected collaborators must have a role suffix | constructor params vs name | PHPStan custom rule | medium |
| Constructor property / parameter name ends in the role word of its type | type suffix vs variable name | PHPStan custom rule | medium |
| Bare noun class holds only fields and reads its own fields (no collaborators) | constructor and method scan | PHPStan | medium |
| Banned names: `leave`, `record`, `process`, `apply`, `run`, bare `handle`, `of`, `for` | name list | AST, PHPCS | low |
| Method starts with an allowed verb; write vs read verbs | verb list | PHPCS | medium |
| Named constructors start with `from` | name pattern | AST | low |
| Read repository has no write verbs; write repository has no `find` / `list` | verb vs class suffix | PHPStan, AST | medium |
| No `now()`, `time()`, `new DateTime`, `Carbon::now` outside `Clock` | forbidden call | PHPStan forbidden-functions, AST | low |
| `Clock` injected, not static | constructor scan | PHPStan | low |
| No wrapper class that only forwards one call | method body shape | PHPStan custom rule | medium |
| No base class for services, no command objects | extends and name check | Deptrac / PHPArkitect | low |
| Service size signal (~200 lines) | line count | PHPCS, PHPMD | low |
| Interface exists for DB / external-system classes | class uses PDO, HTTP client, queue without interface | PHPStan | medium |
| No `NotImplemented*`, `Demo*`, `Fixed*`, `No*` stand-in classes | name pattern | AST | low |
| Unbuilt boundary body has `FIXME: not implemented` or throws `NotImplementedException` | body scan | AST | low |
| Service that can refuse returns the shared answer, no per-feature refusal enum or union return | return type | PHPStan | medium |
| `Money` is a value object, no float arithmetic on money fields | type usage | PHPStan | high |
| Data classes live in the right direction folder (`Input`, `View`, `Row`, `Domain`) | path vs suffix | PHPArkitect | low |
| Pure rule classes injected, not static (Validator / Calculator / Policy) | static method on these roles | PHPStan | low |
| No commented-out code; TODO and FIXME carry a reason | token scan | PHPCS | low |
| Comment has no emoji, no filler phrases ("in order to", "it should be noted") | text pattern | AST, grep | low |
| Comment is UCE (one thought per line, short) | style | Review (partly a line-length check) | n/a |
| Comment explains why, not what; no bare plan id | meaning | Review | n/a |
| Test describes behaviour, does not mirror folders | meaning | Review (check: test paths do not mirror `src/`) | n/a |
| Stored strings unchanged in a refactor | diff of tables, events, permissions, routes | Test (baseline) | medium |
| Traits as named boxes for a large repository | meaning | Review | n/a |

### Reading of the list
- About two thirds of the architecture rules are checkable with a dependency tool alone (Deptrac or PHPArkitect, a borrowed solution; see rule "borrow before inventing"). Next step is a single config generated from the registry in option A.
- Naming rules are cheap by regex; the variable-name rule needs a PHPStan rule (the owner already planned it as a guard test).
- Not checkable: meaning rules (sub-domain choice, "why" comments, behaviour-style tests). They stay in review.
- Each module in the registry gets `checkable: yes | partial | review` so the enabled modules define which checks run.

## Open decisions (also asked in one form)
1. Configurator shape: A (modules block, in two steps) vs C (profiles only) vs B.  Recommended: A in two steps.
2. Fill the gaps: aggregates, domain events, read-path rule. Recommended: write only the read-path rule and an anti-corruption note now; skip events and aggregates until a project needs them.
3. Static checks: which tool family first. Recommended: Deptrac or PHPArkitect for layers and suffixes (architecture plus naming), PHPStan custom rules only for variable naming and `Clock`, later.
4. Where the registry and checks live. Recommended: registry in `modules/standards/` of SocratexAI, project config only holds the `code_standard` block; no analyser config generated until step 2.

## Owner decisions (2026-12-14)
1. Configurator: option A with module switches (`use: all`, `all` + `except`, `only`); step 1 = use + except, step 2 = only, overrides, presets.
2. Gaps to write into the rules: read-path rule, anti-corruption note, domain events, aggregates (all four). Not done yet: rule text is unchanged, this is the next task.
3. Static tools: all four (Deptrac, PHPArkitect, PHPStan, ast-grep). They run locally from SocratexAI, so a project adds no dependency. Implication: configs are generated from the registry and run by a SocratexAI script against the project path.
4. Registry: `modules/standards/` in SocratexAI holds the architecture and code-style modules (and others later). A project overrides single values in its own `code_standard` block.

## Next steps (not started)
- Write `modules/standards/registry.json` and its schema (stable ids per heading, depends_on, conflicts_with, checkable).
- Write the four gap rules into SOCRATEX-ARCHITECTURE.md as modules (events and aggregates as optional modules, off by default).
- `sox` validation and a runner that generates Deptrac / PHPArkitect / PHPStan / ast-grep configs from the enabled modules (section 3 table is the input list).

## Language-neutral by design (owner, 2026-12-14)
- SocratexAI is not built for PHP. PHP is one implementation, delivered as a language preset. Next: C# with Unity (RiftboundVanguard), then others as projects appear.
- Split: rule documents and module ids stay language-neutral. A preset `modules/standards/presets/<lang>.json` holds what is language-specific: role words, framework suffixes, starter data exceptions, analyser tools, source extensions.
- Project selects it with `code_standard.preset` (`"php"`). Done: `presets/php.json`, validation in `core/standards.py`, schema key.
- SOCRATEX-NAMING.md is now language-independent: universal extra roles in the registry (`naming.extra_roles`), framework suffixes, data exceptions and PHP-only roles in `presets/php.json`. Done.
- SOCRATEX-ARCHITECTURE.md and SOCRATEX-CODE-STYLE.md are neutralised too (no PHP syntax; refactor tooling notes and framework terms moved to `presets/php.json`). Done 2026-12-14.
- Section 3 tool names (Deptrac, PHPStan...) are the PHP preset's tools; another language fills the same slots (layers, types, patterns) with its own (for C#: Roslyn analyzers, NetArchTest or ArchUnitNET; to be checked when that preset is written).

## Step 1 status (2026-12-14)
- Done: `modules/standards/registry.json` (21 modules, depends_on, conflicts_with, checkable), `core/standards.py`, `sox standards show [--project]`, `code_standard` in `core/config.schema.json`, `tests/test_standards.py` (12 pass).
- Not done: filtering `sox context` by enabled modules, the four gap rules, the check runner.

## PHP preset: three automatic layers (2026-12-14)
Owner decision: tools run locally from SocratexAI (no project dependency), three layers, fixers write immediately.
1. **Fixers** (pre-commit hook, write in place): style fixer (project's Pint, else PHP-CS-Fixer), ast-grep rewrites, Rector only with a rename map. `sox standards fix --project P files...`, hook text from `sox standards hook --project P` (printed, not installed).
2. **Checkers** (read-only, AI reacts to findings): Deptrac for layers and import rules, ast-grep for banned method names, the project's own PHPStan. `sox standards check --project P`.
3. **Tests** (AI reacts to failures): the project's own tests. `sox standards test --project P`.
- Tools installed in `state/tools/php` (gitignored): phpstan 2.4, deptrac 4.7, phparkitect 1.3, rector 2.9, php-cs-fixer 3.95. Config backup taken before install (`~/claude-backup/ai-config-20261214-160837.zip`).
- Generated configs: `state/standards/<project>/` (never inside the project).
- Tried on `finance-cc-portal/mle-backend` (read-only): Deptrac 30 hits, all `#[Bind]` (rule 7), filtered; ast-grep 1 real finding (`Pence::of`), `handle()` of commands and middleware filtered; PHPStan clean. Fixer tried on a temp copy only.
## PHP preset, round 2 (2026-12-14)
Principle (owner): write code the way the owner writes it, then adjust it to what the project enforces. SocratexAI is the source of rules and runs outside the project repos; the project adds its own on top and may switch a step off.
- Fixer order: `socratex-style` first (PHP-CS-Fixer, rules from the preset `style_rules`, our binary and generated config, never the project's), then `project-style` (the project's Pint, else its own php-cs-fixer config if it has one, else skipped). Same pattern for later fixers: ours, then the project's.
- Switching a step off: `disable` list in the `code_standard` block with step ids (`socratex-style`, `project-style`, `layers`, `suffix-layer`, `banned-names`, `types`). The block may sit in the project layer or in a local layer (merged by the normal layering). Checked by `sox standards fix` and `check`.
- PHPArkitect rules: a class whose name ends in `Controller`, `Command`, `Middleware` must live in View; `Service`, `Handler`, `Validator` in Application; `Provider` in Infrastructure (preset `rules.suffix_layer`). Generated into `state/standards/<project>/phparkitect.php`. Proved on a temp project (a Controller in Domain is flagged); clean on `mle-backend`.
- Rector rename map: `sox standards rename --project P --map FILE [--write]`, dry-run unless `--write`. Map: `classes {old FQCN: new FQCN}`, `methods [{class, old, new}]`. Rector rewrites every reference (checked on a temp project); it does not move or rename the file itself, that stays with the move script.
- No hook installed anywhere (owner: not for now). `sox standards hook` only prints the script.

## PHP preset, round 3 (2026-12-14): PHP side finished except hook install
- Four gap rules written into SOCRATEX-ARCHITECTURE.md as modules: `read-path`, `anti-corruption` (on with `use: all`), `domain-events`, `aggregates` (marked `opt_in`: left out of `use: all`, switched on with `also: [...]`). Schema has the new `also` key.
- `sox context --project P` now prints which modules are ON and which are OFF (with section names to skip) when the project has a `code_standard` block.
- PHPArkitect step `class-names`: no class named by a bare role word (registry `naming.common_role_words` + extra roles + framework suffixes; so `Handler`, `Controller`, `Manager` alone fail, `PaymentEventHandler` passes) and no stand-in families (`NotImplemented*`, `Demo*`, `NotConnected*`). Step `suffix-layer` now exempts `Common` (the project's own kit).
- ast-grep step `direct-time`: no `now()`, `Carbon::now()`, `new DateTime(Immutable)` outside `*Clock.php`.
- Rename map can be generated: `sox standards rename --map FILE` accepts a migration class map (a JSON list of rows `{from, to}` plus optional `old_method`/`new_method`, or `{rows: [...]}`) and converts it to the Rector map. Moving files stays with the move script.
- Tried on `mle-backend` (read-only, `check --all --no-phpstan`): 3 findings, all real (a `Validator` in Infrastructure, a `NotConnected*` stand-in, `Pence::of`). Negative test on a temp project: bare `Handler`, `Demo*`, `now()` all flagged.
- Still open: hook install (owner: not now), a pass over `mle-backend` `artisan test` (not run: may touch a database), whether `Handler` without an object and bare `handle` stay banned, the CODE-STYLE role-folder wording versus path independence, then the C# check for PHP leaks.
- Owner decision (2026-12-14): method names `leave`/`record`/`apply`/`process`/`run`/`handle` are not banned words; the rule is explicit names (verb + object). The check is a warning-level net. Role folders stay welcome or required, but class names must be complete without them; the guard test checks complete names first.

## C# + Unity preset, step 1 (2026-12-14)
- New preset `modules/standards/presets/csharp-unity.json`, runner `standards_dotnet.py`. The pipeline entry is now neutral (`core/standards_pipeline.py`): the preset names its runner, no preset means an error (no hidden PHP default); `sox standards check --all` needs `--preset`.
- Checks that run today (all ast-grep, C# rules): engine namespace inside a pure library (`using UnityEngine|UnityEditor`; pure libraries = directories with a `.csproj` outside `Unity/`), bare role word or stand-in prefix as a class name (rule generated from the registry word lists), weak method names (warning), direct `DateTime.Now|UtcNow` outside `*Clock.cs`. Tests: `dotnet test <solution>`. Fixer: the project's `dotnet format` on given files.
- Not available yet: our own style step (dotnet format reads only the editorconfig inside the project tree), assembly reference direction (stays in the project's NetArchTest tests), types and analyzers (a build writes bin/obj into the project), rename.
- Tried read-only on Riftbound Vanguard (`check --all --preset csharp-unity`): 83 findings: 0 engine namespaces in the pure library, 61 direct-time (mostly Unity adapters and tests), 21 weak method names (mostly `Apply`/`Run`), 1 bare role word (a nested class named `Reader`). Nothing was changed in that project.
- Leaks from PHP found and fixed: `.php` in an architecture example, the `app/` root in the layout tree, "namespace equals path" (now also package or module), the hidden `php` default of `--all`, `--no-phpstan` flag name (now `--no-types`, old name kept), the layer model assuming folders (new note: layers may be build units), a silent ast-grep failure on an invalid rule file (now reported as a finding).

## C# + Unity preset, step 2 (2026-12-14)
Owner decisions: borrowed and configured beats invented; assembly direction checked by both our checker and the project's NetArchTest; type-aware build as a separate on-request step; time rule is for pure libraries, the engine layer may read engine time.
- Spike result: an existing analyzer (BannedApiAnalyzers, rule RS0030) can be injected from outside with zero project edits: `dotnet build -p:DirectoryBuildPropsPath=<our props> -p:DirectoryBuildTargetsPath=...`; our props import the project's own `Directory.Build.props` first, add the analyzer package and a generated `BannedSymbols.txt`. Build output is redirected to `state/standards/<project>/build/` (obj, bin, project extensions). So no own Roslyn code is needed for the time rule; the own-tool question stays open only for rules no analyzer covers.
- Implemented: step `types` (`sox standards check --build`, on request only), `direct-time` ast-grep step narrowed to pure libraries. The build step downloads the analyzer package on first use (NuGet cache) and builds only non-test pure projects; test projects fail with a shared redirected obj directory (not solved).
- Gotchas found: output paths must be absolute (a relative one lands inside the project and gets compiled, I created and then removed two such stray `state/` dirs in the project, git-ignored); the project's own stale `obj/` must be excluded from compilation; test projects that reference the library break with one shared obj dir.
- Verified on Riftbound Vanguard (read-only): the pure library has 0 banned-time symbols; project status unchanged.
- Still open: our own style step for C# (editorconfig cannot be injected the same way; check whether `dotnet format` honours global properties), assembly reference checker from `.csproj`/`.asmdef`, whether to write own Roslyn rules for bare role words and weak method names (today ast-grep).

## C# + Unity preset, step 3 (2026-12-14)
- Checker `assembly-direction` (files only, no build): a `.csproj` outside the engine folder must not reference engine projects or `UnityEngine`/`UnityEditor`; an `.asmdef` must not reference an editor-only asmdef from a runtime one, nor an engine asmdef from a `noEngineReferences` one. GUID references are resolved through the `.meta` files. It complements the project's own NetArchTest test (owner: both).
- Riftbound Vanguard (read-only): 0 findings, consistent with its own architecture test. Unit tests cover both directions on temp projects.
- Still open: our own style step for C#, own Roslyn rules only where no analyzer covers a rule, build of test projects in the `--build` step.

## Formatting module (2026-12-14)
- Correction: SocratexCodeStyle was already language-independent; what I called "our own style step" was a formatter, and our rules said nothing about formatting. The owner then stated formatting goals: explicit and deterministic, smallest possible diff, easy for AI to read.
- Owner decisions: explicit local types always; multi-line lists one element per line (no width filling); expression-bodied members allowed for one-liners, braces always on control flow.
- New module `style.formatting` (language-neutral section "Formatting" in SOCRATEX-CODE-STYLE.md). PHP preset now maps it to PHP-CS-Fixer rules (trailing commas in multiline lists, fully multiline arguments, single-space operators, no padding, braces, sorted imports); tried on a temp file. C# preset: ast-grep checks `explicit-types` (no `var`) and `braces`; one-element-per-line and trailing commas have no C# tool yet.
- Riftbound Vanguard (read-only) does not follow these two rules today: about 590 `var` declarations and about 1900 control-flow bodies without braces in the pure library. Expect noise; a project can switch the module off with `except: [formatting]` or disable the steps.
- C# fixer spike: an injected global analyzer config is read by `dotnet format`, but `dotnet format style` applied no fix and crashed on a full run ("Changing document properties is not supported"). Open; checkers cover it meanwhile.

## C# fixer (2026-12-14)
- Finding: `dotnet format` takes style options only from an `.editorconfig` inside the tree; an injected global analyzer config is read but its fixes are not applied. So no injection like for the analyzer build.
- Built: our step `socratex-style` works on a mirror copy: the solution's projects (outside the engine folder) are copied to `state/standards/<project>/mirror` without any `.editorconfig`, our generated one (preset `style_editorconfig`) is added at the root, `dotnet format whitespace` and `style` (IDE0007, IDE0008, IDE0011) run on the given files, and only changed files are copied back. Then the project's own `dotnet format` runs (ours first, then the project's). The project tree is only written when a file really changed.
- Tried on a scratch copy of Riftbound Core (not on the real project): a file got explicit types, braces on every body and sorted usings; about 42 seconds, so it is an on-demand or pre-commit-on-few-files step, not a per-keystroke one.
- Limits: projects without a solution file (engine-generated csproj) are skipped; the one-element-per-line and trailing-comma rules still have no C# tool. `--preset NAME` now works on every `sox standards` action when the project's config names none.

