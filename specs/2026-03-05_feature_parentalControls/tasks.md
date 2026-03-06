# Parental Controls — Implementation Tasks

## Backend

- [x] **Task 1: Models** — Create `app/models/parental_controls.py`
  - Enums: `AfterHoursAction`, `ScheduleType`
  - SQLModel tables: `ParentalControls`, `AllowedContact`, `PhoneSchedule`
  - VoIP.ms write response models: `VoipMsSetFilteringResponse`, `VoipMsSetTimeConditionResponse`, `VoipMsCreateVoicemailResponse`
  - API response schemas: `ContactResponse`, `ScheduleResponse`, `ControlsStatusResponse`, `ContactListResponse`
  - Request schemas: `EnableControlsRequest`, `AddContactRequest`, `ScheduleInput`, `SetSchedulesRequest`
  - `normalize_phone_number()` utility
  - Service exceptions: `NotConfiguredError`, `DuplicateContactError`, `MultipleVoicemailsError`

- [x] **Task 2: Alembic migration** — Create migration for `parental_controls`, `allowed_contact`, `phone_schedule` tables with unique constraints and indexes

- [x] **Task 3: VoIP.ms client extensions** — Add write methods to `app/clients/voipms.py`
  - `set_caller_id_filtering()`, `del_caller_id_filtering()`
  - `set_time_condition()`, `del_time_condition()`
  - `set_did_routing()`
  - `create_voicemail()`

- [x] **Task 4: Repository** — Create `app/repositories/parental_controls.py`
  - Pure DB operations: CRUD for controls, contacts, schedules
  - No VoIP.ms interaction

- [x] **Task 5: Service** — Create `app/services/parental_controls.py`
  - `enable_controls()`, `disable_controls()`, `get_status()`
  - `add_contact()`, `remove_contact()`, `get_contacts()`
  - `set_schedules()`, `remove_schedules()`
  - Transactional push pattern (DB write → VoIP.ms push → commit or rollback)

- [x] **Task 6: Router** — Create `app/routers/parental_controls.py`
  - 8 endpoints, register in `app/main.py`
  - Validation, error handling, VoIP.ms error mapping

- [x] **Task 7: Backend tests** — 81 tests
  - `tests/test_phone_number.py` — 8 tests for normalize_phone_number
  - `tests/test_parental_controls_repository.py` — 18 tests for DB operations
  - `tests/test_parental_controls_service.py` — 21 tests for business logic + transactional push
  - `tests/test_parental_controls_router.py` — 34 tests for endpoint validation + error codes

## Frontend

- [x] **Task 8: Hooks** — Create custom hooks
  - `src/hooks/useParentalControls.ts`
  - `src/hooks/useAllowedContacts.ts`
  - `src/hooks/usePhoneSchedule.ts`

- [x] **Task 9: Components** — Create UI components
  - `src/pages/ParentalControls.tsx` (page with embedded components)
  - `src/types/parental-controls.ts` (TypeScript types)
  - Route added at `/phones/:did` in `App.tsx`

- [x] **Task 10: Frontend tests** — 6 tests
  - `src/hooks/useParentalControls.test.ts` — 3 tests
  - `src/hooks/useAllowedContacts.test.ts` — 2 tests
  - `src/hooks/usePhoneSchedule.test.ts` — 1 test

## Quality Gate

- [x] **Task 11: Quality gate** — All checks pass
  - Backend: ruff check ✓, ruff format ✓, pytest (264 passed) ✓
  - Frontend: eslint ✓, prettier ✓, typecheck ✓, vitest (54 passed) ✓
