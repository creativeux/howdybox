# Tasks — Invitation Onboarding Seams

Implementation checklist for [`spec.md`](spec.md). One or more commits per
step; the quality gate is green after each. Order follows the spec's rollout
section (S5 → S2 + S3 → S6 → S1 → S4 → cross-cutting).

## 0. Setup

- [x] `tasks.md` (this file); "implementation started" logged in `README.md`.
- [x] Re-verify every file:line reference in the spec against `main` before
  editing; record any drift in `README.md`.

## 1. S5 — `store_external_connection` + standard fixes

- [x] `ProviderAccountRepository.list_for_account(account_id, provider)` (ordered, never
  the unordered `get`).
- [x] `app/services/provider_connection.py`: `ProviderConnectionService
  .store_external_connection(account_id, provider, credential_payload, *,
  provider_native_id="")` and `ProviderConnectionConflictError`. Checks in
  order: registered adapter → household exists → existing rows (none →
  create; one equal → return its id; anything else → conflict). Flush only.
- [x] `HouseholdNotFoundError` in `app/models/account.py` (shared with S3).
- [x] `delegated_credentials_payload` docstring states it is deterministic.
- [x] `extension-architecture.md`: lines 70, 119-121 (+ flush-only bullet),
  173-177, 207-212, worked example, 266-268 (S4 slot), shared-tenancy bullet
  (S6), reference list, keywords.
- [x] Parent spec line ~463 and contracts row ~1555.
- [x] `app/repositories/voipms/scope.py` module docstring.
- Tests: `tests/test_provider_connection_service.py` (creates + flushes, no
  commit; equal repeat → same id, no new row; different payload → conflict,
  row unchanged; different native id → conflict; two rows → conflict;
  undecryptable → conflict; unknown provider → error, no row; unknown
  household → `HouseholdNotFoundError`, no row; payload absent from `caplog`,
  `str(exc)`, `repr(exc)`); `tests/test_voipms_credentials.py`
  (`delegated_credentials_payload` byte-identical across calls and equal
  scopes); `tests/test_architecture.py` unchanged.

## 2. S2 + S3 — `create_household`, `register_member`, `session_response`

- [x] Set-Cookie snapshot test for `/auth/login`, `/auth/register`,
  `/auth/token`, `/auth/refresh`, recorded **before** the refactor.
- [x] `AccountService.create_household(name)` (strip, 1–100 chars else
  `ValueError`, flush only); `create_account_for_user` rebuilt on it.
- [x] `_link_user_to_account` creates households through
  `AccountService.create_account_for_user`; default name truncated to fit.
- [x] Remove `AccountService.fulfill_pending_invitation` and its two tests
  (re-grep `app/` first).
- [x] `AuthService._create_password_user` shared by `_register` and
  `register_member`; savepoint insert; no email in logs.
- [x] `AuthService.register_member(account_id, email, password, name)`:
  `RegisterRequest` validation → `HouseholdNotFoundError` →
  `EmailAlreadyRegisteredError` → membership + refresh token; flush only.
- [x] `app/auth_session.py`: `session_response(user_id, refresh_token)`;
  auth router uses it for all four routes; `_token_response` removed.
- [x] Re-run the empty-household audit (spec S2 table); record the result.
- Tests: `tests/test_account_service.py` (no membership; no commit;
  blank / whitespace / 101-char names; `create_account_for_user` unchanged;
  long local part still registers); `tests/test_household_router.py` (another
  user never sees the empty household); `tests/test_auth_service.py`
  (`register_member` flushes user + membership + token without commit;
  unknown household with and without an existing email; existing email; weak
  / invalid-email / 73-char password → `ValidationError` and `ValueError`;
  race keeps an earlier household; works under `invitation_only`; invitations
  untouched; `_register` unchanged; no email in `caplog` for success,
  existing email and race on both paths); `tests/test_auth_router.py`
  (snapshot matches; `session_response` produces the same headers).

## 3. S6 — shared tenancy keeps households whole

- [x] `HouseholdTransferNotSupportedError` in `app/models/account.py`.
- [x] `accept_invitation`: after invitation + email checks, before any
  write, raise under `SHARED` tenancy for a sole member.
- [x] `POST /api/account/invitations/{id}/accept` → 409 with a next step.
- [x] Family page hides the "phones will move" line only when
  `edition.provider_tenancy === "shared"`.
