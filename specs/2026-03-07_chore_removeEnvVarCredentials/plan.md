# Plan: Remove VoIP.ms Environment Variable Credentials

## Context

All VoIP.ms API calls currently fall back to `VOIPMS_USERNAME`, `VOIPMS_PASSWORD`, and `VOIPMS_SUB_ACCOUNT` env vars. The wizard already stores per-user credentials in the DB (`VoipmsAccount` table, encrypted). This refactor removes the env var fallback so all API comms use DB-stored credentials entered during onboarding.

## Approach

**Core idea**: `VoipMsClient` requires credentials (no defaults). A new shared helper `get_voipms_client(session, user_id)` builds a client from DB credentials. All services accept a `VoipMsClient` in their constructor instead of creating their own. Routers build the client and pass it in.

---

## Changes

### 1. New helper: `backend/app/dependencies.py`

```python
def get_voipms_client(session: Session, user_id: uuid.UUID) -> VoipMsClient:
    repo = VoipmsAccountRepository(session)
    account = repo.get_by_user(user_id)
    if account is None:
        raise AccountNotConnectedError()
    password = decrypt(account.encrypted_api_password)
    return VoipMsClient(account.api_username, password)
```

Extracts the pattern already in `WizardService._get_client()`.

### 2. `backend/app/clients/voipms.py`

- Make `username` and `password` required (no defaults, no `settings` fallback)
- Remove `from app.config import settings`

### 3. `backend/app/config.py`

- Remove `voipms_username`, `voipms_password`, `voipms_sub_account`
- Also remove `voipms_token` (unused anywhere else in codebase)

### 4. Services — accept `client: VoipMsClient` in constructor

Each service changes from `self._client = VoipMsClient()` to `self._client = client`:

| Service | File | Additional changes |
|---------|------|--------------------|
| `AccountService` | `services/account.py` | `__init__(self, client)` |
| `BalanceService` | `services/balance.py` | `__init__(self, client)` |
| `CDRService` | `services/cdr.py` | `__init__(self, client)` |
| `DiagnosticsService` | `services/diagnostics.py` | `__init__(self, client, session)` — remove `settings.voipms_sub_account` fallback |
| `SnapshotService` | `services/snapshot.py` | `__init__(self, session, client)` — remove `settings.voipms_sub_account` fallback |
| `RemediationService` | `services/remediation.py` | `__init__(self, client, session)` — remove `settings.voipms_sub_account` fallback; pass `client` to inner `ParentalControlsService` |
| `ParentalControlsService` | `services/parental_controls.py` | `__init__(self, session, client)` |

For `sub_account` fallbacks: remove `or settings.voipms_sub_account`. These methods already receive `account` from router query params or resolve from DID routing. If neither is provided, behavior stays the same (the existing DID-resolution logic handles it).

### 5. `backend/app/services/wizard.py`

- `get_server_ip()`: Replace `VoipMsClient().get_ip()` with a call to a public IP service (e.g. `https://api.ipify.org?format=json`). No VoIP.ms credentials needed.
- `_get_client()`: Replace internal implementation with call to `get_voipms_client()` from dependencies.

### 6. Routers — build client from DB, pass to services

All routers that create services need to:
1. Add `session: Session = Depends(get_session)` if not already present
2. Call `get_voipms_client(session, PLACEHOLDER_USER_ID)` to build client
3. Pass client to service constructor

| Router | File | Notes |
|--------|------|-------|
| `balance.py` | Add session dep, build client |
| `cdr.py` | Add session dep, build client |
| `diagnostics.py` | Already has session on most endpoints; add to `check_registration_interval` and `fix_registration_interval` |
| `parental_controls.py` | `parental_controls_service()` ctx mgr gets client; `account_service()` ctx mgr adds session param and gets client |
| `wizard.py` | No change needed (already uses DB creds via `_get_client`) |

### 7. `backend/app/routers/health.py`

- Remove authenticated VoIP.ms check (can't call API without user credentials)
- Replace with simple HTTP reachability check to `https://voip.ms/api/v1/rest.php` (no auth)
- Remove `VoipMsClient` / `VoipMsError` imports

### 8. Config/env cleanup

- `.env.example`: Remove `VOIPMS_USERNAME`, `VOIPMS_PASSWORD`, `VOIPMS_SUB_ACCOUNT`
- `docker-compose.yml`: Remove `VOIPMS_USERNAME` and `VOIPMS_PASSWORD` from backend environment
- `.env`: Remove the three vars (user's local file)

### 9. Test updates

All service tests that construct services need updating. Pattern change:

```python
# Before: mock __init__ then set _client
with patch.object(SomeService, "__init__", ...):
    service._client = AsyncMock()

# After: just pass a mock client directly
client = AsyncMock(spec=VoipMsClient)
service = SomeService(client=client)
```

Also remove any `mock_settings.voipms_sub_account` patches in tests.

Files:
- `tests/test_cdr_service.py`
- `tests/test_diagnostics_service.py`
- `tests/test_snapshot_service.py`
- `tests/test_remediation_service.py`
- `tests/test_parental_controls_service.py`
- `tests/test_wizard_service.py` (for `get_server_ip` change)

### 10. Spec/doc references

Update references in `specs/` docs if they mention env vars for VoIP.ms credentials. These are historical specs so low priority — skip unless trivial.

---

## Implementation Order

1. Create `backend/app/dependencies.py`
2. Update `backend/app/clients/voipms.py` (required params)
3. Update `backend/app/config.py` (remove settings)
4. Update all 7 services (accept client param)
5. Update `wizard.py` service (`get_server_ip` → ipify, `_get_client` → shared helper)
6. Update all routers (inject client)
7. Update health router (reachability check)
8. Update all tests
9. Clean up `.env.example`, `docker-compose.yml`, `.env`
10. Run lint + format + tests

## Verification

```bash
backend/.venv/bin/ruff check backend/
backend/.venv/bin/ruff format --check backend/
backend/.venv/bin/pytest backend/tests/ -q
```

Also grep for any remaining references:
```bash
grep -r "voipms_username\|voipms_password\|voipms_sub_account\|VOIPMS_USERNAME\|VOIPMS_PASSWORD\|VOIPMS_SUB_ACCOUNT" backend/ .env* docker-compose.yml
```
