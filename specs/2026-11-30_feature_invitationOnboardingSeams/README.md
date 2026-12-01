# Trace Log — Invitation Onboarding Seams

**Feature**: `invitationOnboardingSeams`
**Type**: feature (six generic, default-inert extension seams)
**Created**: 2026-11-30
**Status**: Implemented 2026-11-30 on `feat/invitation-onboarding-seams`
(see "Implementation — 2026-11-30"); spec drafted, then revised after
persona review on 2026-11-30.
Standards gate 2026-11-30: PASS after revision (first run blocked on one
violation, since fixed). References re-checked against `main` at 58f2baf
after the PR #42 review.
**Parent**: `specs/2026-07-11_feature_openCoreManagedService/` (extension
contracts; these seams join its contracts table before the
contract-anchoring tag)

## Summary

Six seams, S1–S6. S2, S3, S5 and S6 are extension contracts with no in-tree
caller; S1 is also useful to self-hosters; S4 defaults to today's step.

- **S1** Registration policy (`open` default / `invitation_only`) for
  password and OAuth sign-up, with a bootstrap rule (the first user can
  always register) and one choke point; `registration_open` in
  `GET /auth/config`; login and register pages follow it.
- **S2** `AccountService.create_household(name)`, flush only; the one way
  core creates a household.
- **S3** `AuthService.register_member(account_id, email, password, name)`,
  flush only, savepoint insert, plus a public
  `session_response(user_id, refresh_token)`.
- **S4** `externalProvisioningStep` slot on `SetupWizard` / `AccountStep`.
- **S5** `ProviderConnectionService.store_external_connection(account_id,
  provider, credential_payload, *, provider_native_id="")`, flush only,
  idempotent on an equal row; the extension standard, the parent spec and
  the `scope.py` docstring stop contradicting themselves.
- **S6** Under `SHARED` tenancy, accepting an invitation as the sole member
  of one's household returns 409 instead of moving or deleting it.

Deferred to separate specs: household access gate, password reset and change,
email verification for invitations.

## Session Log

- 2026-11-30 — Spec drafted (`requirements.md`, `spec.md`, this file). Each
  seam was checked against the code at b67cf86: auth router and service,
  `account_service.py`, `repositories/{account,provider_account,user}.py`,
  `services/provisioning.py`, `providers/registry.py`,
  `repositories/voipms/{credentials,scope}.py`, `config.py`, `AccountStep`,
  `SetupWizard`, `LoginPage`, `RegisterPage`, `Family`, `src/lib.ts` and
  `extension-architecture.md`.
- 2026-11-30 — Revised after persona review (Architect, PM, QA). Folder and
  title renamed from "Hosted Onboarding Seams" to "Invitation Onboarding
  Seams". Grep at revision: `fulfill_pending_invitation` has no caller in
  `app/` (only `tests/test_account_service.py:159,165`), so it is removed.
  No application code, tests or standards were changed.
- 2026-11-30 — Revised after standards gate (blocked on one violation, two
  warnings). Fixes: type-flow (`fetchAuthConfig` returns the generated
  `AuthConfigResponse`; hand-written `AuthConfig` deleted; `useAuthConfig`
  test); extension-architecture (exact edits for S2/S3, S4, S6, reference
  list, keywords); compliance (no email in `_create_password_user` logs, with
  `caplog` tests; P1 COPPA compliance-debt entry as an implementation task).
  Advisories also taken: `list(account_id, provider)` for S5's row check,
  registry import named as deliberate, auth-strategy File Map. No
  application code, tests or standards were changed.
- 2026-11-30 — Implementation started on `feat/invitation-onboarding-seams`
  from `main` at 9d5fab0. Checklist in [`tasks.md`](tasks.md); steps follow
  the rollout order (S5, S2 + S3, S6, S1, S4, cross-cutting).
- 2026-11-30 — Implementation complete: all six seams, cross-cutting tests,
  standards, parent-spec contracts table, `PROJECT_STATUS.md`. Files and
  deviations below. Next: `/glados:verify-feature`.

## Decisions made in drafting (for review)

