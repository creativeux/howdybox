# Line Timezone UI & Emergency Callers — Specification

## Overview

Two related parental-controls improvements:

1. **Per-line timezone UI** — let a parent set the phone line's physical
   timezone during onboarding and edit it later. The backend mechanism already
   exists (PR #15: `ParentalControls.timezone`, conversion to US Eastern before
   pushing time conditions); this exposes it through the API and UI so non-Eastern
   lines schedule correctly without manual DB edits.

2. **Emergency callers** — a per-contact **emergency** flag. Allowed contacts
   ring during operating hours; **emergency** contacts ring **any hour**
   (bypass the schedule). Replaces the current behavior where *every* allowed
   contact bypasses hours.

## Decisions

- **Naming**: the bypass flag is `emergency` (not "trusted"); "allowed" already
  implies a permitted number. UI: "Emergency — can call any hour."
- **Allowed = operating hours; Emergency = any hour.** This inverts current
  routing (today all allowed contacts bypass hours).
- **Unknown callers**: keep the existing `allow_all_callers` toggle (ring during
  hours if on, voicemail if off). No new control.
- **Onboarding**: timezone folded into the existing sub-account/phone-name step,
  defaulted from the browser zone (`Intl.DateTimeFormat().resolvedOptions().timeZone`)
  but **requiring explicit confirmation** (phone location ≠ browser location).
- **Timezone list**: a curated North-American set (VoIP.ms is US/Canada), each an
  IANA id. Changing a line's timezone re-pushes its time conditions immediately,
  rejecting any window that would now wrap midnight (`ScheduleWrapsMidnightError`).
- **DST drift** for non-DST zones: out of scope (separate ticket).

## Caller Routing Model

Inbound evaluation order in VoIP.ms: **CallerID Filtering** (per matching
caller) is checked before the **DID default routing**.

| Caller | Rings when | VoIP.ms routing |
|--------|-----------|-----------------|
| **Emergency** contact | Any hour | CallerID filter → `account:{sub}` |
| **Allowed** contact (non-emergency) | Operating hours only | CallerID filter → `tc:{weekday_tc}` |
| **Unknown** (not listed), `allow_all_callers=on` | Operating hours only | DID default → `tc:{weekday_tc}` |
| **Unknown**, `allow_all_callers=off` | Never (voicemail) | DID default → `vm:{id}` |

Notes:
- "Operating hours" is the existing weekday/weekend time-condition chain
  (weekday TC `nomatch` → weekend TC `nomatch` → after-hours action).
- **TC-id coupling**: non-emergency contact filters point at the *current*
  weekday TC id, which is recreated whenever schedules change. The service must
  re-push non-emergency contact filters to the new TC id on every schedule
  change (extend `_update_did_routing_for_schedules` and `sync_config`). This is
  the main new implementation complexity.
- If **no schedules** exist, there are no time conditions: non-emergency allowed
  contacts and (when `allow_all_callers=on`) unknown callers route to
  `account:{sub}` — i.e. "operating hours" with no schedule means always-on, the
  current behavior.

## Data Model

### `AllowedContact` (modified)
- Add `emergency: bool = Field(default=False)`.
- Migration: add column `server_default = 'false'`. **Existing rows** → `true`,
  to preserve today's behavior (all current allowed contacts bypass hours) and
  avoid silently changing live routing; the parent can downgrade individually.

