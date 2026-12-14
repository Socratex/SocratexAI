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
- The guard checks the ending only. Meaning is left to review (`Manager`, `Helper`, `Util` match `er`/`or` but say nothing: review rejects them).
- Names that are banned on meaning stay banned: `Manager`, `Helper`, `Util`, `Handler` without an object.
- A false positive goes on the data-exception list, never into a rename that makes the name worse.
