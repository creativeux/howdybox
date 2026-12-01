# Spec — Invitation Onboarding Seams

**Status**: Draft, revised after persona review (2026-11-30).
**Depends on**: `specs/2026-07-11_feature_openCoreManagedService/` (WS2
extension protocol, WS3 provisioning strategies and `ProviderTenancy`, WS4
edition and `src/lib.ts`, WS6 delegated rows). Code references are to
`main` at 58f2baf (after PRs #40 and #41).
**Requirements**: [`requirements.md`](requirements.md).

Six seams, S1–S6. Each is generic, has its own tests, and is **inert by
default**: with no new setting and no extension installed, a self-hosted
deployment behaves exactly as today.

- S1 is a setting that defaults to `open`, and it is useful on its own to a
  self-hoster.
- **S2, S3, S5 and S6 are extension contracts with no in-tree caller.** S2,
  S3 and S5 are service methods no core route calls; S6 applies only under
  `SHARED` tenancy, which no in-tree strategy declares.
- S4's prop defaults to the current step.

| Seam | What | Layer |
|---|---|---|
| S1 | Registration policy (`open` / `invitation_only`) | config, auth service + router, auth config API, login and register pages |
| S2 | `AccountService.create_household(name)` | service |
| S3 | `AuthService.register_member(...)` + public `session_response(...)` | service, router helper |
| S4 | `externalProvisioningStep` slot on `SetupWizard` / `AccountStep` | frontend |
| S5 | `ProviderConnectionService.store_external_connection(...)` + standard fix | service, standards, docstring |
| S6 | Shared tenancy: a sole member never moves or deletes a household (409) | service, router, Family page |

---

## S1 — Registration policy

### Motivation

- **Self-host.** Someone runs HowdyBox on a public URL for their own family.
  Today any stranger who finds it can register and get a household. With
  `invitation_only`, only people a household member invited can sign up.
- **Extensions.** A deployment that onboards households by invitation needs
  the same switch, for both the password form and OAuth sign-in.

### Interface and config

```python
# app/models/user.py
class RegistrationPolicy(StrEnum):
    OPEN = "open"
    INVITATION_ONLY = "invitation_only"

class RegistrationClosedError(Exception):
    """Sign-up refused: the deployment registers by invitation only."""

class AuthConfigResponse(BaseModel):
    password_auth_enabled: bool
    oauth_providers: list[str]
    registration_open: bool          # new

# app/config.py
class Settings(BaseSettings):
    # env REGISTRATION_POLICY: "open" (default) | "invitation_only".
    # Any other value fails start-up (pydantic enum validation).
    registration_policy: RegistrationPolicy = RegistrationPolicy.OPEN

# app/repositories/user.py
def has_any_user(self, excluding: uuid.UUID | None = None) -> bool: ...
# SELECT 1 FROM user [WHERE id != :excluding] LIMIT 1
```

`AuthService` gains one internal check:

```python
def _registration_allowed(
    self, email: str, *, new_user_id: uuid.UUID | None = None
) -> bool:
    """True when the policy is OPEN, or no user other than ``new_user_id``
    exists (bootstrap), or a pending invitation exists for the normalized
    email."""
```

### Behaviour

- **Bootstrap.** When no user exists other than the one being created,
  registration is allowed whatever the policy, so the first person on a fresh
  `invitation_only` install can sign up and create the first household. After
  that, the policy applies. The test is `has_any_user(excluding=new_user_id)`:
  at the choke point the new user row has already been flushed
  (`UserRepository.create` / `create_with_password` flush), so a plain "any
  user?" would always be true and would refuse the first sign-up. The early
  check runs before the insert and passes no id.
- **Accepted limit: simultaneous first sign-ups.** Two sign-ups racing on an
  empty `invitation_only` install can both pass the bootstrap test and create
  two households, the same outcome `open` mode always allows. It can only
  happen on an empty install, so it is documented rather than guarded.
- **Two checks, one rule.**
  1. *Early check* in `_register`, before the existing-email check. Under
     `INVITATION_ONLY`, if `_registration_allowed` is false,
     `RegistrationClosedError` is raised and nothing is written. Because it
     runs first, an uninvited caller gets the same 403 whether or not the
     address is registered.
  2. *Choke point* in the `else` branch of `_link_user_to_account`
     (`services/auth.py:58`), the only place core creates a household for a
     new user: if the policy is `INVITATION_ONLY` and
     `has_any_user(excluding=user_id)` is true, raise
     `RegistrationClosedError` (this branch has no invitation, so only
     bootstrap can allow it; persona review 2026-11-30). Any present or future
     sign-up path that reaches it is covered. The user row flushed just
     before is never committed: the composite methods commit only after it,
     and the request session is closed without a commit.
- **`POST /auth/register`.** Order: `password_auth_enabled` (403, unchanged)
  → policy (403 `{"detail": "Sign-up is by invitation only. Use the email
  address you were invited with."}`) →
  existing email (409, unchanged). The 403 counts toward the existing
  5/minute limit (the limiter runs before the handler). With a pending
  invitation, registration continues as today: `_link_user_to_account` joins
  the inviting household and fulfils the invitation.
- **OAuth callback.** `_authenticate` steps 1 (known OAuth link) and 2
  (existing user by email, including the `email_taken` refusal at
  `services/auth.py:88-89`) are unchanged, so existing users sign in as
  today. A new user reaches the choke point. The callback
  (`routers/auth.py:132`) gains:

  ```python
  except RegistrationClosedError:
      return RedirectResponse(f"{settings.frontend_url}/login?error=registration_closed")
  ```

  No `user`, `oauth_account` or `auth_code` row is committed.
- **`GET /auth/config`** returns `registration_open`: true when the policy is
  `open` or no user exists yet. It is reported independently of
  `password_auth_enabled`; with password auth off and `invitation_only`, the
  response says both (`password_auth_enabled: false, registration_open:
  false`).
- **Frontend types (type-flow).** `fetchAuthConfig`
  (`frontend/src/api/auth.ts`) is retyped to return the generated
  `AuthConfigResponse` (a type-only import from `src/api/generated/models`),
  and the hand-written `AuthConfig` interface (`api/auth.ts:14-17`) is
  deleted. It is not exported from `src/lib.ts`, so no contract changes.
  `useAuthConfig`, `LoginPage` and `RegisterPage` read `registration_open`
  from the generated type; no hand-written mirror gains the field.
- **Frontend pages** (through `useAuthConfig`). Core sends no email, so copy
  never says "check your email".
  - `LoginPage`: when `registration_open` is false, replace "Don't have an
    account? Sign up" with "Invited? Create your account" (same `/register`
    link). Add `registration_closed: "Sign-up is by invitation only. Ask a
    household member to invite the email address you sign in with, then try
    again."` to
    `ERROR_MESSAGES`. While the config is loading, or if it fails to load,
    render as open (today's page).
  - `RegisterPage`: when `registration_open` is false, show above the form:
    "Sign-up is by invitation only. Use the email address a household member
    invited." The form stays, because invited people sign up
    here. A 403 shows the API's `detail`.
- **`.env.example`** gains, in the deployment block (wording from the
  persona review):

  ```
  # REGISTRATION_POLICY=open   # or invitation_only: only invited email addresses can sign up.
  #   The first account can always be created, so create yours right after deploying.
  #   Invitations are not emailed, and email ownership is not verified (CD-021).
  ```
- **Family page** invite help text adds: "HowdyBox doesn't send an email, so
  let them know yourself."

- **Google requires a verified address (added after review of PR #46).**
  The Google callback is refused unless `userinfo.email_verified` is literally
  `true`, redirecting to `/login?error=email_unverified` before `oauth_login`
  runs. Under `invitation_only` an invitation is the only way in, so an
  unverified copy of an invited address must not claim it. This applies under
  every policy and to already-linked Google users too: it is the one
  deliberate change to default behaviour, recorded in CD-021 and
  `auth-strategy.md`. Facebook reports no equivalent flag.

### Edge cases (documented, pinned by tests)

- **Invited and already registered → 409; uninvited → 403.** Under
  `invitation_only`, an address with a pending invitation passes the policy
  and then hits the existing-email 409. This reveals that an invited address
  is registered, to someone who already knows the invitation exists. `open`
  mode already reveals registered addresses through the 409. Accepted.
- **OAuth `email_taken` before policy.** An OAuth sign-in for an address that
  registered with a password still redirects with `email_taken` under either
  policy, because step 2 runs before the choke point. Same reasoning;
  accepted.
- The invitation lookup uses the normalized email. Only `PENDING`
  invitations count.
- Switching a running deployment to `invitation_only` affects only new
  sign-ups.
- `register_member` (S3) does not reach the choke point and is not subject to
  the policy: the extension calling it has already decided the person may
  join.

### Tests

- `tests/test_auth_service.py`: each policy × (password register with and
  without an invitation, OAuth new email with and without an invitation,
  OAuth known user, password login); bootstrap: under `invitation_only` on an
  empty database the first **password** sign-up succeeds and the second is
  refused, and separately the first **OAuth** sign-up succeeds and the second
  is refused (both paths reach the choke point with the new row already
  flushed); `has_any_user(excluding=...)` ignores the excluded id; the choke
  point raises when `_link_user_to_account` is reached without an invitation
  (called directly, early check bypassed); nothing committed on refusal.
- `tests/test_auth_router.py`: 403 body and no rows; 403 (not 409) for a
  registered, uninvited address; 409 for a registered, invited address; 409
  unchanged under `open`; the 403 consumes the rate limit (sixth request in a
  minute → 429); `GET /auth/config` per policy, including bootstrap and
  `password_auth_enabled=false`; default is `open`.
- `tests/test_auth_autolink.py`: callback redirects to
  `error=registration_closed` and leaves no `user`, `oauth_account` or
  `auth_code` row; existing OAuth user unaffected; password-registered
  address still gets `email_taken`.
- `tests/test_config.py` (new) or `test_edition.py`: an invalid
  `REGISTRATION_POLICY` raises at `Settings()` construction.
- `frontend/src/pages/LoginPage.test.tsx` (new): prompt per
  `registration_open`; renders as open when `/auth/config` fails;
  `registration_closed` message.
- `frontend/src/pages/RegisterPage.test.tsx` (new): notice only when closed;
  form present in both cases; a 403 response shows its `detail`.
- `frontend/src/hooks/useAuthConfig.test.ts`: the hook's data carries
  `registration_open` as returned by the mocked `/auth/config`; `pnpm run
  typecheck` fails if `api/auth.ts` declares its own `AuthConfig` again (no
  such symbol remains to import).

### Standards touched

`auth-strategy.md` (login flows gain the policy step, bootstrap rule and
config field; File Map gains `app/auth_session.py`), `type-flow.md` (the
field reaches the frontend only through the generated type; the hand-written
`AuthConfig` mirror is deleted),
`frontend-state-management.md` (read through `useAuthConfig` only).

---

## S2 — Create an empty household

### Motivation

An extension that onboards a household before anyone has signed up needs to
create the household first and add members later, in a transaction it owns.

### Interface

```python
# app/services/account_service.py
def create_household(self, name: str) -> Account:
    """Create a household with no members. Flushes; does NOT commit — the
    caller owns the transaction."""

def create_account_for_user(self, user_id: uuid.UUID, name: str) -> Account:
    """Unchanged signature; now create_household(name) + one membership."""
```

- `name` is stripped; it must then be 1–100 characters, else `ValueError`.
- **One way to create a household.** `create_account_for_user` is rebuilt on
  `create_household`, and `AuthService._link_user_to_account` calls
  `AccountService.create_account_for_user` instead of
  `AccountRepository.create_account` directly. The default household name
  (`"<local part>'s Household"`) is unchanged; a local part long enough to
  exceed 100 characters is truncated to fit, so a valid email never fails.
- **Dead code removed.** `AccountService.fulfill_pending_invitation` has no
  caller in `app/` (grep at 58f2baf: only `tests/test_account_service.py:159,
  165`). It duplicates `_link_user_to_account` and is removed with its two
  tests.
- No API route.

### Audit: code that assumes a household has a member

Checked at 58f2baf. Every household-scoped route resolves the account from
the caller's membership, so an empty household is unreachable from core:

| Code path | Behaviour with an empty household |
|---|---|
| `dependencies.get_current_account_id` | resolves from the caller's membership; nobody has one in the empty household |
| `AuthService.get_user_profile` | starts from the user; unaffected |
| `AccountService.get_members` / `get_invitations` | return `[]`; only reachable through a member |
| `AccountService.invite_member` | its `account_id` comes from the caller's membership |
| `accept_invitation` / `remove_member` | count members of the **caller's** household |
| `AccountRepository.delete_account` | only called from `accept_invitation` for the caller's old household |

The implementation PR re-runs this audit and records the result.

### Edge cases

- Core never cleans up an empty household. Whoever created it owns its
  lifecycle.

### Tests

`tests/test_account_service.py`: no membership created; commit-spy (below)
shows no commit; blank, whitespace-only and 101-character names raise
`ValueError`; `create_account_for_user` still creates household + member;
a very long email local part still registers. `tests/test_household_router.py`:
another user's `GET /api/account/members` never lists it.

### Standards touched

`extension-architecture.md` (flush-only service seams).

---

## S3 — Register a person into a household, and issue a session

### Motivation

To complete an invitation-style sign-up of its own, an extension must create
the user and their membership in the same transaction as its own rows, then
return the same session cookies core's login returns, without copying core's
cookie code.

### Interface

```python
# app/services/auth.py
def register_member(
    self, account_id: uuid.UUID, email: str, password: str, name: str
) -> tuple[User, str]:
    """Create a password user as a member of an existing household, plus a
    refresh token. Flushes; does NOT commit. Not subject to the registration
    policy. Returns (user, raw_refresh_token). account_id comes from the
    caller's own authorised context, never from request input."""

def _create_password_user(self, email: str, password: str, name: str) -> User:
    """Shared by _register and register_member: normalize the email, reject an
    existing one, hash, insert inside session.begin_nested(), and map an
    IntegrityError to EmailAlreadyRegisteredError."""

# app/models/account.py
class HouseholdNotFoundError(Exception):
    """No household with the given id."""

# app/auth_session.py  (new, public; replaces the router's _token_response)
def session_response(user_id: uuid.UUID, refresh_token: str) -> JSONResponse:
    """The JSON body and httpOnly cookies core's own login returns: creates
    the access token for user_id and sets both cookies."""
```

### Behaviour

Check order, each before any write, pinned by tests:

0. Password auth: `PASSWORD_AUTH_ENABLED=false` → `PasswordAuthDisabledError`
   (`app/models/user.py`; a password user could never sign in). Added by the
   persona review.
1. Input: build a `RegisterRequest(email=..., password=..., name=...)`. An
   invalid email, a password under 8 or over 72 characters, or one with
   fewer than three distinct characters raises pydantic `ValidationError`
   (an instance of `ValueError`).
2. Household: unknown `account_id` → `HouseholdNotFoundError`. This comes
   before the email check, so an unknown household with an existing email
   raises `HouseholdNotFoundError`.
3. `_create_password_user`: existing email → `EmailAlreadyRegisteredError`.
   The insert runs in `session.begin_nested()`. If a concurrent request wins
   the race, the unique index raises `IntegrityError` on flush; only the
   savepoint rolls back, and the caller's earlier writes in the same session
   (for example an S2 household) survive for the caller to decide on.
4. Membership in `account_id`, then a refresh token. Both flushed.

- `_register` uses `_create_password_user` too, so normalize / check / hash /
  `IntegrityError` logic exists once.
- **No email in logs.** `_create_password_user` logs no email address. The
  current `_register` log lines that include the address
  (`services/auth.py:109, 113, 122`) are replaced: the attempt log is
  dropped, the "already exists" warning logs the existing user's id only,
  and the `IntegrityError` warning logs neither the address nor the
  exception text (which can echo the address).
- It does not read, fulfil or cancel `account_invitation` rows.
- Core's `/auth/register`, `/auth/login`, `/auth/token` and `/auth/refresh`
  switch to `session_response(id, raw)`. Responses are unchanged, which a
  Set-Cookie snapshot taken before the refactor proves.
- SQLite note: savepoints under pysqlite need SQLAlchemy's documented
  `begin`-event workaround in the test engine; the fixture for these tests
  installs it. PostgreSQL needs nothing.

### Edge cases

- A pending invitation for the same email in another household stays
  pending. If the person later accepts it, the normal accept rules apply,
  including S6 under shared tenancy.

### Tests

- `tests/test_auth_service.py`: user, membership and refresh token flushed,
  no commit; unknown household (with and without an existing email) →
  `HouseholdNotFoundError`; existing email → `EmailAlreadyRegisteredError`;
  weak password → `ValidationError` and `isinstance(exc, ValueError)`;
  invalid email → `ValidationError`; 73-character password →
  `ValidationError`; race: patch `UserRepository.get_by_email` to return
  `None` for an existing address → `EmailAlreadyRegisteredError`, and a
  household created earlier in the session is still present; works under
  `invitation_only`; invitation rows untouched; `_register` behaviour
  unchanged; for both `register_member` and `_register`, success, existing
  email and the race leave no email address in `caplog`.
- `tests/test_auth_router.py`: Set-Cookie headers (names, flags, paths,
  max-age) and body from `/auth/login`, `/auth/register`, `/auth/token` and
  `/auth/refresh` match a snapshot recorded before the refactor;
  `session_response` produces the same headers.

### Standards touched

`auth-strategy.md` (`session_response` is the one way to build a session
response), `extension-architecture.md` (flush-only seams).

---

## S4 — Wizard slot for the external-provisioning step (frontend)

### Motivation

A consuming frontend whose provisioning strategy is not BYO may need its own
account-connection step rather than the neutral polling step. Today it would
have to copy `SetupWizard`.

### Interface

One substitution mechanism, at the place core already branches
(`AccountStep.tsx:46-47`):

```tsx
// pages/wizard/AccountStep.tsx
export interface AccountStepProps {
  /** Rendered instead of ExternalProvisioningStep when the strategy is not
   *  byo_credentials. Default: ExternalProvisioningStep. */
  externalProvisioningStep?: ComponentType;
}
export function AccountStep(props: AccountStepProps)

// pages/SetupWizard.tsx
export interface SetupWizardProps {
  externalProvisioningStep?: ComponentType;   // passed through to AccountStep
}
export function SetupWizard(props: SetupWizardProps)
```

- `src/lib.ts` already has `export * from` both modules, which exports the
  two interfaces; no new export line is needed.
- The OSS app (`App.tsx`) passes nothing.
- The supplied component takes no props and reads wizard state through the
  exported hooks (`useWizard`, `useEditionContext`).

### Edge cases

- While the edition is loading, the loading placeholder renders even when a
  component is supplied.
- For `byo_credentials` the credentials form renders even when a component is
  supplied.

### Tests

- `frontend/src/pages/wizard/AccountStep.test.tsx`: default unchanged; a
  supplied component renders for a non-BYO strategy and
  `ExternalProvisioningStep` does not; BYO renders the form with a component
  supplied; placeholder while loading with a component supplied.
- `frontend/src/pages/SetupWizard.test.tsx` (new): the component reaches
  `AccountStep` and renders only at `account_connection`.

### Standards touched

`extension-architecture.md` (frontend section names the slot),
`frontend-state-management.md`.

---

## S5 — Store an externally provisioned provider connection

### Motivation

An extension that provisions provider access outside the wizard must store
the household's `provider_account` row. The extension standard says writes to
core tables go through core services, but no service offers this write.

### Interface

```python
# app/models/provider.py
class ProviderConnectionConflictError(Exception):
    """A different connection is already stored for (account_id, provider)."""

# app/services/provider_connection.py  (new)

class ProviderConnectionService:
    def __init__(self, session: Session) -> None: ...

    def store_external_connection(
        self,
        account_id: uuid.UUID,
        provider: str,
        credential_payload: str,
        *,
        provider_native_id: str = "",
    ) -> uuid.UUID:
        """Encrypt and store a provider_account row for a household whose
        provider access was set up outside the wizard. Flushes; the caller
        commits. Idempotent: if exactly one row exists for (account_id,
        provider), its decrypted payload equals credential_payload byte for
        byte and its provider_native_id is equal, return its id and write
        nothing. Any other existing row(s) for the pair raise
        ProviderConnectionConflictError; nothing is overwritten."""
```

### Behaviour

Checks, in order, before any write:

1. `provider` names a registered adapter (`app.providers.registry
   .get_adapter`), else `ProviderAccessUnavailableError`. This is the first
   service to import the provider registry; that is deliberate (the registry
   is provider-neutral and the architecture test allows it).
2. The household exists, else `HouseholdNotFoundError` (S3's error). The
   household row is read with `SELECT ... FOR UPDATE`
   (`AccountRepository.get_account(..., for_update=True)`), so concurrent
   calls for one household serialise until the caller's transaction ends.
   `provider_account.account_id` is not a foreign key, so nothing else would
   stop a row for a household that does not exist.
3. Existing rows for the pair, read with a new
   `ProviderAccountRepository.list_for_account(account_id, provider)` (never the
   unordered `get`): none → create; exactly one, equal → return its
   id; otherwise (different payload or native id, undecryptable, or more than
   one row) → conflict.

- The payload is opaque to the service: encrypted with
  `app.encryption.encrypt` and passed to `ProviderAccountRepository.create`.
  The service imports nothing provider-specific, so the architecture test
  stays green.
- The payload and the decrypted blob never appear in logs, in `str(exc)` or
  in `repr(exc)`. Errors carry the account id and provider slug only.
- **Callers derive `account_id` from their own authorised context** (the
  household they just created, or the authenticated member's household),
  never from request input.

### Limits and differences, stated plainly

- **No unique constraint** on `provider_account (account_id, provider)`. The
  household row lock (step 2) is what makes concurrent calls safe on
  PostgreSQL: the second caller waits, then sees the first row (equal →
  same id; different → conflict). SQLite ignores the lock. Adding the
  constraint needs a data check on existing deployments and is left to a
  later spec.
- **How two rows can already exist.** Under `DEDICATED` tenancy, a sole
  member accepting an invitation moves their provider rows into the inviting
  household (`repositories/account.py:170-179`), which may already have one
  for the same provider. `ProviderAccountRepository.get` then returns an
  unordered `.first()`. S5 refuses such a household rather than guess.
  Recovery: whoever runs the deployment removes the stale row by hand (no core tool
  exists); the household's phones keep their own `provider_account_id`. S6
  removes this cause under `SHARED` tenancy.
- **The wizard overwrites; S5 does not.** The BYO connect step updates an
  existing row when a parent re-enters credentials
  (`services/wizard.py:480-485`). That is a person correcting their own
  credentials. An extension write that finds a different row is more likely
  a bug, so S5 refuses instead of silently replacing it.
- Equality is byte-exact, so payload builders must be deterministic.
  `delegated_credentials_payload(resolver, scope)` is (a pydantic
  `model_dump_json`: fixed field order, compact, no timestamps); its
  docstring says so and a test pins it.

### Standard, docstring and parent-spec fixes

`product-knowledge/standards/extension-architecture.md` states one rule:

- Lines 119-121 stay the rule: extension writes to core tables go through
  core services; an extension never imports a core repository to write.
- Lines 173-177 (a non-BYO strategy "writes the `provider_account` row
  through core's `ProviderAccountRepository`") become: it stores the row with
  `ProviderConnectionService.store_external_connection(...)` using an
  `account_id` from its own authorised context, commits, then calls
  `complete_account_connection`.
- Lines 207-212 (store a delegated row "through `ProviderAccountRepository`")
  become: build the payload with `delegated_credentials_payload(resolver,
  scope)` **inside the extension's own provider repository** (never in a
  service, since services do not import provider types), and store it with
  `store_external_connection`.
- The worked example near line 345 gains the `store_external_connection`
  call before `complete_account_connection`.
- FK wording: line 70 is clarified to cover core's own per-DID tables
  ("core's per-DID tables carry `account_id` as a plain column"); the
  database section's rule that extension tables may hold foreign keys into
  core tables stays.

Edits for the other seams, in the same standard:

- **S2/S3, database contract section** (after lines 119-121), new bullet:
  "Core services that an extension calls inside its own transaction flush
  only and never commit: `AccountService.create_household`,
  `AuthService.register_member` and
  `ProviderConnectionService.store_external_connection`. The extension
  commits once, after its own rows. Every `account_id` passed to them comes
  from the extension's own authorised context, never from request input.
  `register_member` is not subject to the registration policy: the
  extension has already decided the person may join. Issue the session with `app.auth_session.session_response`; never
  set auth cookies yourself."
- **S4, frontend section, lines 266-268.** Replace "A managed app replaces
  that step in its own shell." with: "A consuming app replaces only the
  non-BYO branch, by passing `externalProvisioningStep` to `SetupWizard`
  (forwarded to `AccountStep`). The BYO form and the loading placeholder are
  never replaced. Do not copy `SetupWizard` or `AccountStep`."
- **S6, shared-tenancy section** (after the delegated-row bullets), new
  bullet: "Under `SHARED` tenancy a household is never merged into another:
  a sole member accepting an invitation gets
  `HouseholdTransferNotSupportedError` (409) and nothing moves or is
  deleted. Extension rows keyed to a household can rely on it outliving
  that path."
- **Reference implementation** list gains:
  `backend/app/services/provider_connection.py` (S5);
  `backend/app/auth_session.py` (S3); `backend/app/services/auth.py`
  (`register_member`, registration policy) and
  `backend/app/services/account_service.py` (`create_household`, S6 check);
  `backend/tests/test_extension_onboarding.py` (flush-only and rollback);
  `frontend/src/pages/wizard/AccountStep.tsx` (the slot).
- **Keywords** front matter gains `registration_policy, invitation_only,
  create_household, register_member, session_response,
  store_external_connection, externalProvisioningStep`.

`app/repositories/voipms/scope.py` module docstring: replace
"adapter-private" with: `VoipMsScope` and `DidFees` are stable extension
contracts (an extension builds them in its own provider repository to write a
delegated row); `VoipMsAccess` stays adapter-private; no core service or
router sees any of them.

Parent spec `specs/2026-07-11_feature_openCoreManagedService/spec.md`:

- line ~463 ("writes the `provider_account` row through core's
  `ProviderAccountRepository`") → "stores the `provider_account` row with
  `ProviderConnectionService.store_external_connection` (this spec, S5)";
- contracts row ~1553 ("`ProviderAccountRepository` write path + …
  credentials") → "`VoipMsDirectCredentials` / `VoipMsDelegatedCredentials` +
  `delegated_credentials_payload`"; the write path moves to the S5 row. This
  lands before the contract-anchoring tag, so no promise is broken.

### Tests

`tests/test_provider_connection_service.py` (new): creates and flushes one
row, no commit; equal repeat returns the same id and adds no row; different
payload → conflict, row unchanged; different `provider_native_id` →
conflict; two pre-existing rows → conflict; undecryptable row → conflict;
unknown provider → error, no row; unknown household →
`HouseholdNotFoundError`, no row; the payload string is absent from `caplog`,
`str(exc)` and `repr(exc)` in every error case.
`tests/test_voipms_credentials.py`: `delegated_credentials_payload` is
byte-identical across calls and across equal `VoipMsScope` instances.
`tests/test_architecture.py`: passes unchanged.

### Standards touched

`extension-architecture.md` (amended as above, including the S2/S3, S4 and
S6 edits), `backend-layered-architecture.md` (no text change).

---

## S6 — Shared tenancy: a sole member never moves or deletes a household

### Motivation

Under shared provider tenancy, a household's delegated row and the provider
objects recorded for it belong to that household. They cannot be merged into
another household, and the household cannot simply be deleted: an extension
may hold rows keyed to it. Today `accept_invitation` does both for a sole
member.

### Interface

```python
# app/models/account.py
class HouseholdTransferNotSupportedError(Exception):
    """Under shared tenancy a sole member cannot leave their household by
    accepting an invitation."""
```

### Behaviour

In `AccountService.accept_invitation`, after the existing invitation and
email checks (their 404s unchanged, so a wrong email is still 404) and before
any write:

- If `active_strategy().provider_tenancy is ProviderTenancy.SHARED` and the
  user is the sole member of their current household, raise
  `HouseholdTransferNotSupportedError`.
- `POST /api/account/invitations/{id}/accept` maps it to **409** with a
  detail that gives a next step, for example: "You're the only member of
  your current household, so you can't leave it to join another. Invite
  someone else to your household first, or decline this invitation." The
  contract is the status code and the error type, not the wording.
- Nothing is moved, deleted, fulfilled or cancelled; wizard sessions are
  untouched.
- Under `SHARED` tenancy, a user who is not the sole member is accepted as
  today.
- Under `DEDICATED` tenancy (every self-host deployment) nothing changes.
- Frontend: the Family page already shows the mutation's error message, so
  the 409 detail appears as is. The invitation card hides the "Your N phones
  will move from …" line only when `edition.provider_tenancy === "shared"`.
  (`!isDedicatedTenancy` is not used: it is also true while the edition is
  loading.) **Self-hosters see no change on the Family page.**

### Edge cases

- A user with no membership at all accepts as today.
- The member count is read in the same transaction as the accept; a
  concurrent membership change can race, as with today's `remove_member`
  check. Accepted limit, unchanged by this seam.

### Tests

Backend tests register a `SHARED` test strategy through a fixture
(`register_strategy` + `settings.provisioning_strategy` patched), removed
from `PROVISIONING_REGISTRY` on teardown.

- `tests/test_account_service.py`: shared × sole member with phones and
  per-DID rows (`parental_controls`, `allowed_contact`, `phone_schedule`) and
  a provider row → error, and the row counts of `account`,
  `account_membership`, `phone`, the three per-DID tables and
  `provider_account` per household are unchanged; the invitation is still
  `PENDING`; wizard sessions untouched. Shared × not sole member → accepted,
  nothing moved. Shared × wrong email → `InvitationNotFoundError`, not the
  new error. Dedicated × sole member → migrated and deleted as today.
- `tests/test_household_router.py`: 409 under shared; 404 for a wrong email
  under shared.
- `frontend/src/pages/Family.test.tsx`: move line hidden only for
  `provider_tenancy: "shared"`; shown for dedicated and while loading; a 409
  detail is displayed.

### Standards touched

`extension-architecture.md` (shared-tenancy section: households are not
merged).

---

## Cross-cutting tests

- **Commit spy.** `tests/test_extension_onboarding.py` (new) wraps
  `session.commit` in a spy and asserts it is never called by
  `create_household`, `register_member` or `store_external_connection`.
- **Foreign keys on.** The SQLite engine fixture for the new test files
  enables `PRAGMA foreign_keys=ON` (connect event), so FK violations surface
  in tests as they would on PostgreSQL. It also installs the pysqlite
  savepoint workaround (S3).
- **`test_extension_onboarding_rollback`.** In one session: S2 creates a
  household, S3 registers a member, S5 stores a connection; the caller then
  fails and rolls back. Afterwards `account`, `user`, `account_membership`,
  `refresh_token` and `provider_account` hold zero rows.
- **Set-Cookie snapshot** before and after the `session_response` refactor
  (S3).
- **Codegen diff.** After `pnpm run generate-api`, the generated
  `AuthConfigResponse` contains `registration_open: boolean` and the
  generated files have no other diff; `grep -rn "interface AuthConfig\b"
  frontend/src` outside `api/generated/` finds nothing.

## How "inert by default" is tested

1. Default values: `Settings().registration_policy == OPEN`;
   `GET /auth/config` → `registration_open: true` (`test_auth_router.py`).
2. The existing suites pass with no edits beyond the `session_response`
   refactor and the removal of the two `fulfill_pending_invitation` tests.
3. Regression tests on the self-host paths each seam touches: open register
   and OAuth sign-up create a household (S1, S2); `AccountStep` without a
   prop renders `ExternalProvisioningStep` for non-BYO and the form for BYO
   (S4); dedicated sole-member accept migrates and deletes, and the Family
   move line still shows (S6).
4. S3 and S5 have no route and no core caller; S2 is reached by core only
   through `create_account_for_user`, whose behaviour is pinned.

## Rollout

1. All six seams land on `main` **before** the
   contract-anchoring tag, so the new contracts are part of it.
2. Suggested PR order (each is inert): S5 with the standard, docstring and
   parent-spec fixes; S2 + S3; S6; S1 (backend, then regenerated types and
   pages, plus `.env.example`); S4.
3. The quality gate is green on each PR (ruff check and format, pytest,
   Prettier, ESLint, typecheck, Vitest).
4. Release notes: `REGISTRATION_POLICY` (default `open`; with
   `invitation_only` the first user can still register on an empty install);
   the shared-tenancy accept rule. Self-hosters need no action.
5. The compliance-debt entry below is written in the first PR (an
   implementation task, not a release step).

## Implementation task: compliance-debt entry

Add to `product-knowledge/compliance-debt.md`, in the first PR of this spec:

- **ID**: next free number (CD-021 on `main` at 58f2baf; CD-020 was taken by PR #41).
- **Title**: Invitation acceptance does not verify ownership of the email
  address.
- **What**: Under `invitation_only`, an invitation is the only gate into a
  household, and whoever registers or signs in with the invited address
  joins it. Core never proves the person controls that address. The
  household holds call metadata and contacts about minors.
- **Affects**: COPPA (verifiable parental consent, access to children's
  data), SOC 2 (access control), NIST (IA family).
- **Priority**: **P1** — must be fixed before any deployment that onboards
  households it does not personally know, and before any public launch of
  `invitation_only`.
- **Remediation**: the email-verification spec (deferred above): a
  single-use, time-limited token sent to the invited address and required
  before the membership is created.

## Out of scope

- **Household access gate** (suspend a household; members get a generic 403
  on household routes). Separate future spec.
- **Password reset and change.** Core has none (CD-013). Separate future
  spec.
- **Email verification for invitations.** Separate future spec.
- A unique constraint on `provider_account (account_id, provider)`, and a
  tool to remove duplicate rows.
- Sending invitation emails.
- Any core UI or route that creates households outside the Family page, or
  registers members into a chosen household.

## Contracts table additions

Added to "Explicit contracts" in
`specs/2026-07-11_feature_openCoreManagedService/spec.md`. Stability promise:
**semver-stable from the contract-anchoring tag**, like the rows already
there, unless marked otherwise.

| Contract | Defined in | Stability promise |
|---|---|---|
| `RegistrationPolicy` + `Settings.registration_policy` (env `REGISTRATION_POLICY`) + `AuthConfigResponse.registration_open` + bootstrap rule | `app/models/user.py`, `app/config.py` | semver-stable |
| `AccountService.create_household(name)` (flush only) | `app/services/account_service.py` | semver-stable |
| `AuthService.register_member(account_id, email, password, name)` (flush only, savepoint insert) + `HouseholdNotFoundError` + `PasswordAuthDisabledError` | `app/services/auth.py`, `app/models/account.py`, `app/models/user.py` | semver-stable |
| `session_response(user_id, refresh_token)` | `app/auth_session.py` | semver-stable |
| `ProviderConnectionService.store_external_connection(account_id, provider, credential_payload, *, provider_native_id="")` + `ProviderConnectionConflictError` | `app/services/provider_connection.py`, `app/models/provider.py` | semver-stable; the extension write path for `provider_account` (replaces "`ProviderAccountRepository` write path" in the existing row) |
| `HouseholdTransferNotSupportedError` → 409 on invitation accept under `SHARED` tenancy (status and type; not the wording) | `app/models/account.py`, `app/routers/account.py` | semver-stable |
| `SetupWizardProps` / `AccountStepProps` (`externalProvisioningStep`) | `frontend/src/pages/SetupWizard.tsx`, `pages/wizard/AccountStep.tsx`, via `src/lib.ts` | best-effort until v2.0, like the rest of `src/lib.ts`; replaces the "no slot yet" note on the `src/lib.ts` row |
