---
type: rules
title: SocratexNaming (dictionary: what a role is in a class name)
description: Opt-in dictionary for SocratexCodeStyle: a class name ending in a role does work, any other name is data; the er/or rule, extra roles, data exceptions and a regex for guard tests.
updated: 2026-12-12
---

# 📖 SocratexNaming

OPTIONAL. Part of SocratexCodeStyle (`SOCRATEX-CODE-STYLE.md`, section Names). Applies with it.
Goal: a reader sees from the class name whether it DOES work (role) or only holds data.

## 🧭 The rule
1. A name ending in `er` or `or` is a ROLE (agent noun).  
   Examples: `Controller`, `Handler`, `Writer`, `Reader`, `Validator`, `Calculator`, `Mapper`, `Logger`, `Timer`, `Planner`, `Checker`.
2. A name ending in an EXTRA ROLE word is a role too (no `er`/`or`):  
   `Service`, `Repository`, `ReadRepository`, `WriteRepository`, `Client`, `Policy`, `Command` (console), `Factory`.
3. A name ending in a FRAMEWORK SUFFIX is allowed where the framework requires it:  
   `Listener`, `Extension`, `Pass`, `Middleware`, `Driver`, `Connection`, `Statement`, `Processor`, `Provider`, `Exception`.  
   The project glossary names which ones it uses.
4. A DATA EXCEPTION ends in `er`/`or` but is data, not a role.  
   Starter list: `Order`, `Customer`, `User`, `Error`, `Number`, `Folder`, `Header`, `Layer`, `Color`, `Identifier`, `Parameter`, `Border`, `Letter`, `Buffer`, `Cluster`.  
   The project keeps its own list in its glossary and guard test. Every entry has a one-line reason.
5. Everything else is data (DTO, value object, enum): fields and reading its own fields.
6. `Check` is data (a result), `Checker` is the role.

## 🤖 Regex for a guard test
```
role      : /(er|or)$/            minus the data exceptions
extra role: /(Service|Repository|Client|Policy|Command|Factory)$/
framework : /(Listener|Extension|Pass|Middleware|Driver|Connection|Statement|Processor|Provider|Exception)$/
```
- Check order: data exception, then role (`er`/`or`), then extra role, then framework suffix.
- A class that takes a collaborator (service, repository, logger...) in its constructor must match one of the role patterns.
- A role that is not covered by a pattern needs a one-line reason in the project glossary.

## ⚠️ Limits
- The guard checks the ending only. Meaning is left to review.
- `Manager`, `Helper`, `Util` are allowed (they match the role pattern). A project may ban them in its own glossary.
- A bare role word (`Handler`, `Service`, `Mapper`) is never a class name.  
  The class name says what it works on, as if the path did not exist (`PaymentEventHandler`, not `Handler` in `Payment/`).  
  As a variable, property or parameter a bare role word is fine when the class or method already says the object (`$handler` in a class that has one handler).
- A false positive goes on the data-exception list, never into a rename that makes the name worse.

## 🧭 Path independence
- A class name must be understood without its namespace or folder: no `Payment\Handler`, no `Invoice\Service`.
- The path adds grouping, not meaning. Move the file and the name still says what it is.
- Two classes in different folders do not share one short name (`Invoice\Validator` and `Order\Validator`): each carries its noun (`InvoiceValidator`, `OrderValidator`).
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
