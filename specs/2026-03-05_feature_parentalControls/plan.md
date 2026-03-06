# Parental Controls — High-Level Plan

## Architecture Overview

Our database is the single source of truth for all parental controls state (contacts, schedules, enabled/disabled). VoIP.ms is a downstream enforcement target — we push configuration to it, never read it back to populate the UI or reconcile. VoIP.ms read APIs are available for diagnostics only.

```
┌─────────────────────────────────────────────────────┐
│ Parent Dashboard (React)                            │
│                                                     │
│  ┌──────────────┐  ┌────────────┐  ┌─────────────┐ │
│  │ Allowlist     │  │ Schedule   │  │ Controls    │ │
│  │ Management   │  │ Editor     │  │ Toggle      │ │
│  └──────┬───────┘  └─────┬──────┘  └──────┬──────┘ │
└─────────┼────────────────┼─────────────────┼────────┘
          │                │                 │
          ▼                ▼                 ▼
┌─────────────────────────────────────────────────────┐
│ FastAPI Backend                                     │
│                                                     │
│  ParentalControlsService                            │
│    ├── AllowlistRepository ──┐                      │
│    ├── ScheduleRepository  ──┼── PostgreSQL (SoT)   │
│    └── ControlsRepository ───┘       │              │
│                                      │ push-only    │
│                               VoipmsClient ────►    │
└─────────────────────────────────────────────────────┘
                                              │
                                              ▼
                                     ┌─────────────┐
                                     │  VoIP.ms    │
                                     │ (enforcement │
                                     │  target)    │
                                     └─────────────┘
```

## Implementation Steps

### Step 1: VoIP.ms Client Extensions

Extend `app/clients/voipms.py` with methods for:
- `get_caller_id_filtering(did)` / `set_caller_id_filtering(...)` / `del_caller_id_filtering(filtering_id)`
- `get_time_conditions()` / `set_time_condition(...)` / `del_time_condition(tc_id)`
- `set_did_routing(did, routing)` / `get_dids_info(did)`
- `set_sub_account(id, lock_international=...)` / `get_sub_accounts(account)`

These are thin wrappers — they map parameters to VoIP.ms API calls and return Pydantic response models.

### Step 2: Repositories

**AllowlistRepository** (`app/repositories/allowlist.py`)
- Reads from and writes to PostgreSQL (source of truth)
- Pushes changes to VoIP.ms via client after DB write
- `list_allowed_contacts(did)` — reads from DB
- `add_allowed_contact(did, phone_number, display_name)` — writes to DB, pushes `setCallerIDFiltering` to VoIP.ms, stores returned filtering ID
- `remove_allowed_contact(did, contact_id)` — deletes from DB, pushes `delCallerIDFiltering` to VoIP.ms

**ScheduleRepository** (`app/repositories/schedule.py`)
- Reads from and writes to PostgreSQL (source of truth)
- Pushes changes to VoIP.ms via client after DB write
- `get_schedule(did)` — reads from DB
- `set_schedule(did, start, end, after_hours_action)` — writes to DB, pushes `setTimeCondition` to VoIP.ms
- `remove_schedule(did)` — deletes from DB, pushes `delTimeCondition` to VoIP.ms

### Step 3: Service Layer

**ParentalControlsService** (`app/services/parental_controls.py`)
- Orchestrates the full enable/disable flow
- `enable_controls(did, sub_account_id)`:
  1. Set `parental_controls.enabled = true` in DB
  2. Push DID default routing → voicemail to VoIP.ms
  3. Re-push time conditions from DB to VoIP.ms (if schedule exists)
  4. Push `lock_international` on sub-account
  5. Verify CallerIDFiltering rules exist in VoIP.ms; re-push from DB if missing
- `disable_controls(did)`:
  1. Set `parental_controls.enabled = false` in DB
  2. Push DID default routing → `account:<sub_account>` to VoIP.ms (filtering rules become inert)
  3. Delete time conditions from VoIP.ms (no toggle available; TC IDs preserved in DB for re-creation)
  4. CallerIDFiltering rules left in place in VoIP.ms (harmless when default route rings through)
- `add_contact(did, phone_number, display_name)` — delegates to AllowlistRepository
- `remove_contact(did, filtering_id)` — delegates to AllowlistRepository
- `get_contacts(did)` — delegates to AllowlistRepository
- `set_schedule(did, ...)` — delegates to ScheduleRepository
- `get_schedule(did)` — delegates to ScheduleRepository
- `remove_schedule(did)` — delegates to ScheduleRepository
- `get_controls_status(did)` — reads from DB (not VoIP.ms)

### Step 4: Database Migrations

Alembic migration adding:
- `parental_controls` table — enabled state per DID
- `allowed_contact` table — contact allowlist with VoIP.ms filtering ID references
- `phone_schedule` table — schedule with VoIP.ms time condition ID references

See `requirements.md` data model for full column definitions.

### Step 5: API Endpoints

```
POST   /api/v1/phones/{did}/controls/enable
POST   /api/v1/phones/{did}/controls/disable
GET    /api/v1/phones/{did}/controls/status

GET    /api/v1/phones/{did}/contacts
POST   /api/v1/phones/{did}/contacts
DELETE /api/v1/phones/{did}/contacts/{filtering_id}

GET    /api/v1/phones/{did}/schedule
PUT    /api/v1/phones/{did}/schedule
DELETE /api/v1/phones/{did}/schedule
```

All endpoints require parent authentication.

### Step 6: Frontend

**Pages/Components:**
- Parental Controls panel on the phone detail/status page
- Allowlist management: add contact form, contact list with delete
- Schedule editor: time picker for active hours, after-hours action selector
- Enable/disable toggle with confirmation

**Hooks:**
- `useParentalControls(did)` — status, enable, disable
- `useAllowedContacts(did)` — list, add, remove
- `usePhoneSchedule(did)` — get, set, remove

### Step 7: Tests

- **Backend unit tests**: Service layer with mocked repositories
- **Backend integration tests**: Repository ↔ VoIP.ms client (mocked HTTP)
- **Frontend tests**: Hook behavior, component rendering

## Dependencies

- Voicemail must exist for the DID before enabling controls (FR-2). If voicemail management is not yet implemented, we can create a voicemail box as part of the enable flow using `createVoicemail`.
- Phone/DID must already be provisioned and associated with a sub-account.

## Risk & Open Items

| Risk | Mitigation |
|------|------------|
| VoIP.ms API rate limiting during bulk contact adds | Implement sequential calls with backoff; warn parent if >N contacts |
| CallerIDFiltering rule limits (undocumented) | Test empirically; document limit if found |
| Time condition granularity (what precision does VoIP.ms support?) | Research during implementation; may constrain schedule UI |
| VoIP.ms state drifts from our DB (e.g., manual portal edits) | Re-push from DB; diagnostic endpoint can compare states |

## Relationship to Other Specs

- **Spam Protection** (`specs/2026-03-04_feature_spam-protection/`): Allowlist-only mode is the strongest spam protection. The spam spec's CallerID Filtering section is fully subsumed by this feature. Nomorobo integration remains independent.
- **Voicemail Management**: This feature depends on a voicemail box existing but does not manage voicemail content. Voicemail management is a separate spec.
- **Setup Wizard**: Controls enablement could be a step in the guided setup flow.
