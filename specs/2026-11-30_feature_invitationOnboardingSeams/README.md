# Trace Log — Invitation Onboarding Seams

**Feature**: `invitationOnboardingSeams`
**Type**: feature (six generic, default-inert extension seams)
**Created**: 2026-11-30
**Status**: Spec drafted, then revised after persona review on 2026-11-30.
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
