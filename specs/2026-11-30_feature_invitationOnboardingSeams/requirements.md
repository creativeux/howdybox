# Requirements — Invitation Onboarding Seams

## Goal

Add six small, generic seams to the core so that a deployment can onboard
households **by invitation**, and an extension can provision provider access
**outside the wizard**, without patching core files. Each seam is inert by
default: a self-hosted deployment behaves exactly as it does today.

**S2, S3, S5 and S6 are extension contracts with no in-tree caller.** Core
gains them so an extension can use them; nothing in core calls S3 or S5, core
reaches S2 only through its existing household creation, and S6 applies only
under shared tenancy. S1 is also useful to self-hosters on its own; S4 is a
frontend slot whose default is today's step.

This spec builds on `specs/2026-07-11_feature_openCoreManagedService/`
(extension protocol, provisioning strategies, provider tenancy, delegated
rows, the frontend library entry). A hosted edition of HowdyBox is on the
roadmap (v2.0); this spec covers only the generic contracts it, or any other
extension, would consume.

## Use cases the seams serve

1. **A self-hoster on a public URL.** They run HowdyBox for their own family
   and do not want strangers who find the site to create households.
2. **A deployment that onboards households by invitation.** People join
   because someone invited them, by password or OAuth.
3. **An extension that creates a household before anyone has signed up**, and
   then signs a person up straight into it, inside one database transaction
   the extension owns (household, member and the extension's own rows commit
   together or not at all).
4. **An extension that provisions provider access outside the wizard** and
   must store the household's `provider_account` row without importing a core
   repository, as the extension standard requires.
5. **A consuming frontend that brings its own account-connection step** for a
   non-BYO provisioning strategy, instead of the neutral polling step.
6. **Shared provider tenancy**, where a household's delegated row and the
   provider objects recorded for it belong to that household and cannot be
   merged into another one.

## Current state (checked against the code, `main` at 58f2baf)

- `POST /auth/register` and the OAuth callback always create a user. With no
  pending invitation for the email, `AuthService._link_user_to_account`
  creates a new household (`services/auth.py:47-62`). There is no setting to
  close sign-up. `AuthConfigResponse` has `password_auth_enabled` and
  `oauth_providers` only (`models/user.py:145-147`).
- Households are created in two places: `AccountService
  .create_account_for_user` and, directly through the repository,
  `_link_user_to_account`. Neither creates a household without a member.
  `AccountService.fulfill_pending_invitation` has no caller outside its tests.
- `AuthService` can only register a user into a **new** household or the
  household of a pending invitation, and `register_with_refresh` commits
  (`services/auth.py:170-177`). The cookie-setting response is a private
  router helper, `_token_response(token, refresh)` (`routers/auth.py:65-72`).
- `AccountStep` renders `ExternalProvisioningStep` for every non-BYO strategy
  (`pages/wizard/AccountStep.tsx:46-47`). `SetupWizard` takes no props
  (`pages/SetupWizard.tsx:21`).
- The only code that writes a `provider_account` row is the wizard's BYO
  connect step, which overwrites an existing row (`services/wizard.py:476-491`).
  An extension has no service to call. `extension-architecture.md` says both
  "writes to core tables go through core services" (lines 119-121) and "store
  it through `ProviderAccountRepository`" (lines 173-177 and 207-212); the
  parent spec says the latter too (line ~463). There is no unique constraint
  on `provider_account (account_id, provider)`, `account_id` is not a foreign
  key, and `ProviderAccountRepository.get` returns an unordered `.first()`.
- `accept_invitation` moves every provider row, phone and per-DID row of a
  sole member's household into the inviting household, then deletes the old
  household (`services/account_service.py:220-236`,
  `repositories/account.py:163-200`), under any tenancy.
- The `app/repositories/voipms/scope.py` module docstring calls its types
  "adapter-private", while the contracts table lists `VoipMsScope` and
  `DidFees` as stable extension contracts.

## Gaps this spec closes

1. No way to close open sign-up (password and OAuth) while keeping
   invitations, and a fresh install's first sign-up, working.
2. No service to create a household with no members inside a caller-owned
   transaction, and two code paths that create households.
3. No service to register a person straight into a given household inside a
   caller-owned transaction, and no public way to issue core's session
   cookies.
4. No frontend slot for the wizard's external-provisioning step.
5. No service-layer write path for a provider connection created outside the
   wizard, and a standard (and parent spec) that contradict themselves.
6. Under shared tenancy, accepting an invitation as a sole member merges or
   deletes a household whose provider objects cannot move.

## Success criteria

Each criterion is testable; the spec names the test file for each.

1. **Default is unchanged.** With no new environment variable set,
   `Settings().registration_policy` is `open`, `GET /auth/config` returns
   `registration_open: true`, and every existing backend and frontend test
   passes without edits other than the `session_response` refactor and the
   removal of the dead `fulfill_pending_invitation` tests.
2. **End to end, by invitation.** With `REGISTRATION_POLICY=invitation_only`
   and at least one user: a stranger cannot get in by password (403) or by
   OAuth (redirect to `error=registration_closed`, no rows); a household
   member invites an address from the Family page; that person registers with
   that address, by password or OAuth, and lands in the inviting household.
