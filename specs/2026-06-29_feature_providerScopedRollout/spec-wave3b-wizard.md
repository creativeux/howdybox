# Specification — Provider-Scoped Rollout, Wave 3b (wizard)

Part of `specs/2026-06-29_feature_providerScopedRollout/` (see `plan.md`). The
**final** pair. Wave 3a (parental controls) is merged.

## Overview

`WizardService(session)` (777 lines) builds its own `VoipMsClient` lazily
per-request via `_get_client(account_id)` and calls the client directly for DID
provisioning, sub-account creation, E911, and status reads, translating results
via the stateless `VoipmsProvisioningRepository` (`to_*`). Convert to
provider-scoped layering: a new provider repository owns the client and exposes
thin intent-named commands (absorbing the `to_*` translation); the service
becomes provider-type-free.

**Behavior-preserving only.** No `/api/v1/wizard/...` contract, response, or
provisioning-behavior change. Existing wizard service/router tests are the
regression oracle.

### The wizard-specific wrinkles (and chosen resolutions)

1. **Lazy, per-request client from `account_id`.** WizardService is built with
   only a `session`; `account_id` arrives per method and many endpoints need no
   client. → **Inject a provider factory**: `provider_factory(account_id) ->
   WizardProviderRepository`. The service lazily builds+caches a provider
   (mirroring today's `self._client` caching) and closes it in `close()`.
2. **`connect_account` validates transient, unsaved creds.** → the repo offers a
   **from-credentials** constructor + a `validate_credentials()` command
   (`getBalance` + `getIP`).
3. **Provider-status-specific behavior** (`not_available`, `used_username`) must
   be preserved — see Error Handling.

The DB repos (`WizardRepository`, `PhoneRepository`, `VoipmsAccountRepository`)
and all wizard state/step orchestration, password generation, encryption, and
transaction management stay in the service.

---

## Target design

### 1. Contract — `WizardProviderRepository` (ABC)

New ABC in `repositories/protocols.py`. Owns a client; commands raise
`ProviderLookupError` on generic provider failure (domain errors where noted).

Reads (absorb `VoipmsProvisioningRepository.to_*`, which is deleted):
- `validate_credentials() -> tuple[str, str]` — `getBalance` + `getIP`; returns
  `(current_balance, server_ip)`.
- `get_balance() -> str` — current balance (for the purchase-step check).
- `list_locations(country) -> list[LocationOption]` (states/provinces).
- `list_rate_centers(country, location) -> list[RateCenterOption]`.
- `list_available_numbers(country, location, rate_center) -> list[AvailableNumber]`.
- `list_servers() -> list[ServerOption]`.
- `get_registration_status(sub_account) -> RegistrationStatusResponse`.
- `list_e911_address_types() -> list[E911AddressType]`.

Writes/commands:
- `order_did(*, did, routing, pop, dialtime, cnam, billing_type) -> None` —
  raises `DIDNotAvailableError` on `not_available`, else `ProviderLookupError`.
- `create_sub_account(**params) -> SubAccountCreateResult` — raises
  `SubAccountUsernameTakenError` on `used_username`, else `ProviderLookupError`.
  (Result carries `id` + `account`.)
- `configure_sub_account(**params) -> None` — `setSubAccount` (used for the
  max_expiry set after create and the post-purchase CallerID set).
- `validate_e911(*, did, **addr) -> None` and `provision_e911(*, did, **addr) ->
  None`.
- `delete_sub_account(sub_account_id) -> None`.
- `close() -> None`.

`VoipmsWizardProviderRepository(client)` implements it, with a
`@classmethod from_credentials(username, password)` building its own client.

### 2. Service — `WizardService(session, provider_factory)`

- `__init__(self, session, provider_factory: Callable[[uuid.UUID],
  WizardProviderRepository])`. Drops the `VoipMsClient`/`decrypt`-for-client and
  `VoipmsProvisioningRepository` construction; keeps the DB repos.
- Replace `self._client: VoipMsClient | None` + `_get_client` with
  `self._provider: WizardProviderRepository | None` +
  `_provider_for(account_id)` that builds via the factory and caches (same lazy
  lifecycle as today — rebuild on each call site, close the last in `close()`).
- Every `client.<op>(...)` + `self._provisioning_repo.to_*(raw)` becomes a single
  `provider.<command>(...)` returning the domain value.
- `connect_account`: `provider = VoipmsWizardProviderRepository.from_credentials(
  username, password)`; `balance, ip = await provider.validate_credentials()`;
  `finally: await provider.close()`. (The service imports the concrete repo only
  for this from-creds path — acceptable; it constructs no client. Alternatively a
  second injected `creds_factory` — default to the classmethod to limit
  plumbing.)
- Keep all wizard orchestration, `_generate_password`, encryption, step_data,
  `commit`, and the domain errors.
- `close()` → `await self._provider.close()` if set.

### 3. Router / DI — `routers/wizard.py`

The `wizard_service` context manager injects the factory:
```python
service = WizardService(
    session,
    provider_factory=lambda aid: VoipmsWizardProviderRepository(
        get_voipms_client(session, aid)
    ),
)
```
`get_voipms_client` already raises `AccountNotConnectedError` when no account is
connected — preserving `_get_client`'s behavior. Map `ProviderLookupError` →
the existing wizard error responses (see below).

---

## Error handling (preserve provider-status behavior)

| Today | After |
|---|---|
| `order_did` → `VoipMsError` w/ `not_available` → `DIDNotAvailableError` | `order_did` command raises `DIDNotAvailableError` (domain) directly |
| `create_sub_account` retry on `used_username` (≤3, new random name) | command raises `SubAccountUsernameTakenError` (new domain error); the **service keeps the retry loop**, catching it to regenerate the username — retry policy is business logic, error classification is provider translation |
| best-effort swallow of `(VoipMsError, httpx.*)` in cancel del-sub, post-purchase CallerID, e911 provision failure | swallow / wrap `ProviderLookupError` instead (e911 still wraps in `E911ProvisioningError`) |
| router/service map provider failures to wizard error responses | router maps `ProviderLookupError` kind → identical statuses/details |

- `AccountNotConnectedError` still raised by the factory path (via
  `get_voipms_client`) and handled as today.
- `WizardStateError`, `NoActiveSessionError`, `InsufficientBalanceError`,
  `E911ProvisioningError`, `WizardNotCancellableError` unchanged.
- New domain error `SubAccountUsernameTakenError` in `models/wizard.py`.

## Preservation notes / risks

- **Call sequences/counts unchanged** — each command wraps exactly the client
  call(s) it replaces; `create_sub_account`+`configure_sub_account` reproduce the
  create-then-setSubAccount(max_expiry) pair; the retry loop still issues N
  create attempts.
- **Best-effort semantics preserved** — cancel/CallerID/e911 still swallow or
  wrap without losing DID state; verify DB commits still land before best-effort
  provider calls where they do today (purchase persists before CallerID set).
- **Lazy client lifecycle preserved** — provider built only when a method needs
  it; `close()` closes once; no client for state-only endpoints.
- Highest-risk: `purchase_number` (order + persist + best-effort CallerID) and
  `create_sub_account` (retry + configure).

## Test plan (QA)

- **New** `test_voipms_wizard_provider_repository.py`: mock `VoipMsClient`; assert
  each command's request translation + return mapping (numbers/servers/locations/
  rate-centers/registration/e911-types from the moved `to_*`), `validate_credentials`,
  `order_did` → `DIDNotAvailableError` on `not_available`, `create_sub_account` →
  `SubAccountUsernameTakenError` on `used_username`, generic → `ProviderLookupError`,
  `from_credentials`, conformance, `close`.
