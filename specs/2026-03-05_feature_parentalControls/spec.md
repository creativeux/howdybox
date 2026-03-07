# Specification: Parental Controls

## Overview

Manage who can call a child's phone and when, enforced at the VoIP.ms level. Parents configure an allowlist of approved contacts and a weekday/weekend schedule. Our database is the single source of truth — VoIP.ms is a push-only enforcement target.

---

## Data Models

### Enums

```python
# app/models/parental_controls.py

class AfterHoursAction(StrEnum):
    VOICEMAIL = "voicemail"
    BUSY = "busy"

class ScheduleType(StrEnum):
    WEEKDAY = "weekday"  # Mon-Fri
    WEEKEND = "weekend"  # Sat-Sun
```

### Database Models (SQLModel — Source of Truth)

```python
# app/models/parental_controls.py

import uuid
from datetime import datetime, time

from sqlmodel import Field, SQLModel


class ParentalControls(SQLModel, table=True):
    """Per-DID parental controls state."""

    __tablename__ = "parental_controls"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    did: str = Field(unique=True, index=True)
    sub_account_id: str
    voicemail_id: str
    enabled: bool = Field(default=False)
    lock_international: bool = Field(default=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class AllowedContact(SQLModel, table=True):
    """A phone number approved to reach this DID."""

    __tablename__ = "allowed_contact"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    did: str = Field(index=True)
    phone_number: str
    display_name: str
    voipms_filtering_id: str = Field(default="")
    created_at: datetime = Field(default_factory=datetime.utcnow)


class PhoneSchedule(SQLModel, table=True):
    """Active hours schedule for a DID."""

    __tablename__ = "phone_schedule"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    did: str = Field(index=True)
    schedule_type: ScheduleType
    active_start: time
    active_end: time
    after_hours_action: AfterHoursAction = Field(default=AfterHoursAction.VOICEMAIL)
    voipms_tc_id: str = Field(default="")
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
```

**Constraints:**
- `(did, phone_number)` is unique on `allowed_contact` — no duplicate contacts per DID
- `(did, schedule_type)` is unique on `phone_schedule` — at most one weekday and one weekend schedule per DID
- `did` is unique on `parental_controls` — one config per DID

### Phone Number Storage

Phone numbers are stored as **digits only**, stripped of all formatting on input:

```python
import re

def normalize_phone_number(raw: str) -> str:
    """Strip all non-digit characters. Raises ValueError if result is empty."""
    digits = re.sub(r"\D", "", raw)
    if not digits:
        raise ValueError("Phone number must contain at least one digit")
    return digits
```

- Input: `(555) 123-4567`, `+1-555-123-4567`, `5551234567`
- Stored: `5551234567` or `15551234567`
- Formatting happens in the frontend via `formatPhoneNumber()` (already exists in `src/utils/phone.ts`)
- The same digits-only value is pushed to VoIP.ms `setCallerIDFiltering` as the `callerid` param

### Raw API Response Models (Client Layer)

Already exist in `app/models/diagnostics.py`:
- `VoipMsCallerIDFilter` — single filtering rule
- `VoipMsCallerIDFilteringResponse` — list response
- `VoipMsTimeCondition` — single time condition
- `VoipMsTimeConditionsResponse` — list response
- `VoipMsVoicemail` / `VoipMsVoicemailsResponse` — voicemail boxes

New response model needed for write operations:

```python
# app/models/parental_controls.py

class VoipMsSetFilteringResponse(BaseModel):
    """Response from setCallerIDFiltering."""
    status: str
    filtering: str  # The new filtering rule ID

class VoipMsSetTimeConditionResponse(BaseModel):
    """Response from setTimeCondition."""
    status: str
    timecondition: str  # The new time condition ID

class VoipMsCreateVoicemailResponse(BaseModel):
    """Response from createVoicemail."""
    status: str
    # createVoicemail doesn't return an ID — the mailbox number is the input param
```

### Domain Models (API Response Schemas)

