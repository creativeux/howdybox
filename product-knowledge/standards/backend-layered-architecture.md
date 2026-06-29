---
scope: [backend]
severity: must
keywords: [service, repository, client, architecture, layer, voipms, api, provider, protocol]
---
# Backend Layered Architecture: Service → Repository → Client

## Standard

All backend external integrations follow a layered pattern where **services are
HowdyBox-centric** and **repositories are provider-scoped translators**:

```
Router → Service (HowdyBox domain)
              │  depends on an interface (ABC)
              ▼
        <Concern>Repository (ABC)             ← HowdyBox-owned contract
              ▲ subclasses
        <Provider><Concern>Repository         ← provider-scoped
              │  owns
              ▼
        <Provider>Client                      ← raw provider I/O
```

A repository owns one provider's client for one concern, calls it, and converts
that provider's response shapes into HowdyBox domain models. The service depends
only on the repository **protocol** and contains no provider knowledge. Adding a
second provider = a new client + a new repository implementing the same
protocol, with **zero service changes**.

### Client (`app/clients/`)
- Raw API communication only; returns Pydantic models mirroring the external
  API's response shape.
- No business logic, no translation to domain models, no timezone/unit
  normalization.
- One client per external service (e.g., `voipms.py`).

### Repository (`app/repositories/`)
- **Provider-scoped data gateway + translator.** One repository per provider per
  concern (e.g., `VoipMsCdrRepository`).
- **Owns** its client and is the only place that calls it for that concern.
- Converts provider inputs (HowdyBox terms — a DID, a date range) into provider
  calls, and provider responses into **HowdyBox domain models**, including
  timezone normalization, unit conversion, and provider quirks.
- Subclasses a **provider-agnostic interface** — an `abc.ABC` with
  `@abstractmethod`s, in `app/repositories/protocols.py` — that HowdyBox owns.
  The ABC enforces the contract at runtime (a missing method ⇒ `TypeError` on
  instantiation), so an incomplete provider repository fails in the test suite.
- Raises **domain-level errors** (e.g., `CallLookupError`), never provider
  exceptions.
- Handles DB reads/writes where a feature persists state.

### Service (`app/services/`)
- **HowdyBox-centric business logic.** Depends only on a repository interface
  (the ABC, injected); never on a client or a provider type.
- Owns policy, filtering, aggregation/stats, response assembly, and any
  cross-provider orchestration.
- Contains **no** provider method names, `timezone=` arguments, or `VoipMs*`
  types.
- The only layer routers call.

## Rules

- Routers never call repositories or clients directly.
- `VoipMs*` (and any provider) request/response types appear **only** in that
  provider's client and its repositories — never in a service, router, or API
  response schema.
- Services import repository **interfaces** (the ABCs), not concrete repositories
  or clients.
- A repository may import its client; a service may **not** import a client.
- Each layer is independently testable: services with a fake repository (no
  provider mocking), repositories with a mocked client.

## Worked example — CDR

- `app/repositories/protocols.py` — `CdrRepository` ABC + `CallLookupError`.
- `app/repositories/cdr.py::VoipMsCdrRepository` — owns `VoipMsClient`;
  `fetch_calls()` resolves the DID, requests `getCDR(timezone=0)`, filters,
  normalizes timestamps to UTC, and returns `CallRecord`s.
- `app/services/cdr.py::CDRService(repo: CdrRepository)` — default window, sort,
  `compute_stats`, disposition filter, response assembly. No VoIP.ms anywhere.
- `app/routers/cdr.py` — `CDRService(VoipMsCdrRepository(client))`; maps
  `CallLookupError.kind` → HTTP status.

## Adding a provider

1. Write `<Provider>Client` (raw I/O).
2. Write `<Provider><Concern>Repository` subclassing the existing interface (ABC)
   (translate its shapes → the same HowdyBox domain models; raise the same domain
   errors).
3. Pick the provider in the router/DI. The service and routers are untouched.

## Migration note

This standard was revised (2026-06-28) from an earlier "service owns I/O /
repository is a stateless translator" model. Existing pairs not yet migrated
(parental controls, diagnostics, snapshot, balance, routing, wizard) adopt this
shape opportunistically when next touched. See
`specs/2026-06-28_feature_providerScopedRepositories/`. Note: the diagnostics
**snapshot** deliberately consumes the raw client (it captures verbatim API
state) and is exempt from routing through a translating repository.
