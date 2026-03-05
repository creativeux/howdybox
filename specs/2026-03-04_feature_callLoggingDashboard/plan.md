# Plan: Call Logging Dashboard

## Overview

Add a Call Log Dashboard that follows the established Client → Repository → Service → Router backend pattern and the orval-generated types → custom hooks → component frontend pattern. The feature fetches CDR data from VoIP.ms and presents it as a parent-friendly call history.

## Architecture Notes

**Architect perspective:**
- Follows existing three-layer backend pattern exactly (balance feature is the template)
- No new dependencies required — `httpx` already handles VoIP.ms calls
- No database tables needed — CDR data is fetched on-demand from VoIP.ms API (no local caching in MVP)
- Adds a new `getCDR` method to the existing `VoipMsClient` rather than creating a new client
- No API contract breakage — purely additive (new endpoint)

**QA perspective:**
- VoIP.ms API can return empty CDR lists, large result sets, or errors — all need handling
- Disposition values (ANSWERED, NOANSWER, BUSY, FAILED) must map cleanly to UI states
- Date range validation needed (API requires `date_from` <= `date_to`)
- Timezone handling is critical — VoIP.ms takes an offset integer, not a timezone name

**Product perspective:**
- MVP scope: call list + missed call filter + basic stats. No whitelist matching yet (contacts don't exist as a feature yet)
- Caller identification against whitelist is listed in requirements but **blocked by** the Parental Controls / Contact Management feature — plan the interface but stub the matching
- Keep telecom jargon out of the UI (no "disposition", no "CDR")

---

## Implementation Steps

### Backend

#### 1. Models (`app/models/cdr.py`)
- `VoipMsCDRResponse` — raw API response shape (Pydantic)
  - `status: str`
  - `cdr: list[dict]` (raw CDR entries from API)
- `CallRecord` — domain model
  - `id: str` (from `uniqueid`)
  - `date: str` (ISO 8601)
  - `direction: CallDirection` (enum: INCOMING, OUTGOING — derived from CDR data)
  - `phone_number: str` (caller for incoming, destination for outgoing)
  - `caller_id: str` (carrier-provided caller ID)
  - `contact_name: str | None` (from whitelist match — None until contacts exist)
  - `disposition: CallDisposition` (enum: ANSWERED, MISSED, BUSY, FAILED)
  - `duration_seconds: int`
  - `duration_display: str` (human-friendly, e.g., "2m 34s")
- `CallLogResponse` — API response envelope
  - `calls: list[CallRecord]`
  - `total: int`
  - `stats: CallStats`
- `CallStats` — summary model
  - `total_calls: int`
  - `incoming_calls: int`
  - `outgoing_calls: int`
  - `missed_calls: int`
  - `total_talk_seconds: int`
  - `total_talk_display: str`
  - `top_callers: list[TopCaller]`
- `TopCaller`
  - `phone_number: str`
  - `contact_name: str | None`
  - `call_count: int`

#### 2. Client (`app/clients/voipms.py`)
- Add `get_cdr(date_from, date_to, timezone, account=None)` method to existing `VoipMsClient`
- Returns `VoipMsCDRResponse`

#### 3. Repository (`app/repositories/cdr.py`)
- `CDRRepository.to_domain(raw) -> list[CallRecord]`
  - Maps VoIP.ms field names to domain model
  - Derives `direction` from CDR data (account field or call type)
  - Maps `disposition`: NOANSWER → MISSED for friendlier naming
  - Formats `duration_display` from seconds
  - Stubs `contact_name` as `None` (until contacts feature exists)
- `CDRRepository.compute_stats(calls) -> CallStats`
  - Aggregates totals, breakdowns, top callers

#### 4. Service (`app/services/cdr.py`)
- `CDRService.get_call_log(date_from, date_to, timezone) -> CallLogResponse`
  - Calls client, maps through repository, computes stats
  - Default date range: last 7 days

#### 5. Router (`app/routers/cdr.py`)
- `GET /api/calls` → `CallLogResponse`
  - Query params: `date_from` (optional), `date_to` (optional), `timezone` (optional, default from settings or UTC)
  - Register in `app/main.py`

#### 6. Tests
- `tests/test_cdr_repository.py` — unit tests for domain mapping and stats computation
- `tests/test_cdr_service.py` — service tests with mocked client
- `tests/test_cdr_router.py` — endpoint integration tests

### Frontend

#### 7. Type generation
- Run `pnpm run generate-api` after backend endpoint is live
- Generates TypeScript types + request functions in `src/api/generated/`

#### 8. Custom hook (`src/hooks/useCallLog.ts`)
- Wraps generated request function with `useQuery`
- Accepts date range params
- Returns calls, stats, loading state, error

#### 9. Call Log page (`src/pages/CallLog.tsx`)
- Date range picker (default: last 7 days)
- Call list table/cards:
  - Direction icon (incoming/outgoing arrow)
  - Phone number + contact name (if known) or "Unknown"
  - Relative timestamp ("2 hours ago") with full date on hover
  - Duration
  - Disposition badge (color-coded: green=answered, red=missed, gray=busy/failed)
- Missed calls filter tab/toggle
- Stats summary bar (total calls, talk time, top callers)

#### 10. Routing
- Add `/calls` route in `App.tsx`
- Add navigation link from Dashboard

#### 11. Frontend tests
- `src/hooks/useCallLog.test.ts` — hook tests with mocked API
- `src/pages/CallLog.test.tsx` — component render tests

---

## Open Questions
1. **Direction inference**: How does the VoIP.ms CDR distinguish incoming vs outgoing? Need to inspect actual CDR response data — may be inferred from `account` field or `calltype`.
2. **Timezone**: Should we store a default timezone in settings, or always require it from the client?
3. **Pagination**: VoIP.ms `getCDR` doesn't appear to support pagination — if the result set is large, do we paginate client-side or limit the date range?

## Dependencies
- Existing `VoipMsClient` (extend, don't replace)
- No dependency on contacts/whitelist feature — contact matching is stubbed as `None`

## Risks
- **Rate limiting**: VoIP.ms has API rate limits. Frequent CDR polling could hit them. Consider short-lived caching in the service layer.
- **Large CDR sets**: Users with high call volume may get slow responses for wide date ranges. Client-side pagination mitigates UX impact.