```python
# app/models/parental_controls.py

class ContactResponse(BaseModel):
    """Single allowed contact for API responses."""
    id: str  # UUID as string
    phone_number: str  # digits only
    display_name: str
    created_at: str  # ISO 8601

class ScheduleResponse(BaseModel):
    """Schedule for API responses."""
    schedule_type: ScheduleType
    active_start: str  # HH:MM
    active_end: str  # HH:MM
    after_hours_action: AfterHoursAction

class ControlsStatusResponse(BaseModel):
    """Full parental controls status for a DID."""
    did: str
    enabled: bool
    lock_international: bool
    voicemail_id: str
    contacts: list[ContactResponse]
    schedules: list[ScheduleResponse]

class ContactListResponse(BaseModel):
    """API response for GET /contacts."""
    contacts: list[ContactResponse]
    total: int
```

---

## API Interface

### Controls

#### `GET /api/v1/phones/{did}/controls`

Returns the full parental controls status for a DID.

**Response:** `ControlsStatusResponse` (200 OK)

```json
{
  "did": "5551234567",
  "enabled": true,
  "lock_international": true,
  "voicemail_id": "101",
  "contacts": [
    {
      "id": "550e8400-e29b-41d4-a716-446655440000",
      "phone_number": "5559876543",
      "display_name": "Grandma",
      "created_at": "2026-03-05T14:30:00"
    }
  ],
  "schedules": [
    {
      "schedule_type": "weekday",
      "active_start": "08:00",
      "active_end": "20:00",
      "after_hours_action": "voicemail"
    },
    {
      "schedule_type": "weekend",
      "active_start": "09:00",
      "active_end": "21:00",
      "after_hours_action": "voicemail"
    }
  ]
}
```

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 404    | No parental controls configured for DID | `{"detail": "Parental controls not configured for this phone"}` |

#### `POST /api/v1/phones/{did}/controls/enable`

Enables parental controls for the DID. Creates the `parental_controls` record if it doesn't exist.

**Request Body:**

```json
{
  "sub_account_id": "123456",
  "voicemail_id": "101"
}
```

- `voicemail_id` is optional. If omitted and no voicemail exists, one is created automatically.
- If omitted and multiple voicemails exist, returns 400 asking the parent to choose.

**Response:** `ControlsStatusResponse` (200 OK)

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400    | Multiple voicemails exist, none specified | `{"detail": "Multiple voicemail boxes found. Please specify a voicemail_id.", "voicemails": [{"id": "101", "name": "Main"}, ...]}` |
| 409    | Controls already enabled | `{"detail": "Parental controls are already enabled for this phone"}` |
| 502    | VoIP.ms API error | `{"detail": "Unable to configure phone restrictions"}` |

**VoIP.ms push sequence (all-or-nothing with DB):**
1. Write `parental_controls` record to DB (enabled=true)
2. Push `setDIDRouting(did, routing=vm:<voicemail_id>)` to VoIP.ms
3. Push `setSubAccount(id, lock_international=1)` to VoIP.ms
4. If any VoIP.ms push fails → roll back DB transaction, return 502

#### `POST /api/v1/phones/{did}/controls/disable`

Disables parental controls. Routing reverts to sub-account. CallerIDFiltering rules are left in VoIP.ms (inert). Time conditions are deleted from VoIP.ms.

**Response:** `ControlsStatusResponse` (200 OK) with `enabled: false`

**VoIP.ms push sequence:**
1. Push `setDIDRouting(did, routing=account:<sub_account>)` to VoIP.ms
2. Delete time conditions from VoIP.ms (if any)
3. Update `parental_controls.enabled = false` in DB
4. If VoIP.ms pushes fail → do not update DB, return 502

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 404    | Controls not configured | `{"detail": "Parental controls not configured for this phone"}` |
| 502    | VoIP.ms API error | `{"detail": "Unable to update phone restrictions"}` |

### Contacts

#### `GET /api/v1/phones/{did}/contacts`

Returns all allowed contacts for the DID.

**Response:** `ContactListResponse` (200 OK)

#### `POST /api/v1/phones/{did}/contacts`

Adds a contact to the allowlist.

**Request Body:**

```json
{
  "phone_number": "(555) 987-6543",
  "display_name": "Grandma"
}
```

- `phone_number` is normalized to digits-only before storage
- `display_name` is required, max 100 characters

**Response:** `ContactResponse` (201 Created)

