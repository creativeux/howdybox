# Tasks — Open-Core Managed Service Foundation

Implementation order (README "Implementation kickoff"): WS1 → WS7 → WS2 → WS8a
→ WS3 → WS6 → WS4, with WS5 alongside. WS8b is respecified afterwards.
Each workstream is one or more commits on `feat/open-core-managed-service`,
reviewed by Architect, PM and QA personas before the next starts.

Pre-work (done): `5c12933` sqlmodel pinned `<0.0.45`; `e049b5c` spec committed.

## WS1 — Tenancy hardening

- [x] Models: `account_id` (indexed, no FK) on `ParentalControls`,
      `AllowedContact`, `PhoneSchedule`; `PhoneNotOwnedError` in
      `models/wizard.py`; `Phone.billing_type` nullable (legacy backfill marker)
- [x] Migration `o5p6q7r8s9t0`: validate + backfill `account_id` (phone join →
      sole account → abort naming orphan DIDs), backfill `phone` rows for
      orphan `parental_controls` DIDs, NOT NULL + indexes; reversible
- [x] `ParentalControlsRepository` scoped to an `account_id` (every query,
      including by-id lookups, carries the predicate; writes stamp it)
- [x] Thread `account_id` through `ParentalControlsService`,
      `ContactDirectoryService`, `DiagnosticsService`, `SnapshotService`
      PC context and their router/call sites
- [x] `get_voipms_client_for_phone` hard-fails with `PhoneNotOwnedError`
      (no fallback); app handler → 404 `{"detail": "Phone not found"}`
- [x] Request-supplied sub-account own-check (`account` query param on
      diagnostics, snapshot and registration-interval remediation) before any
      provider client is built
- [x] Tests: migration round-trip (realistic legacy seed incl. orphan DID),
      multi-account + orphan abort, ambiguous-DID abort, empty DB no-op
- [x] Tests: cross-tenant isolation (404 both ways, no provider client built,
      DB rows untouched), repo-level scoping, request-supplied sub-account 404
- [x] `product-knowledge/standards/extension-architecture.md` (ownership rule)
      + `index.yml`
- [x] Quality gate green; README trace `## Implementation — WS1`
- [x] Review fix: invitation migration moves the per-DID rows
- [x] Review fix: adopt unclaimed provider DIDs on listing (skip and hide
      DIDs owned by another account)

## WS7 — Provider write reliability

- [x] Transport: `VoipMsIndeterminateError` (reason: timeout, connection lost,
      empty body, non-JSON body, HTTP 5xx) raised by `VoipMsClient._call`;
      4xx and non-success JSON stay `VoipMsError`; pre-send connect/pool
      failures unchanged
- [x] Timeout classification keeps working for an indeterminate timeout
      (`classify_provider_error`, CDR classifier, snapshot retry + friendly
      error, snapshot SSE router)
- [x] `ProviderWriteUnconfirmedError` (provider-agnostic, `protocols.py`) →
      app-level 503 with a generic detail
- [x] Shared VoIP.ms write helpers: confirm-by-read-back create (one retry
      after an absent read-back) and retry-once for idempotent writes
- [x] `orderDID`: never retried; indeterminate → `getDIDsInfo did=` read-back
      → confirmed / `ProviderWriteUnconfirmedError`; read-back failure →
      unconfirmed
- [x] `createSubAccount`, `setCallerIDFiltering` (create),
      `setTimeCondition` (create): read-back adoption, one retry, then error
- [x] Idempotent writes retried once (`setDIDRouting`, `setSubAccount`,
      deletes) in the wizard, parental-controls and remediation repositories
- [x] Wizard: unconfirmed order records a pending marker (step stays put);
      re-submission reads back before ordering; a read-back-confirmed number
      is adopted only when no other HowdyBox account holds the DID
      (otherwise `DIDNotAvailableError`), then persisted immediately
- [x] Tests: transport classification; orderDID present/absent/resubmit;
      create adoption for sub-account, filter, TC; cross-household DID
