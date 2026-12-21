---
type: rules
title: SocratexArchitecture (optional, ADIV: four layers per business context)
description: Opt-in rules for structuring a business backend: contexts split into Application, Domain, Infrastructure and View, then into business sub-domains; where every kind of class goes, which imports are allowed and how to start or migrate a project.
updated: 2026-12-14
---

# 🏛️ SocratexArchitecture (ADIV)

<!-- rule: socratex-architecture.intro -->
OPTIONAL. Not part of the core rules. It applies only to a project that enabled the extension `socratex-architecture` (`sox ext enable socratex-architecture` in the project config layer) or whose own rules name it. The project's own rules win. Existing code keeps its layout unless the owner asks for a migration.

Origin: a pragmatic compromise of Herberto Graça's "Explicit Architecture" (DDD, hexagonal, onion, clean, CQRS put together; https://herbertograca.com/2017/11/16/explicit-architecture-01-ddd-hexagonal-onion-clean-cqrs-how-i-put-it-all-together/): ports in the core, adapters outside, four folders instead of the full ring model.

ADIV = **A**pplication, **D**omain, **I**nfrastructure, **V**iew. It sits above SocratexCodeStyle (`SOCRATEX-CODE-STYLE.md`): that one says how a class is named and written, this one says where it lives and what it may import. The rules are language-independent; language-specific details (analyser tools, framework classes) live in the language preset (`modules/standards/presets/<lang>.json`). "Class" means the language's named unit (class, struct, record, component).

<!-- rule: socratex-architecture.the-four-layers -->
## 🧱 The four layers
- **Application**: use cases, orchestration, command and query handlers, input data, validators, answers. Knows the domain and uses the ports declared there; never a concrete database or client class.
- **Domain**: entities, value objects, enums, business rules (policies, calculators), stored shapes (rows) of the context's own tables, domain exceptions, and the **ports** (interfaces of repositories, clients, writers) that Application needs. Depends on nobody.
- **Infrastructure**: persistence, external APIs, messaging, health probes, implementations of the ports declared in Domain, the context's composition root (dependency wiring).
- **View**: everything a caller or an operator sees or triggers: controllers, console commands, API schema and docs, response mappers, route file, response-shaped data (`View/Data/`). Things that are shown together live next to each other (one folder per screen, endpoint group or command family), not spread by technical kind.

Who may depend on whom:
- Application -> Domain: yes.
- Infrastructure -> Domain: yes.
- Application -> Infrastructure: never. Application and Infrastructure talk only through the interfaces (ports) declared in Domain; Infrastructure implements them, Application uses them.
- View <-> Application: either may depend on the other (a controller calls a service, a service may return view data).
- View -> Infrastructure and Infrastructure -> View: no. View may use Domain.
- Domain depends on nobody. `Common` is visible to everyone.

<!-- rule: socratex-architecture.layout -->
## 📁 Layout
```
<source root>/
├── Contexts/                  business contexts
│   └── <Context>/             e.g. Invoices, Warehouse
│       ├── Application/[<SubDomain>/]
│       ├── Domain/[<SubDomain>/]
│       ├── Infrastructure/[<SubDomain>/]
│       └── View/[<SubDomain>/]      (+ View/Data/, routes file)
├── Shared/<Layer>/<SubDomain>/      generic code several contexts use, no business entity of any one context
└── Common/                          no business meaning at all (the project's own kit; one-way: it imports nothing of the app)
```
- Namespace (or package, module) equals path. First split is by business context, second by layer, third by business sub-domain, never by technical type.
- The app itself is the top business domain: when the whole application is one product, its contexts sit directly in `app/Contexts/`, there is no extra "product" context.
- A context gets a sub-domain folder only when it has more than one (`Application/InvoiceEntry/`, `Application/InvoiceRun/`). A context with one sub-domain keeps classes directly in the layer folder.
- A layer folder is created only when the context has a class for it. No empty folders.
- Role folders (`Controller/`, `Service/`, `Repository/Read|Write`) are not used: the layer, the sub-domain and the class suffix say what a class is.

