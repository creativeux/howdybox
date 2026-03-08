# Trace: Remove VoIP.ms Environment Variable Credentials

## Sessions

### Session 1 — 2026-03-07
- Created `plan.md`
- Created `tasks.md`
- All tasks implemented and verified (443 tests pass, lint/format clean)

### Session 2 — 2026-03-07 (Verification)
- Full regression: 443 passed, 0 failures
- Lint: all checks passed
- Format: 84 files already formatted
- Grep for stale env var references: none in source (only historical specs)
- Standards gate: backend layered architecture PASS, quality gate PASS
- Updated `PROJECT_STATUS.md` with recent changes entry

## Modified Files

### Created
- `backend/app/dependencies.py` — shared `get_voipms_client()` helper

### Backend — Core
- `backend/app/clients/voipms.py` — required username/password, removed settings fallback
- `backend/app/config.py` — removed voipms_* settings

### Backend — Services
- `backend/app/services/account.py` — accept `client: VoipMsClient`
- `backend/app/services/balance.py` — accept `client: VoipMsClient`
- `backend/app/services/cdr.py` — accept `client: VoipMsClient`
- `backend/app/services/diagnostics.py` — accept client, remove settings fallback
- `backend/app/services/snapshot.py` — accept client, remove settings fallback
- `backend/app/services/remediation.py` — accept client, remove settings fallback, pass client to ParentalControlsService
- `backend/app/services/parental_controls.py` — accept `client: VoipMsClient`
- `backend/app/services/wizard.py` — `get_server_ip()` via ipify, `_get_client()` via shared helper

### Backend — Routers
- `backend/app/routers/balance.py` — build client from DB
- `backend/app/routers/cdr.py` — build client from DB
- `backend/app/routers/diagnostics.py` — build client from DB
- `backend/app/routers/parental_controls.py` — build client from DB
- `backend/app/routers/health.py` — rewritten: unauthenticated HTTP reachability check

### Backend — Tests (service-level)
- `backend/tests/test_cdr_service.py` — direct client injection
- `backend/tests/test_diagnostics_service.py` — direct client injection
- `backend/tests/test_snapshot_service.py` — direct client injection
- `backend/tests/test_remediation_service.py` — direct client injection, removed settings mock
- `backend/tests/test_parental_controls_service.py` — direct client injection

### Backend — Tests (router-level)
- `backend/tests/test_health.py` — rewritten for httpx HEAD mock
- `backend/tests/test_account_router.py` — switched to `get_voipms_client` fixture mock
- `backend/tests/test_cdr_router.py` — added `get_voipms_client` autouse fixture
- `backend/tests/test_diagnostics_router.py` — added `get_voipms_client` autouse fixture
- `backend/tests/test_parental_controls_router.py` — added `get_voipms_client` autouse fixture
- `backend/tests/test_remediation_router.py` — added `get_voipms_client` autouse fixture
- `backend/tests/test_snapshot_router.py` — added `get_voipms_client` autouse fixture

### Config/Env
- `.env` — removed VoIP.ms credential lines
- `.env.example` — removed VoIP.ms vars, added ENCRYPTION_KEY
- `docker-compose.yml` — removed VOIPMS_USERNAME/PASSWORD from backend env
