# Plan 02 — Typed domain exceptions in parental_controls service

Covers report **Consistency Issue #4**.

## Problem

`backend/app/services/parental_controls.py` mixes typed domain exceptions
(`NotConfiguredError`, `AlreadyEnabledError`, `MultipleVoicemailsError`, …, defined in
`backend/app/models/parental_controls.py:319-355`) with **bare `raise ValueError(...)`** in 11
spots. Routers then map `ValueError` inconsistently:

- `routers/diagnostics.py:152-153` and `:187-188` → **404**
- `routers/parental_controls.py:261-262` → **400**

Same exception type, two HTTP meanings — fragile and order-dependent. The clean exemplar is
`routers/account.py` + `services/account_service.py`: **only** typed exceptions, each mapped to a
specific status (`account.py:43-62, 136-140, 213-227`).

## The 11 `ValueError` sites (and intended semantics)

| Line | Context | Meaning | Target exception → status |
|------|---------|---------|---------------------------|
| `:49`, `:55`, `:58` | `_parse_time` bad `HH:MM` | invalid input | `InvalidTimeFormatError` → **400** |
| `:285` | DID not found in VoIP.ms (`_find_sub_account`) | upstream/not found | `SubAccountNotFoundError` (or reuse) → **404** |
| `:305` | no sub-account for DID | not found | `SubAccountNotFoundError` → **404** |
| `:483` | contact not found (set_contact_emergency, pre-write) | not found | `ContactNotFoundError` → **404** |
| `:512` | contact vanished after update | not found | `ContactNotFoundError` → **404** |
| `:523` | malformed `contact_id` UUID (remove_contact) | invalid input | `InvalidContactIdError` → **400** |
| `:528` | contact not found (remove_contact) | not found | `ContactNotFoundError` → **404** |
| `:561` | duplicate schedule type | invalid input | `InvalidScheduleError` → **400** |
| `:705` | sub-account not found during timezone push | not found | `SubAccountNotFoundError` → **404** |
| `:773` | unsupported timezone | invalid input | `UnsupportedTimezoneError` → **400** |
| `:955` | incomplete schedule config (internal) | server/invariant | leave as `ValueError` **or** dedicated `ScheduleStateError` → **500**; see note |

Note `:955` is an "should never happen" invariant after an explicit `logger.error` at `:948-953`.
It is not a user-input error. Keep it a bare `ValueError`/`RuntimeError` (becomes a 500) and do
**not** add a 4xx mapping — or model it as `ScheduleStateError` mapped to 500 for clarity. Either
is fine; do not map it to 400/404.

## Canonical target form

1. Add typed exceptions to `backend/app/models/parental_controls.py` alongside the existing block
   (`:319-355`), each a thin `class XError(Exception)` (some carrying a message), matching the
   style of `NotConfiguredError`/`MultipleVoicemailsError`. Suggested set (collapse where one type
   serves multiple sites): `InvalidTimeFormatError`, `InvalidScheduleError`, `InvalidContactIdError`,
   `ContactNotFoundError`, `SubAccountNotFoundError`, `UnsupportedTimezoneError`.
2. Replace each `raise ValueError(msg)` in the service with the typed exception (keep the existing
   message strings as the exception payload so router `detail=str(exc)` stays informative — but
   per compliance, ensure messages carry no raw VoIP.ms text; current strings are safe).
3. Export the new names where the routers import the existing exceptions
   (`routers/parental_controls.py:17-39` import list; add to `routers/diagnostics.py` imports as
   needed).

## Router mapping (make consistent)

- `routers/parental_controls.py`: in each `async with parental_controls_service(...)` body
  (e.g. `set_timezone` `:256-262`, contact endpoints, schedule endpoints), replace the catch-all
  `except ValueError → 400` (`:261-262`) with specific `except <TypedError>` clauses:
  - `*NotFound*` → **404**, `Invalid*`/`Unsupported*` → **400**.
- `routers/diagnostics.py`: the `except ValueError → 404` at `:152-153` and `:187-188` is in
  `check_registration_interval` / `fix_registration_interval`, which call `RemediationService`,
  **not** the parental-controls service. Its `ValueError` comes from
  `repositories/remediation.py:22` ("Sub-account not found"). That is Plan 03's surface; for this
  plan, either (a) leave those two as `except ValueError → 404`, or (b) coordinate: have Plan 03
  introduce a `SubAccountNotFoundError` reused by both. **Recommendation:** introduce one shared
  `SubAccountNotFoundError` and use it in both the parental-controls service and the remediation
  repo/service so the 404 mapping is uniform across routers.

## Order of changes

1. Define exceptions in the model module.
2. Swap the 11 service `raise` sites.
3. Update the two routers' `except` clauses + imports.
4. Sweep tests for `pytest.raises(ValueError)` / asserted status codes.

## Risks & test impact

- **Status-code change:** `set_timezone` with an unsupported tz currently returns 400 and keeps
  doing so; but DID/sub-account-not-found paths reachable via `_find_sub_account` may shift from
  whatever a bare `ValueError` mapped to → explicit 404. Audit which endpoints surface `:285/:305`
  and confirm 404 is desired (it is — "not found").
- Tests asserting `HTTPException`/status or `ValueError` must update to the typed exceptions /
  new codes. Grep: `pytest.raises(ValueError` and `status_code == 400` in
  `backend/tests/**/parental_controls*`.
- Run the gate: `ruff check`, `ruff format --check`, `pytest backend/tests/ -q`.
- Low blast radius outside parental-controls + the two remediation diagnostics routes.
