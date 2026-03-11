# Guided Setup Wizard — Implementation Tasks

## Phase 1: Backend Foundation

### 1.1 Add `cryptography` dependency
- [x] Add `cryptography>=43.0.0,<44.0.0` to `backend/requirements.txt`
- [x] Add `ENCRYPTION_KEY` to `backend/app/config.py` (`Settings`)
- [x] Create `backend/app/core/encryption.py` (encrypt/decrypt with Fernet)
- [x] Write `backend/tests/test_encryption.py`

### 1.2 Database models + migration
- [x] Create `backend/app/models/wizard.py` — enums (`WizardPath`, `WizardStep`, `PhoneStatus`, `BillingType`), tables (`VoipmsAccount`, `Phone`, `WizardSession`)
- [x] Import new models in `backend/alembic/env.py`
- [x] Generate Alembic migration for 3 new tables (`voipms_account`, `phone`, `wizard_session`)

### 1.3 VoIP.ms client — new wizard methods
- [x] Add response models in `backend/app/models/voipms_wizard.py` — raw API response types for locations, DIDs, ordering, sub-account creation, E911
- [x] Add new methods to `VoipMsClient`:
  - `get_ip()` — unauthenticated, returns server IP
  - `get_states()` / `get_provinces()` — location browsing
  - `get_rate_centers_usa(state)` / `get_rate_centers_can(province)`
  - `get_dids_usa(state, ratecenter)` / `get_dids_can(province, ratecenter)`
  - `order_did(did, routing, pop, dialtime, cnam, billing_type, test)`
  - `create_sub_account(username, protocol, auth_type, password, ...)` — **new** (existing `set_sub_account` only updates)
  - `e911_validate(did, **address_params)` / `e911_provision(did, **address_params)` / `e911_info(did)`
- [x] Write `backend/tests/test_voipms_wizard_client.py` — mock HTTP responses for all new methods

### 1.4 Repositories
- [x] Create `backend/app/repositories/voipms_account.py` — `VoipmsAccountRepository` (get_by_user, create, update_credentials)
- [x] Create `backend/app/repositories/phone.py` — `PhoneRepository` (get_by_id, get_by_user, get_by_did, create, update)
- [x] Create `backend/app/repositories/wizard.py` — `WizardRepository` (get_active_session, create_session, deactivate_session, advance_step, update_phone_id)
- [x] Create `backend/app/repositories/voipms_provisioning.py` — `VoipmsProvisioningRepository` (to_available_numbers, to_server_options, to_locations, to_rate_centers, to_registration_status)
- [x] Write `backend/tests/test_wizard_repository.py`
- [x] Write `backend/tests/test_phone_repository.py`
- [x] Write `backend/tests/test_voipms_provisioning_repository.py`

## Phase 2: Backend Service & API

### 2.1 Domain response models
- [x] Add domain response models to `backend/app/models/wizard.py` — `WizardStatusResponse`, `AccountConnectionResponse`, `LocationsResponse`, `RateCentersResponse`, `AvailableNumbersResponse`, `PurchaseNumberResponse`, `SubAccountResponse`, `ATAConfigResponse`, `E911ConfigResponse`, `RegistrationStatusResponse`, `WizardCompleteResponse`, `ServerOption`, `AvailableNumber`
- [x] Add request models — `StartWizardRequest`, `ConnectAccountRequest`, `PurchaseNumberRequest`, `CreateSubAccountRequest`, `ConfigureE911Request`, `SkipE911Request`
- [x] Add service exceptions — `AccountNotConnectedError`, `InsufficientBalanceError`, `DIDNotAvailableError`, `NoActiveSessionError`

### 2.2 Wizard service
- [x] Create `backend/app/services/wizard.py` — `WizardService` with all methods per spec (start_wizard, connect_account, get_locations, get_rate_centers, get_available_numbers, purchase_number, get_servers, create_sub_account, get_ata_config, configure_e911, skip_e911, get_registration_status, complete_wizard, mark_step_complete)
- [x] Implement step ordering + auto-advance logic
- [x] Implement reconciliation on resume
- [x] Write `backend/tests/test_wizard_service.py`