### `ParentalControls`
- `timezone` field already exists (PR #15). No schema change here.

### API response/request schemas
- `ContactResponse`: add `emergency: bool`.
- `AddContactRequest`: add `emergency: bool = False`.
- New `SetContactEmergencyRequest { emergency: bool }`.
- `ControlsStatusResponse`: add `timezone: str`.
- New `SetTimezoneRequest { timezone: str }` (IANA, validated against the
  supported list).

## API Interface

```
PUT    /api/v1/phones/{did}/timezone           -> ControlsStatusResponse
       body: { timezone: "America/Denver" }
       - validates IANA id is in the supported list
       - re-pushes time conditions converted to the new zone
       - 400 if a stored window would wrap midnight after conversion

POST   /api/v1/phones/{did}/contacts           (existing; body gains `emergency`)
PUT    /api/v1/phones/{did}/contacts/{id}/emergency -> ContactResponse
       body: { emergency: bool }
       - re-pushes that contact's CallerID filter (account vs tc routing)

GET    /api/v1/phones/{did}/timezones          -> list of {id, label}
       - the curated supported-zone list for the picker
```

All require parent authentication. Timezone changes and emergency toggles follow
the existing transactional pattern (DB write → VoIP.ms push → commit, rollback +
"may have been partially modified" warning on failure).

## Frontend

**Type flow**: Python is the source of truth. Update hand-written TS types in
`frontend/src/types/parental-controls.ts` (`ContactResponse.emergency`,
`ControlsStatusResponse.timezone`) to match (CD-007 — still hand-written).

### Onboarding (`frontend/src/pages/wizard/SubAccountStep.tsx`)
- Add a timezone `<select>` (curated list), pre-selected from the browser zone,
  with copy: "Set this to where the phone physically lives." Persist via the
  wizard/controls API.

### Management (`frontend/src/pages/ParentalControls.tsx`)
- **ScheduleCard**: timezone selector at top, with hint "Schedules use this
  phone's local time." Uses a new `useSetTimezone(did)` hook. Show a clear error
  if the chosen zone makes a window wrap (the 400).
- **ContactsCard**: per-contact **Emergency** toggle + badge ("Emergency — any
  hour"). Uses a new `useSetContactEmergency(did)` hook. Add-contact form gains
  an "Emergency" checkbox. Copy clarifying allowed = operating hours, emergency
  = any hour.

### Hooks (`frontend/src/hooks/`)
- `useSetTimezone(did)` — `PUT /timezone`.
- `useSetContactEmergency(did)` — `PUT /contacts/{id}/emergency`.
- `useSupportedTimezones()` — `GET /timezones`.
- `useAddContact` — extend to pass `emergency`.

## Edge Cases

- **Timezone change wraps a window** → 400 `ScheduleWrapsMidnightError`; no
  partial state (already enforced up front in the service). UI surfaces the
  message and keeps the prior zone.
- **Emergency toggle while controls disabled** → update DB + CallerID filter;
  filters are inert until controls are enabled (matches existing contact flow).
- **Schedule change re-pushes contact filters** → non-emergency filters must
  follow the new weekday TC id; emergency filters always point at the account.
- **No schedules** → non-emergency contacts route to `account` (always-on), same
  as today; toggling emergency is then a no-op for routing.
- **Invalid/unsupported timezone** → 400 before any push.
- **VoIP.ms CallerID filter accepting `tc:` routing** → verify during
  implementation; if unsupported, fall back to omitting the filter for
  non-emergency contacts (they then follow the DID default, requiring
  `allow_all_callers=on` to ring during hours — document the limitation).

## Migration

1. Add `emergency` to `allowed_contact` (`server_default='false'`); backfill
   existing rows to `true` (preserve current bypass behavior).
2. No schema change for `timezone` (exists). Existing lines keep their value
   (the prod Denver line was backfilled in PR #15).

## Spec Drift Reconciliation

`specs/2026-03-05_feature_parentalControls/` records "time-of-day applies to all
calls (no bypass for specific contacts)". This feature supersedes that: emergency
contacts bypass hours by design. Update that spec's README and
`PROJECT_STATUS.md` when implemented.

## Out of Scope / Follow-ups

- DST auto-reconcile for non-DST zones (AZ/HI) — separate ticket.
- orval codegen for TS types (CD-007).
- Full IANA timezone search (curated NA list is sufficient for VoIP.ms).
