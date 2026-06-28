# Trace Log: Line Timezone UI & Trusted Callers

## Session Start
- **Date**: 2026-06-28
- **Feature**: Per-line timezone selector (onboarding + management) and trusted-caller clarification (`timezoneAndTrustedCallers`)
- **Phase**: Spec Feature
- **Origin**: Follow-ups from `specs/2026-06-27_bugfix_scheduleTimezone/` ("Out of scope") and the trusted-tier exploration.

## Active Personas
- **Architect** — Type flow (Python→TS), push-only VoIP.ms invariant, wizard structure
- **Product Manager** — Onboarding friction, clear trusted-vs-hours mental model
- **QA** — Timezone edge cases, allowlist bypass verification

## Context carried in
- **Backend timezone mechanism already shipped** (PR #15): `ParentalControls.timezone`, conversion to US Eastern before push, `_is_in_active_window` tz-aware. New lines default to `America/New_York`. This feature adds the **UI to set it** + exposes it through the API.
- **Trusted = allowed contacts**: allowed contacts already route via CallerID Filtering straight to the sub-account, bypassing the Time Condition 24/7. Decision (prior): reuse the allowlist as the "always rings" tier rather than build a separate flag.
- **Spec drift to reconcile**: `parentalControls` README records "time-of-day applies to all calls (no bypass for specific contacts)", which the implementation contradicts. This feature documents the real (trusted-bypass) behavior.

## Log
- `2026-06-28` — Session initialized; feature directory created. Clarifying questions posed to user.
- `2026-06-28` — **Decisions**:
  - Onboarding: fold timezone into the existing sub-account/phone-name step (default from browser, require confirm).
  - DST drift for non-DST zones (AZ/HI): deferred to a separate ticket.
  - **Caller model reframed** (user): the bypass flag is **"emergency"**, not "trusted" — "allowed" already implies a permitted/trusted number. So: *allowed* contacts are subject to operating hours; *emergency* contacts ring 24/7. This **inverts current code**, where all allowed contacts bypass hours.
  - Unknown (non-listed) callers: keep the existing `allow_all_callers` control (hours if on, voicemail if off). (Decision — overridable.)
- `2026-06-28` — Spec drafted → `spec.md`.
- `2026-06-28` — **Persona review**:
  - *Architect* (pass, 1 risk): layering and type-flow respected; main risk is the **TC-id coupling** — non-emergency contact filters must re-push to the current weekday TC id on every schedule change. Hard dependency: VoIP.ms CallerID Filtering must accept a `tc:` routing target (unverified — verify first in implementation; documented fallback).
  - *PM* (pass): clear allowed-vs-emergency model; migrating existing contacts to `emergency=true` avoids surprise routing changes; onboarding friction minimal.
  - *QA* (pass): edge cases enumerated; needs per-tier routing tests, tz-change wrap rejection, and contact-filter re-push on schedule change. Verify `tc:` filter support empirically.
- `2026-06-28` — **Standards gate (pre-implementation)**:
  - Backend layering (Service→Repo→Client): endpoints call service only — **pass**.
  - Type flow (Python→TS): hand-written TS updated to match Pydantic; CD-007 (orval) still open — **pass w/ note**.
  - No `Any`; explicit schemas — **pass**. Frontend state (TanStack Query + custom hooks) — **pass**.
  - Compliance: resolves CD-006's frontend gap (timezone selector); emergency bypass is an intentional parental control — **pass**.
  - **Blocking unknown**: VoIP.ms `tc:` CallerID-filter support must be confirmed before implementing non-emergency routing.
- `2026-06-28` — **`tc:` capability VERIFIED** empirically against the live account: `setCallerIDFiltering(callerid=<fake>, did=7207221131, routing=tc:39454)` → `status=success`; read-back showed `routing: 'tc:39454'`; test filter deleted. Non-emergency tier (filter → `tc:{weekday}`) confirmed; documented fallback not needed. Blocking checkpoint cleared → implementation unblocked.
- `2026-06-28` — **Implemented** (see `tasks.md`). Backend: migration (`l2m3n4o5p6q7`, verified on local DB), `emergency` flag + per-tier CallerID routing (emergency→account, allowed→`tc:{weekday}`, refreshed on every schedule/timezone change), `set_contact_emergency`, `set_timezone` + `get_supported_timezones`, `timezone` on status. Frontend: TS types, `useSetTimezone`/`useSetContactEmergency`/`useSupportedTimezones`, ScheduleCard timezone selector, ContactsCard emergency toggle/badge/checkbox. **Onboarding step (task 9) DEFERRED** — needs `Phone.timezone` plumbing applied at enable-time; management selector covers the need.
- `2026-06-28` — **Gate green**: backend **649 passed**, ruff clean; frontend **233 passed**, prettier/eslint/typecheck clean.
- `2026-06-28` — **verify-feature**:
  - Automated: full suites green (649 + 233); new routes (`/timezone`, `/timezones`, `/contacts/{id}/emergency`) registered; migration `l2m3n4o5p6q7` downgrade→upgrade roundtrip clean on local Postgres.
  - Persona: *Architect* pass (layering + type-flow respected; contact-filters-follow-TC-id re-push pattern sound; `tc:` capability verified). *PM* pass (clear emergency model; existing contacts backfilled to emergency=true → no surprise). *QA* pass (all tiers + toggle + refresh + timezone covered; onboarding deferred → no test, documented).
  - Standards gate (post-implementation): backend layering ✓, type flow Python→TS ✓ (CD-007 orval still open), no `Any` ✓, frontend hooks-only consumption ✓, quality gate ✓.
  - Reconciled spec drift: `parentalControls` README note added (emergency bypass supersedes "time-of-day applies to all calls"). CD-006 frontend-selector remediation complete (management). `PROJECT_STATUS.md` + `ROADMAP.md` updated.

## Status: CLOSED (implemented & verified; onboarding timezone capture deferred as a follow-up)