**VoIP.ms push sequence (all-or-nothing with DB):**
1. Normalize phone number
2. Write `allowed_contact` record to DB
3. Push `setCallerIDFiltering(callerid=<digits>, did=<did>, routing=account:<sub_account>, note=<display_name>)` to VoIP.ms
4. Store returned `filtering` ID in `voipms_filtering_id`
5. Commit transaction
6. If VoIP.ms push fails → roll back DB, return 502

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400    | Phone number empty/invalid | `{"detail": "A valid phone number is required"}` |
| 400    | Display name empty or >100 chars | `{"detail": "Display name must be between 1 and 100 characters"}` |
| 404    | Controls not configured for DID | `{"detail": "Parental controls not configured for this phone"}` |
| 409    | Phone number already in allowlist | `{"detail": "This phone number is already in the allowlist"}` |
| 502    | VoIP.ms API error | `{"detail": "Unable to add contact to phone restrictions"}` |

#### `DELETE /api/v1/phones/{did}/contacts/{contact_id}`

Removes a contact from the allowlist.

**Response:** 204 No Content

**VoIP.ms push sequence (all-or-nothing with DB):**
1. Look up `allowed_contact` by ID
2. Push `delCallerIDFiltering(filtering=<voipms_filtering_id>)` to VoIP.ms
3. Delete `allowed_contact` record from DB
4. Commit transaction
5. If VoIP.ms push fails → roll back DB, return 502

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 404    | Contact not found | `{"detail": "Contact not found"}` |
| 502    | VoIP.ms API error | `{"detail": "Unable to remove contact from phone restrictions"}` |

### Schedule

#### `PUT /api/v1/phones/{did}/schedule`

Creates or updates the schedule. Accepts one or both of weekday/weekend.

**Request Body:**

```json
{
  "schedules": [
    {
      "schedule_type": "weekday",
      "active_start": "08:00",
      "active_end": "20:00",
      "after_hours_action": "voicemail"
    },
    {
      "schedule_type": "weekend",
      "active_start": "09:00",
      "active_end": "21:00",
      "after_hours_action": "busy"
    }
  ]
}
```

**Validation:**
- `active_start` must be before `active_end` (no overnight spans in MVP)
- Time format: `HH:MM` (24-hour)
- Max 2 entries (one weekday, one weekend)
- Duplicate `schedule_type` in the array → 400

**Response:** `list[ScheduleResponse]` (200 OK)

**VoIP.ms push sequence (all-or-nothing with DB):**
1. For each schedule entry:
   a. Upsert `phone_schedule` record in DB
   b. If existing `voipms_tc_id` → push `delTimeCondition` then `setTimeCondition` (VoIP.ms has no update, only create/delete)
   c. If new → push `setTimeCondition`
   d. Store returned TC ID
2. Commit transaction
3. If any VoIP.ms push fails → roll back entire DB transaction, return 502

**VoIP.ms `setTimeCondition` parameter mapping:**

| Our Field | VoIP.ms Param | Value |
|-----------|--------------|-------|
| `active_start` hour | `starthour` | `08` |
| `active_start` minute | `startminute` | `00` |
| `active_end` hour | `endhour` | `20` |
| `active_end` minute | `endminute` | `00` |
| weekday schedule | `weekdaystart` / `weekdayend` | Mon-Fri (values TBD — verify VoIP.ms weekday encoding during implementation) |
| weekend schedule | `weekdaystart` / `weekdayend` | Sat-Sun |
| during active hours | `routing_match` | `account:<sub_account>` (normal routing — filtering rules apply) |
| outside active hours | `routing_nomatch` | `vm:<voicemail_id>` or `sys:busy` |

**Note**: When a time condition is active, the DID routing chain is: DID → TimeCondition → (match: normal filtering, nomatch: voicemail/busy). The DID's default routing points to the time condition (`tc:<tc_id>`), not directly to voicemail. This means enabling controls with a schedule requires setting DID routing to `tc:<tc_id>` instead of `vm:<voicemail_id>`.

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400    | Invalid time format | `{"detail": "Time must be in HH:MM format"}` |
| 400    | Start >= end | `{"detail": "Active hours start must be before end"}` |
| 400    | Duplicate schedule_type | `{"detail": "Duplicate schedule type"}` |
| 404    | Controls not configured | `{"detail": "Parental controls not configured for this phone"}` |
| 502    | VoIP.ms API error | `{"detail": "Unable to update phone schedule"}` |

