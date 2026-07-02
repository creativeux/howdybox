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
- **Folder layout:** all VoIP.ms-specific repositories live under a per-provider
  subfolder — `app/repositories/voipms/`. That includes the client-owning
  translators (which implement the ABCs) **and** the provider-specific non-
  translators: the DB credentials store (`voipms/account.py`) and the exempt
  raw-capture `voipms/snapshot.py` (each documented in-file as not implementing an
  ABC). The base ABCs (`protocols.py`) and HowdyBox-domain/DB repositories
  (accounts/memberships, phones, users, wizard sessions, parental-controls state)
  stay at the top level of `app/repositories/`. Adding a second provider means a
  new `app/repositories/<provider>/` folder implementing the same ABCs.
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

## Repository writes / commands

Reads translate provider responses into domain models; **writes** are exposed as
**intent-named command methods** in HowdyBox terms — not thin pass-throughs of
provider verbs.

- Name commands for the HowdyBox intent (`apply_routing(did, policy)`,
  `sync_allowed_contacts(did, contacts)`, `raise_registration_interval(sub)`),
  **not** `set_did_routing` / `set_caller_id_filtering` / `order_did`.
- The command owns the provider **choreography**: multi-call sequences and their
  ordering (e.g. delete-then-set a time condition), provider quirks (e.g. the
  15-char TC-name limit), and any set-then-verify or create-then-poll loop.
- The **service** decides *what* to do and in what order (business policy); the
  **repository** decides *how* to make the provider do it. No `set_*` / `del_*` /
  `order_*` provider verb or `VoipMs*` type appears in a service.
- Write failures translate to **domain errors** at the repository boundary, the
  same as reads.
- Services stay testable against a fake repository that records the intents it
  was asked to perform.

## Worked example — CDR

- `app/repositories/protocols.py` — `CdrRepository` ABC + `CallLookupError`.
- `app/repositories/voipms/cdr.py::VoipMsCdrRepository` — owns `VoipMsClient`;
  `fetch_calls()` resolves the DID, requests `getCDR(timezone=0)`, filters,
  normalizes timestamps to UTC, and returns `CallRecord`s.
- `app/services/cdr.py::CDRService(repo: CdrRepository)` — default window, sort,
  `compute_stats`, disposition filter, response assembly. No VoIP.ms anywhere.
- `app/routers/cdr.py` — `CDRService(VoipMsCdrRepository(client))`; maps
  `CallLookupError.kind` → HTTP status.

## Provider credentials

Provider API credentials live in a single generic `provider_account` table
(`app/models/provider.py`), **not** per-provider tables. Columns: `account_id`
(household), a `Provider` enum discriminator, `provider_native_id` (the provider's
own account id — an external identifier, not a secret), and an
`encrypted_credentials` opaque Fernet-encrypted JSON blob whose shape is
provider-defined. `Phone.provider_account_id` is a single real FK to it.

- `ProviderAccountRepository` (top-level DB repo) is provider-agnostic — it deals
  only in the opaque blob, keyed by `(account_id, provider)`.
- Each provider owns a small credential value object mapping the blob ↔ its fields
  (VoIP.ms: `repositories/voipms/credentials.py::VoipMsCredentials`).
- Table-per-provider was rejected: it forces `Phone → account` into a polymorphic
  FK with no DB-enforced integrity that degrades as providers grow.

## Adding a provider

1. Write `<Provider>Client` (raw I/O).
2. Write `<Provider><Concern>Repository` subclassing the existing interface (ABC)
   (translate its shapes → the same HowdyBox domain models; raise the same domain
   errors).
3. Add the `Provider` enum value + a credential value object (blob ↔ fields).
   Credential storage reuses `provider_account` — **no schema migration**.
4. Pick the provider in the router/DI. The service and routers are untouched.

## Migration note

This standard was revised (2026-06-28) from an earlier "service owns I/O /
repository is a stateless translator" model. The rollout is **complete**
(`specs/2026-06-29_feature_providerScopedRollout/`): CDR (reference), then Wave 1
(**balance**, **line directory**, **diagnostics**), Wave 2 (**remediation** —
first write command), Wave 3a (**parental controls** — thin commands), and
Wave 3b (**wizard** — provider factory + from-credentials variant). Every
service/repository pair now follows the provider-scoped model. The **only**
exemption is the diagnostics **snapshot**, which deliberately consumes the raw
client (it captures verbatim API state) and is not routed through a translating
repository.

> Thin-command variant (parental controls): when the provider choreography is
> large and safety-critical, the repository may expose one intent-named command
> per provider operation while the service retains the orchestration and provider
> routing-string encoding. The service stays provider-*type*-free (no `VoipMs*`,
> no client); the encoding is an accepted, deliberate leak.
