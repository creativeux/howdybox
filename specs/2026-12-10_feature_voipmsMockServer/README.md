# Trace Log — Provider Mock Server (VoIP.ms first)

**Feature**: `voipmsMockServer`
**Type**: feature (developer tooling)
**Created**: 2026-12-10
**Status**: Spec approved and merged (PR #86, 2026-12-10). Implementation started: PR 1 of 4.

## Active Personas

Architect, QA, Product Manager (owner choice, 2026-12-10).

## Session log

### 2026-12-10 — plan and spec (Claude)

- Owner asked for a way to run the onboarding wizard locally without
  creating VoIP.ms records, then for a mock server covering the API surface
  HowdyBox uses, with seedable scenarios for automation and development.
- Owner decisions: an HTTP mock server in front of the tests' fake;
  state in memory, reloading the last scenario on restart; run via
  docker-compose and a `python -m` command; one browser happy-path test
  included in this feature; review by Architect, QA and Product Manager.
- Created [requirements.md](requirements.md) and [plan.md](plan.md).
- Research (read-only): the transport sends every call as `GET` with all
  parameters in the query string; `BASE_URL` is also copied into
  `adapter.ping` (HEAD probe); the client calls 33 VoIP.ms methods, the
  test fake implements 25 (missing: 7 diagnostics reads and the advanced
  balance; *corrected in revision 3: the client sends 40 VoIP.ms names and
  the fake lacks 8 client methods*) and always reports lines unregistered; no setting identifies a
  development environment; the wheel ships only `app`.
- Wrote [spec.md](spec.md).

- Owner review (2026-12-10): "as long as we don't duplicate anything that
  could be shared". Revised §5 to one engine with two thin front ends:
  behaviour keyed by VoIP.ms method name; tests use the real client over an
  in-process transport (new optional `http_transport` argument on
  `VoipMsTransport`); faults, call log, events, scenarios and the plugin
  registry each exist once; the client-shaped fake and the fault subclasses
  go. Parity tests now cover both front ends, every wire fault's two
  mappings, and forbid a second client-shaped fake.

- Owner review (2026-12-10): prepare for a second provider. Layout is now
  `app/devtools/provider_mocks/` (provider-neutral: `ProviderMock` protocol
  and registry, wire faults, fault engine, call log, scenario framework,
  `/_mock` router, server, CLI, plugins, test helpers) with
  `provider_mocks/voipms/` (world, handlers, params, engine, wire shape,
  events, scenarios, VoIP.ms test helpers), mirroring the app's
  provider-agnostic/provider-scoped split. Settings rule
  `dev_override_allowed()` is provider-neutral; env vars renamed
  `PROVIDER_MOCK_*`; plugin entry-point group `howdybox.provider_mocks`,
  registrations keyed by provider slug. Architect re-check: approve.

- Independent review (2026-12-10, a fresh agent reading the spec against
  the code). Findings and how revision 2 answers them:
  - `ENVIRONMENT` already means `staging`/`production` in `DEPLOY.md`.
    Owner decision: **`PROVIDER_MOCK=voipms`** (plus `PROVIDER_MOCK_URL`)
    is the switch, so later providers use the same one. Adapter gains
    `use_local_mock()`; the check is `is_local_mock_origin()`.
  - The in-process transport could not reach the client, and
    `patch_voipms_clients` would have shipped patching in the wheel. Now
    one client factory (`make_client`, three call sites) and an
    `http_transport` argument on `VoipMsClient`.
  - Timeout and drop cannot behave alike under uvicorn by raising; and
    `ASGITransport` ignores timeouts. Now `Hang` holds until the client
    gives up, `Drop` truncates a response with a declared length, and the
    conformance tests use a real uvicorn.
  - Counts were wrong: 40 method names (41 public methods), fake has 32.
  - Missing `BoughtButLost`; faults could not express `Lossy` or
    `AlwaysTaken`. Faults are now `match` + `apply` + `effect` + `times`
    (+ `after`), with a test-only `before` hook.
  - The write-reliability scripted fake was client-shaped with provider
    rules; it moves onto the engine (only transport classification stays).
  - The mock would have built the app's settings; the transport no longer
    reads `app.config`.
  - Safety could be skipped (`TESTING`) or changed after start-up; now not
    behind `TESTING` and re-checked per call. Documented as an accident
    guard, not an attack defence.
  - Mock and real runs shared the dev database; the override now uses
    `pgdata-mock`.
  - Replies were dumps of the app's models; now VoIP.ms JSON types, checked
    against sanitised recorded responses.
  - Seed script and e2e had the wrong step order; fixed to
    `models/wizard.py`. Open question answered: completing does not need
    registration.
  - PR 2 could not stand alone; `fresh-account` moves into it. The e2e job
    writes `.env` with generated secrets and pins Chromium.
  - The plugin loader is generalised from `app/extensions.py`, not copied.
  - State: no second balance; one inventory key form; prices added.
  - Minor: classification wording, `no_filter` already present,
    `routing.py:82` stops logging a DID, seed moves under `app/devtools/`,
    `e2e/` gets `tsc`, lazy per-engine lock, Host check on `/_mock`,
    injectable clock, architecture test extended rather than duplicated.

- Persona re-review of revision 2 (2026-12-10, fresh agent against the
  code; verified before applying). Revision 3 answers:
  - **Blocking** — the shared loader would pull in `app.config` (which
    builds `Settings()` and demands secrets): it moves to
    `app/entry_points.py`, free of `app.config`. Ten tests patch
    `VoipMsClient` in `adapter`/`wizard` and would silently stop
    intercepting once `make_client` exists: listed in §5.3, moved to the
    factory, guarded by architecture assertions. `set_api_origin()` had no
    reset: `reset_api_origin()` plus an autouse fixture. Counts: name the 8
    missing methods instead of totals.
  - **Architect** — `ProviderConfigurationError` moves to `base.py` (no
    cycle); unknown slug checked in `PROVIDERS`, not `get_adapter`; the
    origin check lives in `app/local_origin.py` (no upward import from the
    transport); `WireAdapter` declares routes and `encode_error`, params
    are not string-only, and a `World` protocol is defined; loader moves to
    PR 3, `/_mock/health` to PR 2. **Approve.**
  - **QA** — `before(world, request)`; in-process latency uses the clock;
    held `Hang` requests released on shutdown; port 0; 0.2 s client
    timeout; `PROVIDER_MOCK_SCENARIO` now outranks the last-scenario file;
    e2e does not depend on ipify (the account step hides the IP panel when
    the lookup fails, `AccountStep.tsx:145`); `AsyncMock` wording.
    **Approve.**
  - **Product Manager** — seed takes `--app-url`/`--mock-url`; `repeat`
    makes "a week of calls" expressible; requirements criteria 4–5 match
    `PROVIDER_MOCK`. **Approve.**

### 2026-12-10 — implementation, PR 1 (Claude)

- Resumed for `/glados:implement-feature` on branch
  `feat/provider-mocks-1-engine`. Active capabilities: GitHub CLI (PRs,
  checks), subagents (independent review), Playwright (PR 4), Railway MCP
  (read-only; not needed).
- Wrote [tasks.md](tasks.md): PR 1 in detail (1.1–1.10), PRs 2–4 outlined;
  owner approved the breakdown.
- **PR 1 implemented**:
  - Seams: `VoipMsTransport`/`VoipMsClient` take `http_transport` (and the
    client `timeout`); `app/repositories/voipms/client_factory.py`
    (`make_client`, `set_client_factory`, `reset_client_factory`), used at
    the three construction sites in `adapter.py` and `wizard.py`.
  - Framework `app/devtools/provider_mocks/`: `__init__.py` (protocols,
    registry), `outcome.py`, `clock.py`, `calllog.py`, `faults.py`,
    `concurrency.py` (`LoopLock`), `engine.py`, `testing.py`.
  - VoIP.ms `provider_mocks/voipms/`: `__init__.py` (`VOIPMS_MOCK`),
    `world.py`, `handlers.py` (33 methods, today's behaviour, VoIP.ms JSON),
    `wire.py`, `testing.py` (`voipms_client`, `use_world`).
  - Tests moved: `test_provider_scope.py` (fault subclasses → faults; six
    patch sites → `use_world`), `test_shared_tenancy_isolation.py`,
    `test_phone_settings.py` (911 `AsyncMock` failures → faults),
    `test_provider_write_reliability.py` (its fake → engine + faults),
    `test_tenancy_isolation.py` and `test_provider_adapter.py` (patch →
    `set_client_factory`); `tests/conftest.py` resets the factory;
    `tests/voipms_world.py` and `tests/test_voipms_world.py` deleted; new
    `tests/provider_mocks/` (world semantics, framework, seams);
    `tests/test_architecture.py` guards extended; models package docstring.
  - Findings while moving: (1) four provider-scope tests called
    `create_sub_account` with only a username and password, which the real
    client refuses (the old fake accepted anything); they now send the
    wizard's full line settings. (2) `world.calls.clear()` became a silent
    no-op once `calls` is a view of the call log; tests use
    `clear_calls()` and the view now refuses `clear()`.
  - Moved to PR 2: `scenarios.py` (nothing to load until `fresh-account`)
    and per-method `params.py` (with the fidelity fixes). To PR 3:
    `World.snapshot()`. Spec §12 and tasks updated.
  - Gate: ruff check and format; backend 1,805 passed in a copy with no
    `.env` and CI's environment; frontend Prettier, ESLint, typecheck, 794
    tests.
- Patterns observed: module-level registries always come with a `reset_*`
  and an autouse conftest fixture (now also the client factory); provider
  behaviour in tests is reached through the real client, never a stand-in
  class (now enforced by `test_architecture.py`).

- **PR #87 independent review** (subagent; nothing blocking), all applied:
  - `no_did` lost coverage (the mock answers `invalid_did`; the reviewer
    proved removing `no_did` from `_DID_ABSENT_STATUSES` passed every
    test). The resubmission read-back test now runs against both replies;
    re-checked by the same mutation, which now fails it.
  - Test-built worlds used real time, so `F.latency` really slept (spec
    §5.4 says it advances the clock). `VoipMsWorld` now defaults to
    `ManualClock`; `VoipMsMock.new_world()` (the server) uses `SystemClock`.
  - Smaller: nested `use_world` restores the outer factory
    (`set_client_factory` returns the one it replaces); the Rejecting fault
    refuses every call again (`times=None`); the 911 read-back test asserts
    the read-back hung; a stale `type: ignore` removed; `LoopLock`'s
    docstring says it orders calls within a loop only; a raising `before`
    hook records `error:<Type>` in the call log.
  - Guards tightened, each proven on examples: client building by
    attribute, `partial`, or an aliased import; the adapter and wizard
    never name the client; `patch.object` / `setattr` with the bare name;
    a second fake now needs only two client methods.
  - Not changed: test helpers leave clients unclosed; their transport is
    in-process, so there is no connection to leak.

- Owner decision (2026-12-10): **Mailpit for email in local development.**
  No noop sender existed in either repository (core sends only when SMTP is
  configured; the managed service only with a Postmark token). Mailpit
  joins `docker-compose.mock.yml` and core's existing SMTP settings point at
  it, so the app is unchanged and a developer can watch delivery and follow
  confirmation and reset links locally. Confirmation does not gate sign-in
  (`services/email_confirmation.py`), so the seed script is unaffected; the
  browser test confirms the email through Mailpit's API. Spec §9.1, §9.2,
  §10.5 and §12 PR 2 updated.

### 2026-12-10 — implementation, PR 2 (Claude)

Branch `feat/provider-mocks-2-server`.

- **Safety**: `app/local_origin.py` (`is_local_mock_origin`: loopback,
  `*.localhost`, single-label service names; refuses dotted names, other
  IPs, integer and `0x` IPv4 forms, credentials, path, query, fragment);
  transport `set_api_origin` / `reset_api_origin` / `api_url` with the
  per-call re-check (a refusal sends nothing, `ApiOriginRefusedError`);
  `adapter.ping` uses `api_url()`; `ProviderConfigurationError` moved to
  `providers/base.py` (re-exported); `ProviderAdapter.use_local_mock`
  (default raises); settings `provider_mock`, `provider_mock_url`;
  `configure_provider_mock` in `create_app` after the extension loop (not
  skipped under `TESTING`); autouse `reset_api_origin` fixture.
- **World and handlers**: account (credentials, IP whitelist), inventory,
  servers, registrations with auto-register on the world clock, CDRs stored
  in true UTC and reported on VoIP.ms's time base (UTC + Eastern DST at
  `timezone=0`), date range and disposition filters, `call_logs`;
  `setSubAccount` applies fields; 8 new methods; `e911_refusal`.
- **Scenarios**: neutral `scenarios.py` (discovery, name rule, duplicate
  names, file/name match, last-scenario file, precedence); VoIP.ms
  `scenario.py` (`VoipMsScenario`, strict, 555 numbers only);
  `fresh-account.json`; `voipms_world(scenario)`.
- **Server**: `server.py` (raw ASGI API route so `Hang` holds until the
  client leaves / shutdown / 10 min and `Drop` truncates; HEAD is
  reachability only, not a call; `/_mock/health`); `MockUvicornServer`
  releases held requests on exit; `running_server` test helper (real
  uvicorn, port 0); CLI `serve`; one log line per call with no values.
- **Recorded shapes** (`voipms/recorded/`, read-only `get*` calls against
  the cloud account; keys and JSON types only, every value replaced; no
  real value printed or kept). What the recordings changed:
  - **App bug fixed**: an area with nothing for sale answers `{"status":
    "success"}` with no `dids` key, which `VoipMsAvailableDIDsResponse`
    rejected; `dids` now defaults to `[]`.
  - A bad CDR date is `invalid_date` (not `invalid_date_from`).
  - An unregistered line has no `registrations` key; `from_server_pop` and
    `rerouted` are ints.
  - Advanced balance: `spent_total` float, `spent_today`/`time_today` ints.
  - Every line carries `reseller_client`/`_package`/`_nextbilling`, blank
    when unused (counted live: 4 of 4 lines); the mock had reported them
    only when set. The dedicated-scope isolation test now allows blank
    reseller fields sent back as read (what production already sends) and
    still refuses any filled one.
  - `getSubAccounts` reports the SIP password; `getDIDsInfo`,
    `getSubAccounts`, `getCDR`, `getCallerIDFiltering`, `getDIDsUSA`
    carry many more fields: the mock fills them with VoIP.ms's types.
  - The seven diagnostics "none" statuses confirmed as the mock had them.
  - `e911Info` is not `get*`, so its shape is the documented one.
- **Compose**: `docker-compose.mock.yml` (mock, backend env, `pgdata-mock`,
  Mailpit `v1.34.1`, both ports on 127.0.0.1); tests parse it and, where
  Docker and a `.env` exist, check Compose's merge.
- **Found while running it**: uvicorn's access log wrote request URLs,
  which carry `api_password`; the mock's server runs without it
  (`server_config`), checked by a test and by grepping a live run's log.
- **Parity**: every client method (41) gives identical results in-process
  and over a real uvicorn; every VoIP.ms method name the client sends has
  a handler; each wire fault is the same failure both ways.
- `routing.py` no longer logs the number (error type only), with a test.
- CI's wheel check also asserts the scenario files ship;
  `requirements-dev.txt` declares PyYAML; `.env.example` documents the
  settings; `.provider-mocks/` ignored.
- **Deviation**: `params.py` not built (see tasks.md).
- Gate: ruff check/format; backend 1,986 passed (1 skipped: the Compose
  merge check, which needs a `.env`) in a copy with no `.env` and CI's
  environment; frontend Prettier, ESLint, typecheck.

### 2026-12-10 — PR 2 review fixes (Claude)

An independent agent reviewed PR #88. All findings fixed:

- **Blank query values** were dropped by the HTTP front end
  (`parse_qsl` default) and kept in-process, so `setSubAccount` with a
  blank field (the app writes fields back as read; blank `reseller_client`
  means no client) cleared it in-process only. `keep_blank_values=True`;
  the parity sequence now sends a blank value (mutation-checked).
- **Names that leave the machine**: a single-label name can gain a search
  domain, and glibc sends `*.localhost` to DNS, so a typo could reach a
  wildcard record with the API credentials. Start-up now also resolves the
  host (`local_origin.resolves_locally`) and requires every address to be
  loopback, RFC 1918, IPv6 unique-local or link-local (an explicit list:
  Python's `is_private` also covers documentation ranges). Spelling rules
  unchanged; the per-call re-check stays syntactic.
- **Recorded-shape test** compared types only for success replies; it now
  always compares `status` (mutation-checked with the reviewer's case).
- **`MockServer.released`** was never reset, so a restarted server
  answered held calls at once; `bind_loop` makes a fresh event (test).
- Unset `PROVIDER_MOCK` now clears a mock set by an earlier `create_app`
  in the process (`ProviderAdapter.stop_local_mock`).
- Example numbers: scenarios accept only NXX-555-0100..0199; the scan
  also finds 11-digit and formatted numbers.
- Advanced balance counts "today" in US Eastern (mutation-checked).
- `Account.password` is kept out of `repr`.
- Not changed (pre-existing, outside this PR): the base compose file
  publishes db, backend and frontend on all interfaces.
- Also run: the full stack with `docker-compose.mock.yml` on Docker (all
  healthy; sign-up email in Mailpit; wizard account, rate centres, numbers
  and the empty-area fix through the backend; no credential in any log).

### 2026-12-10 — implementation, PR 3 (Claude)

Branch `feat/provider-mocks-3-control`.

- **Scenarios**: the nine remaining built-ins (§6.2), each with a test of
  what its row says. `app_seed` (path, through, `after` steps of exactly
  one of event, fault or settings, with `repeat`) lives in the neutral
  `ScenarioBase`; start-up checks each step's event and fields against the
  provider. `e911-rejected` answers `invalid_e911`, a status the app reads
  as a refusal (asserted).
- **`World.snapshot()`**: `VoipMsSnapshot`, credentials and passwords left
  out; registrations as they are now (auto-registration included).
- **Control API** (`control.py`): every §7 route, Pydantic bodies (422),
  404s that list names, 409 for an event that cannot apply, changes under
  the world's lock; Host check on every `/_mock` route (403; the provider
  API is not checked, so the compose service name still reaches it). A
  test per route; the Host check mutation-checked.
- **Events and settings** are data on the `ProviderMock` (`events`,
  `settings`: model + apply), served by the neutral control API, instead of
  a provider `APIRouter` (deviation from §1.1: the mock server is Starlette,
  and this keeps routing in one place). VoIP.ms's are in `voipms/events.py`.
- **Extension seam**: `app/entry_points.py` (the loader moved out of
  `extensions.py`, same rules and messages; imports nothing from `app`);
  `plugins.py` (`register_operation` adds only, `register_scenario_dir`,
  `register_state`, `register_scenario_section`, `reset_plugins`,
  `PROVIDER_MOCK_PLUGINS`); the engine, scenario discovery and validation
  read through it. A plugin's own `PluginError` is kept; any other error
  is named by type only.
- **`seed`** (`seed.py`, CLI `seed`): through the app's API only; tested
  against the real app on in-memory SQLite and the mock on a real port:
  the whole wizard, calls a day apart, the user file (0600), a new user
  each run, a refusal naming its step, no values in the mock's log over a
  full wizard run. A scenario without `app_seed` gets a user only.
- **Compose**: `docker-compose.mock.yml` names its own project
  (`howdybox-mock`), so the mock stack's containers and volumes never mix
  with the plain stack's.
- **Docs**: README "Developing without VoIP.ms"; `docs/voipms/mock-server.md`.
- **Run on Docker** (the `howdybox-mock` stack): `seed voipms
  account-with-ready-phone` walked the real app; the mock then held one
  line (registered), one number, its 911 address and 10 calls; the new user
  signed in through the frontend and the app's call history listed all 10.
  No password in the mock's or the backend's log.
- **Found while running it**:
  - A second `seed` failed: loading the scenario resets the mock but not
    the app's database, which keeps one owner per number, so the first
    number for sale was refused (409). `seed` now buys the first number the
    app accepts (test: two runs, two numbers).
  - The CLI must run from `backend/` (the docs and spec §9.2 said the repo
    root); fixed.
  - httpx's request log printed in `seed`'s output; quieted (it prints the
    sign-in address only).
  - `test_shared_tenancy_isolation` (PR 2) dated its calls an hour ago in
    UTC, but the call history's default window ends at today's *local*
    date: it failed every US evening on a developer's machine (CI runs in
    UTC). Calls now at local noon today; passes under UTC, UTC-7, UTC+14.
  - The seed tests need `ENCRYPTION_KEY` (connecting stores the
    credentials encrypted); the local `.env` hid it. They set their own.

### 2026-12-10 — PR 3 review fixes (Claude)

An independent review of #89 found nothing blocking, plus these, all fixed
on the branch, each with a test (and the guards mutation-checked):

- **`seed` over http**: the app's default Secure session cookie never
  comes back, so the first wizard step was a bare 401. The mock stack now
  sets `SECURE_COOKIES=false`; `seed` names the setting on that 401
  (tested over http with Secure cookies).
- **Cross-site requests**: the Host check stops DNS rebinding, not a page
  elsewhere posting to `localhost` from the developer's browser. The
  control API now also refuses a non-local `Origin`,
  `Sec-Fetch-Site: cross-site`, and a body that is not `application/json`
  (415; such a request needs a preflight the mock never answers).
- **`dev-user.json`**: written to a temporary file with `O_EXCL|O_NOFOLLOW`
  and `fchmod` 0600, then renamed over the name: an earlier 0644 file or a
  link in its place no longer matters. New `backend/.dockerignore` keeps
  `.provider-mocks/`, `.env*`, `.venv` and caches out of every image built
  from `backend/` (the `.venv` had been copied into images too).
- **`repeat`**: events only, and only those with `ago_minutes` (a missing
  one counts as 0; `at` refused); checked at start-up and by `seed`.
- **Faults**: latency adds up and no longer stops the search, so
  `api-degraded`'s slow reads never hide a fault added on a read. A fault
  naming an operation the mock does not serve is refused (422 from the
  API; start-up and load for scenario files).
- **Checked before anything is done**: `seed` validates the whole scenario
  (events, faults, `through` on its path, now an `AppSeed` rule) before it
  loads it, signs up or writes a file, then checks the mock's health and
  provider; `--app-url` and `--mock-url` must be local.
- An invalid plugin scenario file fails start-up (spec §6.3 now says so;
  it said "its load request").
- Architecture test imports the CLI too (server, control API, plugins,
  seed) with `app.config` absent. Clean replies on odd error bodies; the
  number-retry error counts the refusals. The ready-phone scenario's
  outgoing number (3035550199) is no longer one for sale.

### 2026-12-10 — implementation, PR 4 (Claude)

Branch `feat/provider-mocks-4-e2e`.

- `e2e/`: its own pnpm package (Playwright pinned at 1.65.1, Prettier,
  `tsc --noEmit`); one test in the spec's step order. Sign-up lands on
  Home ("Let's set up your phone"); the confirmation link is read from
  Mailpit's API, and only its path and fragment are used (the token is
  in `#token=`; the link's origin is `FRONTEND_URL`). Then welcome (full
  path), connect, hardware guide, line, number, adapter settings, 911, the
  three test-call checks (the line auto-registers in `fresh-account`),
  complete, Home showing "Kitchen phone", "No calls yet." and the rules.
  No assertion on the server IP (ipify).