#### `DELETE /api/v1/phones/{did}/schedule`

Removes all schedules. DID routing reverts to direct voicemail (no time-based logic).

**Response:** 204 No Content

**VoIP.ms push sequence:**
1. Delete time conditions from VoIP.ms
2. Push `setDIDRouting(did, routing=vm:<voicemail_id>)` (revert to always-on filtering)
3. Delete `phone_schedule` records from DB
4. If VoIP.ms push fails → roll back, return 502

---

## DID Routing Chain

The DID routing configuration changes based on controls state and schedule presence:

```
Controls DISABLED (any schedule state):
  DID routing → account:<sub_account>  (all calls ring through)

Controls ENABLED, NO schedule:
  DID routing → vm:<voicemail_id>  (non-allowlisted → voicemail)
  CallerIDFiltering rules → account:<sub_account>  (allowlisted → ring)

Controls ENABLED, WITH schedule(s):
  DID routing → tc:<weekday_tc_id>  (or tc:<weekend_tc_id> — see note)
  TimeCondition match → account:<sub_account>  (during hours, filtering applies)
  TimeCondition nomatch → vm:<voicemail_id> or sys:busy  (after hours)
  CallerIDFiltering rules → account:<sub_account>  (allowlisted → ring, during hours only)
```

**Multiple time conditions**: VoIP.ms DID routing accepts a single routing target. If both weekday and weekend schedules exist, we chain them: DID → `tc:<weekday_tc_id>`, weekday TC nomatch → `tc:<weekend_tc_id>`, weekend TC nomatch → `vm:<voicemail_id>`. This ensures the correct schedule applies on any day. Implementation detail to verify during build.

---

## Backend Implementation Details

### Client Layer (`app/clients/voipms.py`)

Add write methods to `VoipMsClient`:

```python
async def set_caller_id_filtering(
    self,
    callerid: str,
    did: str,
    routing: str,
    note: str = "",
) -> VoipMsSetFilteringResponse:
    data = await self._call(
        "setCallerIDFiltering",
        callerid=callerid,
        did=did,
        routing=routing,
        note=note,
    )
    return VoipMsSetFilteringResponse(**data)

async def del_caller_id_filtering(self, filtering: str) -> None:
    await self._call("delCallerIDFiltering", filtering=filtering)

async def set_time_condition(
    self,
    name: str,
    routing_match: str,
    routing_nomatch: str,
    starthour: str,
    startminute: str,
    endhour: str,
    endminute: str,
    weekdaystart: str,
    weekdayend: str,
) -> VoipMsSetTimeConditionResponse:
    data = await self._call(
        "setTimeCondition",
        name=name,
        routing_match=routing_match,
        routing_nomatch=routing_nomatch,
        starthour=starthour,
        startminute=startminute,
        endhour=endhour,
        endminute=endminute,
        weekdaystart=weekdaystart,
        weekdayend=weekdayend,
    )
    return VoipMsSetTimeConditionResponse(**data)

async def del_time_condition(self, timecondition: str) -> None:
    await self._call("delTimeCondition", timecondition=timecondition)

async def set_did_routing(self, did: str, routing: str) -> None:
    await self._call("setDIDRouting", did=did, routing=routing)

async def create_voicemail(
    self,
    digits: str,
    name: str,
    password: str,
    email: str = "",
) -> VoipMsCreateVoicemailResponse:
    data = await self._call(
        "createVoicemail",
        digits=digits,
        name=name,
        password=password,
        email=email,
    )
    return VoipMsCreateVoicemailResponse(**data)
```

Existing read methods (`get_caller_id_filtering`, `get_time_conditions`, `get_voicemails`, `get_sub_accounts`, `get_dids_info`, `set_sub_account`) are already implemented. The `set_sub_account` method already accepts `**params` so `lock_international` can be passed directly.

### Repository Layer

**`app/repositories/parental_controls.py`** — DB operations (source of truth reads/writes):

