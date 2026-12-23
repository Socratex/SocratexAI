---
type: rules
title: SocratexNaming (language-independent: what a role is in a name)
description: Opt-in dictionary for SocratexCodeStyle: a name ending in a role does work, any other name is data; the er/or rule, path independence and where per-language lists live (presets).
updated: 2026-12-14
---

# 📖 SocratexNaming

<!-- rule: socratex-naming.convention
title: 🏷️ Naming convention
description: A name says whether a thing does work or only holds data.
section: code.style
covers: ["A name ending in er or or is a role", "Everything else is data", "Applies to classes, variables, methods and paths"]
when: naming classes, variables, methods or paths
-->
OPTIONAL. Off until a preset or a project switches this rule on; SocratexCodeStyle (`SOCRATEX-CODE-STYLE.md`, section Names) uses it too.
Goal: a reader sees from the name whether the thing DOES work (role) or only holds data.

## 🌐 Language independence
- This document does not depend on a programming language. It talks about names: of classes (or types), variables, properties, parameters, methods and paths.
- Code and names are English (core rule), so the role grammar is English: agent nouns end in `er` / `or`.
- Anything that differs per language or framework lives in a language preset (`modules/standards/presets/<lang>.json`), never here: framework suffixes, extra role words, starter data exceptions, and the tools that check the rules. A new language adds a preset and changes nothing in this document.
- Examples below use PascalCase type names and `/` as the path separator only as notation. Casing and separators follow the language (`payment_event_handler`, `PaymentEventHandler`); the rule is about the words.
- "Class" means the language's named unit of behaviour or data (class, struct, record, MonoBehaviour, module).

## 🧭 The rule
1. A name ending in `er` or `or` is a ROLE (agent noun).  
   Examples: `Controller`, `Handler`, `Writer`, `Reader`, `Validator`, `Calculator`, `Mapper`, `Logger`, `Timer`, `Planner`, `Checker`.
2. A name ending in a UNIVERSAL EXTRA ROLE word is a role too (no `er`/`or`):  
   `Service`, `Repository`, `ReadRepository`, `WriteRepository`, `Client`, `Policy`, `Factory`.  
   The list is in `modules/standards/registry.json` (`naming.extra_roles`). A language preset may add words.
3. A FRAMEWORK SUFFIX is allowed where the framework requires it. The list comes from the language preset (`roles.framework_suffixes`).  
   The project glossary names which ones it uses.
4. A DATA EXCEPTION ends in `er`/`or` but is data, not a role.  
   Starter list: the language preset (`roles.data_exceptions`).  
   The project keeps its own list in its glossary and guard test. Every entry has a one-line reason.
5. Everything else is data (DTO, value object, enum): fields and reading its own fields.
6. `Check` is data (a result), `Checker` is the role.

## 🤖 Pattern for a guard test
```
role      : name ends in er|or            minus the data exceptions
extra role: name ends in one of naming.extra_roles + preset roles.extra_roles
framework : name ends in one of preset roles.framework_suffixes
```
- Check order: data exception, then role (`er`/`or`), then extra role, then framework suffix.
- A class that takes a collaborator (service, repository, logger...) in its constructor must match one of the patterns.
- A role that is not covered needs a one-line reason in the project glossary.
- The test runs in the language's own tooling (see the preset's `tools`); the lists come from the registry and the preset.

## ⚠️ Limits
- The guard checks the ending only. Meaning is left to review.
- `Manager`, `Helper`, `Util` are allowed (they match the role pattern). A project may ban them in its own glossary.
- A bare role word (`Handler`, `Service`, `Mapper`) is never a class name.  
  The class name says what it works on, as if the path did not exist (`PaymentEventHandler`, not `Handler` in `Payment/`).  
  As a variable, property or parameter a bare role word is fine when the class or method already says the object (`handler` in a class that has one handler).
- A false positive goes on the data-exception list, never into a rename that makes the name worse.

## 🧭 Path independence
- A class name must be understood without its namespace or folder: no `Payment/Handler`, no `Invoice/Service`.
- The path adds grouping, not meaning. Move the file and the name still says what it is.
- Two classes in different folders do not share one short name (`Invoice/Validator` and `Order/Validator`): each carries its noun (`InvoiceValidator`, `OrderValidator`).
- Same for a name read in a call or a log line: no need to see the import to know what it is.
- Guard test: the class name has a noun before the role word (a bare role word fails), and a short name is unique across the project (allowlist with a reason).

Rule in one line: the class name alone holds the full noun and the role; the folder may repeat it or not, and never supplies part of it.

| Path | Verdict | Why |
|---|---|---|
| `<slice>/Handler/PaymentEventHandler` | ok | name complete, folder repeats the role |
| `<slice>/Payment/PaymentEventHandler` | ok | name complete, folder is only grouping |
| `<slice>/Handler/PaymentEvent` | no | role missing in the name (a bare noun is data) |
| `<slice>/Handler/Payment` | no | role missing in the name |
| `<slice>/Payment/EventHandler` | no | noun `Payment` comes from the folder |
| `<slice>/Payment/Handler` | no | noun and object come from the folder |

Guard test: take the class name only (no path); it must be noun(s) plus a role word, and the noun part must not be empty or a bare role word. Checking the name against its folder is not needed for this rule.