### 2.3 Wizard router
- [x] Create `backend/app/routers/wizard.py` — all 18 endpoints per spec
- [x] Register router in `backend/app/main.py`
- [x] Write `backend/tests/test_wizard_router.py`

### 2.4 Backend quality gate
- [x] Run `ruff check` + `ruff format --check` + `pytest` — all must pass

## Phase 3: Frontend — Types, Hooks, Shell

### 3.1 TypeScript types
- [x] Create `frontend/src/types/wizard.ts` — mirror all Python response/request models

### 3.2 Query keys + hooks
- [x] Add wizard query keys to `frontend/src/hooks/queryKeys.ts`
- [x] Create `frontend/src/hooks/useWizard.ts` — status query + start/restart mutations
- [x] Create `frontend/src/hooks/useWizardAccount.ts` — server IP query + connect mutation
- [x] Create `frontend/src/hooks/useWizardNumbers.ts` — cascading location/ratecenter/number queries + purchase mutation
- [x] Create `frontend/src/hooks/useWizardSubAccount.ts` — servers query + create mutation
- [x] Create `frontend/src/hooks/useWizardRegistration.ts` — polling query with refetchInterval

### 3.3 Wizard shell + routing
- [x] Create `frontend/src/pages/wizard/WizardLayout.tsx` — progress bar, back/next nav, step content area
- [x] Create `frontend/src/pages/SetupWizard.tsx` — root component, route guard, step routing
- [x] Add `/setup/*` routes to `frontend/src/App.tsx`

## Phase 4: Frontend — Step Components

### 4.1 Steps 1-2 (Welcome + Account)
- [x] Create `frontend/src/pages/wizard/WelcomeStep.tsx`
- [x] Create `frontend/src/pages/wizard/AccountStep.tsx`

### 4.2 Step 3 (Hardware Guide)
- [x] Create `frontend/src/pages/wizard/HardwareStep.tsx` — content-heavy, no API calls

### 4.3 Steps 4-5 (DID Purchase + Sub-Account)
- [x] Create `frontend/src/pages/wizard/NumberStep.tsx`
- [x] Create `frontend/src/pages/wizard/SubAccountStep.tsx`

### 4.4 Step 6 (ATA Config)
- [x] Create `frontend/src/pages/wizard/ATAConfigStep.tsx`

### 4.5 Steps 7-8 (E911 + Test Call)
- [x] Create `frontend/src/pages/wizard/E911Step.tsx`
- [x] Create `frontend/src/pages/wizard/TestCallStep.tsx`

### 4.6 Completion
- [x] Create `frontend/src/pages/wizard/CompletionStep.tsx`

## Phase 5: Frontend Tests + Quality Gate

### 5.1 Hook tests
- [x] Write `frontend/src/hooks/useWizard.test.ts`
- [x] Write `frontend/src/hooks/useWizardNumbers.test.ts`
- [x] Write `frontend/src/hooks/useWizardRegistration.test.ts`

### 5.2 Component tests
- [x] Write `frontend/src/pages/wizard/WelcomeStep.test.tsx`
- [x] Write `frontend/src/pages/wizard/NumberStep.test.tsx`
- [x] Write `frontend/src/pages/wizard/TestCallStep.test.tsx`

### 5.3 Frontend quality gate
- [x] Run `prettier --check` + `eslint` + `typecheck` + `vitest` — all must pass

## Phase 6: Integration + Polish

### 6.1 Resume + reconciliation
- [ ] Verify wizard resume flow works end-to-end (close/reopen browser)
- [ ] Verify reconciliation detects externally-deleted DIDs

### 6.2 Error messaging polish
- [ ] Verify all VoIP.ms error codes map to user-friendly messages
- [ ] Verify insufficient balance flow with portal links

### 6.3 Trace log + observability
- [x] Update `specs/2026-03-06_feature_guidedSetupWizard/README.md` with all modified files
- [ ] Update `product-knowledge/PROJECT_STATUS.md`