```python
class ParentalControlsRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_controls(self, did: str) -> ParentalControls | None: ...
    def create_controls(self, did: str, sub_account_id: str, voicemail_id: str) -> ParentalControls: ...
    def update_enabled(self, did: str, enabled: bool) -> ParentalControls: ...
    def get_contacts(self, did: str) -> list[AllowedContact]: ...
    def add_contact(self, did: str, phone_number: str, display_name: str) -> AllowedContact: ...
    def update_contact_filtering_id(self, contact_id: uuid.UUID, filtering_id: str) -> None: ...
    def remove_contact(self, contact_id: uuid.UUID) -> AllowedContact: ...
    def get_schedules(self, did: str) -> list[PhoneSchedule]: ...
    def upsert_schedule(self, did: str, schedule_type: ScheduleType, ...) -> PhoneSchedule: ...
    def update_schedule_tc_id(self, schedule_id: uuid.UUID, tc_id: str) -> None: ...
    def remove_schedules(self, did: str) -> list[PhoneSchedule]: ...
```

This repository is pure DB — no VoIP.ms interaction. It uses the injected `Session` for transaction control.

### Service Layer (`app/services/parental_controls.py`)

```python
class ParentalControlsService:
    def __init__(self, session: Session):
        self._repo = ParentalControlsRepository(session)
        self._client = VoipMsClient()
        self._session = session
```

**Key pattern — transactional push:**

Every mutation follows this pattern:

```python
async def add_contact(self, did: str, phone_number: str, display_name: str) -> ContactResponse:
    controls = self._repo.get_controls(did)
    if controls is None:
        raise NotConfiguredError(did)

    normalized = normalize_phone_number(phone_number)
    contact = self._repo.add_contact(did, normalized, display_name)

    try:
        result = await self._client.set_caller_id_filtering(
            callerid=normalized,
            did=did,
            routing=f"account:{controls.sub_account_id}",
            note=display_name,
        )
        self._repo.update_contact_filtering_id(contact.id, result.filtering)
        self._session.commit()
    except Exception:
        self._session.rollback()
        raise

    return ContactResponse(...)
```

DB write → VoIP.ms push → store VoIP.ms ID → commit. Any failure → rollback.

**Service methods:**

```python
async def enable_controls(self, did: str, sub_account_id: str, voicemail_id: str | None = None) -> ControlsStatusResponse: ...
async def disable_controls(self, did: str) -> ControlsStatusResponse: ...
async def get_status(self, did: str) -> ControlsStatusResponse: ...
async def add_contact(self, did: str, phone_number: str, display_name: str) -> ContactResponse: ...
async def remove_contact(self, did: str, contact_id: str) -> None: ...
async def get_contacts(self, did: str) -> ContactListResponse: ...
async def set_schedules(self, did: str, schedules: list[ScheduleInput]) -> list[ScheduleResponse]: ...
async def remove_schedules(self, did: str) -> None: ...
async def close(self) -> None: ...
```

### Router Layer (`app/routers/parental_controls.py`)

```python
router = APIRouter(prefix="/api/v1/phones/{did}")

@router.get("/controls", response_model=ControlsStatusResponse)
@router.post("/controls/enable", response_model=ControlsStatusResponse)
@router.post("/controls/disable", response_model=ControlsStatusResponse)
@router.get("/contacts", response_model=ContactListResponse)
@router.post("/contacts", response_model=ContactResponse, status_code=201)
@router.delete("/contacts/{contact_id}", status_code=204)
@router.put("/schedule", response_model=list[ScheduleResponse])
@router.delete("/schedule", status_code=204)
```

Router catches `VoipMsError` → 502, `httpx.TimeoutException` → 504, `NotConfiguredError` → 404, `DuplicateContactError` → 409. Pattern follows existing `cdr.py` router.

### Database Migration

Alembic migration creates three tables: `parental_controls`, `allowed_contact`, `phone_schedule`.

Unique constraints:
- `parental_controls`: unique on `did`
- `allowed_contact`: unique on `(did, phone_number)`
- `phone_schedule`: unique on `(did, schedule_type)`

Indexes:
- `allowed_contact.did` — for listing contacts by DID
- `phone_schedule.did` — for listing schedules by DID

---

## Frontend Implementation Details

### Custom Hooks

**`src/hooks/useParentalControls.ts`**

