# Spec — Open-Core Managed Service Foundation

**Status**: Draft for review — **amended 2026-11-29 and 2026-11-30** (see
Amendment log at the end). WS1, WS2, WS4 and WS5 are unchanged in substance;
WS3 is revised; WS6 and WS7 are new (2026-11-29); WS8 is new (2026-11-30).
**Implemented** WS1–WS7 and WS8a on `feat/open-core-managed-service`. The
places where the implementation diverged are marked "(as built, 2026-11-30)"
inline. WS8b is open.
**Depends on**: existing `Account` tenancy, `provider_account` credentials
(`2026-07-01_feature_providerAccountCredentials`), provider-scoped
repositories (`2026-06-28/29`).

This spec has eight workstreams. WS1 (tenancy hardening) is a prerequisite for
any shared multi-tenant deployment and stands alone. WS2–WS4 build the
extension seams. WS5 is licensing/positioning. WS6 makes the core correct when
several HowdyBox accounts share **one** provider account. WS7 makes provider
writes safe against indeterminate responses. WS8 makes the provider an
adapter the rest of the core cannot see past, in two parts (8a composition,
8b intent-level contracts). Merge order: WS1 → WS7 → WS2 → WS8a → WS3 → WS6 →
WS4 → WS8b (WS5 and WS7 can land any time; WS6 needs WS1, WS3 and WS8a).

### Provider tenancy (the assumption this amendment corrects)

The original draft assumed every HowdyBox account has its **own** provider
account with its own credentials, so that "every wizard step works unmodified
against whatever credentials `provider_account` holds". A reseller deployment
does not work that way: the provider account is one account, and each
household is a *client* inside it — a billing identity to which sub-accounts
and DIDs are assigned. There is one API credential for the whole provider
account.

Two tenancies therefore exist, and the core must be correct under both:

| | `dedicated` (self-host, today) | `shared` (a reseller deployment) |
|---|---|---|
| Provider credential | one per HowdyBox account | one for the deployment |
| What the provider enforces | everything in the account is the household's | nothing — every household's objects are in the same account |
| Isolation boundary | the provider | **HowdyBox** |

Under `shared` tenancy the provider will happily read or modify another
household's DID, filter or time condition. WS1 and WS6 together are the
isolation boundary; neither is defence in depth.

---

## WS1 — Tenancy hardening (account-scope the per-DID tables)

### Schema changes

Add `account_id: uuid.UUID` (indexed, **not** an FK to `phone`) to:

| Table | New column | Changed constraint |
|---|---|---|
| `parental_controls` | `account_id` (indexed) | `did` stays globally `unique` (a DID is a real E.164 number; global uniqueness is correct even multi-tenant) |
| `allowed_contact` | `account_id` (indexed) | keep `uq_contact_did_phone` |
| `phone_schedule` | `account_id` (indexed) | keep `uq_schedule_did_type` |

**Why a plain column, not FK → `phone.id`**: legacy self-host rows can hold
DIDs that have no `phone` row (the pre-wizard era; see the fallback comment in
`dependencies.py:83`). An FK would make the backfill impossible without
fabricating `phone` rows. `account_id` mirrors the existing pattern on
`provider_account` and `phone` (indexed column, no FK — consistent with
`provider.py`).

### Migration (reversible)

Backfill `account_id` for existing rows, in order of preference:

1. Join on `phone.did` → use `phone.account_id`.
2. Rows with no matching `phone`: if the database contains **exactly one**
   `account` row, use it (the self-host case — every existing deployment).
3. Otherwise **abort loudly** with a message naming the orphan DIDs. Never
   guess in a genuinely multi-account database.

Column is non-nullable after backfill. Downgrade drops the columns.

*(as built, 2026-11-30)* Revision `o5p6q7r8s9t0`. Further rules the
implementation needed:
- A DID whose `phone` rows span two accounts also aborts (`phone.did` is not
  unique).
- `phone.billing_type` became **nullable**: it cannot be derived for legacy
  lines, and "never fabricate" outranked the old NOT NULL. NULL means "not
  recorded" and marks migration-backfilled rows. The backfilled row takes
  `sub_account_name` from `parental_controls.sub_account_id` (that column holds
  the sub-account *name*), `sub_account_id = ""`, and the wizard model's
  defaults (`status='provisioning'`, `e911_configured=False`).
- Downgrade deletes `phone` rows with `billing_type IS NULL` (the backfills).
  This also removes lines adopted from the DID listing after the upgrade (see
  Edge cases), which are created with a NULL billing type too.
- The `account_id` columns are added `NOT NULL` with no server default in one
  step. No expand step was written, so on a rolling deploy the previous
  release's inserts into these tables fail until cut-over (evaluation, Issue 1).

### Query scoping

Every read/write that touches these tables gains an `account_id` predicate:

- `repositories/parental_controls.py` — all methods take `account_id` and
  filter `WHERE did = :did AND account_id = :account_id`.
- `services/parental_controls.py` / `services/contacts.py` — thread
  `account_id` from the router (already available via
  `Depends(get_current_account_id)`); writes stamp `account_id`.
- Routers already resolve `account_id`; no endpoint signature changes.

*(as built, 2026-11-30)* The repository is scoped through its constructor,
`ParentalControlsRepository(session, account_id)`, rather than an `account_id`
argument on every method. Every query (by-id lookups included) carries the
same predicate, and an unscoped query cannot be written. The services take
`account_id` the same way.

### Ownership hard-fail

`dependencies.py::get_voipms_client_for_phone` changes contract:

```python
def get_voipms_client_for_phone(session, did, account_id) -> VoipMsClient:
    phone = ...  # (did, account_id) lookup, as today
    if phone is None:
        raise PhoneNotOwnedError(did)      # NEW: no silent fallback
    if phone.provider_account_id:
        ...  # per-phone credentials, as today
    return get_voipms_client(session, account_id)  # account-level creds, owned phone only
```

- New domain error `PhoneNotOwnedError` (in `models/wizard.py` beside
  `AccountNotConnectedError`), handled by an app-level exception handler →
  **404** `{"detail": "Phone not found"}`. 404, not 403: a 403 confirms the
  DID exists in another tenant (information leak). No DID value in the
  response or logs beyond DEBUG.
- The account-level-credentials path survives **only** for phones the account
  owns (legacy rows without `provider_account_id` FK).
