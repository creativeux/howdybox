# Tasks — Wave 1 implementation

Branch: `feat/provider-scoped-wave1`. Order: shared error → balance (smoke) →
line_directory (rename) → diagnostics (medium) → standard → gate.
Run the backend quality gate after each vertical.

## 0. Shared read-error type
- [x] Add `ProviderLookupError(kind: "timeout"|"unreachable"|"upstream")` to
  `repositories/protocols.py` (mirrors `CallLookupError`; do not touch CDR).
- [x] Add a small `_classify_provider_error(exc)` helper (httpx timeout →
  timeout, `VoipMsError` → upstream, httpx → unreachable) reusable by repos.

## 1. balance vertical
- [x] `BalanceRepository(ABC)` in `protocols.py` (`fetch_balance`, `close`).
- [x] `repositories/balance.py`: `VoipMsBalanceRepository(client)` — owns client,
  `fetch_balance()` calls `get_balance()`, translates, raises `ProviderLookupError`;
  fold in the old `to_domain` as `_to_domain`.
- [x] `services/balance.py`: `BalanceService(repo: BalanceRepository)` — delegate;
  no `VoipMsClient` import.
- [x] `routers/balance.py`: build `BalanceService(VoipMsBalanceRepository(client))`;
  map `ProviderLookupError.kind` → existing 502/504 strings; keep 500 catch-all.
- [x] Tests: extend `test_balance_repository.py` (mock client: mapping + error
  translation); new `test_balance_service.py` (fake repo + close); new
  `test_balance_router.py` (502/504/500 mapping preserved).

## 2. voipms_account → line_directory (rename)
- [x] `LineDirectoryRepository(ABC)` in `protocols.py` (`list_dids`,
  `list_voicemails`, `close`).
- [x] `repositories/line_directory.py`: `VoipMsLineDirectoryRepository(client)` —
  move the `get_dids_info`/`get_voicemails` calls + translation out of the service.
- [x] `services/line_directory.py`: `LineDirectoryService(repo)`; delete
  `services/voipms_account.py`.
- [x] `routers/parental_controls.py`: update import + construction
  (`AccountService` → `LineDirectoryService(VoipMsLineDirectoryRepository(client))`).
- [x] Tests: new `test_line_directory_repository.py`, `test_line_directory_service.py`;
  `test_parental_controls_router.py` passes unchanged.

## 3. diagnostics vertical
- [x] `LineDiagnostics` domain model in `models/diagnostics.py`
  (`sip_registrations`, `sub_account`, `did_routing`).
- [x] `DiagnosticsRepository(ABC)` in `protocols.py` (`fetch_line_diagnostics`,
  `close`).
- [x] `repositories/diagnostics.py`: `VoipMsDiagnosticsRepository(client)` — owns
  did→sub resolution, 4-call gather with graceful degradation, POP map, `tc:`
  re-eval; returns `LineDiagnostics`. Provider-translation helpers become
  private. **Keep** `to_parental_controls_summary`/`_is_in_active_window` as a
  pure helper for the service (DB-domain + timezone — not in the provider repo).
- [x] `services/diagnostics.py`: `DiagnosticsService(repo, session)` — DB
  PC-summary lookup, `FILTERED_ONLY` rule, `is_active` rule, `checked_at`
  assembly; no client/`VoipMs*`.
- [x] `routers/diagnostics.py`: construct via repo; remove now-unreachable
  provider-`except` clauses on the `/api/diagnostics` route (behavior identical).
- [x] Tests: extend `test_diagnostics_repository.py` (gather/degradation/resolution/
  tc re-eval); rewrite `test_diagnostics_service.py` (fake repo); keep
  `test_diagnostics_router.py` unchanged.

## 4. Standard + protocol conformance
- [x] `backend-layered-architecture.md`: add **Repository writes / commands**
  subsection; trim migration note (drop balance, diagnostics, voipms-account).
- [x] Conformance tests: each `VoipMs*Repository` subclasses its ABC.

## 5. Quality gate
- [x] Leak gate empty: `rg "VoipMs|timezone=|client\." services/balance.py
  services/line_directory.py services/diagnostics.py`.
- [x] `ruff check` + `ruff format --check` + full `pytest` green.