```typescript
interface ControlsStatus {
  did: string;
  enabled: boolean;
  lockInternational: boolean;
  voicemailId: string;
  contacts: Contact[];
  schedules: Schedule[];
}

function useParentalControls(did: string) → {
  status: ControlsStatus | undefined;
  isLoading: boolean;
  error: Error | null;
  enable: (subAccountId: string, voicemailId?: string) => Promise<void>;
  disable: () => Promise<void>;
}
```

- `useQuery` for status, `useMutation` for enable/disable
- Invalidates `["parentalControls", did]` query key on mutation success

**`src/hooks/useAllowedContacts.ts`**

```typescript
interface Contact {
  id: string;
  phoneNumber: string;
  displayName: string;
  createdAt: string;
}

function useAllowedContacts(did: string) → {
  contacts: Contact[];
  total: number;
  isLoading: boolean;
  addContact: (phoneNumber: string, displayName: string) => Promise<void>;
  removeContact: (contactId: string) => Promise<void>;
}
```

- `useQuery` for list, `useMutation` for add/remove
- Invalidates `["contacts", did]` and `["parentalControls", did]` on mutation

**`src/hooks/usePhoneSchedule.ts`**

```typescript
interface Schedule {
  scheduleType: "weekday" | "weekend";
  activeStart: string;  // HH:MM
  activeEnd: string;
  afterHoursAction: "voicemail" | "busy";
}

function usePhoneSchedule(did: string) → {
  schedules: Schedule[];
  isLoading: boolean;
  setSchedules: (schedules: Schedule[]) => Promise<void>;
  removeSchedules: () => Promise<void>;
}
```

### Pages/Components

**Parental Controls Panel** — rendered on the phone detail page (not a standalone route for MVP).

```
┌──────────────────────────────────────────────────────┐
│ Parental Controls                    [Enabled ●────] │
├──────────────────────────────────────────────────────┤
│                                                      │
│ Allowed Contacts (3)                                 │
│ ┌──────────────────────────────────────────────────┐ │
│ │ Grandma         (555) 987-6543           [🗑️]   │ │
│ │ Dad Cell        (555) 123-4567           [🗑️]   │ │
│ │ Mom Work        (555) 111-2222           [🗑️]   │ │
│ └──────────────────────────────────────────────────┘ │
│ ┌─────────────────────────────────────┐              │
│ │ Name: [____________]                │              │
│ │ Number: [____________]              │              │
│ │                        [Add Contact]│              │
│ └─────────────────────────────────────┘              │
│                                                      │
│ Phone Schedule                                       │
│ ┌──────────────────────────────────────────────────┐ │
│ │ Weekday (Mon-Fri)                                │ │
│ │ Active: [08:00] to [20:00]  After: [Voicemail ▾]│ │
│ │                                                  │ │
│ │ Weekend (Sat-Sun)                                │ │
│ │ Active: [09:00] to [21:00]  After: [Voicemail ▾]│ │
│ └──────────────────────────────────────────────────┘ │
│                              [Save Schedule]         │
│                                                      │
│ International Calling: Locked 🔒                     │
└──────────────────────────────────────────────────────┘
```

**Components:**
- `ParentalControlsPanel` — container with enable/disable toggle
- `AllowedContactsList` — contact rows with delete buttons
- `AddContactForm` — name + phone number inputs
- `ScheduleEditor` — weekday/weekend time pickers + after-hours action selectors

**UX Notes:**
- Toggle is disabled while mutation is in-flight (prevent double-click)
- Delete contact shows inline confirmation ("Remove Grandma?")
- Schedule is saved explicitly via button (not auto-save on change)
- Phone number input accepts any format; formatted preview shown below input
- When controls are disabled, contacts and schedule sections are dimmed but visible (data preserved)

---

## Edge Cases & Error Handling