1. **The register page keeps its form when sign-up is closed**, with a
   notice; invited people sign up there.
2. **Two documented disclosure edge cases are accepted**: under
   `invitation_only`, an invited, already-registered address gets 409 while
   an uninvited one gets 403; OAuth `email_taken` still precedes the policy.
   `open` mode already reveals registered addresses.
3. **S5 refuses rather than overwrites**, unlike the BYO wizard step, and
   refuses households that already hold two rows for the provider.
4. **S6's wording is not part of the contract**; the status code and error
   type are.

## Persona Review — Spec (2026-11-30)

Three reviewers. All three **approved with changes**. Every change is folded
into `spec.md` and `requirements.md`.

**Architect** — approve with changes.

- *One way to create a household.* Resolved: `create_account_for_user` and
  new-user sign-up are rebuilt on `create_household`; dead
  `fulfill_pending_invitation` removed.
- *No duplicated password-user logic.* Resolved: `_create_password_user`
  shared by `_register` and `register_member`.
- *A duplicate-email race would roll back the caller's writes.* Resolved:
  insert inside `session.begin_nested()`; documented, with a race test.
- *Policy needs one choke point.* Resolved: early check in `_register` plus a
  raise in `_link_user_to_account`'s new-household branch; the OAuth
  callback's new `except` is listed.
- *S5 gaps.* Resolved: `provider_native_id` in equality; household existence
  check (`account_id` is not an FK); the reachable two-row cause and recovery
  named; wizard-overwrites vs S5-conflicts explained; callers take
  `account_id` from their own authorised context; parent spec line ~463 and
  contracts row ~1553 updated.
- *Redundant `lib.ts` export.* Resolved: dropped; `export *` covers it.

**PM** — approve with changes.

- *Fresh installs would lock out the first user.* Resolved: bootstrap rule,
  tested, in `.env.example` and release notes.
- *Give the self-host reason.* Resolved: public-URL use case added.
- *Copy must not imply email delivery.* Resolved: new register notice and
  `registration_closed` text.
- *409 needs a next step.* Resolved: detail suggests inviting someone else
  first or declining; wording is not the contract.
- *Self-hosters must see no Family page change.* Resolved: the move line is
  hidden only for `provider_tenancy === "shared"`, not while loading.
- *An end-to-end outcome criterion.* Resolved: requirements criterion 2.

**QA** — approve with changes.

- *Pin check order and error types in S3.* Resolved: order stated; tests for
  unknown household + existing email, weak, invalid-email and 73-character
  inputs, and the race.
- *S1 edges.* Resolved: 403 counts toward the rate limit; OAuth refusal
  leaves no `oauth_account`/`auth_code` rows; invalid policy fails start-up;
  `/auth/config` with password auth off; config-load failure renders as
  open; 403 detail shown.
- *S4 loading state.* Resolved: placeholder test with a component supplied.
- *S5 leak checks.* Resolved: payload absent from logs, `str(exc)`,
  `repr(exc)`.
- *S6 coverage.* Resolved: registered `SHARED` test strategy fixture with
  teardown; wrong email → 404; full row counts unchanged.
- *Cross-cutting.* Resolved: commit spy; SQLite `foreign_keys=ON`;
  `test_extension_onboarding_rollback`; Set-Cookie snapshot; codegen diff
  check.

## Files created / modified

- Created: [`requirements.md`](requirements.md), [`spec.md`](spec.md), this
  `README.md`. Revised all three after persona review.

## Implementation — 2026-11-30

Branch `feat/invitation-onboarding-seams` from `main` at 9d5fab0. Every item
in [`tasks.md`](tasks.md) is done; the quality gate was green on each commit.
Spec references were re-checked against `main` before editing and matched,
except the parent spec's contracts row, which is at line 1555 (not ~1553).

**Empty-household audit (S2), re-run**: unchanged from the spec's table.
`get_current_account_id` still resolves from the caller's membership;
`AccountRepository.create_account` is now called only from
`AccountService.create_household`, and `delete_account` only from
`accept_invitation`.

### Files

- Backend, new: `app/auth_session.py` (S3), `app/services/provider_connection.py`
  (S5).