- Layers as build units: where the language has build boundaries (assemblies, projects, modules, packages), a layer may be a build unit instead of a folder. A pure library holds Domain and Application and may not reference the engine or framework; the engine or framework assembly holds View and Infrastructure and references the library, never the other way. The import rules below stay the same; they are enforced by references instead of folder names. Folder names inside a build unit are then the project's own (the language preset says how each is checked).

<!-- rule: socratex-architecture.where-each-kind-of -->
## 🗺️ Where each kind of class goes
| Class | Layer |
|---|---|
| Controller, console command, API schema, response mapper, route file | View |
| Response-shaped data (what screens and the API return) | View, `View/Data/` (Application may use it) |
| Service, Handler, Validator | Application |
| Request-shaped input data | Application |
| Answer / refusal envelope of a use case | Application |
| Port (repository, client, writer interface) | Domain |
| Concrete boundary not built yet (no interface, no I/O) | Application (its interface goes to Domain when the boundary is built) |
| Entity, value object, enum, row (stored shape of an own table) | Domain |
| Policy, Calculator, Factory, Mapper that import only Domain | Domain |
| Policy, Calculator, Factory that use a port or only Domain classes | Domain |
| Policy, Calculator, Factory that build view data, orchestrate or log | Application (name unchanged) |
| Domain exception | Domain (it must not import HTTP; render it in the exception handler) |
| Database repository implementation, HTTP / queue client, writer, foreign-shape formatter | Infrastructure |
| Health check (probes the running system) | Infrastructure |
| The context's composition root (dependency wiring) | Infrastructure |
| Clock, generic helpers with no business meaning | Common |
| Business value used by many contexts (money), answer envelope used by many | Shared |

How a class gets its layer, in this order: (1) framework entry points and the kit stay where they are; (2) the class suffix gives a start layer from the table; (3) purity: a Policy / Calculator / Factory stays Domain only while every class of the app it imports is Domain (ports are Domain), otherwise it is Application (repeat until nothing moves, a chain moves together); (4) a short override list holds the judgements, each with a reason.

How a sub-domain is chosen: by the business noun the class is about, not by its technical kind. A big shared pile is cut by that noun; the noun that most classes import becomes its own context (the core entity of the app is a context, not "Shared").

<!-- rule: socratex-architecture.import-rules -->
## 🔒 Import rules (checked by a guard test)
1. Domain imports nothing from Application, Infrastructure or View.
2. Application imports nothing from Infrastructure; it may import View (view data) and Domain.
3. Infrastructure imports only Domain (and Common); nothing from Application or View.
4. View imports nothing from Infrastructure (inject the port); it may import Application and Domain.
5. Context to context: only the other context's Domain, Application and View data, never its Infrastructure or the rest of its View, and only along an edge listed in the test with a reason. A new edge is a design decision.
6. Every class sits under a layer folder (or is Common / a framework entry point) and its suffix is allowed in that layer.
7. A declarative binding on a port (an attribute or annotation naming its implementation) is not an import. A composition root (the wiring module) may import another context's Infrastructure from a named allowlist.
8. Framework HTTP request and response classes never appear in Domain or Application: controllers unpack the request into input data, exceptions are rendered by the handler. Transactions and logging in Application services are allowed unless the project decides on a transaction port.
9. Every allowlist entry in the test carries a reason and is checked for staleness (it must still match a real import).

<!-- rule: socratex-architecture.read-path -->
## 📖 Read path (module `read-path`)
- A query does not have to go through the domain model. A read handler asks a read port (declared in Domain, implemented in Infrastructure) and returns view data directly.
- Reads never change state; a handler is either a read handler or a write handler, never both (this is the read/write split of SocratexCodeStyle seen from the layers).
- The write path keeps the full domain: entities, rules, write port. No rule of the business is copied into a read handler; if a read needs a rule, the rule is a Domain policy both paths call.