3. **Bootstrap.** On an install with zero users, the first registration
   succeeds under `invitation_only` and creates a household;
   `registration_open` is true until then.
4. **Closed password sign-up.** Under `invitation_only`, `POST
   /auth/register` for an uninvited email returns **403** `{"detail":
   "Sign-up is by invitation only. Use the email address you were invited
   with."}` and writes nothing, whether or not
   the email is registered. An invited, already-registered email gets 409.
   The 403 counts toward the 5/minute limit.
5. **One choke point.** Reaching household creation for a new user under
   `invitation_only` (not bootstrap, no invitation) raises
   `RegistrationClosedError` from `_link_user_to_account`, whatever the path.
   An invalid `REGISTRATION_POLICY` value fails start-up.
6. **Frontend follows the policy.** When `registration_open` is false, the
   login page shows "Invited? Create your account" instead of "Sign up", and
   the register page shows the invitation-only notice and keeps the form. If
   `/auth/config` fails, the login page renders as open. The login page has a
   `registration_closed` message; the register page shows a 403's detail.
   No copy mentions email delivery.
   The pages read `registration_open` from the generated
   `AuthConfigResponse`; the hand-written `AuthConfig` interface in
   `api/auth.ts` is deleted.
7. **One way to create a household.** `AccountService.create_household(name)`
   flushes an `Account` with no membership and does not commit; a blank or
   over-long name raises `ValueError`. `create_account_for_user` and new-user
   sign-up both go through it.
8. **Register into a household.** `AuthService.register_member(account_id,
   email, password, name)` flushes a user, one membership and a refresh token,
   and does not commit. Errors, in this order and before any write:
   password auth disabled → `PasswordAuthDisabledError`; invalid
   input → pydantic `ValidationError` (a `ValueError`); unknown household →
   `HouseholdNotFoundError`; existing email → `EmailAlreadyRegisteredError`.
   A duplicate-email race rolls back only its savepoint, so the caller's
   earlier writes survive. Password-user creation exists once, shared with
   `_register`. Neither path logs an email address.
9. **Public session response.** `session_response(user_id, refresh_token)`
   returns a body and Set-Cookie headers identical to core's auth routes,
   which use it; a snapshot taken before the refactor still matches.
10. **Wizard slot.** `SetupWizard` and `AccountStep` accept an optional
    `externalProvisioningStep`. With none, rendering is unchanged. When
    supplied, it renders instead of `ExternalProvisioningStep` for a non-BYO
    strategy at `account_connection` only; BYO still shows the form; the
    loading placeholder still shows while the edition loads. The props types
    are exported from `src/lib.ts`.
11. **Store an external connection.**
    `ProviderConnectionService.store_external_connection(account_id, provider,
    credential_payload, *, provider_native_id="")` flushes a new row and
    returns its id without committing. An equal repeat (payload byte for byte
    and native id) returns the same id and writes nothing. Anything else
    already stored for the pair, including two rows, raises
    `ProviderConnectionConflictError` and changes nothing. Unknown provider →
    `ProviderAccessUnavailableError`; unknown household →
    `HouseholdNotFoundError`. The payload is never in logs, `str(exc)` or
    `repr(exc)`.
12. **One rule in the standard.** `extension-architecture.md` and the parent
    spec state one rule for extension writes to core tables (core services
    only), name `store_external_connection` for `provider_account`, and say
    callers take `account_id` from their own authorised context. The
    `scope.py` docstring agrees with the contracts table.
13. **Shared tenancy keeps households whole.** Under a `SHARED` strategy,
    accepting an invitation as the sole member of one's household returns
    **409** (`HouseholdTransferNotSupportedError`) with a next step in the
    detail, and every row count is unchanged. A wrong email is still 404. A
    non-sole member is accepted as today. `DEDICATED` behaviour, and the
    Family page self-hosters see, are unchanged.
14. **Transactions.** A commit spy shows S2, S3 and S5 never commit. Running
    S2, S3 and S5 in one session and then failing leaves zero rows in
    `account`, `user`, `account_membership`, `refresh_token` and
    `provider_account`. These tests run with SQLite foreign keys on.
15. **Compliance debt recorded.** `compliance-debt.md` has a P1 entry
    (COPPA) for unverified invitation emails, added in the first PR.
16. **Standard matches the seams.** `extension-architecture.md` names the
    flush-only seams, the wizard slot (replacing "replaces that step in its
    own shell"), the shared-tenancy accept rule and the new modules in its
    reference list.
17. **Quality gate.** Ruff check and format, pytest, Prettier, ESLint,
    typecheck and Vitest pass, and regenerated API types differ only by
    `registration_open`, plus a resync of pre-existing drift from PR #44
    (`VoipMsDIDInfo.reseller_account`, a `VoipMsSubAccount` docstring) in
    its own commit.

## Non-goals (each needs its own later spec)

- **Household access gate** — suspend a household so its members get a
  generic 403 on household routes.
- **Password reset and change** — the core has none (CD-013).
- **Email verification for invitations** — today whoever registers with an
  invited address joins that household; ownership of the address is not
  proven.
- Sending invitation emails; a unique constraint on `provider_account
  (account_id, provider)`; per-tenant rate limiting; forwarded-header trust.
