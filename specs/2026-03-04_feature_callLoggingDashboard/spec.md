# Specification: Call Logging Dashboard

## Overview

Fetch CDR (Call Detail Records) from the VoIP.ms API and present them as a parent-friendly call log. Parents see who called, when, whether it was answered, and basic usage stats — no telecom jargon, no portal required.

---

## Data Models

### Enums

```python
# app/models/cdr.py

class CallDirection(str, Enum):
    INCOMING = "incoming"
    OUTGOING = "outgoing"

class CallDisposition(str, Enum):
    ANSWERED = "answered"
    MISSED = "missed"
    BUSY = "busy"
    FAILED = "failed"
```

**Mapping from VoIP.ms disposition:**
| VoIP.ms `disposition` | Domain `CallDisposition` |
|------------------------|--------------------------|
| `ANSWERED`             | `ANSWERED`               |
| `NOANSWER`             | `MISSED`                 |
| `BUSY`                 | `BUSY`                   |
| `FAILED`               | `FAILED`                 |

### Raw API Response Model (Client layer)

```python
class VoipMsCDREntry(BaseModel):
    """Single CDR entry as returned by VoIP.ms getCDR."""
    date: str
    callerid: str
    destination: str
    description: str
    account: str
    disposition: str
    duration: str
    seconds: int
    rate: str
    total: str
    uniqueid: str

class VoipMsCDRResponse(BaseModel):
    """Raw VoIP.ms API response shape for getCDR."""
    status: str
    cdr: list[VoipMsCDREntry]
```

**Note**: `cdr` is typed as `list[VoipMsCDREntry]`, not `list[dict]`. This enforces the no-`Any` standard and catches API changes early. The `rate` and `total` fields are strings (money values, per type-flow standard).

### Domain Models (Repository/Service layer)

```python
class CallRecord(BaseModel):
    """A single call record in parent-friendly format."""
    id: str
    date: str  # ISO 8601
    direction: CallDirection
    phone_number: str
    caller_id: str
    contact_name: str | None = None
    disposition: CallDisposition
    duration_seconds: int
    duration_display: str  # e.g., "2m 34s"

class TopCaller(BaseModel):
    """A frequently-calling phone number."""
    phone_number: str
    contact_name: str | None = None
    call_count: int

class CallStats(BaseModel):
    """Aggregate stats for the selected date range."""
    total_calls: int
    incoming_calls: int
    outgoing_calls: int
    missed_calls: int
    total_talk_seconds: int
    total_talk_display: str  # e.g., "1h 23m"
    top_callers: list[TopCaller]

class CallLogResponse(BaseModel):
    """API response for GET /api/calls."""
    calls: list[CallRecord]
    total: int
    stats: CallStats
```

### No Database Schema Changes

CDR data is fetched on-demand from VoIP.ms. No local storage in MVP. This avoids data retention compliance obligations (per compliance-awareness philosophy: "never store what you don't need").

**Future consideration**: If performance or rate limiting becomes an issue, add a CDR cache table with TTL-based expiry. This would require a compliance-debt entry for data retention.

---

## API Interface

### `GET /api/calls`

Fetches call history for the configured VoIP.ms account.

**Query Parameters:**

| Parameter     | Type   | Required | Default        | Description |
|---------------|--------|----------|----------------|-------------|
| `date_from`   | string | No       | 7 days ago     | Start date, `YYYY-MM-DD` |
| `date_to`     | string | No       | today          | End date, `YYYY-MM-DD` |
| `timezone`    | int    | No       | `0` (UTC)      | UTC offset (-12 to 13), sent from browser |
| `disposition` | string | No       | (all)          | Filter: `answered`, `missed`, `busy`, `failed` |

**Response**: `CallLogResponse` (200 OK)

```json
{
  "calls": [
    {
      "id": "abc123",
      "date": "2026-03-04T14:32:00",
      "direction": "incoming",
      "phone_number": "+15551234567",
      "caller_id": "JOHN SMITH",
      "contact_name": null,
      "disposition": "answered",
      "duration_seconds": 154,
      "duration_display": "2m 34s"
    }
  ],
  "total": 42,
  "stats": {
    "total_calls": 42,
    "incoming_calls": 28,
    "outgoing_calls": 14,
    "missed_calls": 5,
    "total_talk_seconds": 4820,
    "total_talk_display": "1h 20m",
    "top_callers": [
      {
        "phone_number": "+15551234567",
        "contact_name": null,
        "call_count": 8
      }
    ]
  }
}
```

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400    | `date_from` > `date_to` | `{"detail": "Start date must be before end date"}` |
| 400    | Invalid date format | `{"detail": "Invalid date format. Use YYYY-MM-DD"}` |
| 400    | Timezone out of range | `{"detail": "Timezone offset must be between -12 and 13"}` |
| 502    | VoIP.ms API error | `{"detail": "Unable to retrieve call history"}` |

