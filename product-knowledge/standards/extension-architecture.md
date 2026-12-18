---
scope: [backend, api, frontend]
severity: must
keywords: [tenancy, ownership, provisioning strategy, register_strategy, PROVISIONING_STRATEGY, ProviderTenancy, complete_account_connection, provider adapter, get_provider, register_provider, PROVIDER, account_id, provider identifier, did, sub-account, filter, time condition, mailbox, 404, extension, multi-tenant, create_app, entry point, ENABLED_EXTENSIONS, alembic, migration, packaging, edition, EDITION, register_edition_feature, feature flag, EditionProvider, useEditionContext, lib.ts, store_external_connection, create_household, register_member, session_response, HouseholdTransferNotSupportedError, registration_policy, invitation_only, externalProvisioningStep]
---
# Extension Architecture

## Standard

HowdyBox is the isolation boundary between households. Under a shared
provider account (a reseller deployment) the provider will act on any
household's objects, so the core — and every extension built on it — must
never let a request reach a provider object the calling account does not own.

> **Status**: this document is introduced by WS1 of
> `specs/2026-07-11_feature_openCoreManagedService/` and extended by WS2
> (extension protocol, explicit gating, database and layering rules,
> packaging), WS8a (provider access through `get_provider`, the adapter
> registry), WS3 (one provisioning strategy, and so one provider tenancy,
> per deployment), WS6 (provider listings filtered to the account's stored
> identifiers) and WS4 (edition endpoint, feature flags, frontend seam).

## Rules

### Provider identifier ownership (WS1)

A **provider identifier** is any value the provider uses to address an
object: a DID, a sub-account (name or id), a caller-ID filter id, a
time-condition id, a mailbox, or any future equivalent.

- A provider identifier may be used in a provider call **only** if it was
  read from a database row filtered by the caller's `account_id`, or has just
  been own-checked against such a row.
- Identifiers that arrive from a request (path, query or body) are
  **untrusted** until own-checked. Check ownership *before* building a
  provider client, so a failed check cannot make a provider call.
- An ownership failure raises `PhoneNotOwnedError`, which the app maps to
  **404** `{"detail": "Phone not found"}` — never 403 (a 403 confirms the
  identifier exists in another tenant). Never echo the identifier in the
  response; log it at DEBUG at most.
- There is no fallback for unowned identifiers. Account-level credentials
  serve only phones the account owns.
- `app.dependencies.get_provider(session, account_id, did=None)` is the
  **only** place a `provider_account` row becomes provider access, and it
  carries the DID ownership check. Never build a provider client or adapter
  binding any other way.

- **Adoption** is the only way a DID becomes owned outside the wizard: a DID
  listed by the account's *own* provider credentials with no `phone` row in
  any account gets one for that account; a DID owned by another account is
  never adopted or listed (`LineDirectoryService`). Adoption is valid only
  while the listing is scoped to the household (WS6 keeps it so under shared
  tenancy).

- A request-supplied **sub-account** is accepted by its line name only
  (`phone.sub_account_name`), never its numeric id: VoIP.ms reads a numeric
  `getSubAccounts account=` as a reseller client. A provider lookup by name
  must also check that the returned object is the one asked for (WS6 review).
- A request-supplied **mailbox** (`voicemail_id`) must be one of the
  household's own boxes (the scoped listing) — otherwise the same 400
  "Voicemail box not found" whether it exists elsewhere or not (WS6 review).
- **Wizard sessions** belong to the household as well as the user
  (`wizard_session.account_id`); read them only for the caller's account,
  and deactivate a user's sessions whenever their membership changes
  (WS6 review).

### Account-scoped per-DID data (WS1)

- Every table keyed by a provider identifier carries an indexed `account_id`.
  Core's per-DID tables carry `account_id` as a plain column, not an FK —
  matching `phone` and `provider_account`. (Extension tables may still hold
  foreign keys into core tables; see the database contract below.)
- Every read and write of such a table filters on `account_id`, including
  lookups by primary key; inserts stamp it. `ParentalControlsRepository` is
  constructed with the caller's `account_id` so no unscoped query exists.

### Extension protocol and gating (WS2)

