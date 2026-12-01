# Evaluation — Invitation Onboarding Seams (S1–S6)

Evaluated: branch `feat/invitation-onboarding-seams` (HEAD f3b3291) against `origin/main`, 2026-11-30.
Evidence: read the full `backend/app` and frontend source diff, the new and changed tests, the standards and the compliance-debt diff; ran the full quality gate.

Quality gate (run from `howdybox-oss/`):

| Check | Result |
|---|---|
| `ruff check backend/` | All checks passed |
| `ruff format --check backend/` | 198 files already formatted |
| `pytest backend/tests/ -q` | **1247 passed**, 1 warning (starlette/httpx deprecation, not from this branch) |
| Prettier | All matched files use Prettier code style |
| ESLint | clean (exit 0) |
| `pnpm run typecheck` | clean (exit 0) |
| `pnpm test` (Vitest) | **48 files, 312 tests passed** |

### Acceptance Criteria

| Criterion | Verdict | Evidence |
|-----------|---------|----------|
| 1. Default is unchanged | ✅ PASS (with caveat, see Issue 1) | `Settings.registration_policy = RegistrationPolicy.OPEN` (`config.py:37`); `test_config.py::test_registration_policy_defaults_to_open`; `registration_open()` returns True under OPEN. Existing tests changed only in these ways: `create_access_token` patch targets moved (the `session_response` refactor), the two `fulfill_pending_invitation` tests removed, fixtures reorganised (imports), and `"email_verified": True` added to three existing Google callback mocks. That last edit goes beyond the literal allowance. The brief allows it as the deliberate Google refusal (CD-021). |
| 2. End to end, by invitation | ✅ PASS | Router tests (`test_auth_router.py` real-DB class): uninvited 403 with no rows, invited registers into the household. OAuth: `test_auth_autolink.py::test_new_uninvited_user_redirected_and_nothing_stored`, `test_auth_service.py::test_oauth_new_email_with_invitation_joins`. The Family invite flow is unchanged. |
| 3. Bootstrap | ✅ PASS | `test_bootstrap_first_signup_allowed` (router), `test_first_oauth_signup_succeeds_second_refused` and the password counterpart, `test_choke_point_allows_bootstrap`. `registration_open()` returns `not has_any_user()` under invitation_only. |
| 4. Closed password sign-up | ✅ PASS | The exact detail string is in `routers/auth.py` register. The early check in `_register` runs before the existing-email lookup (`test_registered_uninvited_gets_403_not_409`, `test_policy_checked_before_existing_email`). Invited and registered gives 409. `test_403_counts_toward_the_rate_limit` covers the limit. |
| 5. One choke point | ✅ PASS | `_link_user_to_account` else-branch raises `RegistrationClosedError` under INVITATION_ONLY when `has_any_user(excluding=user_id)` (`services/auth.py:112-117`). `test_choke_point_raises_when_reached_directly`. `test_invalid_registration_policy_fails_construction`. |
| 6. Frontend follows the policy | ✅ PASS | `LoginPage.tsx`: `registration_open ?? true` with the "Invited? Create your account" link and the `registration_closed` message. `RegisterPage.tsx` shows the notice and keeps the form, and surfaces `err.message` for a 403. `api/auth.ts` returns the generated `AuthConfigResponse`; `grep "interface AuthConfig\b"` outside `generated/` finds nothing. New `LoginPage.test.tsx` and `RegisterPage.test.tsx` pass. |
| 7. One way to create a household | ✅ PASS | `create_household` strips the name, checks 1–100 characters and flushes through `create_account`. `create_account_for_user` builds on it, and `_link_user_to_account` now calls `AccountService.create_account_for_user`. `_default_household_name` truncates the local part. `fulfill_pending_invitation` is deleted. |
| 8. Register into a household | ✅ PASS | Order in `register_member`: password-auth, `_MemberRegistration` (pydantic, `hide_input_in_errors`), household lookup, then `_create_password_user` inside `begin_nested()`. Tests: `test_unknown_household_checked_before_existing_email`, `test_lost_race_rolls_back_only_its_savepoint`, `test_checked_before_input_and_household`, and caplog tests for success, existing email and race on both paths. |
| 9. Public session response | ✅ PASS | `app/auth_session.py::session_response`; all four routes use it. Commit 29b9f37 recorded the snapshot (`test_auth_session_snapshot.py`) before the refactor in c3bd475, and it still passes. Note: the old `_token_response` skipped the refresh cookie when it was falsy. The new one always sets it, which is equivalent for every core route because each one passes a token. |
| 10. Wizard slot | ✅ PASS | `AccountStep({externalProvisioningStep: ExternalStep = ExternalProvisioningStep})`: loading placeholder first, then the non-BYO branch uses the slot, then BYO shows the form. `SetupWizard` forwards it only at `account_connection`. `lib.ts` has `export *` for both modules. `AccountStep.test.tsx` and `SetupWizard.test.tsx` pass. |
| 11. Store an external connection | ✅ PASS | `provider_connection.py`: order is `get_adapter`, then `get_account(for_update=True)`, then `list_for_account` (ordered). Equal → same id; anything else → `ProviderConnectionConflictError`, which carries only the id and slug. 14 tests cover payload absence from caplog, `str` and `repr`, two rows, undecryptable rows, and lock ordering. |
| 12. One rule in the standard | ✅ PASS | `extension-architecture.md` no longer tells extensions to write through `ProviderAccountRepository`. It names `store_external_connection` (lines 128-139, 207, 246) and the "own authorised context" rule. Parent spec line 464 and contracts row 1557 are updated. The `scope.py` docstring matches the contracts table. |
| 13. Shared tenancy keeps households whole | ✅ PASS | The check runs after the 404 checks and before any write (`account_service.py:239-243`). Router maps it to 409 with a next step. `TestSharedTenancyAccept` covers row counts across all seven tables, invitation still PENDING, wizard still active, a writer-spy test, the not-sole member, wrong email → 404, and dedicated behaviour unchanged. The Family move line hides only when `provider_tenancy === "shared"`. |
| 14. Transactions | ✅ PASS | `test_extension_onboarding.py`: commit spy, rollback leaves zero rows in all five tables, `test_foreign_keys_are_enforced` (PRAGMA on). |
| 15. Compliance debt recorded | ✅ PASS (see Issue 4) | CD-021 was added in this PR (commit 0a25e6f) and lists COPPA. Priority is split: "P1 before any `invitation_only` deployment that onboards households the operator does not know; P2 for a single-family self-host". |
| 16. Standard matches the seams | ✅ PASS | The flush-only bullet, the slot (replacing "replaces that step in its own shell"), the shared-tenancy accept rule (line 257) and the reference-list entries (lines 415-419) are present, and the keywords are updated. |
| 17. Quality gate | ✅ PASS | All seven checks are green (table above). The generated diff is `registration_open` (commit 0a25e6f) plus the PR #44 resync in its own commit (1d73b55). I did not re-run codegen, to avoid touching source. |

