---
scope: [backend]
severity: must
keywords: [service, repository, client, architecture, layer, voipms, api, provider, protocol, adapter, registry, get_provider, architecture test]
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

> **Contracts state intent in HowdyBox terms. Adapters own mechanism.**
> Nothing outside a provider's package names that provider's objects,
> parameters, identifier formats, limits or quirks. (WS8 of
> `specs/2026-07-11_feature_openCoreManagedService/`.)

### Provider adapter and composition (WS8a)

Each provider is one **adapter** (`ProviderAdapter`, `app/providers/base.py`)
registered by string slug in `app/providers/registry.py`, the composition root.
`app.dependencies.get_provider(session, account_id, did=None)` turns the stored
`provider_account` row into a `BoundProvider` (one client per request, closed
once by the caller), whose accessors hand out the repository ABCs. Routers ask
`get_provider` for access and pass the repositories to services; they never
construct a provider repository or client. Before a row exists (the wizard's
connect step) and with no account (`/health`), code uses
`get_adapter(settings.provider)` and the adapter's connection-lifecycle
methods (`verify_connection`, `check_connection`, `describe_connection`,
`ping`).

**No provider import outside a provider package and the composition root.**
`app/services/`, `app/routers/`, `app/models/`, `app/providers/`,
`app/repositories/protocols.py` and `app/dependencies.py` never import
`app.clients` or a provider package (`app/repositories/<provider>/`).
`backend/tests/test_architecture.py` enforces this in the quality gate. Its
allow-list (`services/snapshot.py`, `models/snapshot.py` — the snapshot
exemption — and `providers/registry.py`) may shrink, never grow, without a
spec. No router is on it.

### Client (`app/clients/`)
- Raw API communication only; returns Pydantic models mirroring the external
  API's response shape. Those wire models live in the provider package
  (`app/repositories/voipms/models/`), never in `app/models/`, which holds
  HowdyBox domain and API models only (except `models/snapshot.py`, the
  snapshot exemption).
- No business logic, no translation to domain models, no timezone/unit
  normalization.
- One client per external service (e.g., `voipms.py`).

### Repository (`app/repositories/`)
- **Provider-scoped data gateway + translator.** One repository per provider per
  concern (e.g., `VoipMsCdrRepository`).
- **Folder layout:** all VoIP.ms-specific code lives under a per-provider
  package — `app/repositories/voipms/`: the client-owning translators (which
  implement the ABCs), the adapter (`voipms/adapter.py`), the provider's error
  classification (`voipms/errors.py`), its wire-response models
  (`voipms/models/`), the credential value object (`voipms/credentials.py`)
  and the exempt raw capture (`voipms/snapshot.py`, `voipms/snapshot_source.py`). The base ABCs (`protocols.py`) and HowdyBox-domain/DB repositories
  (accounts/memberships, phones, users, wizard sessions, parental-controls state)
  stay at the top level of `app/repositories/`. Adding a second provider means a
  new `app/repositories/<provider>/` folder implementing the same ABCs.
- Is the only place that calls its client for that concern. It reaches the
  client through the provider's access object (VoIP.ms: `VoipMsAccess`, which
  holds the client, the household's scope under shared tenancy and its
  recorded provider refs; see `extension-architecture.md`). A repository handed
  out by a `BoundProvider` does not close the client (`owns_client=False`): the
  binding owns it and closes it once.
- Converts provider inputs (HowdyBox terms — a DID, a date range) into provider
  calls, and provider responses into **HowdyBox domain models**, including
  timezone normalization, unit conversion, and provider quirks.
- Subclasses a **provider-agnostic interface** — an `abc.ABC` with
  `@abstractmethod`s, in `app/repositories/protocols.py` — that HowdyBox owns.
  The ABC enforces the contract at runtime (a missing method ⇒ `TypeError` on
  instantiation), so an incomplete provider repository fails in the test suite.
- Raises **domain-level errors** (e.g., `CallLookupError`), never provider
  exceptions. Each provider classifies its own exceptions into
  `ProviderErrorKind`; `protocols.py` imports no provider module.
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
  provider mocking), repositories with a mocked client (VoIP.ms: wrapped in
  `VoipMsAccess(client)`).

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
- `app/repositories/voipms/cdr.py::VoipMsCdrRepository(access: VoipMsAccess)` —
  `fetch_calls()` resolves the DID, requests `getCDR(timezone=0)` (scoped:
  `getResellerCDR client=`), filters, normalizes timestamps to UTC, and returns
  `CallRecord`s.
- `app/services/cdr.py::CDRService(repo: CdrRepository)` — default window, sort,
  `compute_stats`, disposition filter, response assembly. No VoIP.ms anywhere.
- `app/routers/cdr.py` — `provider = get_provider(session, account_id, did)`,
  `CDRService(provider.cdr())`, `await provider.close()`; maps
  `CallLookupError.kind` → HTTP status.

## Provider credentials

