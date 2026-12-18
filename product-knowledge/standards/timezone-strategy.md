---
scope: [backend]
severity: must
keywords: [timezone, datetime, utc, naive, aware, timestamp, date, time]
---
# Timezone Strategy

## Standard

All datetimes in the backend are stored and compared as **naive UTC**. The application must never mix timezone-aware and timezone-naive datetimes in the same operation.

## Rules

### Storage
- Database columns use `sa.DateTime()` without timezone info — PostgreSQL stores these as `timestamp without time zone`
- All stored datetimes represent UTC, even though the column type carries no timezone marker
- SQLModel `default_factory` functions use `datetime.now(UTC)` for generation, which produces tz-aware objects; the DB driver strips the tzinfo on write

### Comparison
- When comparing application-generated datetimes against DB-stored values (e.g., in `WHERE` clauses or Python-side checks), strip tzinfo first:
  ```python
  now = datetime.now(UTC).replace(tzinfo=None)
  ```
- This prevents `TypeError: can't compare offset-naive and offset-aware datetimes` which occurs when SQLAlchemy evaluates expressions in-process (e.g., with SQLite in tests, or with the ORM evaluator)

### Why Naive UTC (Not Aware UTC)

PostgreSQL's `timestamp without time zone` is the default for SQLModel/SQLAlchemy `DateTime()` columns. Using `timestamp with time zone` would require explicit column type configuration and introduces complexity with no benefit when the entire system is UTC-only. Naive-UTC is the simpler, more portable choice:

- Works identically across PostgreSQL and SQLite (used in tests)
- Avoids driver-level timezone conversion surprises
- Matches the common Python ORM convention

### Pattern

```python
# Generating timestamps for DB writes (default_factory handles conversion)
created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

# Comparing against DB values in queries or application logic
now = datetime.now(UTC).replace(tzinfo=None)
stmt = update(Model).where(Model.expires_at > now)
```

### What This Standard Does NOT Cover

- **User-facing display**: Timezone conversion for display is a frontend concern (not yet implemented)
- **Phone schedules**: Schedule times (`active_start`, `active_end`) are stored as naive local times relative to the phone's physical location, paired with a per-line IANA `timezone` field on `ParentalControls`. This was the open limitation tracked as CD-006; the per-DID timezone field **shipped 2026-06-27** (`specs/2026-06-27_bugfix_scheduleTimezone/`), with the management timezone selector following on 2026-06-28. Before pushing Time Conditions to VoIP.ms, schedule windows are converted from the line's IANA zone → US Eastern (the VoIP.ms reference clock) in `backend/app/repositories/voipms/reference_clock.py` (`VOIPMS_REFERENCE_TZ`, `to_reference_ranges`; zone resolution stays in `backend/app/schedule_timezone.py`; the selectable IANA zones are defined as `SUPPORTED_TIMEZONES` in `backend/app/models/parental_controls.py`), and the in-hours rule, `backend/app/call_decision.py::in_ringing_hours` (used by the call decision and by the diagnostics' `_is_in_active_window`), is timezone-aware and overnight-capable. Overnight hours (an end at or before the start, e.g. 19:00–07:00) and hours that only cross midnight once converted are supported since 2026-12-07: `to_reference_ranges` splits such a window into an evening range (start–23:59) on the scheduled days and a morning range (00:00–end) on the day after each, all in the schedule type's own time condition (VoIP.ms takes several ranges in one condition as semicolon-separated lists). A night belongs to the day it started on, in the push, in `_is_in_active_window` and in the frontend's ring status alike. New lines default to `America/New_York` until set. Per CD-006, onboarding timezone capture is still deferred and non-DST zones (e.g. Arizona) need a scheduled re-push at DST transitions — see `compliance-debt.md` (CD-006).
- **Provider call-history timestamps**: provider CDR datetimes are normalized to UTC in the provider repository before they become `CallRecord.date` (VoIP.ms: `backend/app/repositories/voipms/cdr.py::_cdr_datetime_to_utc`, because `getCDR timezone=0` is UTC plus the US-Eastern DST delta). Scoped call history (`getResellerCDR`, WS6 shared tenancy) goes through the same function; **whether `getResellerCDR` shares `getCDR`'s quirk is unverified** and must be established by a controlled live call plus a future-dated-row check before shared tenancy is used in production — never inferred from a relative "N minutes ago" reading.