- Backend, modified: `app/config.py`, `app/models/{account,user}.py`,
  `app/repositories/{provider_account,user}.py`,
  `app/repositories/voipms/{credentials,scope}.py` (docstrings),
  `app/routers/{account,auth}.py`, `app/services/{account_service,auth}.py`.
- Backend tests, new: `tests/onboarding_db.py` (SQLite engine with
  `foreign_keys=ON` and the pysqlite savepoint workaround; throwaway Fernet
  key), `test_auth_session_snapshot.py`, `test_config.py`,
  `test_extension_onboarding.py`, `test_provider_connection_service.py`.
- Backend tests, modified: `conftest.py` (`shared_tenancy` fixture),
  `test_account_service.py`, `test_auth_autolink.py`, `test_auth_router.py`,
  `test_auth_service.py`, `test_household_router.py`,
  `test_provider_account_repository.py`, `test_voipms_credentials.py`.
- Frontend: `api/auth.ts`, `api/generated/models/AuthConfigResponse.ts`,
  `pages/{Family,LoginPage,RegisterPage,SetupWizard}.tsx`,
  `pages/wizard/AccountStep.tsx`; tests `hooks/useAuthConfig.test.ts`,
  `pages/Family.test.tsx`, `pages/wizard/AccountStep.test.tsx`, new
  `pages/{LoginPage,RegisterPage,SetupWizard}.test.tsx`.
- Docs: `.env.example`, `product-knowledge/compliance-debt.md` (CD-021),
  `product-knowledge/PROJECT_STATUS.md`, standards `auth-strategy.md`,
  `extension-architecture.md`, `frontend-state-management.md`,
  `type-flow.md`; parent spec line ~463 and contracts table.

### Deviations from the spec

1. **Router tests for `/api/account/*` live in `test_household_router.py`**,
   where those routes are already tested; `test_account_router.py` covers
   `/api/v1/account` (numbers, voicemail).
2. **Set-Cookie snapshot** is its own file, `test_auth_session_snapshot.py`,
   committed before the refactor and parametrised over `SECURE_COOKIES`.
   Existing router tests that patched `app.routers.auth.create_access_token`
   now patch `app.auth_session.create_access_token` (part of the
   `session_response` refactor the spec allows).
3. **Generated types had pre-existing drift** on `main` (PR #44 changed
   `VoipMsDIDInfo` and the `VoipMsSubAccount` docstring without
   regenerating). That resync is a separate commit, so the S1 commit's
   codegen diff is only `registration_open`.
4. **`register_member` validates with a `RegisterRequest` subclass** that
   sets `hide_input_in_errors=True`: still a pydantic `ValidationError` (a
   `ValueError`), but its text never echoes the submitted email or password.
5. **`AuthService.registration_open()`** backs `GET /auth/config` (routers do
   not call repositories); the route gained a session dependency. It
   short-circuits under `open`, so the default path does no query.
6. **Family page tests** wrap the page in `TestEditionProvider`, since the
   invitation row now reads `useEditionContext()`.
7. **CD-021** was written in the S1 commit. If the branch is split into one
   PR per seam, move it to the first PR, as the spec asks.
8. Existing test files that build plain `sqlite://` engines do not get the
   savepoint workaround; only tests whose result depends on rollback
   semantics use `tests/onboarding_db.py`. PostgreSQL needs nothing.

## Standards Gate Report (pre-implementation, 2026-11-30)