**Note**: Error messages are generic — no PII, no VoIP.ms internals exposed (per compliance-awareness).

---

## Backend Implementation Details

### Client Layer (`app/clients/voipms.py`)

Add to existing `VoipMsClient`:

```python
async def get_cdr(
    self,
    date_from: str,
    date_to: str,
    timezone: int,
    account: str | None = None,
    calltype: str | None = None,
) -> VoipMsCDRResponse:
```

- Uses existing `_call()` method
- Passes `answered=1`, `noanswer=1`, `busy=1`, `failed=1` to get all dispositions
- Returns typed `VoipMsCDRResponse`

### Repository Layer (`app/repositories/cdr.py`)

```python
class CDRRepository:
    def to_domain(self, raw: VoipMsCDRResponse) -> list[CallRecord]:
        ...

    def compute_stats(
        self, calls: list[CallRecord], top_n: int = 5
    ) -> CallStats:
        ...
```

**Direction inference logic:**

The VoIP.ms `getCDR` can be called with `calltype` filter (`incoming` or `outgoing`). Strategy:
1. **Preferred**: Make two API calls — one with `calltype=incoming`, one with `calltype=outgoing` — and tag records accordingly. This is authoritative.
2. **Fallback** (if performance is a concern): Single call, infer direction from the `callerid` and `destination` fields — if `destination` matches the sub-account DID, it's incoming; otherwise outgoing. This requires knowing the DID, which adds a config dependency.

**Recommendation**: Start with option 1 (two API calls). It's correct by construction and avoids needing DID configuration. The VoIP.ms API is fast enough for two sequential calls within the same request.

**Duration formatting:**
- 0 seconds → "0s"
- < 60 seconds → "45s"
- < 3600 seconds → "2m 34s"
- ≥ 3600 seconds → "1h 23m"

**`contact_name` stub**: Always `None` in this phase. When the contacts feature ships, the repository will accept a contact lookup function/service to resolve names.

### Service Layer (`app/services/cdr.py`)

```python
class CDRService:
    def __init__(self) -> None:
        self._client = VoipMsClient()
        self._repo = CDRRepository()

    async def get_call_log(
        self,
        date_from: str,
        date_to: str,
        timezone: int,
        disposition_filter: CallDisposition | None = None,
    ) -> CallLogResponse:
```

**Logic:**
1. Fetch incoming CDR and outgoing CDR (two API calls, can be concurrent with `asyncio.gather`)
2. Map both through repository with direction tags
3. Merge and sort by date descending
4. If `disposition_filter` is set, filter the merged list
5. Compute stats from the full (unfiltered) list
6. Return `CallLogResponse`

### Router Layer (`app/routers/cdr.py`)

```python
router = APIRouter()

@router.get("/api/calls", response_model=CallLogResponse)
async def get_calls(
    date_from: str | None = None,
    date_to: str | None = None,
    timezone: int = 0,
    disposition: CallDisposition | None = None,
) -> CallLogResponse:
```

**Validation:**
- Default `date_from` = today minus 7 days, `date_to` = today
- Validate date format (regex or `datetime.strptime`)
- Validate `date_from` <= `date_to`
- Validate `-12 <= timezone <= 13`
- Catch `VoipMsError` → return 502 with generic message

Register in `app/main.py`:
```python
from app.routers import balance, health, cdr
app.include_router(cdr.router)
```

---

## Frontend Implementation Details

### Custom Hook (`src/hooks/useCallLog.ts`)

```typescript
interface UseCallLogParams {
  dateFrom?: string;
  dateTo?: string;
  timezone?: number;
  disposition?: string;
}

function useCallLog(params: UseCallLogParams) → {
  calls, stats, total, isLoading, error
}
```

- Uses `useQuery` with generated request function
- Query key includes all params for proper cache invalidation
- Stale time: 60 seconds (avoid hammering VoIP.ms on tab switches)
- Timezone derived from `Intl.DateTimeFormat().resolvedOptions().timeZone` → converted to UTC offset

### Call Log Page (`src/pages/CallLog.tsx`)

**Layout:**

```
┌──────────────────────────────────────────┐
│ Call Log                    [date picker] │
├──────────────────────────────────────────┤
│ ┌────────┐ ┌────────┐ ┌────────┐        │
│ │ 42     │ │ 1h 20m │ │ 5      │        │
│ │ calls  │ │ talk   │ │ missed │        │
│ └────────┘ └────────┘ └────────┘        │
├──────────────────────────────────────────┤
│ [All] [Missed]                           │
├──────────────────────────────────────────┤
│ ↙ +1 (555) 123-4567       2m 34s  2h ago│
│   JOHN SMITH              Answered       │
│──────────────────────────────────────────│
│ ↗ +1 (555) 987-6543         45s   3h ago│
│   Unknown                 Answered       │
│──────────────────────────────────────────│
│ ↙ +1 (555) 111-2222          —   5h ago │
│   Unknown                  Missed        │
├──────────────────────────────────────────┤
│           [Load more]                    │
└──────────────────────────────────────────┘
```

