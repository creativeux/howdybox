# Specification — Provider-Scoped Rollout, Wave 1 (read-only verticals)

Part of `specs/2026-06-29_feature_providerScopedRollout/` (see `plan.md`).
This spec details **Wave 1 only**. Waves 2–3 get their own specs.

## Overview

Convert the three remaining **read-only** service/repository pairs to the
provider-scoped layering already proven by CDR, and ratify (in the enforced
standard) the **write/command pattern** that Waves 2–3 will need.

**In scope (Wave 1):**
- `balance` — `BalanceService` owns the client + calls `get_balance()`.
- `voipms_account` — `AccountService` owns the client + `list_dids` /
  `list_voicemails`. **Also renamed** (see Naming).
- `diagnostics` — `DiagnosticsService` owns the client + a 4-call gather + TC
  re-evaluation.

**Behavior-preserving.** No `/api/*` contract, response schema, or DB change.
Existing router/API tests must pass unchanged.

### Correction to `plan.md`

The plan said `voipms_account` would exercise "a mixed read + write/command
shape." Reading the code: **all three Wave-1 services are pure reads** — there is
no write to exercise here. Wave 1 therefore *designs and documents* the
write/command pattern in the standard (so it is ratified before the giants), and
**Wave 2 (remediation) is the first wave to actually implement a write command.**
This is the only change from the plan.

---

## Target design per concern

Each follows the CDR recipe: HowdyBox-owned ABC in `repositories/protocols.py`,
a `VoipMs*Repository` that **owns** its client and translates, a service that
depends only on the ABC, router constructs `Service(VoipMsRepo(client))`.

### 1. balance (trivial — the smoke test)

**ABC** (`repositories/protocols.py`):
```python
class BalanceRepository(ABC):
    @abstractmethod
    async def fetch_balance(self) -> AccountBalance: ...
    @abstractmethod
    async def close(self) -> None: ...
```
The existing stateless `BalanceRepository` (pure `to_domain`) is renamed/folded
into `VoipMsBalanceRepository(client)`:
```python
class VoipMsBalanceRepository(BalanceRepository):
    def __init__(self, client: VoipMsClient) -> None: self._client = client
    async def fetch_balance(self) -> AccountBalance:
        raw = await self._client.get_balance()      # may raise; see Errors
        return self._to_domain(raw)                  # was BalanceRepository.to_domain
    async def close(self) -> None: await self._client.close()
```
**Service** becomes `BalanceService(repo: BalanceRepository)` — `get_balance()`
just delegates to `repo.fetch_balance()`; `close()` → `repo.close()`. No
`VoipMsClient` import.

**Router** (`routers/balance.py`): `BalanceService(VoipMsBalanceRepository(client))`.
See Errors for how the existing 502/504/500 mapping is preserved.

### 2. voipms_account → renamed (small)

Currently `services/voipms_account.py::AccountService(client)` with `list_dids`
and `list_voicemails`, consumed by `routers/parental_controls.py:93`. It feeds
the parental-controls UI dropdowns (`DIDOption`, `VoicemailOption`).

**ABC** (`repositories/protocols.py`):
```python
class LineDirectoryRepository(ABC):
    @abstractmethod
    async def list_dids(self) -> list[DIDOption]: ...
    @abstractmethod
    async def list_voicemails(self) -> list[VoicemailOption]: ...
    @abstractmethod
    async def close(self) -> None: ...
```
**Repository** `VoipMsLineDirectoryRepository(client)` owns the client and does
the `get_dids_info` / `get_voicemails` calls + translation (moved out of the
service). **Service** `LineDirectoryService(repo: LineDirectoryRepository)`
delegates. (Name — see Naming; `LineDirectoryService` is the proposed default.)

> Note: `repositories/voipms_account.py::VoipmsAccountRepository` is a **separate,
> DB-backed** repo (stored credentials) used by `dependencies.py`/`auth`/`wizard`.
> It is *not* this concern and is **not** touched in Wave 1.

### 3. diagnostics (medium — multi-call + graceful degradation)

The trickiest Wave-1 vertical: the service interleaves a 4-call gather, a
conditional time-condition re-evaluation, **DB** parental-controls lookups, and
business logic (`FILTERED_ONLY` detection, `is_active` cross-field). The split:

**ABC** (`repositories/protocols.py`):
```python
class DiagnosticsRepository(ABC):
    @abstractmethod
    async def fetch_line_diagnostics(
        self, *, account: str | None, did: str | None
    ) -> LineDiagnostics: ...
    @abstractmethod
    async def close(self) -> None: ...
```
- `LineDiagnostics` is a small internal **domain model** holding the
  provider-derived pieces: `sip_registrations`, `sub_account` (`SubAccountStatus
  | None`), `did_routing` (`DIDRoutingInfo | None`). (Everything in
  `DiagnosticsResponse` *except* `parental_controls` and `checked_at`.)