- [x] Quality gate green; README trace `## Implementation — WS7`
- [x] Review fixes: pre-create id snapshot (sub-account, time condition);
      connection-lost keeps read-side "unreachable"; purchase-specific 503 and
      `adopted_earlier_order`; tests; README "Review fixes"

## WS2 — App factory + extension protocol

- [x] `app/extensions.py`: `HowdyBoxExtension` protocol (`name` slug +
      `register(app)`), `ExtensionLoadError`, slug/duplicate validation
- [x] Discovery: `Settings.enabled_extensions` (env `ENABLED_EXTENSIONS`,
      comma-separated or JSON, default `[]`) resolved against entry-point
      group `howdybox.extensions`; unknown / ambiguous / mismatched /
      failing entry point → startup error; nothing auto-loaded
- [x] `create_app(extensions=())` in `app/main.py`: core handlers, middleware,
      routers, then extensions; `app.state.extensions`; module-level
      `app = create_app(load_configured_extensions())` (uvicorn unchanged)
- [x] Packaging: `[build-system]` hatchling, declared runtime dependencies,
      wheel package `app`, Alembic shipped as `app/alembic`, version from
      `app/__init__.py`; `app/migrations.py::core_script_location()`
- [x] Verified: wheel built + installed into a throwaway venv; core
      `upgrade head` from the installed package; entry-point extension
      enabled / unknown slug rejected in that venv
- [x] Tests: `DummyExtension` (router, middleware, exception handler,
      lifespan) live vs absent; middleware outermost; route order;
      `ENABLED_EXTENSIONS=nonexistent` → startup error; discovery edge
      cases; packaging drift (`test_packaging.py`); existing suite unchanged
      against `create_app()` output
- [x] `extension-architecture.md`: protocol + gating, database contract,
      packaging rules
- [x] Quality gate green; README trace `## Implementation — WS2`

## WS8a — Provider adapter composition

- [x] `app/providers/base.py`: `ProviderCapabilities`, `VerifiedConnection`,
      `ConnectionSummary`, `AccountSnapshotSource`, `BoundProvider`,
      `ProviderAdapter` (provisional), `ProviderAccessUnavailableError`,
      `CapabilityUnavailableError`, `SnapshotCaptureError`
- [x] `app/providers/registry.py`: `register_provider` (duplicate raises),
      `get_adapter` (unknown → `ProviderAccessUnavailableError`),
      `check_provider_configuration`, built-in VoIP.ms registration,
      `reset_registry` for tests
- [x] `Settings.provider` (env `PROVIDER`, default `voipms`)
- [x] VoIP.ms adapter (`repositories/voipms/adapter.py`): `bind` → one client
      per request, closed once; `verify_connection`, `check_connection`
      (direct rows), `describe_connection`, `ping`; `shared_tenancy=False`
- [x] Repositories take `owns_client=False` when bound (their `close()` is a
      no-op); `SnapshotService` likewise
- [x] `get_provider(session, account_id, did=None)` replaces
      `get_voipms_client` / `get_voipms_client_for_phone` /
      `get_voipms_provider_account_id` (removed); carries WS1's ownership
      hard-fail; app handlers: 503 unknown stored slug, 409 capability
- [x] Routers rewired (balance, cdr, diagnostics, parental controls, wizard,
      health); wizard service uses the adapter for connect / status label
- [x] Snapshot through `provider.account_snapshot()`; VoIP.ms source
      translates to `SnapshotCaptureError` with today's messages
- [x] Start-up registry checks run after the extension `register()` loop in
      `create_app` (WS2 review note), not at import
- [x] G4: `classify_provider_error` → `repositories/voipms/errors.py`
      (`protocols.py` imports no provider module);
      `build_parental_controls_summary` → `services/diagnostics.py`;
      `LineDiagnostics.routing_target_kind` replaces `startswith("vm:")`;
      `ProviderAccount.provider` and `ProviderAccountRepository` typed `str`;
      `VoipMs*` wire models → `repositories/voipms/models/`
- [x] `provider_ref` rename, **expand step** (revision `p6q7r8s9t0u1`, own,
      reversible): add + copy; ORM attribute `provider_ref` reads the legacy
      column and mirrors writes (deploy rolls — see README)
