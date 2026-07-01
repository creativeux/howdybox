# Specification — Provider-Scoped Rollout, Wave 2 (remediation)

Part of `specs/2026-06-29_feature_providerScopedRollout/` (see `plan.md`).
Wave 1 (`spec.md`) converted the read-only pairs. Wave 2 converts **remediation**
— the first vertical with a real **write**, exercising the write/command pattern
documented in `backend-layered-architecture.md` (§ Repository writes / commands).

## Overview

`RemediationService(client, session)` today owns a `VoipMsClient`, and its
`RemediationRepository` is stateless — its methods take the client as a
parameter (`get_sub_account_config(client, …)`, `set_sub_account_max_expiry(
client, …)`), the *old* layering. Convert so the repository **owns** the client
and exposes an intent-named write **command** with the set-then-verify
choreography; make the service provider-free.

**Behavior-preserving.** The three `/api/diagnostics/remediate/...` endpoints,
their `RemediationResult` / `RegistrationIntervalStatus` responses, status codes,
and detail strings are unchanged. Provider API call counts per path are
preserved (see Choreography).

### The wrinkle: `sync_parental_controls` depends on a Wave 3 giant

`RemediationService.sync_parental_controls(did)` builds a
`ParentalControlsService(session, client)` and calls `sync_config(did)`. That
service is **not** converted until Wave 3 and still takes a client. To make
`RemediationService` provider-free **now** without dragging in Wave 3, we
**inject** the collaborator rather than construct it from a client:
`RemediationService` receives an already-built `ParentalControlsService`
(service→service composition). When Wave 3 converts parental controls, only the
router wiring changes; `RemediationService` stays clean. (Wave 3 may further move
the sync capability behind the PC repository's command interface; out of scope
here.)

---

## Target design

### 1. Domain contract — `RemediationRepository` (ABC)

Add to `repositories/protocols.py`:

```python
class RemediationRepository(ABC):
    @abstractmethod
    async def get_max_expiry(self, sub_account: str) -> str:
        """Current registration max_expiry (seconds) for the sub-account.
        Raises ValueError if the sub-account is unknown; ProviderLookupError on
        source failure."""

    @abstractmethod
    async def ensure_max_expiry(
        self, sub_account: str, target: str
    ) -> MaxExpiryOutcome:
        """Idempotently drive max_expiry to `target`: read config; if already
        `target`, no write; else setSubAccount + read-back verify. Raises
        ValueError if unknown; ProviderLookupError on source failure."""

    @abstractmethod
    async def close(self) -> None: ...
```

`MaxExpiryOutcome` — small domain result (new model in `models/remediation.py`):
`previous: str`, `changed: bool`, `verified: bool`, `actual: str`. Not an API
model; the service maps it to `RemediationResult`.

### 2. `VoipMsRemediationRepository(client)` (provider-scoped)

`repositories/remediation.py` — owns the client; moves in the current
`get_sub_account_config` / `set_sub_account_max_expiry` logic and the
`_EXCLUDED_FIELDS` passthrough.

- `get_max_expiry(sub)`: `get_sub_accounts(account=sub)`; ValueError if empty;
  return `accounts[0].max_expiry`.
- `ensure_max_expiry(sub, target)` — **the write command**, owns the whole
  choreography:
  1. `get_sub_accounts(account=sub)` → config (ValueError if empty).
  2. If `config.max_expiry == target` → return `MaxExpiryOutcome(previous=target,
     changed=False, verified=True, actual=target)` (**no write**).
  3. Else `set_sub_account(**passthrough_params, max_expiry=target)`.
  4. Read-back `get_sub_accounts(account=…)`; `verified = actual == target`.
  5. Return `MaxExpiryOutcome(previous, changed=True, verified, actual)`.
- Provider failures (`VoipMsError`/`httpx`) → `ProviderLookupError` (shared type
  from Wave 1). `ValueError` (unknown sub-account) is a domain/validation error
  and propagates unchanged (router maps → 404, as today).
- `close()` → `client.close()`.

### 3. `RemediationService` (provider-free)

`services/remediation.py`:

```python
class RemediationService:
    def __init__(
        self,
        repo: RemediationRepository | None = None,
        pc_service: ParentalControlsService | None = None,
    ) -> None: ...
```

- No `VoipMsClient` import. Owns policy: `TARGET_MAX_EXPIRY = "120"`, the
  already-set short-circuit is now inside the repo command, and the
  `RemediationResult` assembly.
- `check_registration_interval(sub)` → `current = repo.get_max_expiry(sub);
  RegistrationIntervalStatus(current, needs_fix = current != TARGET)`.
- `fix_registration_interval(sub)` → `outcome = repo.ensure_max_expiry(sub,
  TARGET)`; build `RemediationResult`:
  - `not changed` → success, detail "already set to 120s".
  - `changed and verified` → success, detail "updated from {previous}s to 120s".
  - `changed and not verified` → **success=False**, detail "verification failed:
    max_expiry is still {actual}". (Preserves current messages.)
  - `previous_value` = outcome.previous, `new_value` = TARGET.
- `sync_parental_controls(did)` → uses the injected `pc_service` (unchanged
  logic: `sync_config`, `NotConfiguredError`/provider-error → `RemediationResult(
  success=False, …)`). Returns the DB-session-missing result when `pc_service`
  is None.
