# Implementation Tasks

## Backend
- [x] 1. Migration: add `emergency` to `allowed_contact` (server_default false; backfill existing → true) — verified on local DB
- [x] 2. Models/schemas: `AllowedContact.emergency`; `ContactResponse.emergency`; `AddContactRequest.emergency`; `SetContactEmergencyRequest`; `SetTimezoneRequest`; `ControlsStatusResponse.timezone`; `TimezoneOption` + `SUPPORTED_TIMEZONES`
- [x] 3. Repository: store/return `emergency`; `update_contact_emergency`; `update_timezone`
- [x] 4. Service: `_entry_tc_routing`/`_contact_routing`/`_refresh_contact_filters`; `add_contact(emergency)`; `set_contact_emergency`; `set_timezone`; refresh non-emergency filters on every schedule/timezone change; `timezone` in status; `get_supported_timezones`
- [x] 5. Router: `PUT /timezone`, `GET /timezones`, `PUT /contacts/{id}/emergency`, extend `POST /contacts`
- [x] 6. Backend tests: routing per tier, emergency toggle re-push, filter refresh on schedule change, set_timezone (unsupported→400, success), supported list

## Frontend
- [x] 7. TS types: `ContactResponse.emergency`, `ControlsStatusResponse.timezone`, `TimezoneOption`, request types
- [x] 8. Hooks: `useSetTimezone`, `useSetContactEmergency`, `useSupportedTimezones`; `useAddContact` passes `emergency`
- [ ] 9. Onboarding timezone in `SubAccountStep` — **DEFERRED** (follow-up). Needs backend plumbing: a `Phone.timezone` column captured in the wizard and applied to `ParentalControls.timezone` at `enable_controls` (the controls row doesn't exist during onboarding). The management selector already lets parents set it post-setup.
- [x] 10. Management: timezone selector on `ScheduleCard`; per-contact emergency toggle + badge + add-contact checkbox in `ContactsCard`
- [x] 11. Frontend tests: `useSetContactEmergency`, `useSupportedTimezones`

## Gate
- [x] 12. ruff check/format, pytest (649); prettier/eslint/typecheck/vitest (233) — all green