Audited `requirements.md` and `spec.md` against every standard in
`product-knowledge/standards/index.yml` and the two `weight: core`
philosophies, with claims checked against the code on
`feat/open-core-managed-service` at b67cf86. Spec line references
(`services/auth.py:47-62`, `routers/auth.py:65-72`, `services/wizard.py:476-491`,
`services/account_service.py:220-236`, `AccountStep.tsx:46-47`,
`extension-architecture.md` lines 70/119-121/173-177/207-212, parent spec
lines 463 and 1553, the `scope.py` docstring, the `fulfill_pending_invitation`
callers) all match the code.

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES |
| frontend-state-management | frontend | must | ✅ PASSES |
| type-flow | api, backend, frontend | must | ❌ VIOLATION → ✅ FIXED |
| quality-gate | all | must | ✅ PASSES |
| auth-strategy | backend, frontend, api | must | ✅ PASSES |
| timezone-strategy | backend | must | ✅ PASSES (no new datetime logic) |
| extension-architecture | backend, api, frontend | must | ⚠️ WARNING → ✅ FIXED |
| Public-repo hygiene (no private product detail) | all | must (gate-specific) | ✅ PASSES |
| Philosophy: separation-of-concerns | architecture | core | ✅ PASSES |
| Philosophy: compliance-awareness | architecture | core | ⚠️ WARNING → ✅ FIXED |

**Gate decision: BLOCKED** — one `must` violation (type-flow). Fix the spec,
then re-run the gate. Warnings do not block.

**Gate decision after revision (2026-11-30): PASS.** The type-flow violation
and both warnings are fixed in `spec.md` (S1 "Frontend types", S3 "No email
in logs", S5 "Edits for the other seams", "Implementation task:
compliance-debt entry") and in `requirements.md` (criteria 6, 8, 15, 16).
The advisories are taken too. Nothing else remains.

### ❌ type-flow — `registration_open` would land in a hand-written type — ✅ FIXED

- **What**: S1 says "types regenerate with orval" and "field is generated",
  and criterion 15 checks the codegen diff. But the frontend does not consume
  the generated type: `useAuthConfig` calls `fetchAuthConfig`, which returns
  the hand-written `AuthConfig` interface in `frontend/src/api/auth.ts:14-17`
  (a duplicate of the generated
  `src/api/generated/models/AuthConfigResponse.ts`). As written, `LoginPage`
  and `RegisterPage` can only read `registration_open` if someone adds it to
  the hand-written mirror, which breaks "No hand-written TypeScript API
  types".
- **Where**: `spec.md` S1 "Frontend" bullet and "Standards touched"
  (`type-flow.md`); cross-cutting "Codegen diff".
- **Fix**: State in S1 that `fetchAuthConfig` is retyped to return the
  generated `AuthConfigResponse` (type-only import, a sanctioned exception)
  and the hand-written `AuthConfig` interface is deleted (it is not exported
  from `src/lib.ts`, so no contract changes). Add a `useAuthConfig` test
  assertion on `registration_open`.

### ⚠️ extension-architecture — the standard rewrite is not fully listed — ✅ FIXED

- **What**: The S5 edits are listed line by line, but the edits for S2/S3
  ("flush-only service seams"), S4 and S6 appear only under "Standards
  touched", with no wording. One line will contradict S4 if left as is:
  `extension-architecture.md:266-268` says "A managed app replaces that step
  in its own shell". The "Reference implementation" list (~line 355) also
  names none of the new modules.
- **Where**: `spec.md` "Standard, docstring and parent-spec fixes" (S5 only).
- **Fix**: Extend that section with the exact edits:
  (a) rewrite lines 266-268 to name the `externalProvisioningStep` slot on
  `SetupWizard`/`AccountStep`;
  (b) add a rule that `create_household`, `register_member` and
  `store_external_connection` flush only, so the extension owns the
  transaction, and that `register_member` bypasses the registration policy;
  (c) add to the WS6 section that a sole member is never moved between
  households under `SHARED` (409, `HouseholdTransferNotSupportedError`);
  (d) add `app/services/provider_connection.py` and `app/auth_session.py` to
  "Reference implementation".

### ⚠️ compliance-awareness — PII in logs, and when the invitation debt is recorded — ✅ FIXED

- **What (1)**: `_register` logs the email address (`services/auth.py:109`
  and the `%r` warnings at lines 113 and 122). S3 moves this logic into
  `_create_password_user`, which the new extension contract `register_member`
  also calls. The spec covers the S5 payload never appearing in logs, but says
  nothing about logging emails. That leaves the email logging in place, now
  on an extension path as well, against "Logging must never include PII".
- **Fix (1)**: In S3, state that `_create_password_user` logs no email
  address (the user id, or nothing). Add a `caplog` assertion to the
  `register_member` and `_register` tests.
- **What (2)**: Joining a household by invitation proves nothing about who
  owns the email address. Under `invitation_only` that is the only gate to a
  household that holds call metadata about minors. The spec defers email
  verification and adds the compliance-debt entry only in rollout step 5,
  with no priority.
- **Fix (2)**: Make writing the `compliance-debt.md` entry an implementation
  task in this spec, not a rollout step. Give it a priority (P1 before any
  managed launch; COPPA) and point it at the email-verification spec.

### Advisories (non-blocking, all PASS rows)

- auth-strategy: when the standard is amended, add `app/auth_session.py`
  (`session_response`) to its File Map and the `REGISTRATION_POLICY` step to
  "Email/Password" and "OAuth". The bootstrap rule means anyone can claim the
  first account on a fresh public install, as with `open` today. Say this in
  the `.env.example` comment and the release notes.
- backend-layered-architecture: `session.begin_nested()` in the service is
  transaction control, which services already own (they commit), so it is
  acceptable. S5 importing `app.providers.registry.get_adapter` into a
  service is new, since no service imports the registry today. The
  architecture test allows it, but name it in the S5 text as a deliberate
  choice. For S5's "more than one row" check, use `list_by_account` (or a new
  `list(account_id, provider)`), not the unordered `get`.