### Standards Compliance

| Standard | Verdict | Notes |
|----------|---------|-------|
| backend-layered-architecture | ⚠️ | Routers call services only, and the new service imports only the provider registry. One exception: the Google `email_verified` check is business logic placed in the router callback (`routers/auth.py:88-94`) rather than in `AuthService`. Service-to-service calls (`AuthService` → `AccountService`, `AccountService` → `active_strategy`) are acceptable. |
| frontend-state-management | ✅ | Pages read config through `useAuthConfig`, Family uses `useEditionContext`, and no component imports from `src/api/`. |
| type-flow | ✅ | The hand-written `AuthConfig` is deleted and the generated `AuthConfigResponse` is used. The regenerated drift is isolated in its own commit. |
| quality-gate | ✅ | All green. |
| auth-strategy | ⚠️ | The policy, `session_response`, `_create_password_user` and `register_member` are all documented. The Google `email_verified` refusal (new `error=email_unverified` redirect, applied to every Google sign-in including known users) is **not** documented in `auth-strategy.md` or in `spec.md`; only CD-021 and the README trace mention it. |
| extension-architecture | ✅ | One rule for writes to core tables; the seams, slot and S6 rule are recorded. |
| compliance-debt (CD-020, CD-021) | ✅ / ⚠️ | CD-020 is untouched and accurate. CD-021 accurately describes the shipped behaviour (Google verified, Facebook and password not). Its priority wording differs from the spec's flat P1 (Issue 4). |

### Persona Reviews

**Architect.** The seams are small, generic and correctly layered. Flush-only service methods, a public `session_response`, a household-row `FOR UPDATE` lock in place of a missing unique constraint, and ordered `list_for_account` instead of the unordered `get` are all sound. There is one choke point for household creation, and `_create_password_user` removes duplicated logic. The weak points:
- The Google verification gate lives in the router and is absent from the governing standard.
- The S5 lock is proven only by a mock that checks call order and the shape of the SQL. Every DB-backed test in this branch runs on SQLite, which ignores `FOR UPDATE`. The brief calls `onboarding_db.py` "real Postgres fixtures"; it is SQLite with FKs on. The PostgreSQL concurrency claim is therefore reasoned, not tested.
- `HouseholdNotFoundError.__init__(account_id: object = None)` is loosely typed for a semver-stable contract.

