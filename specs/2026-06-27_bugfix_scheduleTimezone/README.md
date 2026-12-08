# Trace Log: Schedule Timezone Bug

## Session Start
- **Date**: 2026-06-27
- **Bug**: Operating-hours scheduling ignores the phone line's timezone, routing in-hours calls to voicemail (`scheduleTimezone`)
- **Phase**: Plan Fix
- **Related debt**: CD-006 (Phone schedules lack timezone field)

## Active Personas
- **Architect** — System integrity, timezone strategy, push-only VoIP.ms invariant
- **QA** — Edge cases (DST, overnight windows, name truncation), testability

## Log
- `2026-06-27` — Session initialized from a real incident: call to home phone (DID 303-555-0101) Thursday ~6:30–7 PM Mountain went straight to voicemail.
- `2026-06-27` — Investigated live VoIP.ms account (read-only `getTimeConditions` / `getDIDsInfo` / `getSubAccounts`). Confirmed root cause empirically.
- `2026-06-27` — **Key finding**: VoIP.ms evaluates Time Conditions in its fixed system clock (**US Eastern**), corroborated by voicemail boxes set to `America/New_York` and by the incident's exact timing. HowdyBox pushes naive wall-clock hours, so a Mountain line's window is enforced 2h early.
- `2026-06-27` — **Second defect found**: TC names `HB_{did}_weekday` / `_weekend` both truncate to 15-char `HB_3035550101_w` in VoIP.ms → `used_name` collision on update.
- `2026-06-27` — **Third defect**: `_is_in_active_window()` (diagnostics) uses naive server `datetime.now()` and cannot handle overnight windows.
- `2026-06-27` — **Production stopgap applied**: TC 39455 (weekday) → 09:00–22:30 ET, TC 39454 (weekend) → 10:00–23:00 ET (raw +2h), renamed `HBwd_…`/`HBwe_…` to dodge the collision. This is temporary; UI schedule edits will re-break it until the code fix ships.
- `2026-06-27` — Root cause analysis (5 Whys) complete; fix strategy drafted → `plan.md`.
- `2026-06-27` — **Spec-vs-code drift noted for follow-up**: `parentalControls` README records an MVP decision that "time-of-day applies to all calls (no bypass for specific contacts)", but the implemented allowlist routes contacts straight to the sub-account, bypassing Time Conditions. This is effectively the (undocumented) trusted-tier behavior; to be reconciled in the trusted-tier `spec-feature`.

- `2026-06-27` — **Implementation complete.** Changes:
  - `app/schedule_timezone.py` (new) — `VOIPMS_REFERENCE_TZ`, `to_reference_hhmm()`, `resolve_zone()` (leaf util, top-level like `encryption.py`).
  - `app/models/parental_controls.py` — added `timezone` field (IANA, default `America/New_York`).
  - `app/services/parental_controls.py` — `_tc_name()` (unique within 15 chars) + `_tc_hours()` (line-tz → Eastern); applied at all 4 `set_time_condition` push sites.
  - `app/repositories/diagnostics.py` — `_is_in_active_window()` now tz-aware + overnight-capable; caller passes `controls.timezone`.
  - `alembic/versions/k1l2m3n4o5p6_*` — add `timezone` column (server_default Eastern = identity) + targeted backfill of the prod Denver line to `America/Denver`.
  - Tests: `tests/test_schedule_timezone.py` (new), service conversion regression in `tests/test_parental_controls_service.py`, updated `tests/test_diagnostics_repository.py` signature.
- `2026-06-27` — **Verification**: full backend suite **637 passed**; `ruff check` + `ruff format --check` clean; alembic history chains `j0k1l2m3n4o5 → k1l2m3n4o5p6 (head)`. Regression test asserts Denver 07:00–20:30 → pushed 09:00–22:30 ET (pre-fix pushed raw 07:00–20:30).

- `2026-06-27` — **Migration verified on local DB**: `alembic upgrade head` adds the column (server_default Eastern); backfill set the real local Denver line (`3035550101`) to `America/Denver`; `downgrade -1` / re-`upgrade` roundtrip clean.
- `2026-06-27` — **verify-fix**: full suite green; independent Architect review (code-reviewer) flagged one should-fix — converted windows that cross midnight Eastern were pushed as inverted hours (silent misroute), which the plan required handling.
- `2026-06-27` — **Addressed review finding**: `_tc_hours` now raises `ScheduleWrapsMidnightError` (→ HTTP 400) on wrap; `set_schedules` validates up front (no partial writes). Added unit + service tests. Proper overnight support (split into segments) deferred as a tracked follow-up.
- `2026-06-27` — **Final gate**: **640 passed**, ruff check + format clean. `PROJECT_STATUS.md` updated (Recent Changes); CD-006 marked Mostly Resolved (backend).

- `2026-06-27` — **PR #15 review** (code-reviewer): no blockers; one should-fix — wrap rejection was only enforced in `set_schedules`, so `set_after_hours_action`/`sync_config` → `_update_did_routing_for_schedules` could raise mid-write on a (future) wrapping window, leaving partial VoIP.ms state. Can't trigger today (no tz-edit endpoint; backfilled line doesn't wrap) but a trap once the tz UI ships.
- `2026-06-27` — **Hardened**: `_update_did_routing_for_schedules` now converts all windows up front (rejects wraps before any del/set). Added partial-state regression test. 641 passed, ruff clean. Nits (11-digit-DID name truncation, f-string SQL, auth-test/global-settings coupling, DST auto-reconcile) deferred as follow-ups.

- `2026-12-07` — **Follow-up done: overnight support** (branch `feature/overnight-hours`). VoIP.ms was verified live to accept several ranges in one time condition as semicolon-separated parallel lists and to return them verbatim. `ScheduleWrapsMidnightError` is removed: a window that crosses midnight (as entered, or only once converted to Eastern) is pushed as an evening range on the scheduled days plus a morning range on the day after each (`schedule_timezone.to_reference_ranges`, `services/parental_controls._tc_ranges`). Conversion that moves a whole window to another Eastern day (Hawaii evenings, Halifax small hours) now shifts its days too, where it previously kept the local days. The API refuses only an empty window (start == end).

## Status: CLOSED (code complete & verified locally)

### Remaining before/at prod
- Deploy migration on Railway (verified locally; confirm on prod).
- Post-deploy: place an evening test call (6:30–8:30 PM Mountain) to confirm live behavior.
- Optional: re-push the live TCs through the fixed code path to converge naming/hours (production write — needs explicit OK; stopgap already holds correct values).
- Frontend timezone selector + trusted-tier reconciliation → `/glados:spec-feature` (out of scope here).
