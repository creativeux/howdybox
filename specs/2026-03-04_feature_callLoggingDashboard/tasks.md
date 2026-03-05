# Implementation Tasks: Call Logging Dashboard

## Backend

- [x] **Task 1: CDR Models** — Create `app/models/cdr.py` with enums (`CallDirection`, `CallDisposition`), raw API models (`VoipMsCDREntry`, `VoipMsCDRResponse`), and domain models (`CallRecord`, `TopCaller`, `CallStats`, `CallLogResponse`).

- [x] **Task 2: CDR Client** — Add `get_cdr()` method to `VoipMsClient` in `app/clients/voipms.py`. Accepts `date_from`, `date_to`, `timezone`, optional `calltype`. Returns typed `VoipMsCDRResponse`.

- [x] **Task 3: CDR Repository** — Create `app/repositories/cdr.py` with `CDRRepository`. Implements `to_domain()` (maps raw entries to `CallRecord` list with direction tagging), `compute_stats()` (aggregates totals, top callers), and duration formatting helpers.

- [x] **Task 4: CDR Service** — Create `app/services/cdr.py` with `CDRService`. Fetches incoming + outgoing CDR concurrently via `asyncio.gather`, merges/sorts, applies disposition filter, computes stats, returns `CallLogResponse`.

- [x] **Task 5: CDR Router** — Create `app/routers/cdr.py` with `GET /api/calls`. Validates dates, timezone, defaults. Catches `VoipMsError` → 502. Register router in `app/main.py`.

- [x] **Task 6: Backend Tests** — Write `tests/test_cdr_repository.py` (mapping, disposition, duration formatting, stats, empty list), `tests/test_cdr_service.py` (defaults, merge/sort, filter, error handling), `tests/test_cdr_router.py` (validation, error codes). Run tests to confirm pass.

## Frontend

- [x] **Task 7: Phone Formatting Utility** — Create `src/utils/phone.ts` with `formatPhoneNumber()` for North American formatting.

- [x] **Task 8: Call Log Hook** — Create `src/hooks/useCallLog.ts` with `useCallLog()` hook. Uses `apiFetch` with query params. 60s stale time.

- [x] **Task 9: Call Log Page** — Create `src/pages/CallLog.tsx` with stats bar, filter tabs (All/Missed), call list with direction arrows, formatted phone numbers, duration, relative time, disposition badges, date picker, client-side pagination (25 per page), empty/error states.

- [x] **Task 10: Frontend Routing** — Add `/calls` route and nav link in `App.tsx`. Install `react-router-dom` if not present.

- [x] **Task 11: Frontend Tests** — Write `src/hooks/useCallLog.test.ts` and `src/pages/CallLog.test.tsx`. Run tests to confirm pass.

## Finalize

- [x] **Task 12: Trace & Observability** — Update `README.md` trace log with all modified files. Run pattern-observer module.