- **Repository `VoipMsDiagnosticsRepository(client)`** owns: did→sub-account
  resolution (via `repositories/voipms_routing`), the `asyncio.gather(...,
  return_exceptions=True)` of the 4 calls, **the existing per-result graceful
  degradation** (a failed sub-call → `UNKNOWN`/`None`, logged — NOT raised), the
  POP map, and the `tc:` re-evaluation. Returns `LineDiagnostics`. The existing
  stateless translation methods (`to_sip_registrations`, `to_sub_account_status`,
  `to_did_routing`, `build_pop_map`) move in as private helpers (or stay as pure
  functions the repo calls).
- **Service `DiagnosticsService(repo, session)`** keeps the **HowdyBox** logic:
  the DB parental-controls summary lookup (`ParentalControlsRepository`), the
  `FILTERED_ONLY` mutation, the `is_active` cross-field rule, and final
  `DiagnosticsResponse` assembly with `checked_at`. No `VoipMs*`, no client.

The `ParentalControlsRepository` (DB) stays a service dependency — it's a DB
repo, not a provider client, so the service may use it directly.

**Split the existing translation helpers by data source** (Architect): today's
stateless `DiagnosticsRepository` mixes two kinds of translation.
- *Provider* translation (`to_sip_registrations`, `to_sub_account_status`,
  `to_did_routing`, `_resolves_to_sub_account`, `_derive_routing_mode`,
  `build_pop_map`) → moves into `VoipMsDiagnosticsRepository`.
- *DB-domain* translation (`to_parental_controls_summary` and its
  timezone-aware `_is_in_active_window`) → operates on DB models
  (`ParentalControls`, `PhoneSchedule`) and the per-line IANA zone, so it must
  **not** enter the provider repo. Keep it as a pure helper the **service** calls
  (or relocate to `ParentalControlsRepository`). This keeps `timezone-strategy`
  logic on the HowdyBox/DB side, not in a provider translator.

---

## Write/command pattern (design ratified now, implemented Wave 2)

Added to `backend-layered-architecture.md` as a new subsection. No Wave-1 code
uses it, but it is fixed here so Wave 2/3 have a binding contract:

- A provider repository exposes **intent-named command methods** in HowdyBox
  terms (e.g. `apply_routing(did, policy)`, `raise_registration_interval(sub)`),
  **not** thin pass-throughs of provider verbs (`set_did_routing`, …).
- The command method owns the provider **choreography** (multi-call sequences,
  ordering like del-before-set, provider quirks such as the 15-char TC-name
  truncation, and any set-then-verify).
- The **service** decides *what* to do (policy/order = business logic); the
  **repository** decides *how* to make the provider do it (translation +
  choreography). No `set_*`/`del_*`/`order_*` verb or `VoipMs*` type survives in
  a service.
- Provider write failures translate to **domain errors** at the repo boundary,
  same as reads.
- Services remain testable against a **fake that records intents**.

---

## Naming (Architect decision needed)

`AccountService` is defined in **two** modules and means two different things:
- `services/account_service.py::AccountService` — DB family/account management
  (clean; used by `routers/account.py`). **Keep.**
- `services/voipms_account.py::AccountService` — the VoIP.ms DID/voicemail
  directory (used by `routers/parental_controls.py`). **Rename** to a
  HowdyBox-centric, non-colliding name.

**Proposed default:** `LineDirectoryService` + `LineDirectoryRepository` /
`VoipMsLineDirectoryRepository`, in `services/line_directory.py` /
`repositories/line_directory.py`. (Alternatives: `NumberDirectoryService`,
`ProvisioningOptionsService`.) Update the one import in
`routers/parental_controls.py`. Confirm the chosen name before implementation.

---

## Error handling

| Concern | Today | After |
|---|---|---|
| **balance** | router catches `VoipMsError`/`httpx.*` → 502/504/500 | repo raises a domain error; router maps it. Choose: reuse a shared `ProviderLookupError(kind)` (timeout/unreachable/upstream), mirroring CDR's `CallLookupError`. |
| **voipms_account** | parental-controls router wraps via its own handling | repo raises the same domain error; router maps identically. |
| **diagnostics** | router catches `VoipMsError`/`httpx.*`, but `gather(return_exceptions=True)` + internal degradation means these **never actually fire** | repo preserves graceful degradation (no raise on partial failure). The router's now-unreachable provider-`except` clauses are **removed** (provider types must not appear in routers). Behavior identical. |