- An extension implements `HowdyBoxExtension` (`app/extensions.py`): a
  `name` slug (`^[a-z][a-z0-9_]{0,31}$`, unique per deployment) and
  `register(app: FastAPI) -> None`.
- `create_app(extensions)` (`app/main.py`) calls `register` **after** core
  exception handlers, middleware and routers. Extension middleware therefore
  wraps outermost, and extension routes come after every core route.
  `app.state.extensions` holds the registered slugs.
- In `register`, an extension may only use FastAPI's public composition
  surface (`include_router`, `add_middleware`/`middleware`,
  `add_exception_handler`, router-level `lifespan` for startup/shutdown) and
  the core's documented registries (added by later workstreams). It must not
  remove, replace or reorder core routes, middleware or handlers, and it must
  not monkeypatch core modules.
- Registration happens once, at startup. Nothing is registered per request.
- **Explicit gating.** A package advertises an extension under the
  entry-point group `howdybox.extensions`. The entry-point name equals the
  extension `name`, and its value is a zero-argument callable (usually the
  class) returning the extension. Installing a package changes nothing: only
  slugs listed in `ENABLED_EXTENSIONS` (comma-separated or a JSON list;
  default empty) are loaded. An unknown, duplicated, ambiguous or malformed
  extension fails startup with `ExtensionLoadError`. Never auto-load every
  installed entry point.
- A needed core change is upstreamed to this repository as a generic seam.
  Never patch or copy core code in an extension package.

### Database contract for extensions (WS2)

- Extension tables live in the same database and are named with the
  extension slug as a prefix (`example_widget`). An extension never
  creates, alters or drops a core table, column, index or constraint. Core
  schema changes happen only in this repository's Alembic history.
- Each extension has its **own Alembic environment** with its own version
  table, `alembic_version_<slug>` (`context.configure(version_table=...)`).
  Core's `alembic upgrade head` never sees extension tables. Deploy order:
  core `upgrade head` first (`app.migrations.core_script_location()`), then
  the extension's.
- Keep extension tables out of core autogenerate: an extension declares its
  tables on its own `MetaData`, or its Alembic environment filters with
  `include_object` to its own prefix, so neither environment ever proposes
  changes to the other's tables.
- Foreign keys point **into** core only (`account.id`, `phone.id`,
  `provider_account.id`). Core never references an extension table.
- Extensions may import core models (`app.models`) to read. Writes to core
  tables go through core **services**. An extension never imports a core
  repository to write a core table. The layering standard
  (`backend-layered-architecture.md`) applies across the package boundary.
- Core services that an extension calls inside its own transaction flush
  only and never commit: `AccountService.create_household`,
  `AuthService.register_member` and
  `ProviderConnectionService.store_external_connection`. The extension
  commits once, after its own rows. Every `account_id` passed to them comes
  from the extension's own authorised context (the household it just
  created, or the authenticated member's household), never from request
  input. `register_member` is not subject to the registration policy (the
  extension has already decided the person may join) but raises
  `PasswordAuthDisabledError` when `PASSWORD_AUTH_ENABLED` is false. Issue the session with `app.auth_session.session_response`; never
  set auth cookies yourself.