- `close()` closes whichever collaborators were provided (`repo` and/or
  `pc_service`).

### 4. Router / DI (`routers/diagnostics.py`)

Three endpoints, each builds only what it needs:

- `GET …/registration-interval/status` and `POST …/registration-interval`:
  `RemediationService(repo=VoipMsRemediationRepository(client))`.
- `POST …/parental-controls-sync`:
  `RemediationService(pc_service=ParentalControlsService(session, client))`.

Error mapping: catch `ProviderLookupError` → the **existing** 502/504 strings
(timeout→504, unreachable/upstream→502); keep `ValueError` → 404. The bare
`VoipMsError`/`httpx` catches on the two registration endpoints are replaced by
the `ProviderLookupError` mapping. (`parental-controls-sync` already returns a
`RemediationResult` and does not surface provider exceptions.)

---

## Choreography & call-count preservation

| Path | Today | After |
|---|---|---|
| check | 1 × getSubAccounts | 1 (`get_max_expiry`) |
| fix, already at 120 | 1 × getSubAccounts | 1 (`ensure_max_expiry` no-op) |
| fix, updates | get + set + verify-get (3) | `ensure_max_expiry` = get + set + verify-get (3) |

No extra provider calls. The idempotent "already at target ⇒ no write" check
lives in the command (not the service) precisely to avoid a double read.

---

## Error handling

- Provider failure in the repo → `ProviderLookupError(kind)`; router maps kind →
  identical 502/504. (Same shared type introduced in Wave 1.)
- Unknown sub-account → `ValueError` from the repo → router → 404 (unchanged).
- `sync_parental_controls` swallows `NotConfiguredError` and provider errors into
  a `RemediationResult(success=False, …)` (unchanged) — it never raises.

## Standard / docs

- Update the migration note in `backend-layered-architecture.md`: remove
  **remediation** from the not-yet-migrated list (leaving parental controls +
  wizard).
- Optionally cite `ensure_max_expiry` as the worked write-command example in the
  § Repository writes / commands.

## Test plan (QA)

- **Repository** (`test_remediation_repository.py`, rewrite for the client-owning
  repo, mock `VoipMsClient`): `get_max_expiry` value + ValueError-on-empty;
  `ensure_max_expiry` for (a) already-at-target no-write (assert `set_sub_account`
  **not** called), (b) update + verify success, (c) verify mismatch →
  `verified=False`, (d) verify empty-accounts → `verified=False`; `_EXCLUDED_FIELDS`
  passthrough; `ProviderLookupError` translation; `close()` delegation. Preserve
  the existing passthrough/exclusion/verification cases against the new command.
- **Service** (`test_remediation_service.py`, rewrite with a `FakeRemediationRepository`
  + a fake/stub `pc_service`): `check_*` needs_fix logic; `fix_*` maps the three
  outcomes to the right `RemediationResult` (success + details), the already-set
  path, `ValueError` propagation on missing sub-account; `sync_parental_controls`
  success / `NotConfiguredError` / provider-error → `RemediationResult`, and the
  no-`pc_service` (session-missing) result; `close()` closes provided collaborators.
- **Router** (`test_remediation_router.py`): behavior preserved — 200s, the
  502/504 mapping now driven by `ProviderLookupError`, 404 on `ValueError`,
  service closed in `finally`. Patches `RemediationService`, so construction is
  unaffected; update the error-injection tests to raise `ProviderLookupError`.
- **Protocol conformance**: `VoipMsRemediationRepository` subclasses the ABC.
- **Leak gate**: `rg "VoipMs|timezone=|client\." services/remediation.py` empty.
- **Quality gate**: full `pytest`, `ruff check`, `ruff format --check` green.

## Edge cases

- **Injected `pc_service` lifecycle**: the sync endpoint's `finally` must close
  the service (which closes its client) exactly once; the registration endpoints
  close the repo (which closes its client). Verify no double-close and no leak.
- **`RemediationResult` requires `previous_value`/`new_value`** (non-optional) —
  the service must always supply them (use `outcome.previous` / `TARGET`).
- **Do not convert `ParentalControlsService`** here — it is injected as-is and
  still owns its client until Wave 3.
- **`sync_parental_controls` is not a provider read/write on the remediation
  repo** — it stays a delegation; resist folding it into the repository.

## Open decisions (defaults chosen)

- **Idempotency lives in `ensure_max_expiry`** (repo), not the service — chosen
  to preserve call counts and keep the choreography whole.
- **`MaxExpiryOutcome` domain model** (not returning `RemediationResult` from the
  repo) — keeps API-response shaping in the service, matching CDR.
- **`sync_parental_controls` via injected `ParentalControlsService`** — smallest
  seam that makes the service provider-free without converting Wave 3.

## Acceptance

- `RemediationService` provider-free (leak gate clean); `VoipMsRemediationRepository`
  owns its client and exposes `ensure_max_expiry` as an intent-named command.
- All three remediation endpoints byte-identical (responses, statuses, details).
- Migration note updated; full quality gate green.

## Handoff

`/glados:implement-feature` against this spec on `feat/provider-scoped-wave2`,
one PR. Then Wave 3 (parental controls + wizard).