**Product Manager.** For a self-hoster with defaults nothing visible changes except two copy additions: the Family "doesn't send an email" note, and a new Login error message that only appears on refusal. Under `invitation_only` the wording is consistent ("Sign-up is by invitation only"), gives a next step, and never promises an email. The `.env.example` note tells operators to claim the first account immediately, which is the right mitigation for the documented bootstrap race. Two product concerns:
- The Google `email_verified` refusal applies under the default `open` policy and to already-linked Google users. That is a deliberate but real behaviour change for self-hosters, and it isn't in the spec or the release-notes plan.
- The login page shows the "Invited? Create your account" link even when password auth is disabled, the same as today's "Sign up" link, which would lead an invited OAuth-only user to a form that returns 403.

**QA.** Coverage is unusually thorough: the policy × path matrix, bootstrap for both paths, ordering tests that patch writers to prove nothing is written before an error, caplog and `str`/`repr` leak checks, savepoint-race survival, the commit spy and a full rollback. Gaps found:
- No test on PostgreSQL for the lock or the savepoint path.
- No test that a known, already-linked Google user with a missing `email_verified` is refused. The router test patches `AuthService`, so the behaviour is implied, but the regression impact isn't pinned as intended.
- `.env.example` puts an inline `# ...` comment after the value on line 38. If an operator uncomments it and their env loader keeps inline comments (e.g. Railway raw variables, some `docker run --env-file` versions), `Settings()` fails at start-up. That failure is loud rather than silent, but avoidable.
- Criterion 1's "no edits to existing tests" is broken by the three `email_verified: True` mock additions. It is explainable but strictly a deviation.

### Issues Found

1. **Google `email_verified` refusal is a default-config behaviour change outside the spec, and not in the auth standard.**
   - What is wrong: every Google sign-in, including already-linked users, is refused unless `email_verified is True`. Existing test mocks had to be edited (criterion 1's literal allowance). The rule appears only in CD-021 and the README trace, not in `spec.md` or `product-knowledge/standards/auth-strategy.md`, and not in the rollout and release-notes section.
   - Where: `backend/app/routers/auth.py:88-94`; `backend/tests/test_auth_router.py:287,338,772`.
   - Severity: warning. The brief names it as a deliberate exception; document it in `auth-strategy.md` and the release notes.
2. **Verification logic in the router.**
   - What is wrong: the `email_verified` decision is business logic in the router rather than in `AuthService`, against the Service → Repository layering.
   - Where: `backend/app/routers/auth.py:88-94`.
   - Severity: note.
3. **The S5 concurrency guarantee is untested on PostgreSQL.**
   - What is wrong: all DB-backed tests in this branch use SQLite (`backend/tests/onboarding_db.py`), which ignores `SELECT ... FOR UPDATE`, and the brief's "real Postgres fixtures" description is inaccurate. The lock is verified only by query shape and call order, so the claim that "concurrent calls serialise" is not exercised.
   - Where: `backend/app/services/provider_connection.py:65`; `backend/tests/test_provider_connection_service.py:220-260`.
   - Severity: warning.
4. **CD-021 priority differs from the spec.**
   - What is wrong: the spec says flat P1. The shipped entry says P1 only for deployments that onboard unknown households, and P2 for a single-family self-host. Criterion 15 ("a P1 entry") is still met, but the downgrade isn't in the spec.
   - Where: `product-knowledge/compliance-debt.md:183`.
   - Severity: note.
5. **The `.env.example` line has an inline comment after the value.**
   - What is wrong: if the line is uncommented under a loader that doesn't strip inline comments, the value becomes invalid and start-up fails.
   - Where: `.env.example:38`.
   - Severity: note.
6. **The register link shows when password auth is disabled.**
   - What is wrong: "Invited? Create your account" (like today's "Sign up") is rendered even when `password_auth_enabled` is false, leading to a form that returns 403. This existed before the branch but is more visible with the new copy.
   - Where: `frontend/src/pages/LoginPage.tsx:148-167`.
   - Severity: note.
7. **`HouseholdNotFoundError` takes an `object` typed argument with a `None` default.**
   - What is wrong: the argument is loosely typed for an error that is part of a semver-stable contract.
   - Where: `backend/app/models/account.py:79`.
   - Severity: note.
8. **`decline_invitation` email comparison now normalised.**
   - What is wrong: a small unrequested behaviour fix bundled into the branch. It is harmless and consistent with `accept_invitation`.
   - Where: `backend/app/services/account_service.py:282`.
   - Severity: note.

### Overall Verdict

**PASS.** All 17 acceptance criteria are met, the full quality gate is green (pytest 1247 passed, Vitest 312 passed, ruff, Prettier, ESLint and tsc clean), and there are no blocking issues. Two warnings should be addressed before merge or soon after: document the Google `email_verified` refusal in `auth-strategy.md` and the release notes (Issue 1), and acknowledge or test the PostgreSQL-only lock guarantee (Issue 3).