- A `provider_account` row is stored with
  `ProviderConnectionService(session).store_external_connection(account_id,
  provider, credential_payload, *, provider_native_id="")`
  (`app/services/provider_connection.py`). Take `account_id` from your own
  authorised context (the household you just created, or the authenticated
  member's household), never from request input. The call flushes and never
  commits. It is idempotent on an equal row (same payload byte for byte and
  same native id → the same id, nothing written); any other row already
  stored for the pair, including two rows, raises
  `ProviderConnectionConflictError` (`app/models/provider.py`) and nothing
  is overwritten (unlike the
  BYO wizard step, which updates a parent's own row). Unknown provider →
  `ProviderAccessUnavailableError`; unknown household →
  `HouseholdNotFoundError`. There is no unique constraint on
  `(account_id, provider)`; the call locks the household row
  (`SELECT ... FOR UPDATE`) before reading, which is what makes concurrent
  calls for one household safe.
- Every rule above about provider identifier ownership applies to extension
  code too.

### Provider adapters (WS8a)

- Provider access is a `BoundProvider` from `get_provider`; repositories come
  from its accessors (`provider.cdr()`, `provider.parental_controls()`, …).
  The caller closes the bound provider once (`await provider.close()`);
  repository `close()` calls on bound repositories are no-ops.
- Adapters are registered by string slug in `app/providers/registry.py`
  (`register_provider`, `get_adapter`). The slug is the value stored in
  `provider_account.provider`. `Settings.provider` (env `PROVIDER`, default
  `voipms`) names the adapter used before a row exists and for account-level
  access; it must name a registered adapter or start-up fails. Start-up
  checks run **after** extensions register, so an extension that calls
  `register_provider` from `register()` satisfies them.
- `ProviderAdapter` / `BoundProvider`, `register_provider`,
  `CallPolicyRepository`, `decide` and `policy_for` are **provisional** —
  possible for an extension (the memory provider in the tests proves the
  call-policy contract is sufficient), not a promised contract until a second
  real adapter exists (WS8b owner decision Q6).
- A stored row whose slug no adapter handles is a 503
  (`ProviderAccessUnavailableError`); never substitute a default adapter.
- A capability the bound provider lacks (e.g. `account_snapshot`) raises
  `CapabilityUnavailableError` → 409 before any provider call.

### Provisioning strategy (WS3)

- A `ProvisioningStrategy` (`app/services/provisioning.py`) declares how a
  household's `provider_account` row comes to exist, the deployment's
  `ProviderTenancy` (`DEDICATED` or `SHARED`), and `authorize_purchase`, which
  may veto a number purchase. Strategies are services-layer code: they never
  import a provider package or touch a client (the architecture test scans
  `app/services/`); provider data arrives as a repository protocol
  (`authorize_purchase` receives a `BalanceRepository`).
- **Exactly one strategy is active per deployment**
  (`Settings.provisioning_strategy`, env `PROVISIONING_STRATEGY`, default
  `byo_credentials`), **so a deployment has exactly one provider tenancy.**
  Mixing tenancies, or picking a strategy per household, is unsupported.
- Core registers `ByoCredentialsStrategy` (`DEDICATED`; its
  `authorize_purchase` is the BYO balance precheck). An extension registers
  its own by calling `register_strategy(...)` from `register(app)`; a
  duplicate slug raises. Never register per request.
- Start-up (in `create_app`, after every extension's `register()`) fails if
  `PROVISIONING_STRATEGY` names no registered strategy, or if the strategy is
  `SHARED` and the `PROVIDER` adapter lacks `capabilities.shared_tenancy`.
- A `SHARED` strategy keeps its purchase policy in its own
  `authorize_purchase`. The balance it is handed is read through the
  household's scoped provider access (WS6): for VoIP.ms, the household's
  reseller-client ledger (`getResellerBalance client=`), never the operator's
  funds. A veto raises `PurchaseNotAuthorizedError` (→ 402, generic detail;
  the reason is logged only).
- The `connect-account` endpoints are the `byo_credentials` strategy's
  surface and answer **409** under any other strategy. A non-BYO strategy
  owns its endpoints: it provisions the household by its own means, stores
  the `provider_account` row with
  `ProviderConnectionService.store_external_connection(...)` using an
  `account_id` from its own authorised context, commits, then calls
  `WizardService.complete_account_connection(user_id, account_id,
  provider_account_id)`. That call own-checks the row
  (`ProviderAccountNotOwnedError` → 404, id never echoed, no provider call),
  checks working provider access through the adapter's `check_connection`
  (a row the deployment's adapter cannot serve → 503), and advances the wizard
  exactly as the BYO connect step does. It is **idempotent**: once the step
  is complete and the session has moved past it, a repeat call returns the
  current status unchanged (no rewind, no provider call), so a retry can
  never lead to a second sub-account.
- Obtain the service with `app.dependencies.open_wizard_service(session)`
  (an async context manager: it builds provider access lazily and closes it
  on exit). It does no HTTP mapping: domain errors propagate. App-level
  handlers already map `ProviderAccountNotOwnedError` (404),
  `ProviderAccessUnavailableError` (503) and `PurchaseNotAuthorizedError`
  (402). Your endpoint maps the rest (`NoActiveSessionError`,
  `InvalidCredentialsError`, `ProviderLookupError`, …). Never import the
  wizard router's internal helper.
- **`PurchaseRequest` fee fields (`monthly_cost`, `setup_cost`) are
  provisional placeholders** — still `None` after WS6: the per-number fees
  are the `DidFees` the strategy itself wrote into the household's scope
  (services never see the scope), so a strategy reads its own records. A
  strategy must not base a money decision on these fields; key policy on
  `did`, `billing_type` and its own records.
- Never accept an untyped payload to "configure" a strategy through a core
  endpoint (type-flow standard).

### Provider scope under shared tenancy (WS6)

- Under `SHARED` tenancy one provider credential reaches every household's
  objects; HowdyBox (WS1 + WS6) is the isolation boundary, not the provider.
- A shared deployment's `provider_account` rows are **delegated**: the
  encrypted blob holds no secret, only a credential-resolver slug and the
  household's scope (VoIP.ms: `VoipMsScope(client_id, package_id, did_fees)`).
  Build the payload with `delegated_credentials_payload(resolver, scope)`
  (`app/repositories/voipms/credentials.py`; deterministic, so an equal
  repeat is recognised) **inside the extension's own provider repository**
  — never in a service, since services do not import provider types — and
  store it with `store_external_connection` (it encrypts). A blob with no
  `kind` is `direct` (every self-host row); no migration exists or is
  needed.
- Register the resolver from `register(app)` with
  `register_credential_resolver(...)` (`app/providers/credentials.py`). Its
  `resolve()` returns an opaque mapping the adapter validates; never log it.
  OSS registers none. An unregistered resolver, a resolver failure, a
  credential the provider rejects, or a scope the provider rejects is
  `ProviderAccessUnavailableError` (→ 503, generic detail) — never a fallback
  to another credential, never an unscoped read, never a 401.
- Under `SHARED` tenancy a household is never merged into another: a sole
  member accepting an invitation gets `HouseholdTransferNotSupportedError`
  (409) and nothing moves or is deleted. Extension rows keyed to a household
  can rely on it outliving that path. (A member who is not the sole member
  is accepted as today; `DEDICATED` behaviour is unchanged.)
- **Invariant**: scoped access **iff** the deployment's tenancy is `SHARED`.
  A `direct` row on a `SHARED` deployment, or a `delegated` row on a
  `DEDICATED` one, is a 503. Mixed deployments are unsupported. Adapters
  receive the tenancy in `bind(..., tenancy=)` / `check_connection(...,
  tenancy=)`; `get_provider` and the wizard pass the active strategy's.
- The scope never leaves the adapter: services and routers hold a
  `BoundProvider` and its repositories. Scoped bindings have no
  `account_snapshot` capability (the whole-account snapshot → 409).
- **A provider listing that cannot be scoped is filtered to the account's
  stored identifiers before use** under `SHARED` tenancy (time conditions:
  ids stored in `phone_schedule`; scoped voicemail listings: mailboxes
  recorded for the account or routed to by its own numbers). Under
  `DEDICATED` tenancy the whole provider account is the household's: do not
  filter it to HowdyBox-recorded ids — that only loses objects made in the
  provider portal or whose stored id drifted. Never rely on
  passing a filter parameter the provider may silently ignore — VoIP.ms
  `getTimeConditions` / `getCallerIDFiltering` ignore `client` and fail open.
- Fleet-wide namespaces (sub-account usernames, mailbox numbers,
  time-condition names) are shared by every household: allocate, and on a
  "taken" error pick again.
- `VoipMsTransport` (`app/clients/voipms_transport.py`) is the public,
  semver-stable request path (credential injection, credential-free errors).
  An extension that needs a provider method core does not wrap builds on it
  rather than copying it.

### Edition and the frontend seam (WS4)

- `GET /api/v1/meta/edition` (unauthenticated, `Cache-Control: public,
  max-age=300`) returns `EditionResponse`: `edition` (`Settings.edition`, env
  `EDITION`, `self_hosted` | `managed`), the active `provisioning_strategy`
  slug, its `provider_tenancy`, and `features`. It discloses deployment
  flavour only; never add tenant data, secrets or provider capabilities to it.
- An extension switches a feature on with `register_edition_feature(slug)`
  (`app/extensions.py`, lower-case slug, idempotent) from `register(app)`.
  `create_app` freezes the response after the extension loop
  (`app.state.edition`); a later registration is never served. Features are
  deny-by-default: unlisted = off.
- Frontend: components read `useEditionContext()` (never `useEdition` or
  `useQuery`); `EditionProvider` is mounted above the router. If the endpoint
  fails, the provider's `fallback` applies and the request is retried. The
  default fallback is `SELF_HOSTED_EDITION`, so a self-host UI never depends
  on the endpoint; a shell for another kind of deployment passes its own
  fallback (e.g. shared tenancy), so a failed request never shows its
  households dedicated-only surfaces.
- UI that only makes sense with a dedicated provider account (the
  whole-account snapshot, provider-portal instructions) is gated on
  `isDedicatedTenancy` — the typed `provider_tenancy`, never the strategy
  slug — and stays hidden until the edition is known.
- The wizard's account step renders the BYO form for `byo_credentials` and
  `ExternalProvisioningStep` (polls status until the step advances) for any
  other strategy. A consuming app replaces only the non-BYO branch, by
  passing `externalProvisioningStep` to `SetupWizard` (forwarded to
  `AccountStep`). The BYO form and the loading placeholder are never
  replaced. Do not copy `SetupWizard` or `AccountStep`.
- A managed frontend consumes `howdybox-frontend` as **source** through
  `src/lib.ts` (`package.json` `exports`), compiles it with its own Vite, and
  adds the package path to Tailwind's `@source`. No runtime plugin loading
  and no build flags in the OSS app; anything not exported from `lib.ts` is
  internal.

### Line credentials managed by the deployment

- A deployment that sets adapters up itself calls
  `withhold_line_credentials()` (`app/line_credentials.py`) from
  `register(app)`. Off by default: a self-hosted household types these values
  into its own adapter.
- When on, the line's username, password and server never reach a browser
  through core: `GET /phones/{did}/adapter-settings`, `GET /wizard/ata-config`
  and every snapshot endpoint answer 409; creating a line, setup status,
  registration status, setup completion and `GET /api/diagnostics` leave them
  out. `EditionResponse.line_credentials_managed` tells the UI, which reads
  `useEditionContext().lineCredentialsManaged`.
- Services still return the values, because the extension that sets the
  adapter up needs them (`PhoneSettingsService.adapter_settings`). Its own
  endpoints must not pass them on.
- The carrier's list of servers (`GET /wizard/servers`) is not withheld: it
  says nothing about a line, and the choice is sent back by hostname.
- Any new response that carries one of these values goes through
  `app/line_credentials.py` and gets a case in
  `tests/test_line_credentials.py`.

### A deployment's own setup

`FamilyApp` takes `slots`; a frontend built on this package can replace:

- `setup`: the page at `/setup`. It drives the same wizard session and can
  reuse the exported step screens (`NumberStep`, `TestCallStep`,
  `CompletionStep`) through their props. `accountStep` is then unused.
- `setupPrompt`: what Home shows while the household has no phone. Calls and
  Controls then lead to Home and the navigation is left out.

With neither, the app is unchanged.

### Packaging (WS2)

- `backend/` is an installable distribution, `howdybox-backend` (hatchling;
  wheel package `app`). Core's Alembic scripts are shipped inside it as
  `app/alembic/`. The version is single-sourced from `app/__init__.py`.
- An extension package depends on core with
  `howdybox-backend @ git+https://…@vX.Y.Z#subdirectory=backend`, pinned to a
  release tag.
- `[project].dependencies` in `backend/pyproject.toml` must match
  `backend/requirements.txt` (the Docker image installs from the latter).
  `tests/test_packaging.py` fails on drift.

## Examples

```python
# Correct: DID own-checked (raises PhoneNotOwnedError → 404) before any call
provider = get_provider(session, account_id, did)
try:
    service = CDRService(provider.cdr())
    ...
finally:
    await provider.close()

# Correct: request-supplied sub-account own-checked first
if account is not None:
    require_owned_sub_account(session, account, account_id)
provider = get_provider(session, account_id)

# Wrong: request value passed straight to the provider
provider = get_provider(session, account_id)
await provider.remediation().get_max_expiry(request_account)
```

```toml
# Extension package pyproject.toml: advertise, then enable explicitly with
# ENABLED_EXTENSIONS=example
[project.entry-points."howdybox.extensions"]
example = "example_extension.extension:ExampleExtension"
```

```python
class ExampleExtension:
    name = "example"

    def register(self, app: FastAPI) -> None:
        app.include_router(example_router)  # router may carry a lifespan
        app.add_exception_handler(ExamplePolicyError, example_handler)
        register_strategy(ExampleStrategy())  # PROVISIONING_STRATEGY


class ExampleStrategy:
    slug = "example_shared"
    display_name = "Example"
    provider_tenancy = ProviderTenancy.SHARED

    async def authorize_purchase(
        self, account_id: UUID, purchase: PurchaseRequest,
        balance: BalanceRepository,
    ) -> None:
        if not await policy_allows(account_id, purchase):  # its own policy
            raise PurchaseNotAuthorizedError("purchase not allowed")


# Its own endpoint. account_id comes from its own authorised context; the
# payload was built in its own provider repository.
provider_account_id = ProviderConnectionService(
    session
).store_external_connection(
    account_id, "voipms", payload, provider_native_id=client_id
)
session.commit()
async with open_wizard_service(session) as service:  # app.dependencies
    try:
        status = await service.complete_account_connection(
            user_id, account_id, provider_account_id
        )
    except NoActiveSessionError as exc:
        raise HTTPException(404, detail="No active setup wizard") from exc


# Wrong: extension writing a core table through a core repository
PhoneRepository(session).create(...)  # use the core service instead
```

## Reference implementation

- `backend/app/dependencies.py` — `get_provider`, `require_owned_sub_account`,
  `open_wizard_service`
- `backend/app/providers/` — adapter contracts (`base.py`) and registry
- `backend/tests/test_provider_adapter.py` — registry, `get_provider`,
  start-up checks
- `backend/app/repositories/parental_controls.py` — account-scoped repository
- `backend/tests/test_tenancy_isolation.py` — cross-tenant 404 with no
  provider client built
- `backend/app/services/account_service.py` (`create_household`; the
  shared-tenancy accept check);
  `backend/app/services/auth.py` (`register_member`);
  `backend/app/auth_session.py` (`session_response`)
- `frontend/src/pages/wizard/AccountStep.tsx` — the
  `externalProvisioningStep` slot (`SetupWizardProps` / `AccountStepProps`)
- `backend/app/services/provider_connection.py` —
  `store_external_connection` (the extension write path for
  `provider_account`); `backend/tests/test_provider_connection_service.py`

### Pitfalls for extension authors (WS2 review)

- Never import `app.main` from an extension module: it is only partly
  initialised while extensions load. Use the `app` passed to `register()`.
- Extension middleware wraps outside core's CORS middleware. A middleware
  that answers early (for example a quota 4xx) returns without CORS headers;
  harmless behind the same-origin proxy, but add them if that changes.
- Running migrations programmatically through `core_script_location()`
  skips Alembic's `fileConfig` logging setup; configure logging yourself.

- `backend/app/providers/credentials.py` — credential resolvers (WS6);
  `backend/app/repositories/voipms/{scope,credentials,adapter}.py` — scope,
  credential kinds, tenancy invariant;
  `backend/tests/test_shared_tenancy_isolation.py` — every router against
  one provider account holding two households
- `backend/app/extensions.py` — protocol, entry-point discovery, gating,
  `register_edition_feature`; `backend/app/routers/meta.py`,
  `backend/tests/test_edition.py`; `frontend/src/contexts/EditionContext.tsx`,
  `frontend/src/lib.ts`
- `backend/app/services/provisioning.py` — strategy protocol, registry, BYO
  strategy; `backend/tests/test_provisioning_strategy.py`
- `backend/app/main.py` — `create_app`
- `backend/app/migrations.py` — `core_script_location()`
- `backend/tests/test_extensions.py`, `backend/tests/test_packaging.py`
