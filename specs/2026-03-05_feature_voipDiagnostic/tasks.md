# Implementation Tasks: VoIP Diagnostic Tool

## Backend

### Models & Client

- [ ] **T1: Extend existing raw API models** — Add `server_recommended` to `VoipMsServerInfo`, add `server_pop`/`register_transport`/`register_useragent` to `VoipMsRegistrationEntry`. Add new models: `VoipMsBalanceDetail`, `VoipMsBalanceAdvancedResponse`, `VoipMsCallerIDFilter`, `VoipMsCallerIDFilteringResponse`, `VoipMsTimeCondition`, `VoipMsTimeConditionsResponse`, `VoipMsVoicemail`, `VoipMsVoicemailsResponse`, `VoipMsRingGroup`, `VoipMsRingGroupsResponse`, `VoipMsIVR`, `VoipMsIVRsResponse`, `VoipMsForwarding`, `VoipMsForwardingsResponse`, `VoipMsGenericListResponse`.
- [ ] **T2: Add new client methods** — `get_balance_advanced`, `get_caller_id_filtering`, `get_time_conditions`, `get_voicemails`, `get_ring_groups`, `get_ivrs`, `get_forwardings`, `_get_generic_list`, `get_call_huntings`, `get_queues`, `get_disas`, `get_sip_uris`. Update `get_servers_info` to accept optional `server_pop`.
- [ ] **T3: Create snapshot models** — `app/models/snapshot.py` with `DiagnosticSnapshot` (SQLModel table), `SnapshotStatus`, `SnapshotPhase`, `AnomalySeverity`, `SnapshotProgress`, `AnomalyFlag`, `SnapshotSummary`, `SnapshotReport`.
- [ ] **T4: Create Alembic migration** — `diagnostic_snapshots` table with JSONB columns.

### Repository, Service, Router

- [ ] **T5: Create snapshot repository** — `app/repositories/snapshot.py` with `build_raw_data`, `extract_did`, `compute_anomalies`, all 8 anomaly check functions.
- [ ] **T6: Create snapshot service** — `app/services/snapshot.py` with `capture` (async generator + DB persistence), `list_snapshots`, `get_report`.
- [ ] **T7: Add snapshot endpoints** — Extend `app/routers/diagnostics.py` with SSE capture, list snapshots, get snapshot. Inject `Session` via `Depends`.

### Backend Tests

- [ ] **T8: Client method tests** — `tests/test_voipms_client_snapshot.py`
- [ ] **T9: Snapshot repository tests** — `tests/test_snapshot_repository.py` (build_raw_data, extract_did, all anomaly flags)
- [ ] **T10: Snapshot service tests** — `tests/test_snapshot_service.py` (DB-backed, verify row persistence)
- [ ] **T11: Snapshot router tests** — Extend `tests/test_diagnostics_router.py`

## Frontend

- [ ] **T12: Snapshot hooks** — `useSnapshot.ts` (SSE capture), `useSnapshots.ts` (list + single report)
- [ ] **T13: Diagnostic page** — `src/pages/Diagnostic.tsx` with progress bar, report sections, anomaly badges, snapshot history
- [ ] **T14: DiagnosticsCard enhancement** — Add "Run Full Diagnostic" link to `/diagnostic`
- [ ] **T15: Routing** — Add `/diagnostic` route + nav link in `App.tsx`

## Frontend Tests

- [ ] **T16: Hook tests** — `useSnapshot.test.ts`
- [ ] **T17: Page tests** — `Diagnostic.test.tsx`

## Quality Gate

- [ ] **T18: Run all lint/format/test checks** — `ruff check`, `ruff format`, `pytest`, `prettier`, `eslint`, frontend tests
