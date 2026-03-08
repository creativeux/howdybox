# Tasks: Remove VoIP.ms Environment Variable Credentials

## Implementation Tasks

- [x] **T1**: Create `backend/app/dependencies.py` — shared `get_voipms_client()` helper
- [x] **T2**: Update `backend/app/clients/voipms.py` — make `username`/`password` required, remove settings import
- [x] **T3**: Update `backend/app/config.py` — remove `voipms_username`, `voipms_password`, `voipms_token`, `voipms_sub_account`
- [x] **T4**: Update services to accept `client: VoipMsClient` in constructor
  - [x] T4a: `services/account.py`
  - [x] T4b: `services/balance.py`
  - [x] T4c: `services/cdr.py`
  - [x] T4d: `services/diagnostics.py` — also remove `settings.voipms_sub_account` fallback
  - [x] T4e: `services/snapshot.py` — also remove `settings.voipms_sub_account` fallback
  - [x] T4f: `services/remediation.py` — also remove `settings.voipms_sub_account` fallback, pass client to inner `ParentalControlsService`
  - [x] T4g: `services/parental_controls.py`
- [x] **T5**: Update `services/wizard.py` — `get_server_ip()` → ipify, `_get_client()` → shared helper
- [x] **T6**: Update routers to build client from DB and pass to services
  - [x] T6a: `routers/balance.py`
  - [x] T6b: `routers/cdr.py`
  - [x] T6c: `routers/diagnostics.py`
  - [x] T6d: `routers/parental_controls.py`
  - [x] T6e: `routers/wizard.py` (minimal — already uses DB creds)
- [x] **T7**: Update `routers/health.py` — replace authenticated VoIP.ms check with reachability check
- [x] **T8**: Update tests
  - [x] T8a: `tests/test_cdr_service.py`
  - [x] T8b: `tests/test_diagnostics_service.py`
  - [x] T8c: `tests/test_snapshot_service.py`
  - [x] T8d: `tests/test_remediation_service.py` — also remove `mock_settings.voipms_sub_account`
  - [x] T8e: `tests/test_parental_controls_service.py`
  - [x] T8f: `tests/test_wizard_service.py`
  - [x] T8g: `tests/test_health.py` — rewritten for unauthenticated reachability check
  - [x] T8h: `tests/test_account_router.py` — switched from VoipMsClient mock to `get_voipms_client` mock
  - [x] T8i: `tests/test_cdr_router.py` — added `get_voipms_client` autouse fixture
  - [x] T8j: `tests/test_diagnostics_router.py` — added `get_voipms_client` autouse fixture
  - [x] T8k: `tests/test_parental_controls_router.py` — added `get_voipms_client` autouse fixture
  - [x] T8l: `tests/test_remediation_router.py` — added `get_voipms_client` autouse fixture
  - [x] T8m: `tests/test_snapshot_router.py` — added `get_voipms_client` autouse fixture
- [x] **T9**: Config/env cleanup — `.env.example`, `docker-compose.yml`, `.env`
- [x] **T10**: Lint, format, test — verify all green (443 passed)