<!-- rule: socratex-architecture.anti-corruption -->
## 🛡️ Anti-corruption (module `anti-corruption`)
- A foreign system (another service, a vendor API, a legacy table) has its own shapes and names. Those shapes stop in Infrastructure.
- One translator per foreign system maps the foreign shape to domain types (and back for writes). The port in Domain speaks only domain words.
- A foreign field name, status code or enum never appears in Domain or Application. When the foreign model changes, only the translator changes.

<!-- rule: socratex-architecture.domain-events -->
## 📣 Domain events (module `domain-events`, opt-in)
- A business fact that already happened is a past-tense event: `InvoicePaid`, never `PayInvoice`. It is a plain data class in Domain.
- Domain code raises it; Application handlers react (send, project, call another context). The raiser does not know the handlers.
- An event is a stored contract: renaming or reshaping one is a migration, not a refactor. Across contexts, only the event type crosses (rule 5 of the import rules).

<!-- rule: socratex-architecture.aggregates -->
## 🧺 Aggregates (module `aggregates`, opt-in)
- Entities that must stay consistent together form one aggregate with one root entity. Outside code holds and loads only the root.
- Rules that span the group live on the root; one write port per aggregate loads and saves the whole group in one transaction.
- Other aggregates are referenced by identity, not by object. A change that needs two aggregates in one transaction is a design smell: split it or use an event.

<!-- rule: socratex-architecture.composition -->
## 🧩 Composition
- A context has its own routes file in `View/` and its own composition root in `Infrastructure/` when it needs one; the framework-level one stays at the app root. Route paths, middleware and permission strings are not changed by moving a file.
- Console commands are View (a caller-facing entry point, like a controller); handlers driven by messages or schedules are Application.
- Tests describe behaviour, do not mirror the folder layout and survive a full move of classes. Test doubles live in the tests' own support folder.

<!-- rule: socratex-architecture.new-project-or-new -->
## 🚀 New project or new context
1. Name the business contexts (nouns the business uses), not technical modules.
2. Create only the layer folders you have classes for; add a sub-domain folder only for the second sub-domain.
3. Write the guard test first (layers and context edges), with an empty allowlist.
4. Put every port (interface) in Domain and its implementation in Infrastructure in the same sub-domain.
5. Anything used by two contexts: first check whether one of them owns the noun (then import along a declared edge); only then move it to Shared.
6. Update the project's index and decision records (a new context, a new edge).

<!-- rule: socratex-architecture.migrating-existing-code -->
## 🔁 Migrating existing code
- Moves and renames only; behaviour and stored strings (tables, events, permissions, API and route paths) do not change. A deliberate fix (a leak the layers expose) is its own small change with its own test, named in the commit.
- Order: write the target and decide every real choice with the owner as side-by-side variants; generate a class map (every class: current place, target place, layer, chunk) with a script, never by hand; run chunks of about 40 classes that do not touch the same files, each one session, committed and gated (tests, static analysis, formatter, build or autoload check, leftover-name grep, route-list baseline when routes move); a guard test in dual mode (old layout or new) until the last move, then rewritten to the final layout; cleanup of empty folders and docs last.
- A move script (namespace or package, file, every reference in code, strings and docs) beats hand edits; keep it outside the repository tree.

<!-- rule: socratex-architecture.with-socratexcodestyle -->
## 🔗 With SocratexCodeStyle
- Class names keep their role suffix (Service, Handler, ReadRepository, WriteRepository, Controller...). The `Repository/Read|Write` sub-folders are not used: layer and sub-domain already say where a class lives (`Infrastructure/InvoiceEntry/DbInvoiceEntryReadRepository`).
- Banned method names, the role rule (`er`/`or` plus extra roles), `Clock`, `Money` and the refusal envelope from SocratexCodeStyle stay in force; the guard test checks suffix-to-layer instead of folder-to-suffix.