- The migration backfills `phone` rows for DIDs that exist in
  `parental_controls` but not in `phone` (fields available: `did`,
  resolved `account_id`, `sub_account_id`; `provider_account_id` from the
  account's sole `provider_account` row when unambiguous, else NULL). This
  keeps legacy self-host deployments working after the hard-fail lands.

*(as built, 2026-11-30)* `get_voipms_client_for_phone` no longer exists. WS8a
replaced it (and `get_voipms_client`) with
`dependencies.get_provider(session, account_id, did=None) -> BoundProvider`,
which carries this hard-fail unchanged: a `did` the account does not own raises
`PhoneNotOwnedError` before any provider client exists. An empty `did` is
treated as none. `PhoneNotOwnedError` (in `models/wizard.py`) is also raised by
`require_owned_sub_account` (below). One app-level handler in `main.py` maps
both to the 404 `{"detail": "Phone not found"}`, and the identifier is logged
only at DEBUG.

### Edge cases

- DID owned by account A requested by account B → 404, and the per-DID tables
  can no longer be read/written cross-tenant even if a `did` collides.
- Empty DB / fresh install → migration is a no-op.
- Contacts/schedules created after WS1 always carry `account_id`.
- Accepting an invitation as a sole member moves the per-DID rows
  (`parental_controls`, `allowed_contact`, `phone_schedule`) with the phones
  in `migrate_account_resources`, so no row is orphaned under the deleted
  account (added at implementation, 2026-11-30).
- A DID listed by the account's own provider credentials
  (`GET /api/v1/account/dids`) with no `phone` row in any account is
  **adopted**: a `phone` row is created for the account (same shape as the
  migration backfill). A listed DID owned by another account is neither
  adopted nor listed. This relies on the listing being the household's own;
  WS6 must keep that true under shared tenancy (added at implementation,
  2026-11-30).

### Request-supplied provider identifiers (added 2026-11-29)

Ownership hard-fail covers DIDs. It must also cover every **other** provider
identifier that arrives from a request rather than from an account-scoped row:

- `GET /api/diagnostics` and `GET /api/diagnostics/snapshot` accept an
  `account` query parameter (a provider sub-account name). It must resolve to
  a `phone` row owned by `account_id` (`phone.sub_account_id` /
  sub-account name) or the request fails with the same **404** as an unowned
  DID. Today the value is passed to the provider unchecked.
- Rule for all present and future endpoints: a provider identifier (DID,
  sub-account, filter ID, time-condition ID, mailbox) is used in a provider
  call only if it was read from a row filtered by `account_id`, or has just
  been own-checked against one. Captured in the `extension-architecture.md`
  standard as a `must`.

*(as built, 2026-11-30)*
- `dependencies.require_owned_sub_account(session, sub_account, account_id)`
  performs the check through `PhoneRepository.get_by_sub_account`. The
  registration-interval remediation endpoints also take a request-supplied
  `account`, so they are own-checked too.
- **Name-only sub-accounts.** A sub-account is identified by its **line name**
  (`phone.sub_account_name`, e.g. `100000_kid`) and never by its numeric id.
  The own-check matches the name only. Under shared tenancy a numeric value
  could be read as a reseller client id. Provider reads that look up a
  sub-account by name (`VoipMsRemediationRepository._get_config`,
  `VoipMsParentalControlsRepository.get_sub_account_config`, the
  `resolve_sub_account` fast path) treat a reply whose line name differs from
  the requested name as not found.
- **Voicemail ownership.** A request-supplied `voicemail_id`
  (`enable_controls`) must be in the household's own mailbox listing
  (`list_voicemails()`, scoped under shared tenancy) in **both** tenancies.
  Otherwise `UnknownVoicemailError` returns **400 "Voicemail box not found"**,
  the same response for another household's box and for one that does not
  exist. This changes self-host behaviour: a supplied box costs one
  `getVoicemails` read, and a box that is not in the account is refused.

### Tests

- Request-supplied sub-account owned by another account → 404, no provider
  call made (assert on the fake client's call log).
- Cross-tenant isolation test: two accounts, same service calls, account B
  gets 404 for account A's DID and vice versa; DB rows untouched.
- Migration round-trip (seed legacy rows incl. an orphan DID +
  single-account backfill; upgrade → assert scoping **and** the backfilled
  `phone` rows; downgrade → original shape). Multi-account + orphan DID →
  migration aborts. Seed data must model a realistic self-host DB (legacy
  DID with no `phone` row), not just fresh-install fixtures. The backfill
  aborts rather than fabricating any `Phone` column value it cannot derive.
- Existing parental-controls suite passes unchanged (behavior-preservation
  oracle for the single-account case).

---

## WS2 — App factory + extension protocol

### `create_app()`

`app/main.py` refactors from import-time construction to:

```python
def create_app(extensions: Sequence[HowdyBoxExtension] = ()) -> FastAPI:
    app = FastAPI(title="HowdyBox", version=...)
    # limiter, exception handlers, middleware, core routers — as today
    for ext in extensions:
        ext.register(app)
    app.state.extensions = tuple(ext.name for ext in extensions)
    return app

app = create_app(load_configured_extensions())  # uvicorn app.main:app unchanged
```

Ordering guarantee: extensions register **after** core middleware and routers,
so extension middleware wraps outermost and extension routes cannot be
shadowed by core route registration order changes.

*(as built, 2026-11-30)* Additions to the factory:
- Extension names are validated as slugs (`^[a-z][a-z0-9_]{0,31}$`, because
  the name becomes a table prefix and `alembic_version_<slug>`), and duplicate
  names are rejected.
- After the extension loop, `create_app` runs the start-up registry checks:
  `check_provisioning_configuration` (WS3), then
  `check_provider_configuration(settings.provider, tenancy)` (WS8a). It then
  freezes `app.state.edition = describe_edition()` (WS4). Registries are read
  only after every `register()` has run.
- `app.__version__` (`0.1.0`) is the single source of FastAPI's `version` and
  the package version. It does not yet match the repo's `v1.2.x` release tags
  (evaluation, Issue 8).

### Extension protocol

New module `app/extensions.py`:

```python
class HowdyBoxExtension(Protocol):
    name: str                                  # unique slug, e.g. "cloud"
    def register(self, app: FastAPI) -> None: ...
```

`register()` receives the fully-configured core app and may:
`include_router`, `add_middleware`, `add_exception_handler`, attach lifespan
startup/shutdown via router-level lifespans, and call the registries from WS3
(provisioning strategies) and WS4 (edition contributions).

### Discovery + configuration

- `load_configured_extensions()` reads `Settings.enabled_extensions:
  list[str]` (env `ENABLED_EXTENSIONS`, default `[]`) and resolves each name
  against Python entry points, group **`howdybox.extensions`**
  (`importlib.metadata.entry_points`).
- Explicit-list gating (no auto-load of everything installed): installing a
  package must not silently change app behavior.
- Unknown name in `ENABLED_EXTENSIONS` → fail at startup with a clear error
  (fail fast beats a silently-degraded managed service).

*(as built, 2026-11-30)* `ENABLED_EXTENSIONS` accepts a comma-separated list
or a JSON list (`NoDecode`, which raised the `pydantic-settings` floor to
`>=2.7.0`). An entry point's value is a zero-argument factory (usually the
class), and its name must equal `ext.name`. Two distributions that provide the
same name fail start-up, and so does an import error. Every load failure is an
`ExtensionLoadError` that names only the exception type, with the cause
chained, so no path or secret is echoed. Public helpers:
`load_extensions(names)`, `load_configured_extensions(settings=None)`,
`validate_extensions`, `ENTRY_POINT_GROUP`.

### Database contract for extensions

- Extension tables live in the same PostgreSQL database, prefixed by the
  extension slug (e.g. `cloud_subscription`), managed by the extension's
  **own Alembic environment** with its own version table
  (`alembic_version_<slug>`). Core's `alembic upgrade head` never sees them.
- Extensions may FK **into** core tables (`account.id`, `phone.id`,
  `provider_account.id`); core never references extension tables. Core schema
  changes remain the exclusive domain of this repo.
- Core exports its SQLModel metadata as-is (`app.models`); extensions import
  models read-only and go through core services/repositories for writes to
  core tables (layering standard applies across the package boundary).

### Packaging (how the private repo consumes core)

`backend/pyproject.toml` is currently app-shaped: no `[build-system]`, no
declared dependencies, no package selection. WS2 makes it an installable
distribution so `howdybox-cloud` can depend on it directly from the public
repo at a pinned release tag:

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
dependencies = [ ... ]           # runtime deps, currently undeclared

[tool.hatch.build.targets.wheel]
packages = ["app"]               # include alembic/ as package data
```

Consumption: `howdybox-backend @ git+https://…/howdybox.git@vX.Y.Z
#subdirectory=backend`. Alembic migration scripts ship inside the package so
the cloud deploy can run core's `upgrade head` before its own. The private
repo imports core services/repositories/models — never copies them; a needed
core change is upstreamed as a generic seam, never patched privately.

*(as built, 2026-11-30)* `backend/alembic/` stays where it is, so
`alembic.ini`, the Dockerfile, Railway and Compose are unchanged. The wheel
maps it to `app/alembic` with a hatch `force-include`, and
`app.migrations.core_script_location()` returns the right directory for both
a source checkout and an installed package. `requirements.txt` stays the
Docker install source, and a test fails if it and `[project].dependencies`
diverge. Extension tables must stay out of core autogenerate (their own
`MetaData` or an `include_object` filter). The standard records this.

### Tests

- A fixture `DummyExtension` registering a router + middleware + exception
  handler; assert all are live on `create_app((DummyExtension(),))` and
  absent on `create_app()`.
- `ENABLED_EXTENSIONS=nonexistent` → startup error.
- Existing full test suite runs against `create_app()` output (proves
  refactor is behavior-neutral).

---

## WS3 — Pluggable provisioning strategy (wizard seam)

*Revised 2026-11-29: the strategy now declares the deployment's provider
tenancy, and the claim that downstream wizard steps work unmodified is
withdrawn — see WS6.*

### The seam

A `ProvisioningStrategy` describes how a household's `provider_account` row
comes to exist and what kind of provider account sits behind it:

```python
# app/services/provisioning.py
class ProviderTenancy(StrEnum):
    DEDICATED = "dedicated"   # one provider account per HowdyBox account
    SHARED = "shared"         # one provider account for the deployment

class ProvisioningStrategy(Protocol):
    slug: str                         # "byo_credentials" | "managed_reseller" | ...
    display_name: str
    provider_tenancy: ProviderTenancy

    async def authorize_purchase(
        self,
        account_id: UUID,
        purchase: PurchaseRequest,
        balance: BalanceRepository,       # protocol, already tenancy-scoped (WS6)
    ) -> None:
        """Raise PurchaseNotAuthorizedError to veto a number purchase.
        Called by WizardService before ordering."""

PROVISIONING_REGISTRY: dict[str, ProvisioningStrategy]  # module-level registry
def register_strategy(s: ProvisioningStrategy) -> None
def active_strategy() -> ProvisioningStrategy   # from Settings.provisioning_strategy
```

`PurchaseRequest` is a typed Pydantic model (`did`, `billing_type`,
`monthly_cost: str`, `setup_cost: str` — money as strings per the type
conventions).

*(as built, 2026-11-30)*
- `ProviderTenancy`, `PurchaseRequest`, `PurchaseNotAuthorizedError` and
  `ProviderAccountNotOwnedError` are defined in `app/models/provisioning.py`
  and re-exported by `app/services/provisioning.py`. This lets
  `app/providers/registry.py` and WS4's `EditionResponse` use them without
  importing upward.
- The fee fields are `monthly_cost: str | None = None` and
  `setup_cost: str | None = None`. The wizard sends `None` for both, and they
  stay `None` after WS6 (see the contracts table). A strategy must not base a
  money decision on them.
- The registry module also exposes `get_strategy(slug)`,
  `check_provisioning_configuration(slug)`, `BYO_CREDENTIALS_SLUG` and
  `reset_strategies()` (tests).
- `ByoCredentialsStrategy` is registered at import of
  `app.services.provisioning`. `app.services.wizard` imports that module, so
  the rule below holds transitively.
- `WizardService(..., strategy=None)` defaults to `active_strategy()` and
  reads it once per construction.
- The BYO balance read goes through the wizard's own provisioning access,
  wrapped as a `BalanceRepository` (`_ProvisioningBalance`). It does not use
  `BoundProvider.balance()`, because that repository formats the balance,
  raises on an unparseable value and maps credential errors differently, and
  self-host 402/401 behaviour would change.

Registries (`PROVISIONING_REGISTRY`, WS4's `EDITION_FEATURES`, WS6's
`CREDENTIAL_RESOLVERS`) are global mutable state by design, but registration
happens **only** at import/startup — never per-request. Tests get an
autouse-able reset fixture.

- `Settings.provisioning_strategy: str = "byo_credentials"` (env
  `PROVISIONING_STRATEGY`). Exactly **one** active strategy per deployment —
  self-host = BYO, managed = reseller. Startup fails if the configured slug
  is not registered. Because there is one strategy, there is one provider
  tenancy per deployment.
- OSS registers `ByoCredentialsStrategy` (`DEDICATED`) at import of
  `app.services.wizard`. Its `authorize_purchase` is today's balance check,
  moved: read the balance through the passed `BalanceRepository` protocol
  (strategies live in the service layer and never touch a client) and raise
  `InsufficientBalanceError` below the existing threshold. **No behavior
  change** for self-host.
- An extension registers its own strategy in `register()`. A `SHARED`
  strategy's `authorize_purchase` is where its own policy lives; core does not
  consult the provider-account balance on its behalf (that balance is the
  operator's, not the household's).

### Strategy-agnostic core API (the contract the cloud package consumes)

Strategies do **not** funnel through one generic endpoint with an untyped
payload (`Dict[str, Any]` is banned by the type-flow standard). Instead each
strategy owns its endpoints/UI, and core exposes one service-level completion
API:

```python
# WizardService (new public method)
async def complete_account_connection(
    self, user_id: UUID, account_id: UUID, provider_account_id: UUID
) -> WizardStatusResponse:
    """Mark the account_connection step done for an externally-provisioned
    provider_account row and advance the wizard. Validates the row belongs
    to account_id and that it resolves (WS6) to working provider access."""
```

"Working provider access" is verified per credential kind (WS6):

- `direct` credentials: the existing live verification call.
- `delegated` credentials: the resolver slug is registered, resolves, and one
  **scoped** read succeeds for the row's provider scope. A row whose scope the
  provider does not recognise fails here, not at first use.

- The existing `/api/v1/wizard/connect-account` (+ `/continue`) endpoints stay
  and become the `byo_credentials` strategy's surface — **no behavior
  change**. When the active strategy is not `byo_credentials`, they return
  **409** `{"detail": "This deployment does not use manual credentials"}`.
- An extension provisions the household at the provider by its own means,
  stores the `provider_account` row with
  `ProviderConnectionService.store_external_connection`
  (`specs/2026-11-30_feature_invitationOnboardingSeams/`, S5; with
  `delegated` credentials and a provider scope — WS6), then calls
  `complete_account_connection(...)` from its own endpoint.
- Downstream wizard steps are **not** tenancy-neutral. Line creation, number
  ordering and every account-wide read behave differently under `SHARED`
  tenancy; WS6 specifies each.

*(as built, 2026-11-30)*
- **`open_wizard_service(session)`** (`app/dependencies.py`, an async context
  manager) is the public way for an extension to obtain a `WizardService`
  outside core's router. It wires the deployment's adapter and the active
  strategy, builds one `BoundProvider` lazily on first provider use, closes it
  once on exit (also on error), and does no HTTP mapping. Core's wizard router
  wraps it in an internal `_wizard_service` helper that adds the router's
  error mapping.
- `complete_account_connection` is **idempotent**. If `account_connection` is
  already recorded and the session has moved past it, a repeat call returns
  the current status with no rewind and no provider call. The own-check still
  runs first. It advances exactly as `connect_account` does, but records no
  balance (a shared balance belongs to the operator). A row whose `provider` is
  not the deployment's adapter returns 503.
- The 409 on `connect-account` / `/continue` is checked before body
  validation, so a non-BYO deployment never hints at the credential form.
- `authorize_purchase` runs only when an order will actually be placed. When a
  pending unconfirmed order (WS7) is resolved by read-back, nothing new is
  bought, so nothing is authorised.

### Edge cases

- `complete_account_connection` with a `provider_account_id` not owned by
  `account_id` → domain error → 404 (same leak-avoidance rule as WS1).
- `direct` credentials that fail live verification → existing
  `InvalidCredentialsError` path (401 mapping already in the wizard router).
- `delegated` credentials whose resolver is unregistered or whose scope fails
  the scoped read → `ProviderAccessUnavailableError` → **503** with a generic
  detail. Never a 401: the household supplied nothing and cannot fix it.
- `authorize_purchase` veto → `PurchaseNotAuthorizedError` → **402** with a
  generic detail; `InsufficientBalanceError` keeps its existing mapping.
- No active wizard session → existing `NoActiveSessionError` → 404.

*(as built, 2026-11-30)* The 402 and 404 mappings are **app-level** handlers,
so an extension's endpoints get them as well. The veto text is "This number
purchase isn't available on your account. Contact support if you think this is
wrong." `NoActiveSessionError` has **no** global handler, because existing
endpoints map it with different texts. Extension endpoints map it themselves.

### Tests

- Registry: duplicate slug registration raises; unknown active slug fails
  startup; default deployment resolves `byo_credentials` with `DEDICATED`
  tenancy.
- `connect-account` under a non-BYO active strategy → 409.
- `complete_account_connection`: happy path advances the wizard identically
  to the BYO flow (assert same `WizardStatusResponse` shape/step); unowned
  `provider_account_id` → 404; unregistered resolver → 503; existing wizard
  suite unchanged.
- `ByoCredentialsStrategy.authorize_purchase` reproduces today's
  insufficient-balance behavior exactly (existing tests pass unmodified).
- A fake `SHARED` strategy that vetoes → purchase not attempted (no
  `orderDID` in the fake client's call log).

---

## WS4 — Edition config + frontend seam

### Backend

New router `app/routers/meta.py`:

```
GET /api/v1/meta/edition        (unauthenticated; static, cacheable)
```

```python
class EditionResponse(BaseModel):
    edition: Edition                      # StrEnum: SELF_HOSTED | MANAGED
    provisioning_strategy: str            # active strategy slug
    provider_tenancy: ProviderTenancy     # from the active strategy (WS3)
    features: list[str]                   # explicit flag slugs, no Any/dict
```

- `Settings.edition: Edition = Edition.SELF_HOSTED` (env `EDITION`).
- `features` starts empty in OSS; extensions append slugs (e.g. `"billing"`)
  via a small `EDITION_FEATURES` registry in `app/extensions.py` that
  `register()` can call. Response is deny-by-default: unknown = absent.
- Unauthenticated is safe: it discloses deployment flavor only — no tenant
  data, no secrets.

*(as built, 2026-11-30)*
- The response is computed once at start-up (`app.state.edition`, set
  after the extension loop) and served with `Cache-Control: public,
  max-age=300`. A browser can therefore keep showing the old edition for up to
  five minutes after a strategy change (evaluation, Issue 3).
- The feature registry is `register_edition_feature(slug)` in
  `app/extensions.py` (lower-case slug, at most 64 characters). It is
  idempotent, malformed slugs raise, and a registration made after start-up is
  ignored. `services/edition.py::describe_edition()` builds the response.
- An unknown `EDITION` value fails settings validation.

### Frontend

- `useEdition()` hook (`src/hooks/useEdition.ts`) — TanStack Query,
  `staleTime: Infinity`; `EditionContext`/`EditionProvider`
  (`src/contexts/EditionContext.tsx`) mounted in `App.tsx` above the router —
  client-state-per-concern per the frontend-state-management standard.
  Components consume `useEditionContext()` only (never `useQuery` directly).
- `SetupWizard.tsx` / `AccountStep`: render the BYO credentials form when
  `provisioning_strategy === "byo_credentials"`; for any other slug render a
  neutral `ExternalProvisioningStep` ("Your phone service is provisioned
  automatically…") that polls wizard status until the step advances. The
  cloud frontend replaces this component with its real flow.
- **Tenancy-gated UI** (added 2026-11-29): surfaces that only make sense for
  a dedicated provider account are hidden when `provider_tenancy ===
  "shared"` — the diagnostic snapshot action (WS6) and any copy that tells
  the user to open their provider portal. The decision is made on
  `provider_tenancy`, a typed enum, never on the strategy slug.
- **Composition model for cloud-only pages**: the OSS frontend adds a library
  entry (`src/lib.ts`) exporting pages, layout components, contexts, hooks,
  and the generated API types, plus a `package.json` `exports` map pointing at
  **source** (keep `"private": true` — it only blocks registry publishing,
  not git/workspace/file installs; amended at WS4 implementation review
  2026-11-30; no built-library/rollup step — the
  consuming app compiles the sources with its own identical Vite toolchain
  and adds the package path to Tailwind's `@source` scan). The private repo
  is a separate small Vite app depending on the OSS frontend as a git package
  pinned to the same release tag as the backend; it owns only its shell
  (router, signup, `ManagedProvisioningStep`, billing/admin pages) and
  imports everything else. No runtime plugin loading, no build flags inside
  the OSS app — OSS `pnpm build` output stays byte-identical for
  self-hosters. Cloud-only API types come from running orval against the
  cloud backend's OpenAPI (extension routes register on the same app).
- Types for `EditionResponse` flow Python → OpenAPI → generated TS per the
  type-flow standard.

*(as built, 2026-11-30)*
- `useEdition` sets `staleTime`/`gcTime: Infinity` and `retry: false`, and
  aborts after `EDITION_TIMEOUT_MS` (3 s). On any error or timeout,
  `EditionProvider` serves `SELF_HOSTED_EDITION` with `isFallback: true`. The
  fallback **fails open** to self-host UI. On a managed deployment the backend
  still refuses with 409s, but during an edition outage the user sees the BYO
  form and the snapshot action (evaluation, Issue 4).
- The context value is `edition`, `isLoading`, `isFallback`, `hasFeature`
  (deny-by-default) and `isDedicatedTenancy`. Dedicated-only surfaces are
  gated on "loaded **and** dedicated", not on "not shared".
  `useEditionContext` throws outside the provider. `test/edition.tsx` provides
  `TestEditionProvider`.
- `AccountStep` switches on the strategy: a loading placeholder, then the BYO
  form (the internal `ByoCredentialsStep`) or `ExternalProvisioningStep`, which
  polls through `useWizardStepPolling` every 5 s. `SetupWizard` renders
  `AccountStep` directly and has **no slot** for a managed app to substitute
  its own step. Until one is added, the cloud app would have to fork
  `SetupWizard` (evaluation, Issue 2).
- Tenancy-gated surfaces as built: the `Diagnostic.tsx` run button,
  `?trigger=true` prompt and "Try again"; the "Full Diagnostic" link in
  `DiagnosticsCard.tsx`; and the incoming-call tip in `TestCallStep.tsx`, which
  is replaced by a tip that does not mention the portal. Other VoIP.ms naming
  is unchanged (see "Not in WS8").
- Library entry: `src/lib.ts`. `package.json` is renamed to
  `howdybox-frontend`, keeps `"private": true` and adds `exports` (`.` →
  `./src/lib.ts`, `./index.css` → `./src/index.css`). `NavBar` moved to
  `components/NavBar.tsx` so it can be exported. `main.tsx` does not import
  `lib.ts`. The bundle is functionally the same, but because the import graph
  changed it was not checked to be byte-identical to the previous build.

### Tests

- Backend: endpoint shape; extension-contributed feature slug appears;
  unauthenticated access.
- Frontend (Vitest): `AccountStep` renders creds form for `byo_credentials`
  and `ExternalProvisioningStep` otherwise; `ExternalProvisioningStep`
  status polling (fake timers); `useEdition` caching; provider wiring;
  snapshot action hidden under `shared` tenancy and present under
  `dedicated`.

---

## WS5 — License, contributions, positioning

1. **`LICENSE`** at repo root: verbatim GNU AGPL-3.0. `README.md` license
   section replacing "TBD": AGPL-3.0 for this repo; the hosted service
   includes proprietary extensions not in this repo.
2. **Contribution policy**: `CONTRIBUTING.md` requiring a **CLA** (copyright
   assignment or broad license grant to the project owner). Rationale: AGPL +
   closed cloud package is only sustainable while the owner can relicense the
   whole; DCO alone does not grant that. (Decision recorded here; a
   lightweight CLA-assistant bot is an implementation detail.)
3. **`MISSION.md` reconciliation**: replace the implicit "no intermediary"
   framing with an explicit two-track privacy stance — self-hosted: your
   infra, your VoIP.ms account, no third party; managed: HowdyBox is the
   VoIP.ms account holder, and commits to no call-audio recording/transit,
   minimal metadata retention, and data export. COPPA/FERPA posture note
   added to `product-knowledge/philosophies/compliance-awareness.md`.
4. **Compliance-debt entries** (`product-knowledge/compliance-debt.md`):
   - Per-tenant encryption keys (single global `ENCRYPTION_KEY` today) —
     deferred; priority raised by managed launch.
   - Managed-service DPA/ToS/privacy policy — deferred to private-repo
     launch work.
   - *(added 2026-11-29)* **Shared provider credential**: under shared
     tenancy one provider credential reaches every household's telephony
     configuration and call metadata. Per-tenant encryption keys do not
     mitigate this (delegated rows hold no secret). Mitigations in scope
     here: WS1 + WS6 isolation, credential held outside the database.
     Deferred: rotation procedure, access audit trail for the credential.
   - *(added 2026-11-29)* **Unscoped time-condition read** under shared
     tenancy (data-minimization gap bounded by the WS6 filter; see WS6 Known
     limits).
5. **Repo hygiene for OSS release**: `.env.example` audit (staleness noted:
   "per-user" comment), no real hostnames/IDs in committed docs (Railway IDs
   currently live only in memory/CI secrets — verify), `SECURITY.md` with a
   disclosure contact.

*(as built, 2026-11-30)* All text is drafted and marked DRAFT for owner and
legal review. `CONTRIBUTING.md` requires a CLA but adopts no CLA text.
`SECURITY.md` points at GitHub private vulnerability reporting, which is not
yet enabled on the repo. The compliance-debt entries are CD-016 to CD-019.
`.env.example` documents `EDITION`, `ENABLED_EXTENSIONS`, `PROVIDER` and
`PROVISIONING_STRATEGY`. The hygiene check of item 5 found that the Railway
service IDs **are** in a committed file (`.github/workflows/deploy-production.yml`).
It also found the household's DID and sub-account name in older specs, a
migration and tests. These are left for the owner; they remain in git history
(evaluation, Issue 7).

---

## WS6 — Provider scope (correctness under a shared provider account)

*New 2026-11-29.* Under `SHARED` tenancy one credential reaches every
household's objects, so two things the core takes for granted stop being
true: that an account's credentials are *its own*, and that a provider
listing returns only *its* data.

### Credential kinds

The encrypted `provider_account.encrypted_credentials` blob becomes a
discriminated union. **No schema migration**: the column is already an opaque
blob, and a blob with no `kind` is read as `direct` (every existing row).

```python
# app/repositories/voipms/credentials.py  (Pydantic, discriminated on `kind`)
class VoipMsDirectCredentials(BaseModel):
    kind: Literal["direct"] = "direct"
    api_username: str
    api_password: str

class VoipMsDelegatedCredentials(BaseModel):
    kind: Literal["delegated"]
    resolver: str              # slug registered by an extension
    scope: VoipMsScope         # this household's slice of the provider account

VoipMsStoredCredentials = Annotated[
    VoipMsDirectCredentials | VoipMsDelegatedCredentials,
    Field(discriminator="kind"),
]
```

A `delegated` row holds **no secret** — only the name of a resolver and the
household's scope. The deployment credential lives wherever the extension
keeps it (environment/secret store) and is rotated in one place, not in one
row per household.

```python
# app/providers/credentials.py
class CredentialResolver(Protocol):
    slug: str
    def resolve(self) -> Mapping[str, str]: ...   # opaque to this module

CREDENTIAL_RESOLVERS: dict[str, CredentialResolver]
def register_credential_resolver(r: CredentialResolver) -> None
```

The resolver returns an opaque mapping; the provider adapter that asked for
it validates the shape (VoIP.ms: `VoipMsDirectCredentials`). The generic
module names no provider type (WS8).

OSS registers no resolver. A `delegated` row whose resolver is not registered
raises `ProviderAccessUnavailableError` (→ 503, generic detail) — it never
falls back to any other credential.

*(as built, 2026-11-30)* `VoipMsCredentials` is kept as the direct-row writer.
It still writes the same JSON without a `kind`, gains `from_mapping` and a
`repr` that omits the password, and refuses a delegated row. Readers use
`parse_stored_credentials` / `load_stored_credentials`, and an extension builds
a delegated blob with `delegated_credentials_payload`. A stored blob that
cannot be parsed returns 503 with no content echoed. Before this it was an
unhandled `KeyError`. The generic module adds `resolve_credentials(provider,
resolver_slug)`, which returns 503 for an unregistered **or** failing resolver
and never echoes the resolver's text, and `reset_credential_resolvers()`
(tests).

### Provider scope

```python
# app/repositories/voipms/scope.py
class DidFees(BaseModel):
    monthly: str     # money as strings
    setup: str
    minute: str

class VoipMsScope(BaseModel):
    client_id: str                    # provider's client identifier
    package_id: str | None = None     # applied to lines created in this scope
    did_fees: DidFees | None = None   # applied to numbers ordered in this scope
```

`VoipMsScope` is provider vocabulary and lives beside the provider's other
value objects. The values are per-household data written by the extension at
provisioning time; core holds no defaults for them.

### Provider access (replaces the bare client in `dependencies.py`)

```python
@dataclass(frozen=True)
class VoipMsAccess:
    client: VoipMsClient
    scope: VoipMsScope | None      # None = the whole provider account is ours

def get_voipms_access(session, account_id) -> VoipMsAccess
def get_voipms_access_for_phone(session, did, account_id) -> VoipMsAccess
```

These replace `get_voipms_client` / `get_voipms_client_for_phone` (the WS1
ownership hard-fail carries over unchanged). *Placement amended 2026-11-30:*
they are private to the VoIP.ms adapter (`app/repositories/voipms/`), called
from its `bind()`; routers reach a provider only through `get_provider`
(WS8a) and never see `VoipMsAccess`. Every `VoipMs*Repository`
constructor takes `VoipMsAccess` instead of `VoipMsClient`. Services and
routers stay provider-agnostic: they hold a `BoundProvider` and the
repositories it hands out, and never see the access object or its `scope`
(layering standard).

Invariant, enforced at construction and tested: `scope is None` **iff** the
active strategy's tenancy is `DEDICATED`. A `SHARED` deployment that resolves
an unscoped access object raises `ProviderAccessUnavailableError` rather than
operate on the whole account.

*(as built, 2026-11-30)* There is a single builder,
`get_voipms_access(session, row, tenancy)` in
`repositories/voipms/adapter.py`. It takes the row that `get_provider` already
chose, so there is no `_for_phone` variant, and the DID hard-fail stays in
`get_provider`. `VoipMsAccess` holds `client`, `scope` and the household's
`OwnedProviderRefs` (stored time-condition ids and recorded mailboxes, read
lazily from the account-scoped tables), because the time-condition filter and
the scoped voicemail listing need them and repositories hold no session.
Tenancy reaches the adapter as a required keyword argument on
`bind(..., tenancy=)` and `check_connection(..., tenancy=)`. `get_provider`
passes the active strategy's tenancy, so the adapter never imports services.
A mismatch returns 503 and builds no client. The VoIP.ms adapter declares
`shared_tenancy=True` (flipped in this change). A scoped binding has
`account_snapshot=False`, and a delegated row is labelled "Managed phone
service". `ProviderAccessUnavailableError` carries a `reason` that is logged
and never returned. A provider `invalid_client` rejection becomes
`ProviderAccessUnavailableError` (`errors.raise_if_scope_rejected`).

### Scoped behavior, call by call

The repository decides; the client just gains the parameters. "Unscoped" is
today's behavior, byte for byte.

| Concern (repository) | Unscoped (today) | Scoped |
|---|---|---|
| Line directory — list numbers | `getDIDsInfo` | `getDIDsInfo client=<client_id>` |
| Line directory / parental controls — list voicemail boxes | `getVoicemails` | Only mailboxes referenced by the account's own `phone` rows / routing. `getVoicemails client=<client_id>` exists and is honoured by the provider, but a mailbox created through the API has no documented way to be given a client owner, so the provider filter alone would hide the household's own boxes. Never the unfiltered list |
| Parental controls — sub-account fallback scan | `getSubAccounts` (all) | `getSubAccounts account=<client_id>` |
| Call history — incoming | `getCDR calltype=incoming`, filtered by destination when a DID is given | `getResellerCDR client=<client_id>`; then the same destination filter |
| Call history — outgoing | `getCDR calltype=outgoing [account=…]` | `getResellerCDR client=<client_id> [account=…]` |
| Balance | `getBalance` | `getResellerBalance client=<client_id>` (the household's ledger, not the operator's funds) |
| Routing / diagnostics — time conditions | `getTimeConditions` (all) | Same call (the API has no filter), then **discard every time condition whose ID is not stored for this account** before use |
| Wizard — create line | `createSubAccount` | `+ reseller_client=<client_id>`, `reseller_package=<package_id>` when set |
| Wizard — order number | `orderDID` | `+ account=<sub-account>`, and `monthly`/`setup`/`minute` from `did_fees` when set (orders and assigns in one call) |
| Parental controls — create voicemail box | `createVoicemail` | Same call — the API documents no client parameter for it. The created mailbox number is recorded against the account so the scoped listing can find it |
| Wizard — purchase precheck | provider balance threshold | moved to `ProvisioningStrategy.authorize_purchase` (WS3) |

*(as built, 2026-11-30)* Where the code differs from the table, or goes
further:
- **Voicemail listing.** Calls `getVoicemails` with no `client` parameter and
  filters in memory to the household's recorded mailboxes plus the `vm:`
  targets (routing and failovers) of its own numbers. Like the time-condition
  read, this reads the whole list.
  `ParentalControlsProviderRepository.create_voicemail` now returns the mailbox
  it actually created, and the service records that number.
- **Mailbox allocation** (both tenancies; the first attempt in a dedicated
  deployment is unchanged). Any `used_*` status counts as taken. The
  repository then retries with a random 4-digit number, up to 3 attempts in
  total, before returning the usual provider error.
- **Reseller balance mapping.** `calls_in_progress=0` (the provider does not
  report it) and `time_played=time_total`.
- **Scoped `orderDID`.** Takes `account` from the `account:` routing. If no
  `did_fees` are set, it sends `0.00` for all three fees.
- **WS7 read-backs under scope.** The sub-account read-back and the snapshot
  of existing ids use `getSubAccounts account=<client_id>`. The time-condition
  and filter read-backs send no `client` (the provider ignores it). They stay
  safe because a filter is keyed by an owned DID and a time-condition name
  embeds the DID (`HBwd_<did>`), and the match also requires every value and
  an id that is new since the pre-create listing.
- **Wizard number adoption.** Under `SHARED` tenancy,
  `WizardService._assert_did_adoptable` also requires the read-back number to
  be routed to this session's sub-account. An empty session sub-account is
  refused. The service keys this on `strategy.provider_tenancy`, never on
  scope.
- **Per-line diagnostics without a DID.** `GET /api/diagnostics` used to read
  the whole account's `getDIDsInfo` and check its first number. Scoped, it now
  lists `getDIDsInfo client=` (found by the isolation suite).
- **Time-condition filter, self-host release note.** ~~A line routed through a
  time condition that HowdyBox did not create now resolves to no sub-account.
  Re-saving the schedule in HowdyBox recreates a known condition.~~
  *(amended 2026-11-30, PR review)* The filter applies only under `SHARED`
  tenancy (scoped access). Under `DEDICATED` tenancy the whole provider
  account is the household's, so every time condition is followed, including
  ones made in the provider portal or whose stored id drifted; self-host
  routing resolution is unchanged from before WS6.

**Call-history timestamps (timezone-strategy standard).** `getResellerCDR`
results go through the same normalization as `getCDR`
(`repositories/voipms/cdr.py::_cdr_datetime_to_utc`); `CallRecord.date` stays
UTC. `getCDR`'s `timezone=0` is known to mean "UTC plus US-Eastern DST", not
true UTC. Whether `getResellerCDR` shares that quirk is **unverified** and must
be established **before shared tenancy is used in production** by a controlled
call and a future-dated-row check against a real shared account — not assumed
from the docs, and not inferred from a relative "N minutes ago" reading.
*(Amended 2026-11-30 at WS6 review, pending owner confirmation: the gate was
"before WS6 merges". OSS registers no credential resolver, so `SHARED`
tenancy — and with it `getResellerCDR` — is unreachable without the private
extension; merging WS6 cannot expose the unverified path.)*

The time-condition filter applies in **both** tenancies: it is correct for
self-host too and removes an over-read.

**What the provider can and cannot scope** (checked 2026-11-29 against the
published WSDL, the portal API reference and read-only calls on a real shared
account). A client parameter exists on a minority of methods: the client
lifecycle and ledger methods, `getDIDsInfo`, `getSubAccounts` (via `account`),
`getResellerCDR` / `getResellerSMS` / `getResellerMMS`, `getCallTypes`,
`getVoicemails`, the sequences methods, and `createSubAccount` /
`setSubAccount` / the `orderDID` family for assignment. **No client parameter
exists for caller-ID filtering, time conditions, DID routing, E911, or the
other feature listings** (ring groups, IVRs, forwardings, call hunting,
queues, DISAs, SIP URIs). `getTimeConditions` and `getCallerIDFiltering`
silently ignore an unknown `client` parameter and return the whole account —
so an unsupported filter fails **open**, and a scoped read must never rely on
passing one speculatively. The WSDL under-reports: `getVoicemails client=` is
honoured although the WSDL does not list it.

Calls keyed by a single owned identifier (`getRegistrationStatus`,
`getSubAccounts account=<sub-account>`, `getDIDsInfo did=`,
`getCallerIDFiltering did=`, `setCallerIDFiltering`, `delCallerIDFiltering`,
`setTimeCondition`, `delTimeCondition`, `setDIDRouting`, `setSubAccount`,
`delSubAccount`, the `e911*` family) need no scope parameter — the provider
offers none. Their safety under `SHARED` tenancy rests entirely on WS1's
ownership rule.

Fleet-wide namespaces under `SHARED` tenancy: sub-account usernames, voicemail
box numbers and time-condition names are unique across the whole provider
account. The existing username-collision retry stands; mailbox allocation must
not assume the account's own boxes are the only ones (allocate, and on a
"taken" error pick again — same pattern as usernames).

### Diagnostic snapshot

`GET /api/diagnostics/snapshot` captures the entire provider account by design
(a dozen unscoped listings). Under `SHARED` tenancy that is every household's
configuration.

- When `scope is not None` the endpoint returns **409**
  `{"detail": "Not available on this deployment"}` before any provider call.
- The frontend hides the action on `provider_tenancy === "shared"` (WS4).
- A fleet-level or per-household diagnostic for a shared deployment is the
  operator's tool and belongs to the extension, built on scoped reads.
- `GET /api/diagnostics` (the per-line check) stays available: its calls are
  keyed by an owned DID/sub-account, plus the filtered time-condition read.

*(as built, 2026-11-30)* New endpoint **`GET
/api/diagnostics/snapshot/availability`**. It returns 204 when a capture is
possible and otherwise the same 409, with no provider call. The snapshot
stream uses `EventSource`, which cannot read a non-200 body, so when the stream
fails before sending any data, `useSnapshot.ts` probes this endpoint and shows
its 409 detail instead of "Connection lost". This is an additive API change.

### Household-scoped wizard sessions (as built, 2026-11-30)

The adversarial review found that a wizard session belonged to the **user**,
not the household. After accepting an invitation into household A, a user
could read the SIP password of the line they had started in household B and
cancel (`delSubAccount`) it. Fix:
- `WizardSession.account_id`, added by its own reversible revision
  `q7r8s9t0u1v2`. The backfill attributes a session through its `phone_id`, or
  to the sole account when the database has exactly one. Any other session is
  stored under the user's membership only to satisfy NOT NULL, and is
  **deactivated** so it can never be resumed. With no membership and several
  accounts, the migration aborts.
- `WizardRepository.get_active_session(user_id, account_id)` and
  `create_session(user_id, account_id, path)`. `_get_phone` rejects a phone
  outside the session's account. `get_ata_config` and `complete_wizard` take
  `account_id`.
- `AccountService.accept_invitation` and `remove_member` deactivate the user's
  active sessions (`deactivate_user_sessions`).

### Known limits (accepted, logged)

- `getTimeConditions` cannot be scoped at the provider, so under shared
  tenancy each use reads the deployment's whole list before filtering. It is
  held in memory for the request only, never returned, never logged. Cost
  grows with the number of households; caching or a provider-side alternative
  is future work, not part of this spec.
- One credential carries every household's traffic, so provider rate limits
  and outages are deployment-wide. Not addressed here.

### VoIP.ms client additions

Raw API coverage only, no logic (client layer rule): `get_reseller_cdr`,
`get_reseller_balance`; optional `client` on `get_dids_info`; optional
`reseller_client` / `reseller_package` /
`reseller_nextbilling` on `create_sub_account`; optional `account` / `monthly`
/ `setup` / `minute` on `order_did`. Response models mirror the API.

### Transport reuse

Extract the request path from `VoipMsClient` into
`app/clients/voipms_transport.py::VoipMsTransport` — credential injection,
base URL, `httpx` lifecycle, and the credential-free error conversion that
keeps the request URL (which carries the API password) out of every log.
`VoipMsClient` composes it; behavior is unchanged. It is a public,
semver-stable contract so an extension that needs provider methods the core
does not wrap builds on the same security-sensitive code instead of copying
it.

*(as built, 2026-11-30)* `VoipMsError`, `VoipMsIndeterminateError`,
`IndeterminateReason` and `BASE_URL` live in the transport module and are
re-exported from `app.clients.voipms`. The transport re-raises pre-send httpx
errors (connect or pool timeout, connect error, any `RequestError`) as the
same type with a fixed message. The new error has no `request` (its URL
carries the password) and no chained original, and its classification is
unchanged.

### Edge cases

- `delegated` row, resolver registered, provider rejects the scope's
  `client_id` → `ProviderAccessUnavailableError` → 503. Not retried, not
  degraded to an unscoped read.
- Scoped CDR for a household with no calls → empty list (`no_cdr` handling
  as today).
- `did_fees` absent in scope → number is ordered and assigned with zero
  fees; `package_id` absent → line created with the client but no package.
  Both are valid provider states; neither is an error.
- Mixed deployment (some rows `direct`, some `delegated`) is **not
  supported**: tenancy is per deployment. A row whose kind contradicts the
  active tenancy fails with `ProviderAccessUnavailableError`.
- Under `SHARED` tenancy *(amended 2026-11-30, PR review: not under
  `DEDICATED`)*, a time condition referenced by an owned DID's routing but not
  stored for the account (drift, or created by hand at the provider) is
  treated as unknown:
  the existing "routing may be inaccurate" degraded path, never a read of a
  foreign object.

### Tests

- **Shared-tenancy isolation suite** (the acceptance bar for WS6): two
  accounts whose `provider_account` rows are `delegated` to the same resolver
  with different `client_id`s, driven against a recording fake client holding
  both households' objects. Exercise every router. Assert: (a) every listing
  call carries the caller's `client_id`; (b) no response contains the other
  household's DID, sub-account, mailbox, contact, time condition or call
  record; (c) no provider call carries an identifier belonging to the other
  household; (d) snapshot → 409 with zero provider calls.
- Dedicated-tenancy oracle: the entire existing suite passes unmodified, and a
  call-log assertion shows no `client` / `reseller_*` parameter is ever sent.
- Credentials: a legacy blob with no `kind` parses as `direct`; round-trip of
  both kinds; unregistered resolver → 503; kind/tenancy mismatch → 503.
- `VoipMsTransport`: an HTTP error never surfaces the request URL or password
  in the exception text or logs (existing test, re-pointed).
- Time-condition filter: a foreign time condition in the provider response is
  ignored for routing resolution under `SHARED` tenancy. *(amended 2026-11-30,
  PR review: under `DEDICATED` tenancy every time condition on the account is
  followed, and an unrecorded one still resolves.)*
- Scoped call history: timestamps normalized to UTC across a DST boundary
  (same fixtures as the existing CDR normalization tests, fed through the
  scoped path).

---

## WS7 — Provider write reliability

*New 2026-11-29. Independent of the managed service; self-hosters hit the same
provider behavior.*

The provider API regularly answers a **successful** write with something that
is not a success payload — a timeout, an empty body, an HTTP 5xx from the
edge — and equally can fail a write that never applied. Today
`response.json()` on an empty body raises an unhandled decode error, and the
wizard treats any exception from `orderDID` as "not purchased" even when the
number was bought.

### Indeterminate outcome

```python
class VoipMsIndeterminateError(VoipMsError):
    """The request was sent; whether it applied is unknown."""
```

The transport raises it for: timeout or connection loss after the request was
sent, an empty or non-JSON body, and HTTP 5xx. HTTP 4xx and a JSON body with a
non-success `status` remain definite failures (`VoipMsError`), as today.

*(as built, 2026-11-30)* The error carries an `IndeterminateReason`
(`StrEnum`). A 5xx keeps `status="http_error"` and its old message. Pre-send
failures (`ConnectTimeout`, `PoolTimeout`, `ConnectError`) are not
indeterminate, because the request never left. On reads, a connection lost
after sending is still classified as `"unreachable"`, as before WS7. The
provider-agnostic `ProviderWriteUnconfirmedError` lives in
`repositories/protocols.py`. Its subclass `NumberOrderUnconfirmedError`
(raised by `order_did` and `find_did`) maps to a purchase-specific 503: "We
couldn't confirm your number purchase. Try again — we'll check first and won't
buy it twice." Other unconfirmed writes return the generic 503.

### Confirm by read-back (never blind retry)

For writes that create or buy something, the repository resolves an
indeterminate outcome by reading provider state. A create is **never** simply
re-sent.

| Write | Read-back | Present → | Absent → |
|---|---|---|---|
| `orderDID` | `getDIDsInfo did=` | success **only if the number is this household's** (see below); continue the wizard | `ProviderWriteUnconfirmedError` |
| `createSubAccount` | `getSubAccounts account=<username>` | success, adopt the returned ID | one retry of the create, then error |
| `setCallerIDFiltering` (create) | `getCallerIDFiltering did=` matched on caller ID | success, adopt the ID | one retry, then error |
| `setTimeCondition` (create) | `getTimeConditions` matched on name | success, adopt the ID | one retry, then error |

- **"Present" is not enough for `orderDID`.** Under shared tenancy
  `getDIDsInfo did=` finds a number owned by *any* household, so presence
  alone would let one household adopt another's number. The read-back
  confirms the purchase only when all of these hold: no `phone` row for that
  DID exists under a different `account_id`; and, when scoped, the DID's
  provider assignment is the sub-account this wizard session created.
  Otherwise the result is `DIDNotAvailableError` (the existing "taken" path),
  never adoption.
- `orderDID` is the only write with **no** automatic retry: a second order
  spends money. `ProviderWriteUnconfirmedError` maps to **503** with a generic
  detail; the wizard step stays where it was and can be re-submitted, at which
  point the read-back runs again first.
- If the read-back itself fails, the outcome stays indeterminate → same 503.
  Nothing is persisted on a guess.
- Updates and deletes that are naturally idempotent (`setDIDRouting`,
  `setSubAccount`, deletes, updates by ID) are retried once on an
  indeterminate outcome; no read-back needed.
- The wizard's "persist immediately after purchase" rule is kept and now also
  fires on a read-back-confirmed purchase, so a bought number is never left
  unrecorded.

*(as built, 2026-11-30)*
- **Read-back table, as implemented.** `createSubAccount` lists sub-accounts
  (scoped `account=<client_id>` under WS6) and matches the `<main>_<username>`
  suffix. A filtered call with the bare username could miss a real create.
  `setTimeCondition` matches on the name (against the provider's 15-character
  truncation) **and** every value sent. Both adopt only an object whose id is
  **new since a listing taken before the create**
  (`write_reliability.snapshot_ids`), so a pre-existing object, such as another
  line's sub-account, is never adopted. More than one match, or a failed
  pre-create listing followed by an indeterminate outcome, gives
  `ProviderWriteUnconfirmedError` with no retry. Filters keep the specified
  rule, which is the existing `used_filter` reconciliation. The helpers are in
  `repositories/voipms/write_reliability.py`: `create_confirmed`,
  `retry_once_if_indeterminate` and `read_back_or_unconfirmed`.
- "Absent" is only a definite answer: success without the object, or
  `no_did` / `invalid_did` / `no_account` / `no_filter` / `no_timecondition`.
  Any other read failure counts as unknown and returns the 503.
- If the retry of an idempotent write is also indeterminate, the error
  propagates through the existing 502/504 paths, not the 503.
  `createVoicemail` and `e911Provision` are neither retried nor read back.
- **Pending-order marker.** A re-submission needs to know that an earlier
  order was unconfirmed. On `ProviderWriteUnconfirmedError` the session's
  `step_data["pending_did_order"]` records `{did, billing_type,
  friendly_name}`, committed before the error is re-raised. The next
  submission reads back the **pending** number before the strategy veto and
  before ordering. If the number is present it is adopted, even when the user
  now asked for a different number. The `phone` row then records the earlier
  order's `billing_type` (what the provider charges), and its `friendly_name`
  when a different number was adopted. A re-submission of the same number
  keeps the new name unless it is empty. A marker that holds only `did`
  (written before 2026-11-30's verification fix), or one with an unknown
  billing type, falls back to the request's values. If the number is absent,
  the marker is cleared and the normal order runs.
- `PurchaseNumberResponse.adopted_earlier_order` (default `false`, an additive
  API field) is true when the earlier order's number was recorded instead of
  the one just picked. `step_data.did_purchase.adopted_earlier_order` is
  written only when the value is true.
- If this household already has a `phone` row for the number (for example,
  adopted from the line listing while the order was unconfirmed), the purchase
  completes that row instead of creating a duplicate.

### Tests

- Transport: empty body, non-JSON body, 5xx and post-send timeout each raise
  `VoipMsIndeterminateError`; 4xx and non-success JSON raise `VoipMsError`.
- `orderDID` indeterminate + number present on read-back → wizard advances,
  `phone` row persisted, **exactly one** `orderDID` in the call log.
- `orderDID` indeterminate + number absent → 503, no `phone` row, exactly one
  `orderDID`. Re-submission performs the read-back before ordering.
- Create-then-indeterminate for sub-account, filter and time condition:
  adopts the existing object, no duplicate created.
- Shared tenancy: `orderDID` indeterminate for a DID that the fake provider
  shows assigned to **another** household's sub-account → `DIDNotAvailableError`,
  no `phone` row, the other household's row untouched.

---

## WS8 — Provider portability (the adapter boundary)

*New 2026-11-30.* The project continues on VoIP.ms. This workstream makes that
a choice the rest of the core cannot see: a second provider must be addable as
one new adapter package, with no edit to a service, a router or a table.

### Where the core stands today

Already in place: provider-agnostic ABCs in `app/repositories/protocols.py`,
services that take them by injection, VoIP.ms implementations under
`app/repositories/voipms/`, and a generic `provider_account` table.

Four gaps keep that from being a working adapter boundary:

| # | Gap | Evidence (`main` @ `ce8cf90`) |
|---|---|---|
| G1 | **Composition is hard-wired.** Routers and `dependencies.py` build `VoipMs*Repository` objects directly; nothing selects an implementation from `provider_account.provider` | `routers/{cdr,balance,diagnostics,parental_controls,wizard}.py`, `dependencies.py:56,69` |
| G2 | **The parental-controls contract is VoIP.ms mechanism, not intent.** It exposes caller-ID filters, time conditions and routing strings, and the *service* composes `tc:` / `account:` / `vm:` / `sys:busy` strings, the two-time-condition weekday/weekend chain, the 15-character name and the US-Eastern hour conversion. (The layering standard records this as an accepted "thin-command" exception; 8b ends it) | `protocols.py` `ParentalControlsProviderRepository`; `services/parental_controls.py:94-156, 335-367, 782-887`; `services/diagnostics.py:61` (`startswith("vm:")`) |
| G3 | **The wizard contract passes provider parameters through.** `**params: str` on sub-account calls, `pop` / `billing_type` / `dialtime` / `cnam` on `order_did`; the wizard service imports the concrete VoIP.ms repository and credential classes | `protocols.py` `WizardProviderRepository`; `services/wizard.py:52-53, 162, 325, 334` |
| G4 | **Provider names leak** into generic modules, persisted columns and API fields | `protocols.py:19` (`VoipMsError`); `services/diagnostics.py:13`; `routers/diagnostics.py:12,100`; `routers/health.py:15,31` (hard-coded provider URL); `models/snapshot.py:10`; `Provider`-typed model field and `ProviderAccountRepository` signatures; `allowed_contact.voipms_filtering_id`; `phone_schedule.voipms_tc_id`; `has_voipms_credentials`; `HealthResponse.voipms`; `VoipMs*` wire models in `app/models/` |

G2 is the one that matters. The providers evaluated as alternatives store no
rules at all: they ask the application what to do when a call arrives. A
contract made of "create a time condition" cannot be implemented by them, so
the contract must say *what the household wants*, and the adapter must decide
*how the provider achieves it*.

### The rule

> **Contracts state intent in HowdyBox terms. Adapters own mechanism.**
> Nothing outside a provider's package names that provider's objects,
> parameters, identifiers' formats, limits or quirks.

This is the existing layered-architecture standard taken to its conclusion;
the standard doc is amended to say so (see Standards).

**What this buys, plainly.** Nothing changes for a self-hoster today. WS8 is
optionality for the project: it keeps a provider switch a contained piece of
work. 8a is small and also tidies where WS3 and WS6 land. 8b is the larger
refactor and is **not ready to implement from this document** (see 8b).

### WS8a — Composition: adapter, registry, enforcement

```python
# app/providers/base.py
@dataclass(frozen=True)
class ProviderCapabilities:
    account_snapshot: bool        # whole-account raw capture available
    shared_tenancy: bool          # correct under ProviderTenancy.SHARED (WS6)

class ProviderAdapter(ABC):
    slug: str                     # value stored in provider_account.provider
    capabilities: ProviderCapabilities

    @abstractmethod
    def bind(self, session: Session, account: ProviderAccount) -> "BoundProvider": ...
    @abstractmethod
    async def verify_connection(self, raw: Mapping[str, str]) -> VerifiedConnection: ...
    @abstractmethod
    async def check_connection(self, session: Session, account: ProviderAccount) -> None: ...
    @abstractmethod
    def describe_connection(self, account: ProviderAccount) -> ConnectionSummary: ...
    @abstractmethod
    async def ping(self) -> bool: ...          # unauthenticated reachability, for /health

class BoundProvider(ABC):
    """One request's access to one provider account."""
    capabilities: ProviderCapabilities
    def cdr(self) -> CdrRepository: ...
    def balance(self) -> BalanceRepository: ...
    def line_directory(self) -> LineDirectoryRepository: ...
    def diagnostics(self) -> DiagnosticsRepository: ...
    def remediation(self) -> RemediationRepository: ...
    def parental_controls(self) -> ParentalControlsProviderRepository: ...   # today's ABC
    def provisioning(self) -> WizardProviderRepository: ...                  # today's ABC
    def account_snapshot(self) -> AccountSnapshotSource: ...                 # raises if unsupported
    async def close(self) -> None: ...
```

```python
# app/providers/registry.py
PROVIDERS: dict[str, ProviderAdapter]
def register_provider(adapter: ProviderAdapter) -> None     # duplicate slug raises
def get_adapter(slug: str) -> ProviderAdapter               # unknown → ProviderAccessUnavailableError

# app/config.py
Settings.provider: str = "voipms"      # env PROVIDER — the adapter used when no row exists yet

# app/dependencies.py
def get_provider(session, account_id, did: str | None = None) -> BoundProvider
```

**Selecting an adapter**

- *With a stored row* — `get_provider` is the **only** place a
  `provider_account` row becomes provider access. It carries WS1's ownership
  hard-fail (a `did` the account does not own → 404 before any provider call),
  looks the adapter up by the row's `provider`, and calls `bind`. With a `did`
  it resolves per phone, as `get_voipms_client_for_phone` does today. Without
  one it uses the account's row for `Settings.provider` (today's code filters
  on `Provider.VOIPMS`, so this is the same row). An unregistered slug raises
  `ProviderAccessUnavailableError` (→ 503), never a default adapter.
- *Before a row exists* (the wizard's connect step) and *with no account at
  all* (`/health`) — `get_adapter(Settings.provider)`.
- Start-up check, run after extensions have registered: the adapter named by
  `Settings.provider` exists; and if the active strategy's tenancy is `SHARED`
  its `shared_tenancy` is true. The VoIP.ms adapter declares
  `shared_tenancy=False` until WS6 merges and flips it in the WS6 change.

*(as built, 2026-11-30)* The adapter ABCs gained a required keyword `tenancy`
on `bind` and `check_connection` (WS6). WS6 has merged, and VoIP.ms declares
`shared_tenancy=True`. The start-up check is
`check_provider_configuration(slug, tenancy)` and runs in `create_app` after
the extension loop and after `check_provisioning_configuration`. The registry
also has `register_builtin_providers()` and `reset_registry()` (tests; reset by
a `conftest.py` fixture). `get_voipms_client`, `get_voipms_client_for_phone`
and `get_voipms_provider_account_id` are removed. `WizardService` takes a
required keyword `adapter` (services never import the registry). The wizard
router builds one `BoundProvider` lazily per request through
`open_wizard_service` (WS3). An unknown stored slug returns 503 with a generic
detail, and the slug is logged.

**Connection lifecycle through the adapter.** The wizard service today builds
a VoIP.ms repository from raw credentials, encrypts a `VoipMsCredentials`, and
decrypts `api_username` on every status call (`services/wizard.py:159-165,
325-346`). Those three become:

| Wizard need | Adapter method | Returns |
|---|---|---|
| Verify what the user typed, before any row exists | `verify_connection(raw)` | `VerifiedConnection`: credential payload to encrypt, provider native id, display facts (balance, server IP) |
| WS3's "working provider access" check on a stored row, direct or delegated | `check_connection(session, account)` | nothing; raises a domain error. The direct/delegated distinction stays inside the adapter |
| The account label shown in wizard status | `describe_connection(account)` | `ConnectionSummary(label: str)` |

The service stores and shows what it is given without reading it.

**Client ownership.** A `BoundProvider` creates one client for the request and
its `close()` closes it once. Repositories obtained from it do not close the
client (today each repository's `close()` does); services keep calling the
repository's `close()`, which becomes a no-op for bound repositories.

**Snapshot.** The snapshot stays a VoIP.ms raw capture and keeps its layering
exemption, but the router stops receiving a raw client: it asks
`provider.account_snapshot()`, which raises `CapabilityUnavailableError`
(→ 409 `{"detail": "Not available on this deployment"}`, zero provider calls)
when `capabilities.account_snapshot` is false or the access is scoped (WS6's
rule, same response). The VoIP.ms source wraps today's `SnapshotRepository`
and translates `VoipMsError` to a domain `SnapshotCaptureError` carrying
today's message text, so the endpoint's error responses are unchanged.

**Extensions.** The registry is keyed by string and the `provider` field is
retyped `str` (below), so nothing in core prevents an extension registering an
adapter. That is **not** a promised contract yet: `ProviderAdapter` and
`BoundProvider` are provisional until WS8b settles the two accessors that will
change (`parental_controls()`, `provisioning()`), and `register_provider` is
left out of the extension contracts table.

WS6's VoIP.ms-specific pieces (`VoipMsScope`, `VoipMsAccess`, credential
kinds) live wholly inside the VoIP.ms adapter. `CredentialResolver` and its
registry live in `app/providers/` (not `app/services/`), so the adapter never
imports upward.

**G4 clean-up in 8a (mechanical, no behavior change):**

| Today | After |
|---|---|
| `protocols.py` imports `VoipMsError` to classify failures | Each adapter classifies its own exceptions into `ProviderErrorKind`; `protocols.py` imports no provider module |
| `services/diagnostics.py` imports `build_parental_controls_summary` from `repositories.voipms` | The function reads only HowdyBox tables (its own docstring says it is not provider translation); it moves to core beside the diagnostics service |
| `services/diagnostics.py:61` tests `routing_target.startswith("vm:")` | `LineDiagnostics` gains a typed routing-kind field set by the repository; the service reads that |
| `routers/diagnostics.py` receives a raw client and catches `VoipMsError` for the snapshot | `provider.account_snapshot()` and `SnapshotCaptureError` (above) |
| `routers/health.py` calls a hard-coded provider URL | `get_adapter(Settings.provider).ping()` |
| `ProviderAccount.provider: Provider`, `ProviderAccountRepository` signatures typed `Provider` | Typed `str`. The column is already a string; no migration. The `Provider` enum remains as named constants for in-tree providers |
| `allowed_contact.voipms_filtering_id`, `phone_schedule.voipms_tc_id` | Renamed `provider_ref`. **Own Alembic revision**, reversible, after WS1's. About 60 references move with it (the parental-controls service, both snapshot modules, `test_snapshot_pc_anomalies.py`). Snapshot export keys are unchanged, with a test |
| `UserResponse.has_voipms_credentials`, `HealthResponse.voipms` | Add `has_provider_connection` and `provider`. Old fields stay populated, marked `deprecated` in OpenAPI, through the contract-anchoring release (the first tag, cut after WS6) and are removed in the minor release after it, with an upgrade note in the release notes. `HealthResponse.voipms` may be read by self-hosters' monitoring. The frontend's readers (about a dozen files) switch in 8a |
| `VoipMs*` wire-response models in `app/models/` | Move under `app/repositories/voipms/models/`. `app/models/` holds HowdyBox domain and API models only, except `models/snapshot.py` (snapshot exemption) |

**Deploy note for the rename.** Old code cannot run against the renamed
columns. The expectation is stop → migrate → start, with no window in which
old code serves against the new schema. The implementation plan must confirm
that this is how both the self-host compose stack and the hosted deployment
apply migrations today; if either rolls, the rename is split into add-copy /
switch / drop instead.

*(as built, 2026-11-30)* **The hosted deployment rolls.** Railway runs
`preDeployCommand = "alembic upgrade head"`, and the previous deployment keeps
serving until the new one passes its health check. Compose stops the old
container first. The rename is therefore split into **expand / switch /
contract**, and this branch ships **expand** only:
- **Expand** (revision `p6q7r8s9t0u1`). Adds `provider_ref` with
  `server_default ''` (so the previous release's inserts still work) and
  copies the data. The ORM attribute is named `provider_ref` everywhere but is
  still stored in the legacy column. An ORM listener mirrors every write into
  the new column. A Core `update()` bypasses the listener, as the model comment
  warns.
- **Switch** (a later release, separate hosted deploy). Re-copies legacy →
  `provider_ref`, maps the attribute to `provider_ref`, gives the legacy
  columns `server_default ''` and **reverses** the mirror (new → legacy),
  because the expand release still reads the legacy column during the switch
  window.
- **Contract** (after the switch is live). Drops the listener and
  `voipms_filtering_id` / `voipms_tc_id`.

A self-hoster may take switch and contract together. Both are tracked in
`tasks.md` "WS8a follow-ups". This deploy-window analysis was applied only to
the rename: WS1's and the wizard session's `account_id` columns are added NOT
NULL in one step (evaluation, Issue 1).

**Enforcement (8a).** An architecture test, plain pytest with `ast` (no new
dependency), fails the quality gate if any module under `app/services/`,
`app/routers/`, `app/models/`, `app/providers/base.py`,
`app/repositories/protocols.py` or `app/dependencies.py` imports from
`app.clients` or a provider package (absolute or relative `import` /
`from … import`; `importlib` calls with a literal provider path are also
flagged). Module-level allow-list, each entry with a one-line reason:
`services/snapshot.py` and `models/snapshot.py` (snapshot exemption),
`app/providers/registry.py` (composition root). No router is on it. The test
proves itself against a fixture module containing a forbidden import. The
allow-list may shrink, never grow, without a spec.

*(as built, 2026-11-30)* `tests/test_architecture.py` scans **all** of
`app/providers/`, not just `base.py`. It discovers provider packages as the
sub-packages of `app/repositories/` plus `app.clients`, and it fails on a
stale allow-list entry, so the list can only shrink. Other G4 details as
built:
- `routing_target_kind` (`RoutingTargetKind`) is on `LineDiagnostics`, not on
  `DIDRoutingInfo`, so the diagnostics API response is unchanged.
- Deprecated API fields use `json_schema_extra={"deprecated": True}`, which
  sets the OpenAPI flag without a runtime warning. A model validator rejects
  disagreement between the old and new fields.
- `VerifiedConnection.credential_payload` is the plaintext JSON
  (`repr=False`), and the service encrypts it without reading it.
  `provider_native_id` stays `""` for VoIP.ms.
- The snapshot source is `repositories/voipms/snapshot_source.py::VoipMsSnapshotSource`.
  It wraps `SnapshotService` with `owns_client=False`, and every VoIP.ms
  translator takes `owns_client`. Provider errors are classified by
  `repositories/voipms/errors.py::classify_provider_error`.
- The DB repository method names `update_contact_filtering_id` and
  `update_schedule_tc_id` are kept to limit churn (candidates for 8b).

### WS8b — Intent-level contracts (direction; needs its own spec)

> **Respecified 2026-11-30** in `specs/2026-11-30_feature_providerIntentContracts/`, which supersedes this section's direction and maps each constraint below to its design.

**Status: not implementation-ready.** Review on 2026-11-30 found that the
first draft of this section could not meet its own acceptance tests. What
follows is the agreed direction and the constraints any design must satisfy.
8b gets its own `/glados:spec-feature` pass before any code, scheduled after
the contract-anchoring tag.

**Direction.** The service says what the household wants; the adapter decides
how the provider achieves it.

- *Call policy.* `ParentalControlsProviderRepository` (filters, time
  conditions, routing strings) is replaced by a `CallPolicyRepository` taking
  a HowdyBox-domain `CallPolicy`: the line, its timezone, enabled, allow-all,
  contacts (id, number, **label**, emergency), schedule windows, after-hours
  action, voicemail, international lock. The adapter returns opaque
  `provider_ref` handles for the service to store. Everything that knows a
  routing string, a time-condition name, the weekday/weekend chain or the
  Eastern-time conversion moves into the VoIP.ms adapter, ending the
  "thin-command" exception in the layering standard.
- *Provisioning.* `WizardProviderRepository` loses `**params` and raw order
  parameters in favour of typed requests. **The parent's choices stay in the
  request**: the billing plan (per-minute or flat) and the registration server
  are chosen in the wizard today and remain inputs. Only values the code
  hard-codes today (dial time, CNAM) become adapter internals.

**Constraints the 8b spec must meet** (each is a review finding against the
first draft, with the evidence):

1. **A diff of previous and desired policy is not enough.** Several operations
   send provider calls when the stored policy does not change:
   `sync_config` (full rebuild), re-saving the same international-lock or
   emergency value, and `set_schedules`, which acts on the windows
   *submitted* (`services/parental_controls.py:427-456, 510-570, 649-675,
   741-780`). The contract needs a convergent `apply` **and** an explicit
   `reconcile` for sync and for recovery after a failure.
2. **Exact call-sequence parity is the wrong bar.** Today's sequences include
   quirks a clean adapter should not copy (schedules are created twice in
   `set_schedules`; re-enabling pushes no-schedule routing even when
   schedules exist, `:231-251`). The bar is: sequences are **recorded before
   the move** at the client boundary (after WS6 and WS7 have merged, in both
   tenancies, including one failure path per operation), and every difference
   afterwards is on a reviewed list of deliberate deviations.
3. **The policy must carry what the provider calls use**: the contact label
   (sent as the filter note), numbers in the stored bare-digit format (not
   E.164), and the line's sub-account identity, with a stated place where the
   line handle persists.
4. **Enable must not reorder side effects.** Today the sub-account is resolved
   before a voicemail box is listed or created (`:210-218`); a separate
   `ensure_voicemail` call ahead of `apply` could create a mailbox for an
   unknown number.
5. **Failure semantics, per operation.** Today every operation rolls the
   database back on a provider failure, which also discards handles the
   provider did create. The spec must give, for each operation (enable,
   disable, each contact operation, schedules with one and two windows,
   timezone, sync): what policy is stored afterwards, which handles are
   stored (including handles destroyed, and handles for a contact whose row
   was rolled back), and what a retry does. Handles returned on failure are
   the full authoritative set, not a delta.
6. **Concurrency.** Nothing locks a line today. Two requests changing one
   line's policy read the same handles and can double-delete or orphan
   provider objects. Specify a per-line lock or version check with a test, or
   record it as an accepted limit.
7. **The test strategy is a restructure, and must say so.** Router suites
   mock the service classes and service suites assert on the VoIP.ms client
   (about 200 client assertions in the parental-controls service tests), so
   "run the existing suites over two adapters" exercises nothing. Mechanism
   assertions move to adapter tests. A new behaviour-level suite (real
   SQLite session, `get_provider` overridden) runs over the VoIP.ms adapter
   and an in-memory fake.
8. **The fake must have an observable.** A fake that only accepts calls proves
   that nothing crashed. It exposes a pure decision — given the stored policy,
   a caller and a time, does the call ring, get busy, or go to voicemail — and
   the behaviour suite asserts on it.
9. **Provisioning gets the same treatment as call policy**: recorded sequences
   for number order, device create/configure and E911, since these spend
   money.
10. **Limits surface as domain errors, before any write.** Today's
    `ScheduleWrapsMidnightError` becomes an adapter-raised
    `PolicyNotRepresentableError` with the same 422 and message, tested under
    both adapters.

**Known remainders even after 8b.** A provider that decides calls as they
arrive also needs an inbound endpoint (an extension can mount one through
WS2's `register(app)`) and a UI that does not name VoIP.ms. "A new provider is
one adapter package" is true for the backend's services, routers and tables;
it is not the whole job.

**Knock-on, accepted.** WS6 writes its scoped filter and time-condition
handling against today's contract inside the VoIP.ms adapter; 8b moves that
code again within the same package.

### Edge cases (8a)

- A `provider_account` row whose slug no adapter is registered for → 503
  `ProviderAccessUnavailableError`, row left intact.
- `Settings.provider` names an unregistered adapter → start-up fails with a
  clear message.
- Account with rows for more than one provider: phone-level requests resolve
  per phone; account-level requests use `Settings.provider`'s row. A household
  on two providers at once is not otherwise designed here.
- Deprecated and new API fields must agree for as long as both exist.

### Tests (8a)

- Architecture test passes on the tree and fails on its fixture module.
- Registry: duplicate slug raises; unknown stored slug → 503; unknown
  `Settings.provider` or `SHARED` tenancy with `shared_tenancy=False` fails at
  start-up. A fixture resets the module-level registry between tests.
- `get_provider`: foreign `did` → 404 with zero provider calls (WS1 suite
  re-pointed here); one client per request, closed exactly once.
- Connection: `verify_connection` path produces the same stored row and the
  same wizard responses as today; `describe_connection` yields today's label;
  `check_connection` covers a direct row here (delegated rows in WS6).
- Snapshot: 409 with zero provider calls when the capability is false;
  provider failure returns today's status and message; export keys unchanged
  after the rename.
- Migration: `provider_ref` rename up/down round-trips with data preserved.
- API: `has_provider_connection` equals `has_voipms_credentials`;
  `HealthResponse.provider` equals `.voipms`; both old fields are marked
  deprecated in the generated OpenAPI.
- The existing suite passes with no assertion changed other than the renamed
  column and constructor wiring.

### Not in WS8

- No second provider is built, and no inbound call-webhook endpoint or hook
  for one.
- Frontend copy that names VoIP.ms (about 50 source files) is unchanged; only
  the two renamed API fields are switched. A provider-neutral UI is separate
  work, recorded on the roadmap's multi-provider entry.
- No provider capabilities on the edition endpoint: that endpoint is
  per-deployment and unauthenticated, capabilities are per provider account,
  and with one provider nothing would change for the user.

---

## Explicit contracts consumed by `howdybox-cloud` (summary)

| Contract | Defined in | Stability promise |
|---|---|---|
| `HowdyBoxExtension` protocol + entry-point group `howdybox.extensions` | `app/extensions.py` | semver-stable from first tagged release (cut a `v1.x` tag when WS2 merges to anchor this) |
| `create_app(extensions=...)` | `app/main.py` | same |
| `ProvisioningStrategy` + `register_strategy` + `PROVISIONING_STRATEGY` env | `app/services/provisioning.py` | same |
| `ProviderTenancy` + `ProvisioningStrategy.authorize_purchase` + `PurchaseRequest` | `app/services/provisioning.py` (`ProviderTenancy`, `PurchaseRequest` defined in `app/models/provisioning.py`) | same |
| `WizardService.complete_account_connection` | `app/services/wizard.py` | same |
| `open_wizard_service(session)` (async context manager: the public way to obtain a `WizardService` outside core's router; no HTTP mapping, closes provider access) | `app/dependencies.py` | same (added by WS3 review) |
| `PurchaseRequest.monthly_cost` / `setup_cost` | `app/models/provisioning.py` | **provisional** — remain `None` after WS6: per-number fees live in the household's `VoipMsScope.did_fees`, which the strategy wrote and services never see; strategies must not base money decisions on these fields |
| `VoipMsDirectCredentials` / `VoipMsDelegatedCredentials` + `delegated_credentials_payload` | existing + WS6 (`app/repositories/voipms/credentials.py`) | same; the `provider_account` write path is `store_external_connection` (row below, invitation onboarding seams S5) |
| `VoipMsScope` / `DidFees` | `app/repositories/voipms/scope.py` | same |
| `CredentialResolver` + `register_credential_resolver` | `app/providers/credentials.py` | same |
| `VoipMsTransport` | `app/clients/voipms_transport.py` | same |
| `Settings.provider` (env `PROVIDER`) | `app/config.py` | same (WS8a) |
| `ProviderAdapter` / `BoundProvider` + `register_provider` | `app/providers/` | **provisional — not a promised contract** until WS8b's own spec settles the call-policy and provisioning accessors |
| Extension DB rules (`cloud_*` tables, own Alembic version table, FK into core only) | this spec + `product-knowledge/standards/` (new standard doc) | same |
| `EDITION_FEATURES` registry + `GET /api/v1/meta/edition` | `app/extensions.py` / `routers/meta.py` | same |
| `register_edition_feature(slug)` (the registry's write path) *(as built, 2026-11-30)* | `app/extensions.py` | same |
| `core_script_location()` (core's Alembic directory, source or installed) *(as built, 2026-11-30)* | `app/migrations.py` | same |
| Frontend library entry `src/lib.ts` | frontend | best-effort until v2.0. *(as built, 2026-11-30)* The wizard's non-BYO account step is replaceable through `SetupWizardProps.externalProvisioningStep` (row below) |
| `RegistrationPolicy` + `Settings.registration_policy` (env `REGISTRATION_POLICY`) + `AuthConfigResponse.registration_open` + bootstrap rule *(invitation onboarding seams S1, 2026-11-30)* | `app/models/user.py`, `app/config.py` | semver-stable |
| `AccountService.create_household(name)` (flush only) *(S2)* | `app/services/account_service.py` | semver-stable |
| `AuthService.register_member(account_id, email, password, name)` (flush only, savepoint insert) + `HouseholdNotFoundError` + `PasswordAuthDisabledError` *(S3)* | `app/services/auth.py`, `app/models/account.py`, `app/models/user.py` | semver-stable |
| `session_response(user_id, refresh_token)` *(S3)* | `app/auth_session.py` | semver-stable |
| `ProviderConnectionService.store_external_connection(account_id, provider, credential_payload, *, provider_native_id="")` + `ProviderConnectionConflictError` *(S5)* | `app/services/provider_connection.py`, `app/models/provider.py` | semver-stable; the extension write path for `provider_account` (replaces "`ProviderAccountRepository` write path" in the credentials row) |
| `HouseholdTransferNotSupportedError` → 409 on invitation accept under `SHARED` tenancy (status and type; not the wording) *(S6)* | `app/models/account.py`, `app/routers/account.py` | semver-stable |
| `SetupWizardProps` / `AccountStepProps` (`externalProvisioningStep`) *(S4)* | `frontend/src/pages/SetupWizard.tsx`, `pages/wizard/AccountStep.tsx`, via `src/lib.ts` | best-effort until v2.0, like the rest of `src/lib.ts` |

A new standard doc `product-knowledge/standards/extension-architecture.md`
(severity: must) captures the durable rules: extensions never alter core
tables, never import core repositories for core-table writes (services only),
one active provisioning strategy (and therefore one provider tenancy) per
deployment, explicit extension gating, and — added 2026-11-29 — the provider
identifier ownership rule (WS1) and "a listing that the provider cannot scope
is filtered to the account's stored identifiers before use" (WS6).

`backend-layered-architecture.md` is amended by WS8 (severity stays must):
contracts state intent and adapters own mechanism; no provider import outside
a provider package and the composition root (enforced by the architecture
test); `app/models/` holds no provider wire models; a new provider is an
adapter registered in `app/providers/registry.py`, keyed by a string slug
(the "add a `Provider` enum value" step is replaced). The "thin-command
variant" paragraph stays until WS8b removes the exception it describes.

## Out of scope (private repo)

Provider client lifecycle (creating, funding and closing a household's client
at the provider), the credential resolver implementation, purchase policy,
operator-level diagnostics for a shared provider account, number inventory,
Stripe billing/plans/quotas, dunning, admin/ops console, managed signup and
onboarding UX, per-tenant rate limiting, marketing site.

## Rollout / sequencing

1. WS1 ships alone (isolation fix is valuable regardless).
2. WS7 ships alone, any time (reliability fix is valuable regardless).
3. WS2 → WS8a → WS3 → WS6 → WS4 land behind no behavior change for self-host
   (`EDITION=self_hosted`, `PROVISIONING_STRATEGY=byo_credentials`,
   `ENABLED_EXTENSIONS=[]` are the defaults; tenancy `dedicated`, no scope).
   WS8a precedes WS3 and WS6 so their new code is written against
   `get_provider` and lands inside the adapter, not in routers.
4. WS5 any time; LICENSE ideally before any public promotion of the repo.
5. Quality gate green at each step (ruff, pytest, prettier, eslint,
   typecheck, vitest; migration up/down round-trips).
6. The first tagged release that anchors the extension contracts is cut after
   **WS6**, not WS2: until WS6 lands the contract surface is known to be
   incomplete for a shared provider account.
7. WS8b follows the tag and needs its own spec first. It does not hold up a
   deployment on the current provider. Consequences, stated plainly: this
   spec is **not complete at the tag** (success criterion 9b is open); the
   adapter ABCs are provisional until then; and a second provider cannot be
   added without touching services until 8b merges.

## Amendment log

- **2026-11-29** — Provider-tenancy amendment. Trigger: setting up a real
  reseller account showed that a household is a *client* inside one provider
  account with a single API credential, not an account with credentials of
  its own; and a static audit of the core's provider calls found seven call
  patterns that would expose or over-read other households' data on a shared
  account, plus three writes needing client parameters. Changes: intro
  (provider tenancy); WS1 (+ request-supplied identifier rule); WS3 (revised:
  `provider_tenancy`, `authorize_purchase`, delegated-credential
  verification; "works unmodified" withdrawn); WS4 (+ `provider_tenancy`
  field and tenancy-gated UI); WS6 and WS7 (new); contracts table; rollout
  (release tag moves to after WS6). WS2 and WS5 untouched.

- **2026-11-30** — Provider-portability amendment. Trigger: a provider
  evaluation found that the realistic alternatives enforce call rules at call
  time rather than storing them, and the decision was taken to stay on the
  current provider while keeping a switch cheap. A read of the core found the
  adapter contracts exist but composition is hard-wired in routers and the
  parental-controls and wizard contracts expose the current provider's
  mechanism. Changes: WS8 (new, in two parts); WS6 (resolver returns an opaque
  mapping; access helpers become adapter-private); intro and rollout (WS8a
  before WS3/WS6, WS8b after the release tag); contracts table; standards
  note. WS1–WS5 and WS7 untouched in substance.
- **2026-11-30, after review** — Architect, Product Manager and QA each
  approved with required changes. WS8a revised: adapter selection without a
  stored row (`Settings.provider`), connection lifecycle methods, snapshot
  access through the bound provider, client ownership, further leak
  clean-ups, rename in its own revision with a deploy note, a named removal
  point for the deprecated fields, adapter ABCs marked provisional; cut as
  speculative: the adapter `routers()` hook, the enforcement-mode and balance
  capabilities, and capabilities on the edition endpoint. WS8b reduced from a
  design to a direction plus ten constraints, and now requires its own spec.
- **2026-11-30, WS6 review (pending owner confirmation)** — WS6 "Call-history
  timestamps": the `getResellerCDR` timezone check is a gate on using shared
  tenancy in production, not on merging WS6 (OSS registers no resolver, so
  `SHARED` is unreachable without the private extension). Contracts table:
  `PurchaseRequest` fee fields stay `None` after WS6; per-number fees are the
  household's `VoipMsScope.did_fees`.
- **2026-11-30, as built (verify-feature retrospection)** — The spec was brought
  in line with the implementation of WS1–WS7 and WS8a. Every change is marked
  "(as built, 2026-11-30)" inline. Main items:
  - `get_provider` replaces the per-phone client helper, and
    `PhoneNotOwnedError` is raised by it and by `require_owned_sub_account`.
  - Constructor-scoped repositories; nullable `phone.billing_type`.
  - Sub-accounts are identified by name only; a request-supplied voicemail box
    must be the household's own.
  - `WizardSession.account_id`, giving household-scoped wizard sessions.
  - The snapshot availability endpoint.
  - The single `get_voipms_access` builder, carrying `OwnedProviderRefs`.
  - `tenancy=` on `bind` / `check_connection`.
  - WS7: read-back matching rules, `NumberOrderUnconfirmedError`, the
    pending-order marker carrying the earlier order's terms, and
    `adopted_earlier_order`.
  - The `provider_ref` expand/switch/contract plan.
  - `open_wizard_service`; idempotent `complete_account_connection`;
    `PurchaseRequest` fees staying `None`; `ProviderTenancy` in
    `app/models/provisioning.py`.
  - Edition frozen at start-up with `max-age=300`, a fail-open fallback, and
    `"private": true` kept.
  - Packaging through `force-include` and `core_script_location`.

  Open gaps found by the evaluator are cited as "evaluation, Issue N". The WS8b
  direction section is unchanged; it will be specified separately.