Provider API credentials live in a single generic `provider_account` table
(`app/models/provider.py`), **not** per-provider tables. Columns: `account_id`
(household), a `provider` string slug (the registered adapter's; the `Provider`
enum only names the in-tree slugs), `provider_native_id` (the provider's
own account id — an external identifier, not a secret), and an
`encrypted_credentials` opaque Fernet-encrypted JSON blob whose shape is
provider-defined. `Phone.provider_account_id` is a single real FK to it.

- `ProviderAccountRepository` (top-level DB repo) is provider-agnostic — it deals
  only in the opaque blob, keyed by `(account_id, provider)`.
- Each provider owns a small credential value object mapping the blob ↔ its fields
  (VoIP.ms: `repositories/voipms/credentials.py` — `VoipMsCredentials` writes a
  direct row; `VoipMsStoredCredentials` is the `direct` | `delegated` union read
  by `parse_stored_credentials`, a blob without `kind` being `direct`).
- Table-per-provider was rejected: it forces `Phone → account` into a polymorphic
  FK with no DB-enforced integrity that degrades as providers grow.

## Adding a provider

1. Create the provider package `app/repositories/<provider>/` with its client
   (raw I/O; the client may live in `app/clients/`), wire models and error
   classification.
2. Write `<Provider><Concern>Repository` subclassing each existing interface
   (ABC) (translate its shapes → the same HowdyBox domain models; raise the same
   domain errors), plus a credential value object (blob ↔ fields). Credential
   storage reuses `provider_account` — **no schema migration**.
3. Write the adapter (`ProviderAdapter` + `BoundProvider`) and register it under
   a new string slug in `app/providers/registry.py` (no enum change). Select it
   with `PROVIDER=<slug>`. Services, routers and tables are untouched.
   `bind` and `check_connection` take a keyword-only `tenancy`; declare
   `capabilities.shared_tenancy=True` only if the adapter confines every call
   to the household's slice under `ProviderTenancy.SHARED` (start-up refuses a
   `SHARED` strategy otherwise).

For call policy (parental controls), a provider implements
`CallPolicyRepository` and proves it with the behaviour suite
(`tests/behaviour/`, WS8b). Until WS8b-2 replaces the wizard contract, a second
provider must still implement the mechanism-shaped `WizardProviderRepository`.

## Call-policy contract (WS8b)

`ParentalControlsService` states the `CallPolicy` it wants (`app/models/call_policy.py`)
and hands it to the provider's `CallPolicyRepository` with the handles stored now.
The provider decides the calls; the call-policy services
(`services/parental_controls.py`, `services/call_policy.py`) build no routing
string and name no provider object (enforced by `tests/test_architecture.py`).

- **Aspects.** `apply(desired, current, change)` makes the provider hold `desired`
  for the aspects (`ADMISSION`, `HOURS`, `INTERNATIONAL`) and contacts `change`
  names, and nothing else; `reconcile(desired, current)` brings the whole line to
  `desired` (off: routing, contacts and windows, never the lock).
  `attach_line` finds the line and the voicemail box.
- **Handles.** Opaque refs to provider objects (per contact, per window), stored by
  the service and passed back as `current`. `apply` and `reconcile` return the full
  new set.
- **`stores_rules`.** A provider that keeps rules (VoIP.ms) answers real handles; a
  call-time provider (`stores_rules=False`) answers `""` and stores nothing. Such an
  adapter is expected to decide each call with `decide(policy_for(...))`
  (`app/call_decision.py`, `app/services/call_policy.py`). No call-time adapter or
  decision endpoint exists yet; the tests' memory provider stands in for one.
- **Ring on unreachable (a requirement).** A call-time adapter **must** set the
  provider's fallback to ring the line when its decision endpoint is unreachable
  (connection failure, timeout, 5xx or a malformed answer): the safe default for a
  child's home phone.
- **Failure contract.** Once a write has been sent, any failure is a
  `PolicyApplyError` carrying the handles that exist now (authoritative) and the
  refs that may be orphaned. The service rolls the rows back, stores those handles,
  and raises the original cause. Enable commits its row off first (D10).
- **Concurrency.** Overlapping writes to one line are not serialised; the last
  write wins and the next save or sync converges the line (WS8b §6).

## Migration note

This standard was revised (2026-06-28) from an earlier "service owns I/O /
repository is a stateless translator" model. The rollout is **complete**
(`specs/2026-06-29_feature_providerScopedRollout/`): CDR (reference), then Wave 1
(**balance**, **line directory**, **diagnostics**), Wave 2 (**remediation** —
first write command), Wave 3a (**parental controls** — thin commands), and
Wave 3b (**wizard** — provider factory + from-credentials variant). WS8a
(2026-11-30) added the adapter, registry, `get_provider` and the architecture
test. Every
service/repository pair now follows the provider-scoped model. The **only**
exemption is the diagnostics **snapshot**, which deliberately consumes the raw
client (it captures verbatim API state) and is not routed through a translating
repository.

> Thin-command variant (provisioning only, until WS8b-2): when the provider
> choreography is large and safety-critical, the repository may expose one
> intent-named command per provider operation while the service retains the
> orchestration and provider routing-string encoding. Call policy no longer uses
> it: see "Call-policy contract". The service stays provider-*type*-free (no `VoipMs*`,
> no client); the encoding is an accepted, deliberate leak.