- Public-repo grep: the spec folder was searched for private product
  vocabulary, personal identifiers, phone numbers and long numeric ids. Nothing private was found. "Hosted edition on the
  roadmap (v2.0)" and `DidFees` are already public in the parent spec and
  standards.

## Persona review — 2026-11-30

Architect, QA and PM reviewed the implementation branch. All three: approve
with changes, no blockers. Every change was applied as new commits on the
same branch; the spec, requirements, tasks and standards were updated where
a contract or wording changed.

**Architect**

| Finding | Resolution |
|---|---|
| S5: two concurrent equal calls could both insert (no unique constraint) | `store_external_connection` locks the household row (`AccountRepository.get_account(..., for_update=True)` → `SELECT ... FOR UPDATE`) before reading; the standard no longer asks callers to serialise. SQLite ignores the lock, so tests pin the call order and that the statement compiles to `FOR UPDATE` on PostgreSQL |
| The authorised-`account_id` rule was stated only for S5 | Now in the `create_household` and `register_member` docstrings and the standard's flush-only bullet |
| `register_member` with password auth off creates a user who can never sign in | `PasswordAuthDisabledError` (`app/models/user.py`), raised first, before any write; tested |
| Choke point repeated the invitation lookup | Now `INVITATION_ONLY and has_any_user(excluding=user_id)` |
| Error type lived in the service module | `ProviderConnectionConflictError` moved to `app/models/provider.py` (no re-export: nothing imports it from the service); contracts tables updated |
| `ProviderAccountRepository.list` shadows a builtin name | Renamed `list_for_account` |

**QA**

| Finding | Resolution |
|---|---|
| Non-PENDING invitations | Parametrised over `fulfilled` and `cancelled`, password and OAuth. Core has no `expired` status, so there is nothing to test for it |
| No end-to-end test of criterion 2 | Router tests: a member invites through the API, then the invited address signs up by password and by OAuth callback under `invitation_only` and lands in the inviter's household |
| 403-not-409 test was thin | Also asserts no `Set-Cookie` and an unchanged user count |
| Login "config fails" test used a fixed sleep | Waits for the query's `error` state |
| Register 403 test mocked the error object | Goes through the real request function with a stubbed 403 `{detail}` body |
| Criterion 17 vs the resync commit | Amended to name the separate resync of PR #44 drift |
| S6 edge case "no membership" untested | Added under `SHARED` |
| Spec named `test_account_router.py` | Spec and tasks now name `test_household_router.py` |

**PM**

