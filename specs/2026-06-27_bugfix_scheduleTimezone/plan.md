# Schedule Timezone Bug — Fix Plan

## Summary

Incoming calls to a phone line are routed to voicemail during hours that should
ring, because operating-hours windows are pushed to VoIP.ms as **naive
wall-clock hours with no timezone**, while VoIP.ms evaluates Time Conditions in
its **fixed system clock (US Eastern)**. A Mountain-time line's window is
therefore enforced 2 hours early.

This plan fixes three coupled defects:
1. **Timezone** — add a per-line timezone and convert windows to US Eastern before push (resolves CD-006).
2. **TC name collision** — VoIP.ms truncates TC names to 15 chars, collapsing `weekday`/`weekend` to one name.
3. **Diagnostics** — `_is_in_active_window()` uses server-naive time and ignores overnight windows.

## Empirical Evidence (live VoIP.ms, 2026-06-27)

Home phone DID `3035550101` → `tc:39455`.

| TC | Days | Stored window | Enforced as (ET) | Effective Mountain |
|----|------|---------------|------------------|--------------------|
| 39455 | Mon–Fri | 07:00–20:30 | 07:00–20:30 ET | **05:00–18:30** ❌ |
| 39454 | Sat–Sun | 08:00–21:00 | 08:00–21:00 ET | 06:00–19:00 ❌ |

Incident: Thursday (weekday) 6:30–7:00 PM Mountain = 8:30–9:00 PM Eastern = at/past the 20:30 cutoff → no match → fell through to the weekend TC → no match on a weekday → voicemail.

Offset is uniquely +2h (Eastern), not UTC: a UTC clock would kill the phone every afternoon, which was never observed. Only-evenings-fail is the signature of the Eastern shift.

## Root Cause Analysis (5 Whys)

1. **Why did the call go to voicemail at 6:30 PM Mountain?** The Time Condition's 20:30 end was evaluated as Eastern (18:30 Mountain), so the call was "after hours."
2. **Why was 20:30 treated as Eastern?** HowdyBox pushes raw `starthour`/`endhour` with no timezone, and VoIP.ms Time Conditions always evaluate in its system clock (US Eastern).
3. **Why does HowdyBox push naive hours?** Schedules are stored as naive `time` values and there is no per-line timezone to convert from.
4. **Why is there no per-line timezone?** MVP assumed the server is colocated with the phone (CD-006); a timezone selector was deferred to reduce scope.
5. **Why did that assumption fail in production?** The stack runs on Railway (UTC) serving a Mountain-time phone, enforced by VoIP.ms (Eastern) — three different clocks. The colocation assumption never held once deployed.

**Root cause**: Operating-hours times are timezone-naive end-to-end, and the one clock that actually matters (VoIP.ms = US Eastern) is neither the server's nor the phone's.

## Fix Strategy

### Design decision: convert in code, treat VoIP.ms as fixed US Eastern

VoIP.ms Time Conditions evaluate in US Eastern (DST-observing) and do **not**
reliably honor a per-account timezone setting. Two options were considered:

- **(A) CHOSEN — Convert in HowdyBox.** Store a per-line IANA timezone; convert each window from the line's zone → US Eastern before computing `starthour`/`endhour`. Keeps our DB as the single source of truth (consistent with the parental-controls push-only invariant), supports multiple DIDs in different zones under one VoIP.ms account, and does not depend on VoIP.ms account settings.
- **(B) Rejected — Set the VoIP.ms account/sub-account timezone.** Unreliable (TCs use system Eastern regardless), and a single account-level setting cannot serve two DIDs in different timezones.

`US/Eastern` (`America/New_York`) is encoded as a single named constant
(`VOIPMS_REFERENCE_TZ`) so the assumption is explicit and testable.

### Defect 1 — Per-line timezone + conversion

**Data model** (`app/models/parental_controls.py`)
- Add `timezone: str` to `ParentalControls` (IANA, e.g. `America/Denver`).
- Alembic migration: add column with `server_default='America/New_York'`. Eastern default = identity conversion = preserves each existing line's current (naive==Eastern) behavior until the owner sets the real zone. **Backfill the existing production line to `America/Denver`** as a data step (this user is Mountain).