**UI Elements:**
- **Stats bar**: Total calls, total talk time, missed calls count (cards)
- **Filter tabs**: "All" and "Missed" (disposition filter)
- **Call list**: Each row shows:
  - Direction arrow (↙ incoming / ↗ outgoing)
  - Phone number (formatted: `+1 (555) 123-4567`)
  - Caller ID or contact name (secondary text, dimmed)
  - Duration (right-aligned)
  - Relative time ("2h ago") with ISO date tooltip on hover
  - Disposition badge: green text "Answered", red text "Missed", gray "Busy"/"Failed"
- **Date picker**: Two date inputs for range selection, defaults to last 7 days
- **Pagination**: "Load more" button, client-side (show 25 at a time)

**No top callers in MVP UI**: Stats model includes `top_callers` but the initial UI just shows the three summary cards. Top callers can be added to the UI later without backend changes.

### Routing (`App.tsx`)

- Add `/calls` route → `CallLog` page
- Add "Call Log" nav link to sidebar/header navigation

### Phone Number Formatting

Utility function in `src/utils/phone.ts`:
- Format to `+1 (555) 123-4567` for North American numbers
- Pass through international numbers as-is
- Handle edge cases: empty string, short numbers

---

## Edge Cases & Error Handling

| Scenario | Handling |
|----------|----------|
| No calls in date range | Show empty state: "No calls found for this period" |
| VoIP.ms API down/timeout | Show error banner: "Unable to load call history. Try again." with retry button |
| VoIP.ms rate limit hit | Service catches `api_limit_exceeded` → 502 with retry-after guidance |
| Invalid VoIP.ms credentials | Service catches `invalid_credentials` → 502, generic message (no credential details) |
| CDR entry with 0 seconds | Display "0s" duration, still show the record |
| Caller ID is empty | Display phone number only, skip caller ID line |
| Very long date range (>90 days) | Allow it — client-side pagination handles the volume. May be slow but not blocked |
| Date range in the future | Allow it — VoIP.ms will return empty, no harm |
| Same date for from/to | Valid — returns calls for that single day |
| Unknown disposition value | Map to `FAILED` as safe default (future-proofs against VoIP.ms adding new statuses) |
| Non-numeric or negative `seconds` | Default to `0`, log a warning (no PII in log — just the `uniqueid`) |

---

## Test Plan

### Backend Unit Tests

**`tests/test_cdr_repository.py`:**
- Maps raw VoIP.ms CDR entry to `CallRecord` correctly
- Maps each VoIP.ms disposition to domain disposition (NOANSWER → MISSED)
- Formats duration correctly (0s, 45s, 2m 34s, 1h 23m)
- Handles empty CDR list
- Computes stats correctly (totals, breakdowns, top callers)
- Top callers sorted by count descending, limited to top N

**`tests/test_cdr_service.py`:**
- Default date range is last 7 days when not specified
- Merges incoming and outgoing calls sorted by date descending
- Disposition filter applies to calls but not stats
- VoIP.ms errors are caught and re-raised as appropriate exceptions

**`tests/test_cdr_router.py`:**
- 200 with valid params
- 400 for date_from > date_to
- 400 for invalid date format
- 400 for timezone out of range
- 502 when VoIP.ms returns error
- Default params applied when omitted

### Frontend Tests

**`src/hooks/useCallLog.test.ts`:**
- Returns calls and stats on success
- Handles loading state
- Handles error state
- Passes params correctly to API

**`src/pages/CallLog.test.tsx`:**
- Renders call list with correct data
- Shows empty state when no calls
- Shows error state on API failure
- Missed filter tab filters displayed calls
- Stats cards show correct numbers

---

## Compliance Notes

- **No PII in logs**: CDR data (phone numbers, caller IDs) must not appear in application logs. Log only: request params (date range), response count, errors (without payloads).
- **No local CDR storage**: Data fetched on-demand, not persisted. No data retention obligation.
- **Generic errors**: API errors never expose VoIP.ms response details, phone numbers, or account info.
- **No new compliance debt**: This feature introduces no new deferred compliance decisions.

---

## Future Extensions (Not in Scope)

These are designed for but not implemented:
- `contact_name` field in `CallRecord` — ready for contacts feature integration
- `top_callers[].contact_name` — same
- `CallLogResponse.stats.top_callers` — data available, UI deferred
- CSV export of call history (v1.5 roadmap item)
- CDR caching layer (if rate limiting becomes an issue)