| Scenario | Handling |
|----------|----------|
| Enable with no voicemail, none exists | Auto-create voicemail via `createVoicemail`, use returned mailbox ID |
| Enable with no voicemail, multiple exist | Return 400 with list of voicemails for parent to choose |
| VoIP.ms push fails during contact add | Roll back DB insert, return 502 |
| VoIP.ms push fails during enable | Roll back DB, return 502 — controls remain disabled |
| Add duplicate phone number | Return 409 — "already in allowlist" |
| Phone number with no digits | Return 400 — "valid phone number required" |
| Display name >100 characters | Return 400 — "must be between 1 and 100 characters" |
| Delete last contact while controls enabled | Allow it — phone becomes "allowlist with no entries" (nobody can call, non-allowlisted → voicemail). Parent is effectively blocking all calls. |
| Schedule with start >= end | Return 400 — overnight spans not supported in MVP |
| Disable while no contacts/schedule exist | Still works — just flips routing. Idempotent. |
| Enable when already enabled | Return 409 |
| Disable when already disabled | Return 409 |
| DID doesn't exist in VoIP.ms | VoIP.ms push fails, returns error → 502 to parent |
| VoIP.ms rate limit during bulk operations | Sequential calls with error surfacing. No retry in MVP — parent sees error and can retry manually. |
| Contact's `voipms_filtering_id` is empty (push failed previously) | On enable, re-push contacts with empty IDs. On delete, skip VoIP.ms `del` call. |

---

## Test Plan

### Backend Unit Tests

**`tests/test_parental_controls_repository.py`:**
- Creates `parental_controls` record
- Prevents duplicate DID
- Adds contact, enforces `(did, phone_number)` uniqueness
- Updates `voipms_filtering_id` after creation
- Lists contacts for a DID (doesn't leak other DIDs' contacts)
- Removes contact by ID
- Upserts schedule (create + update)
- Enforces `(did, schedule_type)` uniqueness
- Removes all schedules for a DID

**`tests/test_parental_controls_service.py`:**
- Enable: writes DB + pushes VoIP.ms routing + lock international
- Enable: auto-creates voicemail when none exists
- Enable: returns 400 when multiple voicemails, none specified
- Enable: rolls back DB on VoIP.ms failure
- Disable: pushes routing change + deletes time conditions + updates DB
- Disable: rolls back on VoIP.ms failure
- Add contact: normalizes phone number, writes DB, pushes filtering rule
- Add contact: rolls back on VoIP.ms failure
- Remove contact: deletes from VoIP.ms then DB
- Set schedule: creates time conditions, stores TC IDs
- Set schedule: replaces existing schedule (delete old TC + create new)
- Remove schedule: deletes TCs, reverts DID routing to voicemail

**`tests/test_parental_controls_router.py`:**
- 200/201/204 for happy paths
- 400 for invalid phone number, bad time format, start >= end
- 404 for non-configured DID
- 409 for duplicate contact, already enabled/disabled
- 502 for VoIP.ms errors

**`tests/test_phone_number.py`:**
- Strips formatting: `(555) 123-4567` → `5551234567`
- Strips international prefix formatting: `+1-555-123-4567` → `15551234567`
- Preserves digits-only input unchanged
- Raises ValueError on empty/no-digit input

### Frontend Tests

**`src/hooks/useParentalControls.test.ts`:**
- Returns status on success
- Handles loading and error states
- Enable/disable mutations invalidate query

**`src/hooks/useAllowedContacts.test.ts`:**
- Returns contact list
- Add contact triggers mutation and invalidation
- Remove contact triggers mutation and invalidation

**`src/hooks/usePhoneSchedule.test.ts`:**
- Returns schedules
- Set/remove triggers mutation

---

## Compliance Notes

- **No PII in logs**: Phone numbers, contact names, and DID numbers must not appear in application logs. Log only: operation type, DID (hashed or last-4), success/failure, VoIP.ms error codes (without payloads).
- **No PII in error responses**: API errors use generic messages. Never include phone numbers or contact names in error detail strings.
- **Minimal local storage**: We store contacts and schedules because they're the source of truth. No CDR data, no call content, no voicemail content.
- **No new compliance debt**: The `parental_controls`, `allowed_contact`, and `phone_schedule` tables contain phone numbers and contact names — this is necessary operational data, not surveillance. Data retention/deletion (CD-005) applies when implemented.

---

## Future Extensions (Not in Scope)

These are designed for but not implemented:
- Schedule bypass for specific contacts (e.g., "parents always ring through") — would add a `bypass_schedule` boolean to `allowed_contact`
- Per-day schedule granularity (7 individual day configs) — would change `schedule_type` enum
- Overnight schedules (start > end, e.g., 20:00-08:00) — would require two time conditions per schedule
- Outbound call restrictions — no VoIP.ms API support; would need DISA/IVR approach
- Bulk contact import (CSV upload)
- Contact groups / categories