- [x] `has_provider_connection` / `HealthResponse.provider` added; old fields
      kept, equal (validator), `deprecated` in OpenAPI; frontend readers and
      generated models switched
- [x] Architecture test (`tests/test_architecture.py`) with allow-list and
      fixture self-test
- [x] Tests: registry, start-up, `get_provider`, connection, snapshot 409,
      migration round trip + mirror, API fields, export keys
- [x] Standards: `backend-layered-architecture.md`,
      `extension-architecture.md`
- [x] Quality gate green; README trace `## Implementation — WS8a`

### WS8a follow-ups (later releases; each a separate hosted deploy)

- [ ] `provider_ref` **switch** release (after WS8a is live everywhere): a
      migration re-copies legacy → `provider_ref`; the ORM attribute maps to
      the `provider_ref` column; the legacy columns get `server_default ''`;
      the listener is **reversed** (mirror `provider_ref` → legacy column),
      because the expand release still serves and reads the legacy column
      during the switch deploy window (WS8a review)
- [ ] `provider_ref` **contract** release (after the switch is live): drop
      the mirror listener and `voipms_filtering_id` / `voipms_tc_id`
- [ ] Remove `has_voipms_credentials` and `HealthResponse.voipms` in the minor
      release after the contract-anchoring tag, with an upgrade note

## WS3 — Provisioning strategy

- [x] `app/models/provisioning.py`: `ProviderTenancy` (StrEnum),
      `PurchaseRequest` (money as strings), `PurchaseNotAuthorizedError`,
      `ProviderAccountNotOwnedError`
- [x] `app/services/provisioning.py`: `ProvisioningStrategy` protocol
      (`authorize_purchase(account_id, purchase, balance: BalanceRepository)`),
      `PROVISIONING_REGISTRY`, `register_strategy` (duplicate raises),
      `get_strategy`, `active_strategy`, `check_provisioning_configuration`,
      `reset_strategies` (tests); built-in `ByoCredentialsStrategy`
      (`DEDICATED`) holding today's balance precheck
- [x] `Settings.provisioning_strategy` (env `PROVISIONING_STRATEGY`, default
      `byo_credentials`)
- [x] `WizardService.purchase_number` calls the active strategy's
      `authorize_purchase` before ordering (inline balance check removed);
      `PurchaseNotAuthorizedError` → 402 generic detail
- [x] `WizardService.complete_account_connection(user_id, account_id,
      provider_account_id)`: own-check (→ 404), working provider access,
      advance like the BYO connect
- [x] `connect-account` and `/continue` → 409 when the active strategy is not
      `byo_credentials`
- [x] Start-up registry checks run after the extension `register()` loop in `create_app` (WS2 review note), not at import.
- [x] Start-up tenancy check (WS8a, deferred here because the strategy and
      `ProviderTenancy` arrive with WS3): if the active strategy's tenancy is
      `SHARED`, `get_adapter(settings.provider).capabilities.shared_tenancy`
      must be true, else start-up fails; extend
      `app/providers/registry.py::check_provider_configuration` and add the
      test to `tests/test_provider_adapter.py`
- [x] WS3's "working provider access" check on a stored row calls
      `adapter.check_connection(session, account)` (WS8a; delegated rows
      land in WS6)
- [x] Tests (spec WS3 "Tests"): registry, start-up, 409, completion API,
      BYO balance characterisation, vetoing SHARED strategy makes no order
- [x] `extension-architecture.md`: WS3 rules; README `## Implementation — WS3`
- [x] Quality gate green

## WS6 — Provider scope

Checklist (expanded at implementation start):

- [x] `app/clients/voipms_transport.py::VoipMsTransport` (credential injection,
      base URL, httpx lifecycle, credential-free error conversion, WS7
      indeterminate classification); `VoipMsClient` composes it, errors
      re-exported, behaviour unchanged
- [x] Client additions: `get_reseller_cdr`, `get_reseller_balance`, `client`
      on `get_dids_info`, `reseller_*` on `create_sub_account`,
      `account`/`monthly`/`setup`/`minute` on `order_did`; response models
