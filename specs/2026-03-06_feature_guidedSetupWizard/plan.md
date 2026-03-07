# Guided Setup Wizard — High-Level Plan

## Approach

The wizard is a **full-stack feature** spanning backend API endpoints, VoIP.ms client integration, database models, and a multi-step frontend UI. We build it in layers: data models → VoIP.ms client → repositories → services → API endpoints → frontend wizard UI.

This follows the established Service → Repository → Client pattern. The wizard orchestrates multiple VoIP.ms operations through a single service layer that manages state, rollback, and error recovery.

---

## Phase 1: Backend — Data Models & VoIP.ms Client

### 1a. Database Models

New SQLModel tables:

| Model | Purpose |
|-------|---------|
| `VoipmsAccount` | Stores encrypted VoIP.ms API credentials per user |
| `Phone` | A configured phone line — DID, sub-account reference, friendly name, POP server, status, E911 flag |
| `WizardSession` | Tracks wizard progress: selected path (full/has_hardware), current step, step completion data, timestamps |

Key relationships:
- User → VoipmsAccount (1:1 for MVP)
- User → Phone (1:many — one per DID, wizard creates one at a time)
- User → WizardSession (1:1 active session)
- All queries filter by `user_id` — multi-tenant ready from day one

Alembic migration for all three tables.

### 1b. VoIP.ms Client Layer (`app/clients/voipms.py`)

Raw HTTP client for VoIP.ms REST API. Methods map 1:1 to API functions:

**Account/Auth**:
- `get_ip()` → `getIP`
- `get_balance()` → `getBalance`

**DID Operations**:
- `get_states()` → `getStates`
- `get_provinces()` → `getProvinces`
- `get_rate_centers_usa(state)` → `getRateCentersUSA`
- `get_rate_centers_can(province)` → `getRateCentersCAN`
- `get_dids_usa(state, ratecenter)` → `getDIDsUSA`
- `get_dids_can(province, ratecenter)` → `getDIDsCAN`
- `order_did(did, routing, ...)` → `orderDID`
- `set_did_routing(did, routing)` → `setDIDRouting`
- `get_dids_info(did)` → `getDIDsInfo`

**Sub-Account**:
- `create_sub_account(...)` → `createSubAccount`
- `get_sub_accounts(account)` → `getSubAccounts`
- `get_registration_status(account)` → `getRegistrationStatus`

**Server Info**:
- `get_servers_info()` → `getServersInfo`

**E911** (pending API verification):
- `set_e911(did, address, ...)` → E911 endpoints

All methods return Pydantic response models that mirror VoIP.ms JSON structure. Error handling at this layer: raise typed exceptions for `invalid_credentials`, network errors, etc.

### 1c. Repository Layer (`app/repositories/`)

Translates VoIP.ms response shapes into domain models:

- `VoipmsAccountRepository` — credential storage/retrieval with encryption
- `PhoneRepository` — CRUD for phone records
- `WizardRepository` — wizard session state management
- `VoipmsProvisioningRepository` — maps VoIP.ms responses (DID lists, sub-account creation results) into domain types. Shields service layer from VoIP.ms API shape changes.

---

## Phase 2: Backend — Service Layer & API Endpoints

### 2a. Wizard Service (`app/services/wizard.py`)

The orchestrator. Manages the wizard flow as a state machine with two paths:

```
WELCOME → ACCOUNT_CONNECTION → ┬─ (full)   → HARDWARE_GUIDE ─┐
                                └─ (has hw) ──────────────────┤
                                                              ▼
                               DID_PURCHASE → SUB_ACCOUNT → ATA_CONFIG → E911_SETUP → TEST_CALL → COMPLETE
```

Two wizard paths selected in Step 1:
- **Full**: All steps (starting from scratch, no hardware yet)
- **Has hardware**: Skips hardware guide (Step 3) — user already has ATA connected, or is adding another phone

Steps that are already complete (e.g., account already connected from a previous wizard run) are auto-advanced — the wizard detects existing state and skips them, not as a separate flow but as normal resume logic.

Key methods:
- `start_wizard(user_id, path)` → creates or resumes WizardSession with selected path
- `connect_account(credentials)` → validates via `getBalance`, stores encrypted creds
- `get_available_numbers(country, state/province, ratecenter)` → fetches DID options
- `purchase_number(did, billing_type)` → orders DID, stores in Phone record
- `create_sub_account(phone_id, friendly_name)` → creates sub-account, sets DID routing
- `get_ata_config(phone_id)` → returns pre-populated HT801 settings
- `configure_e911(phone_id, address)` → sets up E911
- `check_registration(phone_id)` → polls registration status
- `complete_wizard(phone_id)` → marks wizard complete, transitions Phone to active

Error recovery:
- Each step checks for partial completion before executing.
- DID ordering is checked via `getDIDsInfo` on resume.
- Sub-account creation is checked via `getSubAccounts` on resume.

### 2b. API Endpoints (`app/routers/wizard.py`)

RESTful endpoints consumed by the frontend:

| Method | Endpoint | Purpose |
|--------|----------|---------|
| `GET` | `/api/wizard/status` | Get current wizard state (step, progress) |
| `POST` | `/api/wizard/start` | Start or resume wizard |
| `POST` | `/api/wizard/connect-account` | Validate & store VoIP.ms credentials |
| `GET` | `/api/wizard/server-ip` | Get our server's IP (for whitelisting) |
| `POST` | `/api/wizard/hardware-complete` | Mark hardware step as done |
| `GET` | `/api/wizard/locations` | Get states/provinces for DID selection |
| `GET` | `/api/wizard/rate-centers` | Get rate centers for state/province |
| `GET` | `/api/wizard/available-numbers` | Get available DIDs |
| `POST` | `/api/wizard/purchase-number` | Order a DID |
| `POST` | `/api/wizard/create-sub-account` | Create sub-account + route DID |
| `GET` | `/api/wizard/ata-config` | Get HT801 configuration values |
| `POST` | `/api/wizard/ata-complete` | Mark ATA config step as done |
| `POST` | `/api/wizard/configure-e911` | Set up E911 |
| `GET` | `/api/wizard/registration-status` | Check ATA registration with VoIP.ms |
| `POST` | `/api/wizard/complete` | Mark wizard as complete |

