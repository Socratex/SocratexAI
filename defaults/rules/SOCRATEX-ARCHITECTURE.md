---
type: rules
title: SocratexArchitecture (optional, four layers per business context)
description: Opt-in folder architecture for business code - contexts split into Application, Domain, Infrastructure and View, then into business sub-domains.
updated: 2026-12-10
---

# 🏛️ SocratexArchitecture

OPTIONAL. Not part of the core rules. It applies only to a project that enabled the extension `socratex-architecture` (`sox ext enable socratex-architecture` in the project config layer) or whose own rules name it. The project's own rules win. Existing code keeps its layout unless the owner asks for a migration.

## 🧱 The four layers
- **Application**: use cases, orchestration, command and query handlers. Knows the domain, never HTTP or the database.
- **Domain**: entities, value objects, business rules, invariants. Knows nothing outside itself.
- **Infrastructure**: persistence, external APIs, messaging, implementations of adapters and ports.
- **View**: views and controllers (what talks to the user or the caller).

Dependency direction: `View` -> `Application` -> `Domain`. `Infrastructure` implements the ports declared in `Application` and `Domain`. `Domain` depends on nobody.

## 📁 Layout
```
app/
├── Contexts/                 business contexts
│   └── <Context>/            e.g. Invoices, Warehouse
│       ├── Application/<SubDomain>/
│       ├── Domain/<SubDomain>/
│       ├── Infrastructure/<SubDomain>/
│       └── View/<SubDomain>/
├── Shared/                   shared between contexts (something that lies between two contexts); same four layers when needed
└── Common/                   generic, no business meaning (the project's own kit)
```
- First split is by business context, second by layer, third by business sub-domain (e.g. `InvoiceEntry`), never by technical type.
- A class that belongs to two contexts moves to `Shared`; a class with no business meaning moves to `Common`.
- Every context has the same four layer folders; an empty layer is not created until it has a class.

## 🔗 With SocratexCodeStyle
- The layers are the level above the role folders: `Application/InvoiceEntry/InvoiceEntryService.php`, `Infrastructure/InvoiceEntry/InvoiceEntryReadRepository.php`.
- Class names keep their role suffix (Service, Handler, ReadRepository, WriteRepository, Controller...). The `Repository/Read` and `Repository/Write` sub-folders are not used: the layer and the sub-domain already say where a class lives.
- A role belongs to one layer: Controller and view data in `View`; Service, Handler, Validator, Policy in `Application` (pure rules about an entity in `Domain`); Repository implementations, Client, Writer in `Infrastructure`; entities, value objects, Calculator in `Domain`.

## 🧪 Checks
- A guard test fails when `Domain` imports from `Application`, `Infrastructure` or `View`, when `Application` imports from `Infrastructure` or `View`, or when a context imports another context's layers directly (go through `Shared` or an interface).
