# Tasks — Wave 2 (remediation)

Branch: `feat/provider-scoped-wave2`. Behavior-preserving; full gate after.

## 1. Domain + contract
- [x] `models/remediation.py`: add `MaxExpiryOutcome(previous, changed, verified, actual)`.
- [x] `protocols.py`: `RemediationRepository(ABC)` — `get_max_expiry`,
  `ensure_max_expiry`, `close`.

## 2. Repository (owns client + write command)
- [x] `repositories/remediation.py`: `VoipMsRemediationRepository(client)`.
  `get_max_expiry(sub)` (ValueError if unknown); `ensure_max_expiry(sub, target)`
  = read config → no-write if already target → else set + verify → `MaxExpiryOutcome`.
  Keep `_EXCLUDED_FIELDS`. Translate provider errors → `ProviderLookupError`;
  ValueError propagates. `close()`.

## 3. Service (provider-free)
- [x] `services/remediation.py`: `RemediationService(repo=None, pc_service=None)`.
  No VoipMsClient import. `check_registration_interval`, `fix_registration_interval`
  (map `MaxExpiryOutcome` → `RemediationResult`, 3 outcomes, TARGET policy),
  `sync_parental_controls` (uses injected `pc_service`; None → session-missing
  result). `close()` closes provided collaborators.

## 4. Router / DI
- [x] `routers/diagnostics.py`: registration endpoints build
  `RemediationService(repo=VoipMsRemediationRepository(client))`; sync endpoint
  builds `RemediationService(pc_service=ParentalControlsService(session, client))`.
  Map `ProviderLookupError` → 502/504; keep `ValueError` → 404.

## 5. Tests
- [x] `test_remediation_repository.py`: rewrite for client-owning repo — get value +
  ValueError; ensure_max_expiry no-write (assert set NOT called), update+verify,
  verify-mismatch, verify-empty; exclusion passthrough; ProviderLookupError; close.
- [x] `test_remediation_service.py`: fake repo + stub pc_service — check needs_fix;
  fix 3 outcomes + already-set + ValueError; sync success/NotConfigured/error/None;
  close.
- [x] `test_remediation_router.py`: 200s; ProviderLookupError → 502/504; ValueError
  → 404; close in finally.
- [x] Conformance: `VoipMsRemediationRepository` subclasses ABC.

## 6. Standard + gate
- [x] `backend-layered-architecture.md`: drop remediation from migration note.
- [x] Leak gate empty for `services/remediation.py`; ruff + full pytest green.