- [x] `repositories/voipms/scope.py`: `DidFees`, `VoipMsScope`,
      `VoipMsAccess` (+ the account's owned provider refs)
- [x] `repositories/voipms/credentials.py`: direct/delegated discriminated
      union over the existing blob (kind-less = direct, no migration;
      direct blobs written byte-identically)
- [x] `app/providers/credentials.py`: `CredentialResolver`,
      `CREDENTIAL_RESOLVERS`, `register_credential_resolver`, lookup →
      `ProviderAccessUnavailableError`; test reset fixture
- [x] Adapter: `bind`/`check_connection` take the deployment tenancy;
      invariant scope-is-None iff DEDICATED (mismatch → 503); delegated rows
      resolved through the registered resolver; scoped binding has no
      `account_snapshot` (→ 409, zero provider calls); `get_provider` and
      `WizardService` pass the active strategy's tenancy
- [x] Every `VoipMs*Repository` takes `VoipMsAccess`; scoped behaviour per the
      spec table (line directory, voicemail listing, sub-account fallback,
      CDR via `getResellerCDR` + `_cdr_datetime_to_utc`, balance via
      `getResellerBalance`, create line / order number with reseller params)
- [x] Provider rejecting the scope's client (`invalid_client`) →
      `ProviderAccessUnavailableError` (503), never retried or degraded
- [x] Time-condition filter (shared tenancy only — amended 2026-11-30, PR
      review): only TCs stored for the account are used for routing
      resolution (CDR, diagnostics); dedicated tenancy follows every TC
- [x] Mailbox allocation retries on a "taken" status (fleet-wide namespace)
- [x] Tests: credentials, resolver registry, tenancy invariant, scoped calls,
      TC filter, scoped CDR across DST, transport leak test re-pointed,
      dedicated call-log oracle, shared-tenancy isolation suite (every
      router)
- [x] Quality gate green (backend + frontend); README `## Implementation — WS6`

Carried from earlier workstreams:

- [x] WS3 follow-up: `complete_account_connection` on a **delegated** row —
      `VoipMsAdapter.check_connection` resolves through the registered
      resolver and performs one scoped read; an unregistered resolver or a
      scope the provider rejects raises `ProviderAccessUnavailableError`
      (→ 503, never 401). Add the spec's "unregistered resolver → 503" test
      for a delegated row (WS3 covers the unknown-adapter-slug case only).

- [x] Snapshot page: the frontend opens the capture with `EventSource`; a 409 (scoped access) would show "Connection lost". Fetch-check or surface the 409 message before opening the stream (WS8a review).

- [x] Flip `VOIPMS_CAPABILITIES.shared_tenancy` to `True`
      (`repositories/voipms/adapter.py`); scoped access makes
      `account_snapshot()` raise `CapabilityUnavailableError`;
      `check_connection` covers delegated rows; `CredentialResolver` lives in
      `app/providers/` (WS8a)
- [x] Snapshot 409 under scoped access: `useSnapshot.ts` uses `EventSource`,
      which cannot read a non-200 body (it would show "Connection lost…");
      preflight or hide the capture for scoped/unsupported access (WS8a note)

- [x] Keep `GET /api/v1/account/dids` listing the household's **own** DIDs
      under shared tenancy (scoped `getDIDsInfo client=`): WS1's line adoption
      creates `phone` rows for every unclaimed DID the listing returns
- [x] WS7 read-back scope check: in `WizardService._assert_did_adoptable`
      (the single hook), when scoped also require the read-back DID's
      provider assignment (`ProvisionedDID.routed_sub_account`) to be the
      sub-account this wizard session created; otherwise
      `DIDNotAvailableError`. Scope the WS7 create read-backs too
      (`getSubAccounts`/`getCallerIDFiltering`/`getTimeConditions` with the
      client parameter) so a same-named object of another household is never
      adopted — done for `getSubAccounts` (`account=<client_id>`, read-back
      and pre-create snapshot). **Not** for `getCallerIDFiltering` /
      `getTimeConditions`: the provider ignores `client` there (fails open);
      filters are keyed by an owned DID and time-condition names embed the
      DID, so neither can match another household's object (README WS6)

### WS6 review fixes

- [x] Request-supplied `voicemail_id` must be the household's own box (400,
      no existence oracle), both tenancies