- **Number choice**: the mock is reset before the test, the app's
  database is not, and the app keeps one owner per number. The test buys
  the first number the app takes, deciding from the purchase response
  (409: taken, try the next). Reading the screen raced: the previous
  attempt's notice stays up while the next request is in flight. A
  database lasts three runs (Denver's numbers); then the test says to
  start a fresh stack. CI always starts fresh.
- Playwright 1.66.0 was released today; pnpm's minimum release age
  refused it, so 1.65.1 is pinned rather than bypassing the policy.
- CI job `e2e` (pull requests to `main`): `.env` from `.env.example` with
  generated secrets and `SECURE_COOKIES=false`, the mock stack with
  `--wait`, Chromium with its dependencies, Prettier, `tsc`, the test; on
  failure uploads the trace, the report and the stack's logs.
- `lint-staged` runs Prettier and `tsc` on changed `e2e/` files;
  `quality-gate.md`, `CLAUDE.md` and the README list the checks.
- Ran locally against a fresh Docker mock stack: three consecutive passes
  (about 9 s each).
- After watching it run headed: the adapter steps went by without being
  looked at. The test now opens each of the hardware guide's five parts
  (checking each one's text), and on the adapter settings checks every
  value against the line the mock holds (`/_mock/state`), copies them
  with "Copy all" and reads the clipboard back, and checks the six
  instructions. `E2E_SLOW_MO` (default 0) slows each action for a headed
  run.
- Review of #90 (nothing blocking), fixed: Home now asserts the phone's
  status line ("Your phone is ready to use.", mutation-checked: a dropped
  registration fails it) and that the rules loaded; the Complete step
  shows the number that was bought; a 409 is retried only with the app's
  "no longer available" message; the welcome choice is asserted; the
  clipboard read-back replaces the 2-second "Copied" check; the Mailpit
  helper retries until its deadline. CI artifacts (public for 7 days) hold
  only per-run test data; `main` has no branch protection, so the job is
  advisory like the others.

## Persona review (spec, first pass — superseded by the re-review above)

- **Product Manager**: Approve after one change. §6.5 offered two routes
  to app-side state ("adopt" or "walk"), which leaves the developer unsure
  what a scenario gives them. *Resolved*: one route, walk the wizard from a
  fresh account through the app's own API, then apply an `app_seed.after`
  list; added `stuck-registration` so the wizard's wait can be reproduced
  without seeding. Success is measurable (§10, requirements criteria).
- **QA**: Approve after two changes. (1) The mock must reproduce the
  `getCDR` time base (UTC plus the US-Eastern DST amount at `timezone=0`),
  or the Calls screen passes against the mock and fails live. *Resolved*:
  §4.2 row plus a summer/winter test. (2) The `timeout` fault would make
  tests wait 30 s. *Resolved*: tests use a short client timeout and small
  `delay_ms`. Unhappy paths are covered by scenarios (credentials, IP,
  balance, inventory, 911, degraded API) and fault kinds mapped to each
  transport classification.
- **Architect**: Approve after one change. Browser tests must not join the
  frontend's build or lint config. *Resolved*: `e2e/` has its own
  `package.json`, Prettier-checked. Noted and accepted: the mock ships in
  the wheel under `app/devtools/provider_mocks/` (the managed-service repository installs
  the wheel and must extend it); an import-scan test keeps the application
  from importing it, and the start-up check keeps a deployed backend from
  using it. No database schema change; no API contract change for the app.
  New dependency: Playwright (dev-only, `e2e/`).

## Standards Gate Report (first pass — superseded below)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| Backend layered architecture | backend | must | ✅ PASSES (the mock is a separate process; the app's layers are unchanged; `api_url()` stays in the transport) |
| Frontend state management | frontend | must | ✅ PASSES (no frontend change) |
| Type flow | api, backend, frontend | must | ✅ PASSES (control API uses Pydantic models; it is not part of the app's OpenAPI, so no orval change) |
| Quality gate | all | must | ✅ PASSES (new code under `app/` is covered by ruff and pytest; `e2e/` adds a Prettier check and a CI job) |
| Auth strategy | backend, frontend, api | must | ✅ PASSES (no change; `dev_seed_app.py` signs in through the normal flow) |
| Timezone strategy | backend | must | ✅ PASSES (mock stores UTC and reproduces the provider's CDR time base; the app's conversion is unchanged) |
| Extension architecture | backend, api, frontend | must | ✅ PASSES (entry-point group gated by `PROVIDER_MOCK_PLUGINS`, slug rule, register once at start-up, `reset_*` for tests, add-never-replace, no monkeypatching; default-inert) |
| Philosophy: separation of concerns | core | — | ✅ PASSES |
| Philosophy: compliance awareness | core | — | ✅ PASSES (call log and logs drop credentials and passwords; example data only; no new storage of personal data) |

No violations; no warnings.

**Re-check after the §5 revision**: Architect (the `http_transport`
argument is a generic, default-inert seam on the semver-stable transport;
removing the client-shaped fake makes every provider test exercise the real
client) and QA (tests that relied on the fake's partial call-log params are
updated; parity across front ends added) approve; standards verdicts
unchanged.

## Standards Gate Report (revision 3)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| Backend layered architecture | backend | must | ✅ PASSES (transport depends only on `app/local_origin.py`, which imports nothing from the app; services and routers untouched) |
| Frontend state management | frontend | must | ✅ PASSES (no frontend change) |
| Type flow | api, backend, frontend | must | ✅ PASSES (control API uses Pydantic models outside the app's OpenAPI) |
| Quality gate | all | must | ✅ PASSES (mock and seed under `app/`; `e2e/` Prettier and `tsc` added to `quality-gate.md`, `lint-staged` and CI) |
| Auth strategy | backend, frontend, api | must | ✅ PASSES (seed and e2e use normal sign-up) |
| Timezone strategy | backend | must | ✅ PASSES (CDR time base reproduced; summer and winter tests) |
| Extension architecture | backend, api, frontend | must | ✅ PASSES (no patching; `reset_api_origin`, `reset_client_factory`, `reset_provider_mocks`, `reset_*` plugin registries; default-inert) |
| Philosophy: separation of concerns | core | — | ✅ PASSES |
| Philosophy: compliance awareness | core | — | ✅ PASSES (secrets redacted; mock logs carry no values; `routing.py:82` DID log removed; example data only) |

No violations; no warnings.