**Decision:** introduce a shared `ProviderLookupError(kind: "timeout" |
"unreachable" | "upstream")` in `repositories/protocols.py` for read failures, so
balance/voipms_account don't each invent one. CDR's `CallLookupError` may either
alias it or stay as-is (do **not** churn CDR in this wave — leave it, note the
overlap as follow-up). Router maps `kind` → the **existing** status/detail
strings verbatim, so responses are byte-identical.

---

## Standard / docs update

`product-knowledge/standards/backend-layered-architecture.md`:
- Add the **Repository writes / commands** subsection (above).
- Update the migration note: remove `balance`, `diagnostics`, and the
  voipms-account directory from the "not yet migrated" list.

---

## Test plan (QA persona)

Behavior preservation is the bar: existing router tests are the regression
oracle and must pass **unchanged** (except construction/wiring edits).

- **balance** — *gap to fill.* No `test_balance_service`/`_router` exist today.
  - Repo test (`test_balance_repository.py`, extend): mock `VoipMsClient`; assert
    `get_balance` called, response→`AccountBalance` mapping, **and** domain-error
    translation on `VoipMsError`/timeout/`httpx` failure.
  - New `test_balance_service.py`: inject a `FakeBalanceRepository`; assert
    delegation + `close()` propagation.
  - New `test_balance_router.py`: assert the 502/504/500 mapping is preserved
    (the behavior currently only implicitly covered).
- **voipms_account / line_directory** — *gap to fill.* No dedicated test today.
  - Repo test: mock client; assert `list_dids`/`list_voicemails` mapping + error
    translation.
  - Service test: fake repo delegation.
  - Existing `test_parental_controls_router.py` (the dropdown endpoints) must
    pass unchanged after the rename + rewire.
- **diagnostics** — all three layers already have tests.
  - `test_diagnostics_repository.py`: extend to cover the client gather,
    partial-failure degradation, did→sub-account resolution, and `tc:`
    re-evaluation (moved in from the service).
  - `test_diagnostics_service.py`: **rewrite** to inject a `FakeDiagnosticsRepository`
    returning canned `LineDiagnostics`; assert the DB PC-summary lookup,
    `FILTERED_ONLY` rule, `is_active` rule, and `checked_at` assembly. No client
    mocking.
  - `test_diagnostics_router.py`: must pass **unchanged**.
- **Protocol conformance**: assert each `VoipMs*Repository` subclasses its ABC
  (instantiation `TypeError` on an incomplete impl), mirroring the CDR test.
- **Leak gate**: `rg "VoipMs|timezone=|client\." app/services/balance.py
  app/services/line_directory.py app/services/diagnostics.py` returns nothing.
- **Quality gate**: full `pytest`, `ruff check`, `ruff format --check` green.

---

## Edge cases & considerations

- **Client lifecycle**: `service.close()` → `repo.close()` → `client.close()`
  exactly once; verify each router `finally` still closes once.
- **diagnostics degradation must not regress**: a single failed sub-call still
  yields a partial `DiagnosticsResponse` (UNKNOWN/None), never a 5xx. This is the
  highest-risk behavior in the wave — assert it explicitly.
- **diagnostics `session=None`**: the PC-summary path is skipped when no session;
  preserve (the `list_snapshots`/`get_report` paths construct `SnapshotService`
  without a client and are unrelated).
- **No CDR churn**: leave `CallLookupError` as-is; only *add* the shared error
  type. Reconciling the two is a documented follow-up, not Wave 1.
- **`VoipmsAccountRepository` (DB creds)** is a different object from the renamed
  directory repo — do not conflate.

---

## Open decisions (defaults chosen)

- **Directory service name** → `LineDirectoryService` (Architect to confirm).
- **Shared read error** → `ProviderLookupError(kind)` in `protocols.py`; CDR's
  `CallLookupError` untouched this wave.
- **diagnostics return type** → new internal `LineDiagnostics` domain model
  (not a tuple) for clarity and test assertions.
- **Translation helpers** → move into the provider repo as private methods /
  co-located pure functions; not shared up into the service.

---

## Acceptance

- `balance`, `diagnostics`, and the renamed directory pair conform: ABC +
  client-owning repo + provider-free service.
- `AccountService` collision resolved.
- Leak gate empty for the three services; provider `except` clauses gone from
  their routers.
- Standard updated (command subsection + migration-note trim).
- Full quality gate green; `/api/balance`, `/api/diagnostics`, and the
  parental-controls dropdown endpoints byte-identical.

## Handoff

`/glados:implement-feature` against this spec on a new branch
(`feat/provider-scoped-wave1`), one PR. Then `/glados:spec-feature` for Wave 2
(remediation — first real write command).
