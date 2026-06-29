# Implementation Tasks: Provider-Scoped Repositories (CDR reference)

Behavior-preserving. `/api/calls` responses, UTC times, and error statuses/messages stay identical.

## Code
- [x] 1. `app/duration.py` — extract pure `format_duration` (shared by repo translation + service stats; avoids cross-layer import).
- [x] 2. `app/repositories/protocols.py` — `CdrRepository` Protocol + `CallLookupError(kind)` domain exception.
- [x] 3. `app/repositories/cdr.py` — replace `CDRRepository` with `VoipMsCdrRepository` (owns client; `fetch_calls()` does resolution + `timezone=0` gather + incoming-by-destination filter + entry→`CallRecord` mapping; `close()`). Relocate `cdr_datetime_to_utc` here as private `_cdr_datetime_to_utc`. Drop `to_domain`/`compute_stats`. Wrap provider errors → `CallLookupError`.
- [x] 4. `app/clients/voipms.py` — remove `cdr_datetime_to_utc` (moved to repo); leave raw `get_cdr` untouched (snapshot faithful).
- [x] 5. `app/services/cdr.py` — `CDRService(repo: CdrRepository)`; `get_call_log` = date-default + `repo.fetch_calls` + sort + `compute_stats` + disposition filter; module `compute_stats(calls)`; `close()` → `repo.close()`. No provider types.
- [x] 6. `app/routers/cdr.py` — wire client → `VoipMsCdrRepository` → `CDRService`; catch `CallLookupError` and map `kind` → identical (504/502 + same messages). No `VoipMsError`/`httpx` provider catches.

## Tests
- [x] 7. `app/duration.py` tests — move `TestFormatDuration` from repo tests.
- [x] 8. `test_cdr_repository.py` — rewrite for `VoipMsCdrRepository` (mock client): resolution, `timezone=0`, filtering, mapping, `CallLookupError`; move `_cdr_datetime_to_utc` cases here (summer/winter/transition/unparseable).
- [x] 9. `test_voipms_client.py` — remove `TestCdrDatetimeToUtc` (relocated).
- [x] 10. `test_cdr_service.py` — `FakeCdrRepository`; assert date default, descending sort, disposition filter, stats (incl. moved `compute_stats` cases).
- [x] 11. `test_cdr_router.py` — error tests raise `CallLookupError(kind=…)`; assert identical statuses/messages.

## Gate
- [x] 12. Full backend suite green; `ruff check` + `ruff format` clean; no frontend/codegen change. Optional: live spot-check `/api/calls` output unchanged.

## Standard
- [x] 13. Rewrite `product-knowledge/standards/backend-layered-architecture.md` to the provider-scoped model (keep `index.yml` `must`).