- Tests: registered `SHARED` strategy fixture with teardown;
  `tests/test_account_service.py` (shared × sole member with phones, per-DID
  rows and a provider row → error, all row counts unchanged, invitation still
  `PENDING`, wizard sessions untouched; shared × not sole → accepted; shared
  × wrong email → `InvitationNotFoundError`; dedicated × sole → migrated and
  deleted); `tests/test_household_router.py` (409 under shared; 404 for a wrong
  email under shared); `frontend/src/pages/Family.test.tsx` (move line hidden
  only for shared; shown for dedicated and while loading; 409 detail shown).

## 4. S1 — registration policy

- [x] `RegistrationPolicy`, `RegistrationClosedError`,
  `AuthConfigResponse.registration_open` (`app/models/user.py`);
  `Settings.registration_policy` (`app/config.py`).
- [x] `UserRepository.has_any_user(excluding=None)`.
- [x] `AuthService._registration_allowed(email, *, new_user_id=None)`; early
  check in `_register`; choke point in `_link_user_to_account`.
- [x] Router: `/auth/register` 403; OAuth callback redirect
  `error=registration_closed`; `/auth/config` `registration_open`.
- [x] Regenerate frontend API types; `fetchAuthConfig` returns the generated
  `AuthConfigResponse`; hand-written `AuthConfig` deleted.
- [x] `LoginPage` / `RegisterPage` copy and states.
- [x] `.env.example` line.
- [x] `compliance-debt.md` CD-021 (P1, COPPA).
- [x] `auth-strategy.md`, `type-flow.md`, `frontend-state-management.md`.
- Tests: `tests/test_auth_service.py` (policy matrix; password and OAuth
  bootstrap; `has_any_user(excluding=...)`; choke point called directly;
  nothing committed on refusal); `tests/test_auth_router.py` (403 body and
  no rows; 403 not 409 for registered uninvited; 409 for registered invited;
  409 under open; rate limit counts the 403; `/auth/config` per policy,
  bootstrap and password auth off; default open);
  `tests/test_auth_autolink.py` (callback redirect, no rows; existing OAuth
  user unaffected; `email_taken` unchanged); `tests/test_config.py`
  (invalid policy fails `Settings()`); `LoginPage.test.tsx`,
  `RegisterPage.test.tsx`, `useAuthConfig.test.ts`.

## 5. S4 — wizard slot

- [x] `AccountStepProps` / `SetupWizardProps` with
  `externalProvisioningStep?: ComponentType`; only the non-BYO branch is
  replaced.
- Tests: `AccountStep.test.tsx` (default unchanged; supplied component
  replaces `ExternalProvisioningStep` for non-BYO; BYO form kept; loading
  placeholder kept); `SetupWizard.test.tsx` (new; reaches `AccountStep`,
  renders only at `account_connection`).

## 6. Cross-cutting

- [x] `tests/test_extension_onboarding.py`: commit spy for S2, S3, S5;
  SQLite `foreign_keys=ON` + pysqlite savepoint workaround;
  `test_extension_onboarding_rollback`.
- [x] Codegen diff: only `registration_open` changes; no
  `interface AuthConfig` outside `api/generated/`.
- [x] Contracts table rows in the parent spec.
- [x] `PROJECT_STATUS.md` current focus + recent changes.
- [x] `README.md` "Implementation — 2026-11-30": files, deviations.
- [x] Full quality gate + public-repo grep.

## 7. Persona review fixes (2026-11-30)

- [x] Architect: household row lock in `store_external_connection`;
  authorised-`account_id` rule in every seam's docstring and the standard;
  `PasswordAuthDisabledError` in `register_member`; simpler choke point;
  `ProviderConnectionConflictError` in `app/models/provider.py`;
  `list` → `list_for_account`.
- [x] QA: non-PENDING invitations (password, OAuth); end-to-end invite →
  sign-up router tests (password, OAuth); 403 leaves no cookie or row;
  login failure test waits for the error state; register 403 through the
  real request path; criterion 17 amended; S6 no-membership test; router
  test file references fixed.
- [x] PM: CD-021 wording and priority; `.env.example`; Family "no email"
  note; login and register copy; "Sign-up" in the 403 detail.