**Conversion** (`app/services/parental_controls.py`)
- New helper `to_reference_hours(local_time, tz)` → `(hour, minute, day_shift)`: localize the naive `time` on a representative date in `tz`, convert to `VOIPMS_REFERENCE_TZ`, return Eastern wall-clock.
- Use it in `set_schedules` (~L434) and `_update_did_routing_for_schedules` (~L677–735) instead of pushing `sched.active_start.hour` directly.
- DB still stores the line-local naive window (the user's intent); conversion happens only at the push boundary.

**Cross-midnight after conversion**: if conversion pushes `end` past midnight Eastern (e.g. a Mountain window ending after 22:00 local, or a late Pacific window), the reference window wraps (`start > end`). VoIP.ms single-TC overnight support is unverified, so pushing inverted hours risks silent misrouting — the exact failure class this fix exists to remove.

**Implemented**: `_tc_hours()` raises `ScheduleWrapsMidnightError` (a `ValueError`, mapped to HTTP 400) when the converted window wraps, and `set_schedules` validates all inputs up front so rejection happens before any DB/VoIP.ms write (no partial state). This fails loud instead of silently. **Deferred follow-up**: proper overnight support by splitting a wrapping window into two same-day TC segments (`start→23:59`, `00:00→end`), or allowing wrap if VoIP.ms is empirically confirmed to support it. Tests: unit (`_tc_hours` wrap) + service (rejection with no writes).

### Defect 2 — Unique TC names within 15 chars

VoIP.ms truncates TC names to 15 chars; `HB_{did}_weekday`/`_weekend` both
become `HB_3035550101_w`. Adopt a scheme that keeps the discriminator **within
the first 15 chars**, e.g. `HBwd_{did}` / `HBwe_{did}` (= `HBwd_3035550101`, 15
chars, distinct at char 4). Centralize in a `_tc_name(did, schedule_type)`
helper and assert `len(name) <= 15`. The deletion-by-ID reconciliation is
unaffected (we track `voipms_tc_id`, not name).

### Defect 3 — Diagnostics `_is_in_active_window()`

`app/repositories/diagnostics.py` (~L161–190):
- Compute "now" in the line's timezone (`datetime.now(ZoneInfo(controls.timezone))`), not naive server time.
- Handle overnight windows: when `active_start > active_end`, in-window iff `t >= active_start or t < active_end`.
- Requires threading the line's `timezone` into the diagnostics path.

## Test Plan

- **Conversion unit tests**: Mountain (DST + standard → constant +2h), Pacific, Eastern (identity), Arizona (non-DST → offset differs by season), and a window that wraps midnight after conversion.
- **TC naming**: `_tc_name` ≤ 15 chars and weekday ≠ weekend for representative DIDs.
- **`_is_in_active_window`**: in/out for same-day and overnight windows across timezones; weekday/weekend selection.
- **Service push**: assert `set_time_condition` is called with Eastern-converted hours for a known line tz (mocked client).
- **Regression**: existing parental-controls service tests still pass with the new `timezone` field (default Eastern = identity).
- Full quality gate (ruff, ruff format, pytest, frontend lint/typecheck/test) before done.

## Rollout & Stopgap Reconciliation

- The manual stopgap shifted live TCs +2h and renamed them. After deploy: set the line's `timezone = America/Denver`; the code converts the DB-stored Mountain window (07:00–20:30) → 09:00–22:30 ET — **identical to the stopgap values** — so re-pushing is consistent and idempotent. New unique names replace the temporary `HBwd_`/`HBwe_`.
- `implement-fix` should include a one-time reconcile (re-push from DB) for the existing line, and the migration backfill above.

## Risks & Open Items

| Risk | Mitigation |
|------|------------|
| VoIP.ms reference clock assumed Eastern | Encoded as `VOIPMS_REFERENCE_TZ` constant; verified empirically; conversion test pins it. Re-verify with a post-deploy evening test call. |
| Non-DST zones (e.g. Arizona) drift vs Eastern across DST transitions | Offset is computed for the current date, so it's correct except in the transition window. Add a scheduled twice-yearly reconcile (re-push) as a follow-up; document limitation. |
| Window wraps midnight after Eastern conversion | **Done**: rejected up front (`ScheduleWrapsMidnightError` → 400), no inverted hours pushed. **Superseded 2026-12-07**: split into evening and morning ranges in one time condition; the error is gone (see README). |
| User edits schedule in UI before fix ships | Documented: avoid UI schedule edits on the affected line until deploy. |
| Browser-derived timezone ≠ phone location | Onboarding/management UI (separate `spec-feature`) must default-from-browser but require explicit confirmation. |

## Out of Scope (→ trusted-tier `spec-feature`)

- Per-line timezone selector in onboarding + management UI.
- Reconciling the "time-of-day applies to all calls" vs implemented allowlist-bypass drift (the trusted-tier behavior).