All endpoints return Pydantic response models. Errors return structured error responses with codes the frontend can map to user-friendly messages.

---

## Phase 3: Frontend — Wizard UI

### 3a. Routing & State

- Wizard lives at `/setup` route.
- Each step is a sub-route: `/setup/welcome`, `/setup/account`, `/setup/hardware`, etc.
- Wizard state from backend drives which step is accessible (can't skip ahead without completing prerequisites).
- TanStack Query for all API state. Custom hooks in `src/hooks/useWizard.ts`.

### 3b. Step Components

Each step is a self-contained React component:

| Component | Key UI Elements |
|-----------|----------------|
| `WelcomeStep` | Path selection (2 options), adaptive checklist, time estimate, "Start" button |
| `AccountStep` | Email + password inputs, connection status indicator, balance display *(skipped if account already connected)* |
| `HardwareStep` | Illustrated guide with sections, expandable details, "Done" button *(full path only)* |
| `NumberStep` | Country/state/ratecenter cascading selects, number grid, cost summary, confirm |
| `SubAccountStep` | Phone name input, auto-populated settings display, credential display with copy |
| `ATAConfigStep` | Pre-filled config values table with copy buttons, checklist, "Done" button |
| `E911Step` | Address form, validation status, cost display, confirm |
| `TestCallStep` | Registration status poller, test call instructions, troubleshooting accordion, celebration |

### 3c. Shared Wizard UI

- **Progress bar**: shows all 8 steps, highlights current, marks completed.
- **Navigation**: back/next buttons (back always available, next requires step completion).
- **Error boundary**: catches step-level errors, offers retry.
- **Loading states**: skeleton screens during API calls.

### 3d. Hardware Guide Content

The hardware guide (Step 3) is the most content-heavy piece:
- SVG or image diagrams for topology, wiring, connection chain.
- Responsive layout — must work on mobile (user may be reading this next to the phone).
- Expandable sections for different phone types (rotary vs touch-tone).
- Content source: static React components or MDX, not CMS for MVP.

---

## Phase 4: Integration & Polish

### 4a. Wizard Resume Logic
- On `/setup` load, fetch wizard status from backend.
- If active session exists, show "Resume where you left off?" with step summary.
- Option to start over (soft-deletes current session).

### 4b. Reconciliation
- On resume, verify external state matches our records:
  - Call `getDIDsInfo` to confirm DID still exists and is ours.
  - Call `getSubAccounts` to confirm sub-account exists.
  - Call `getRegistrationStatus` to check current ATA state.
- If state diverges (e.g., user manually deleted DID in portal), surface the discrepancy and guide recovery.

### 4c. Error Messaging
- Map VoIP.ms error codes to user-friendly messages.
- Common errors get dedicated UI treatment (not just toast notifications):
  - `invalid_credentials` → "Your API password seems incorrect. Here's how to reset it..."
  - `insufficient_balance` → "Your account balance is $X. You need at least $Y." + link to VoIP.ms portal to add funds (no API for self-funding) + "Re-check balance" button
  - `did_not_available` → "That number was just taken. Here are other options..."

---

## Implementation Order

Build bottom-up, test each layer before proceeding:

1. **Database models + migrations** — foundation for all state
2. **VoIP.ms client** — raw API integration with tests (mock responses)
3. **Repositories** — domain model translation
4. **Wizard service** — orchestration logic with tests
5. **API endpoints** — wire service to HTTP, test with API client
6. **Frontend wizard shell** — routing, progress bar, step skeleton
7. **Frontend steps 1-2** — Welcome + Account Connection (first interactive steps)
8. **Frontend step 3** — Hardware Guide (content-heavy, no API, full path only)
9. **Frontend steps 4-5** — DID Purchase + Sub-Account (core provisioning)
10. **Frontend step 6** — ATA Configuration Guide
11. **Frontend step 7** — E911 Setup
12. **Frontend step 8** — Test Call & Verification
13. **Resume logic + reconciliation** — robustness
14. **Error messaging polish** — user-friendly error states
15. **Hardware guide illustrations** — final content polish

---

## Dependencies

- **Codebase boilerplate** (`specs/2026-03-04_feature_codebaseBoilerplate/`): The wizard assumes the FastAPI + React + PostgreSQL scaffolding exists. This feature should be implemented after boilerplate.
- **Auth**: The wizard is per-user. Minimal auth (even a simple session/token) is needed before this feature. Could be built with a placeholder auth layer.
- **E911 API verification**: Need to confirm VoIP.ms E911 API endpoints are available and document their behavior before implementing Step 7.

---

## Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| VoIP.ms API rate limiting | DID search/order could be throttled | Cache state/province/ratecenter data. Implement backoff. |
| E911 API may not exist | Step 7 would need to link to VoIP.ms portal instead | Research early. Fallback: guided portal instructions with deep link. |
| HT801 config varies by firmware | Guide may not match user's device | Note firmware version in guide. Link to Grandstream docs as fallback. |
| DID ordering is a financial transaction | Failed orders or orphaned DIDs cost money | Idempotency checks. Reconciliation on resume. Clear cost display before confirm. |
| Long wizard = user drop-off | Users may abandon mid-flow | Persist state aggressively. Resume flow. Keep steps short and rewarding. |