- [x] `wizard_session.account_id` (revision `q7r8s9t0u1v2`), session reads
      scoped by user + account, `_get_phone` account-scoped, sessions
      deactivated on invitation acceptance and member removal
- [x] Request-supplied sub-account by name only; provider lookups verify the
      returned line is the one asked for
- [x] Isolation suite: `ata-config`, `configure-e911`, and a regression per
      leak; migration tests
- [x] Spec amendments (production gate for `getResellerCDR`; fee row) —
      **owner confirmation pending**
- [x] Transport strips credentials from pre-send httpx errors; docstring
      warning
- [x] README release note (unknown time conditions; unknown mailbox refused)

### WS6 open live checks (owner; required before shared tenancy in production)

- [ ] `getResellerCDR` timezone: a controlled live call plus a future-dated-row
      check on a real shared account; the code routes it through
      `_cdr_datetime_to_utc` on the **unverified** assumption that it matches
      `getCDR` (`timezone=0` = UTC + US-Eastern DST). Never infer it from a
      relative "N minutes ago" reading
- [ ] `getResellerBalance` response shape (assumed `{"balance": {...}}` like
      `getBalance`, fields per the API reference)
- [ ] `createVoicemail` status for a mailbox number that is already taken
      (treated as any `used_*` status)
- [ ] One scoped wizard run on a real reseller client: `createSubAccount`
      with `reseller_client`/`reseller_package`, then `orderDID` with
      `account` + fees assigns the number to the client

## WS4 — Edition config + frontend seam

- [x] `app/models/edition.py`: `Edition` (StrEnum), `EditionResponse`
      (`edition`, `provisioning_strategy`, `provider_tenancy`, `features`)
- [x] `Settings.edition` (env `EDITION`, default `self_hosted`)
- [x] `EDITION_FEATURES` registry in `app/extensions.py`:
      `register_edition_feature` (slug-validated, idempotent),
      `reset_edition_features` + autouse conftest fixture
- [x] `EditionResponse.provider_tenancy` reads
      `app.services.provisioning.active_strategy().provider_tenancy`
      (`ProviderTenancy` lives in `app/models/provisioning.py`) (WS3 note)
- [x] `app/services/edition.py::describe_edition`, frozen into
      `app.state.edition` in `create_app` after the extension loop and
      start-up checks (never at import)
- [x] `app/routers/meta.py`: `GET /api/v1/meta/edition`, unauthenticated,
      `Cache-Control: public, max-age=300`
- [x] No provider capabilities on the endpoint (WS8 review)
- [x] Generated TS: `Edition`, `EditionResponse`, `ProviderTenancy`,
      `generated/meta/meta.ts` (orval from a dumped OpenAPI)
- [x] Frontend: `useEdition` (TanStack Query, `staleTime: Infinity`),
      `EditionContext`/`EditionProvider` mounted in `App.tsx` above the
      router, `useEditionContext`; self-host fallback when the endpoint fails
- [x] `AccountStep` renders the BYO form for `byo_credentials`, otherwise
      `ExternalProvisioningStep` (polls wizard status until the step advances,
      `useWizardStepPolling`)
- [x] Tenancy-gated UI: diagnostic snapshot actions (Diagnostic page run
      button / trigger prompt / retry, Dashboard card link) and the
      provider-portal tip in the test-call step hidden unless dedicated
- [x] Library entry `src/lib.ts`; `package.json` `exports` → source, no
      `private`; `NavBar` extracted from `App.tsx` as an exported layout
      component
- [x] Tests (spec WS4 "Tests"): backend shape / extension feature /
      unauthenticated; frontend AccountStep per strategy, polling (fake
      timers), `useEdition` caching, provider wiring + fallback, snapshot
      action hidden under shared and present under dedicated
- [x] `extension-architecture.md` WS4 rules; README `## Implementation — WS4`
- [x] Quality gate green (+ `pnpm run build`)

## WS5 — License, contributions, positioning
