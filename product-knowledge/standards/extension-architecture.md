---
scope: [backend, api]
severity: must
keywords: [tenancy, ownership, provider adapter, get_provider, register_provider, PROVIDER, account_id, provider identifier, did, sub-account, filter, time condition, mailbox, 404, extension, multi-tenant, create_app, entry point, ENABLED_EXTENSIONS, alembic, migration, packaging]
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
> packaging) and WS8a (provider access through `get_provider`, the adapter
> registry). Later workstreams extend it (WS3: one provisioning strategy per
> deployment; WS6: provider listings filtered to the account's stored
> identifiers).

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

### Account-scoped per-DID data (WS1)

- Every table keyed by a provider identifier carries an indexed `account_id`
  (a plain column, not an FK — matching `phone` and `provider_account`).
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
  extension slug as a prefix (`cloud_subscription`). An extension never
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
- `ProviderAdapter` / `BoundProvider` and `register_provider` are
  **provisional** — possible for an extension, not a promised contract —
  until WS8b settles the call-policy and provisioning accessors.
- A stored row whose slug no adapter handles is a 503
  (`ProviderAccessUnavailableError`); never substitute a default adapter.
- A capability the bound provider lacks (e.g. `account_snapshot`) raises
  `CapabilityUnavailableError` → 409 before any provider call.

### Packaging (WS2)

- `backend/` is an installable distribution, `howdybox-backend` (hatchling;
  wheel package `app`). Core's Alembic scripts are shipped inside it as
  `app/alembic/`. The version is single-sourced from `app/__init__.py`.
- The private repo depends on core with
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
# ENABLED_EXTENSIONS=cloud
[project.entry-points."howdybox.extensions"]
cloud = "howdybox_cloud.extension:CloudExtension"
```

```python
class CloudExtension:
    name = "cloud"

    def register(self, app: FastAPI) -> None:
        app.include_router(billing_router)  # router may carry a lifespan
        app.add_exception_handler(QuotaExceededError, quota_handler)


# Wrong: extension writing a core table through a core repository
PhoneRepository(session).create(...)  # use the core service instead
```

## Reference implementation

- `backend/app/dependencies.py` — `get_provider`, `require_owned_sub_account`
- `backend/app/providers/` — adapter contracts (`base.py`) and registry
- `backend/tests/test_provider_adapter.py` — registry, `get_provider`,
  start-up checks
- `backend/app/repositories/parental_controls.py` — account-scoped repository
- `backend/tests/test_tenancy_isolation.py` — cross-tenant 404 with no
  provider client built

### Pitfalls for extension authors (WS2 review)

- Never import `app.main` from an extension module: it is only partly
  initialised while extensions load. Use the `app` passed to `register()`.
- Extension middleware wraps outside core's CORS middleware. A middleware
  that answers early (for example a quota 4xx) returns without CORS headers;
  harmless behind the same-origin proxy, but add them if that changes.
- Running migrations programmatically through `core_script_location()`
  skips Alembic's `fileConfig` logging setup; configure logging yourself.

- `backend/app/extensions.py` — protocol, entry-point discovery, gating
- `backend/app/main.py` — `create_app`
- `backend/app/migrations.py` — `core_script_location()`
- `backend/tests/test_extensions.py`, `backend/tests/test_packaging.py`