| Finding | Resolution |
|---|---|
| CD-021 too narrow | Covers both policies; notes Google-verified addresses vs the password path; P1 for `invitation_only` deployments onboarding unknown households, P2 for a single-family self-host |
| `.env.example` | Three-line comment: invited addresses only, create your account right after deploying, not emailed or verified (CD-021) |
| Invitees may never hear about an invite | Family invite help: "HowdyBox doesn't send an email, so let them know yourself." |
| Copy consistency | "Sign-up" throughout: 403 detail "Sign-up is by invitation only. Use the email address you were invited with."; register banner and login `registration_closed` message reworded |

The resync commit and the `fulfill_pending_invitation` removal stay as
disclosed above.

## PR #46 review fixes (2026-11-30)

An independent review of PR #46 (verdict: merge) found one should-fix and two nits, all fixed:

- **Google sign-in requires a verified address.** The callback now refuses a Google sign-in unless `userinfo.email_verified` is literally `true`, redirecting to `/login?error=email_unverified` before `oauth_login` runs (no sign-in, auto-link or invitation fulfilment). Under `invitation_only` an invitation is the only way in, so an unverified copy of an invited address must not claim it. This predates the PR. CD-021 now records that Facebook's login reports no equivalent flag. Tests: `test_google_unverified_email_is_refused_before_sign_in` (false, missing, non-boolean); the Login page message.
- **`_registration_allowed`** drops its unused `new_user_id` parameter; the docstring explains the before-insert / after-insert split.
- **`decline_invitation`** compares normalized addresses, as `accept_invitation` does (`test_decline_matches_email_like_accept`).


## Verification (2026-11-30)

Evaluation brief: [`evaluation-brief.md`](evaluation-brief.md). A fresh evaluator wrote [`evaluation.md`](evaluation.md).

**Verdict: PASS.** All 17 success criteria were met and nothing was blocking. Quality gate: ruff check and format clean, pytest 1247 passed, Prettier and ESLint clean, typecheck clean, Vitest 312 passed. The brief wrongly called `onboarding_db.py` "Postgres fixtures": it is SQLite with foreign keys on.

| # | Finding | Severity | Resolution |
|---|---|---|---|
| 1 | Google `email_verified` refusal changes default behaviour but was not in the spec or the auth standard | warning | Added to S1 Behaviour in `spec.md` and to `auth-strategy.md`; goes in the next release notes |
| 2 | The `email_verified` check lives in the router, not `AuthService` | note | Kept. It is a property of Google's userinfo payload, checked before any service call, alongside the existing provider-specific extraction in the router |
| 3 | S5's `FOR UPDATE` lock is never exercised on PostgreSQL (tests use SQLite) | warning | Already stated as a limit in spec S5. Follow-up: a Postgres-backed concurrency test, or the unique constraint the spec defers |
| 4 | CD-021 priority is split P1/P2, while the spec says P1 | note | Kept. The split is the PM review's resolution (P1 wherever unknown households onboard) |
| 5 | `.env.example` put an inline comment after `REGISTRATION_POLICY=open` | note | Fixed. The explanation moved above the commented-out line |
| 6 | "Invited? Create your account" shows when password auth is off | note | Already the case for "Sign up" before this branch. Left as a follow-up |
| 7 | `HouseholdNotFoundError(account_id: object = None)` is loosely typed | note | Left as a follow-up |
| 8 | `decline_invitation` normalisation was not requested | note | Intentional review fix (see above) |

### Retrospection

Retrospection on the spec and standards brought two changes. The S1 Google rule was added to `spec.md` and to `auth-strategy.md`. Every other divergence was already recorded in the sections above.

### Test sync

**References.** No stale imports were found. The evaluator found every test imports only modules that exist.

**Test doubles.** The S5 tests use the real `ProviderAccountRepository` on SQLite, not a fake. The only gap is the lock, which is finding 3.

**Coverage.**
- Every new public method has tests: `create_household`, `register_member`, `session_response`, `store_external_connection`, `list_for_account`, `has_any_user` and the S6 409.
- Siblings: the `register_member` tests mirror the `register` tests (duplicate email, password disabled, policy refusal), and the S5 tests mirror the provider-account repository tests.

**Gate after these edits.** The changes since the evaluator's run are docs and `.env.example` only. ruff and Prettier were re-run.