- **Rewrite** `test_wizard_service.py`: inject a fake/recording provider factory;
  assert orchestration, the username-collision retry (fake raises
  `SubAccountUsernameTakenError` once then succeeds), balance gating, best-effort
  swallow paths, and step advancement — no VoIP.ms client mocking. Preserve every
  existing behavioral assertion.
- **`test_wizard_router.py`**: passes with the factory wiring; provider-error
  mapping via `ProviderLookupError`.
- **Delete** `test_voipms_provisioning_repository.py`'s stateless-translator cases
  or move them into the provider-repo test (the `to_*` logic lives there now).
- **DB** `test_wizard_repository.py`: unchanged.
- Leak gate: `rg "VoipMs|self\._client|clients\.voipms" services/wizard.py` — only
  the documented `VoipmsWizardProviderRepository.from_credentials` reference for
  connect_account remains (a repo import, not a client). No `VoipMsClient`
  construction, no `client.` calls.
- Full `pytest` + `ruff` green.

## Standard / docs

- `backend-layered-architecture.md`: migration note — **rollout complete**; all
  pairs migrated except the snapshot exemption. Remove "wizard" from pending.
- Update `plan.md`/trace: rollout done.

## Acceptance

- New `VoipmsWizardProviderRepository` owns the client; `WizardService` builds no
  client and makes no `client.*` calls (leak gate clean but for the documented
  from-creds repo reference).
- `VoipmsProvisioningRepository` (stateless translator) removed; its `to_*` logic
  lives in the provider repo.
- All wizard endpoints byte-identical; provider call sequences unchanged.
- Rollout complete; full quality gate green.

## Handoff

`/glados:implement-feature` on `feat/provider-scoped-wave3-wizard`, one PR. This
closes the provider-scoped rollout.
