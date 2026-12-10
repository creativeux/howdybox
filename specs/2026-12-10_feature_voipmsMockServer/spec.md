# Spec — VoIP.ms Mock Server

**Requirements**: [requirements.md](requirements.md) · **Plan**: [plan.md](plan.md)

## 0. Constraint coverage

| Requirement (binding input) | Where |
|---|---|
| 1. HTTP server; real client and transport unchanged | §2, §3 |
| 2. The API surface HowdyBox uses | §4 |
| 3. Seedable scenarios, control API | §6, §7 |
| 4. One implementation shared with the tests | §5 |
| 5. State in memory; restart reloads the last scenario | §6.4 |
| 6. docker-compose and a `python -m` command | §9 |
| 7. Start-up safety check | §3.2 |
| 8. Extension seam | §8 |
| 9. One browser happy-path test | §10.4 |

## 1. Shape of the change

```
backend/app/devtools/provider_mocks/   new package (ships in the wheel; inert)
  __init__.py       ProviderMock protocol + registry of provider mocks
  __main__.py       `python -m app.devtools.provider_mocks <provider>`
  outcome.py        Outcome: Reply | wire faults (HTTP-generic)
  faults.py         fault declarations and the fault engine
  calllog.py        the call log (redaction rule per provider)
  scenarios.py      scenario discovery, name rules, registry, last-scenario
  control.py        the /_mock control API router (lifecycle, calls, faults)
  server.py         builds one provider's app: its API routes + /_mock
  plugins.py        extension seam (§8), keyed by provider
  testing.py        provider-neutral test helpers (§5.4)
  voipms/           the VoIP.ms mock
    __init__.py     registers the `voipms` ProviderMock
    world.py        provider state + world actions (register_line, add_call, …)
    handlers.py     VoIP.ms behaviour: one handler per VoIP.ms method name
    params.py       typed request models, one per method (query -> fields)
    engine.py       VoipMsEngine: credentials, IP, dispatch (on the shared
                    fault engine and call log)
    wire.py         VoIP.ms request/response shape (GET query, JSON status)
    events.py       /_mock/events/* for VoIP.ms (registration, calls)
    scenarios/      the VoIP.ms scenarios (*.json) and their model
    testing.py      voipms_world, voipms_client, patch_voipms_clients
backend/app/clients/voipms_transport.py   API address at call time; optional
                                          injected httpx transport (§5.4)
backend/app/config.py                     ENVIRONMENT, VOIPMS_API_URL + check
docker-compose.mock.yml                   opt-in override: mock service + env
scripts/dev_seed_app.py                   drives the app's own API (§6.5)
e2e/                                      Playwright happy path (§10.4)
```

### 1.1 Provider-neutral vs provider-specific

The layout mirrors the app's own split (provider-agnostic services,
provider-scoped repositories): a second provider adds a sibling package
(`provider_mocks/<slug>/`) and reuses everything above it.

| Provider-neutral (`provider_mocks/`) | Provider-specific (`provider_mocks/voipms/`) |
|---|---|
| `ProviderMock` protocol and registry (slug, build world, API routes, in-process transport, scenario model) | The `voipms` registration |
| Wire faults and their mapping to HTTP and to httpx exceptions | How a reply is encoded (VoIP.ms: JSON with `status`) |
| Fault declarations, matching (`method`, `times`, `after`) and the engine | Which names a fault can target (VoIP.ms method names) |
| Call log, ordering, cap, redaction mechanism | Which parameters are secret (`api_username`, `api_password`, `password`) |
| Scenario discovery, name rules, load/reset, last-scenario file, `app_seed` runner | Scenario content model and files |
| `/_mock` lifecycle, calls and faults routes | `/_mock/events/*` (registration, calls) |
| Plugin discovery and registry | — |
| CLI, logging format, start-up | — |
| The development-only URL check (`is_local_dev_url`) | The `VOIPMS_API_URL` setting that uses it |

```python
class ProviderMock(Protocol):
    slug: str                      # same slug as the app's provider adapter
    api_routes: APIRouter          # the provider's API, served at its real path
    event_routes: APIRouter        # provider-specific /_mock/events/*
    scenario_model: type[BaseModel]
    def new_world(self, scenario: BaseModel | None) -> MockWorld: ...
    async def handle(self, world: MockWorld, request: ProviderRequest) -> Outcome: ...
    def secret_params(self) -> frozenset[str]: ...
```

`register_provider_mock(mock)` / `reset_provider_mocks()` follow the app's
`register_provider` pattern; the slug matches the app's provider adapter
slug (`voipms`). One mock process serves one provider:
`python -m app.devtools.provider_mocks voipms`.

**Why `app/devtools/provider_mocks/`.** The managed-service repository installs core as a
wheel and must import the mock to extend it (§8), and the wheel ships only
`app`. The package is inert in a deployed backend: nothing in the
application imports it (a test enforces this, §10.3), and the backend
refuses to talk to anything but VoIP.ms outside development (§3.2). It is
not a service, repository or client layer; it is a separate process that
stands in for the provider.

## 2. Wire contract the mock must honour

From `app/clients/voipms_transport.py`:

- **Every call is `GET <api url>`** with all parameters in the query string:
  `api_username`, `api_password`, `method`, then the method's parameters,
  all strings. No path routing.
- **The body is a JSON object** with `status`. `"success"` carries the
  payload keys beside it; anything else is an error status (`message` and
  `description` are optional).
- **HEAD on the API address** must return 200: `/api/health` (and the
  compose healthcheck) probes reachability with `HEAD <api url>`
  (`adapter.ping`).
- **Classification the mock must be able to trigger** (faults, §7.3): read
  timeout → indeterminate `timeout`; connection dropped → indeterminate
  `connection_lost`; HTTP ≥ 500 → indeterminate `server_error`; HTTP 4xx →
  `http_error`; empty body, non-JSON, non-object → indeterminate
  `invalid_response`; `status != success` → `VoipMsError(status)`.

The mock serves the API at `/api/v1/rest.php`, so `VOIPMS_API_URL` is the
real URL with only the origin changed.

## 3. Pointing the backend at the mock

### 3.1 Configurable address

- New setting `voipms_api_url: str | None = None` (env `VOIPMS_API_URL`).
- `voipms_transport` gains `def api_url() -> str: return
  settings.voipms_api_url or BASE_URL`, read **at call time** in `_call` and
  in `adapter.ping`. `BASE_URL` stays a module constant with today's value.
- `adapter.py` stops importing `BASE_URL` by name and calls `api_url()`.
  Tests that monkeypatch `voipms_transport.BASE_URL` keep working: with the
  setting unset, `api_url()` reads the module attribute at call time.
  (The managed-service repository's test guard patches `BASE_URL` in three
  modules with `hasattr`; it stays effective because the transport is the
  one that matters. Its copy in `adapter` becomes a no-op.)
- `voipms_api_url` must be an absolute `http`/`https` URL; anything else
  fails start-up.

### 3.2 Start-up safety check

- New setting `environment: Literal["production", "development"] =
  "production"` (env `ENVIRONMENT`). Default is production, so nothing
  changes for any existing deployment.
- A `Settings` model validator (beside `_validate_secrets`, so it fails at
  import exactly as the secret checks do) refuses to start when
  `voipms_api_url` is set and differs from `BASE_URL`, unless **both** of the
  following hold. The rule is one provider-neutral function in `app/config.py`,
  `dev_override_allowed(url, environment)`, so a second provider's
  `<PROVIDER>_API_URL` setting reuses it rather than restating it:
  1. `environment == "development"`, and
  2. the URL's host is a loopback address (`localhost`, `127.0.0.1`, `::1`),
     ends in `.localhost`, or is a single-label name (a docker-compose
     service such as `voipms-mock`).
- The error names the setting, never the URL's credentials or query
  (`VOIPMS_API_URL may point away from VoIP.ms only when ENVIRONMENT=development
  and the host is local`).
- When the override is active, start-up logs one WARNING:
  `VoIP.ms API overridden for development (host=<host>)`.
- `environment=development` alone changes nothing else in this feature.

### 3.3 The wizard's server-IP step

`GET /wizard/server-ip` asks `api.ipify.org`, not VoIP.ms. It is left
alone: with internet access it returns the developer's address, which is
harmless, and the mock's `getIP` is what the connect step checks. Running
fully offline is a non-goal.

## 4. Method surface

### 4.1 Served methods

Every VoIP.ms method `VoipMsClient` sends (33 names; `getBalance` serves
both plain and `advanced=true`). **Today's fake already implements 25**;
this feature adds the 8 it lacks:

| Area | Methods | In fake today |
|---|---|---|
| Account | getBalance, getBalance advanced=true, getIP, getServersInfo | all but advanced |
| Reseller-scoped reads | getResellerBalance, getResellerCDR | yes |
| Lines | getSubAccounts, createSubAccount, setSubAccount, delSubAccount, getRegistrationStatus | yes |
| Numbers | getStates, getProvinces, getRateCentersUSA/CAN, getDIDsUSA/CAN, orderDID, getDIDsInfo, setDIDRouting | yes |
| Calls | getCDR | yes |
| Parental controls | getTimeConditions, setTimeCondition, delTimeCondition, getCallerIDFiltering, setCallerIDFiltering, delCallerIDFiltering | yes |
| Voicemail | getVoicemails, createVoicemail | yes |
| 911 | e911AddressTypes, e911Validate, e911Provision, e911Update, e911Info | yes |
| Diagnostics reads | getRingGroups, getIVRs, getForwardings, getCallHuntings, getQueues, getDISAs, getSIPURIs | **no** |

The seven diagnostics reads answer their documented "none" status
(`no_ringgroup`, `no_ivr`, …) unless a scenario lists items. The advanced
balance answers from the account balance.

### 4.2 Behaviour changes from today's test fake

Each is a fidelity fix needed for a running app; each gets a test.

| Change | Why |
|---|---|
| `getRegistrationStatus` reads per-line registration state (default not registered) instead of always `no` | The wizard waits for registration (§7.4). |
| `setSubAccount` applies the fields it is given (`max_expiry`, `callerid_number`, `lock_international`, …) | Screens read them back. |
| `getDIDsUSA/CAN` and rate centres come from the world's inventory, not constants | Scenarios set what can be bought (§6.2). |
| `getDIDsInfo` with no matching numbers returns `no_did` (the real status) | Fidelity; the client already maps it to empty. Tests that relied on `success` with an empty list are updated, not their meaning. |
| `getCallerIDFiltering` with none returns the `no_filter` status the same way as other "none" statuses | Consistency with the real API. |
| `getCDR` honours `date_from`/`date_to` and stored disposition and duration | Calls screen, overnight-hours checks. |
| `getCDR` reproduces VoIP.ms's time base: records are stored in true UTC and, at `timezone=0`, returned as UTC **plus the US-Eastern DST amount** (UTC+1 in summer, UTC in winter), as the live API does; other `timezone` values shift from that base | The app's `_cdr_datetime_to_utc` correction must be exercised, or the Calls screen would be right against the mock and wrong against the real API. A test pins a summer and a winter call. |
| Credentials and IP: requests are refused with `invalid_credentials` / `ip_not_enabled` when the world says so (§6.2) | The connect step's failure paths. |

### 4.3 Requests and responses

- `params.py` has one Pydantic model per method that parses the query
  string (all strings) into typed fields, with the API's own parameter names
  (`filter` for the filtering id). A missing required parameter answers the
  status VoIP.ms documents for it (`missing_<param>` where documented,
  otherwise `invalid_<param>`).
- Handlers return the app's own response models
  (`app/repositories/voipms/models/`), serialised with
  `model_dump(by_alias=True, mode="json")`: `by_alias` matters for
  `getTimeConditions` (`timecondition`). Fields the models exclude
  (voicemail passwords, DISA pins) are omitted, as the client never reads
  them. Reusing the app's models means a field the client needs cannot be
  missing from the mock's answer.
- A `VoipMsError(status)` from a handler becomes `{"status": <status>}`
  with HTTP 200, as VoIP.ms does.
- Unknown `method` → `{"status": "invalid_method"}`; missing `method` →
  `missing_method`; missing credentials → `missing_credentials`.

## 5. One implementation for tests and mock

### 5.1 The rule

Every piece of mock behaviour exists **once**, below the point where tests
and the HTTP server meet. The only code specific to HTTP is reading a
request and writing a response; the only code specific to tests is wiring
the real client to the engine in-process. Nothing else is duplicated:

| Capability | Lives in | Used by tests | Used by the server |
|---|---|---|---|
| Provider state | `voipms/world.py` | fixtures build or load worlds | the engine's world |
| VoIP.ms behaviour | `voipms/handlers.py` (keyed by VoIP.ms method name) | through the engine | through the engine |
| Parameter parsing | `voipms/params.py` | through the engine | through the engine |
| Credentials, IP check | `voipms/engine.py` | yes | yes |
| Faults | `faults.py` (provider-neutral), applied by the engine | declarations in tests | `/_mock/faults` |
| Call log | `calllog.py` (provider-neutral), one log on the world | `world.calls` assertions | `/_mock/calls` |
| Events (registration, calls) | world actions | called directly | `/_mock/events/*` call the same actions |
| Scenarios | `scenarios.py` + `voipms/scenarios/` (returns a world) | `voipms_world("low-balance")` | `/_mock/scenario/{name}` |
| Extension methods and scenarios | `plugins.py` registry | registered in test setup | loaded at start-up |

### 5.2 The engine

`MockEngine(world)` has one entry point:

```python
async def handle(self, method: str, query: Mapping[str, str]) -> Outcome
```

It checks credentials and IP against `world.account`, records the call,
consults the fault engine, runs the handler, and returns an `Outcome`: either
`Reply(json_body)` or one of the **wire faults** (`HttpStatus(code)`,
`EmptyBody`, `InvalidJson`, `Timeout(delay_ms)`, `Drop`). Both front ends
turn an `Outcome` into what the client sees (§5.4), and that mapping is the
only place the two differ. A per-engine `asyncio.Lock` makes each call
atomic.

### 5.3 What happens to today's fake

- `tests/voipms_world.py`'s state moves to `voipms/world.py`; its
  `FakeVoipMs` methods become `voipms/handlers.py` entries keyed by VoIP.ms method name, with
  the same behaviour. **There is no client-shaped fake any more.**
- Tests that injected `FakeVoipMs` as the client instead get a **real
  `VoipMsClient`** wired to the engine in-process (§5.4). The real client
  then parses every response in every test.
- The ad-hoc subclasses that fake failures (`Rejecting`, `Lossy`,
  `AlwaysTaken`, `_LostOrder` in `tests/test_provider_scope.py`) become
  fault declarations (§7.3). If one cannot be expressed as a fault, the
  fault vocabulary is extended rather than a subclass kept.
- `world.calls` keeps its shape `(method, params)` but records the full
  parameters (credentials and passwords removed) instead of today's
  per-method subsets; assertions are updated without changing what they
  check.
- `tests/test_provider_write_reliability.py` keeps its own scripted fake:
  it tests the client's retry rules against exact wire sequences, not
  provider behaviour.

### 5.4 Front ends and test helpers

- **HTTP** (`server.py`, provider-neutral): builds a FastAPI app from a
  `ProviderMock`, mounting its `api_routes` (for VoIP.ms, `GET`/`HEAD
  /api/v1/rest.php` to the engine) and the `/_mock` router, and maps wire
  faults to real HTTP effects (status codes, empty or broken bodies, sleeping, closing the
  connection).
- **In-process**: `VoipMsTransport` gains an optional constructor argument
  `http_transport: httpx.AsyncBaseTransport | None = None`, passed to its
  `httpx.AsyncClient`, so a test supplies a transport instead of patching
  internals (a generic seam; the default is unchanged). The
  provider-neutral `provider_mocks/testing.py` provides
  `engine_transport(mock, world)`, an `httpx.MockTransport` that calls
  `engine.handle` and maps wire faults to the exceptions httpx would raise
  (`Timeout` → `httpx.ReadTimeout`, `Drop` → `httpx.RemoteProtocolError`,
  `HttpStatus` → that status), so the transport classifies them exactly as
  it does live.
- `provider_mocks/testing.py` also provides `mock_app(mock, world)`, the
  HTTP app over a world, for tests of the server itself.
- `provider_mocks/voipms/testing.py` provides, for both repositories:
  - `voipms_world(scenario: str | None = None) -> VoipMsWorld`;
  - `voipms_client(world, *, timeout=…) -> VoipMsClient`, the real client
    on the in-process transport;
  - `patch_voipms_clients(world)`, a context manager that makes every
    `VoipMsClient` the app builds (adapter and wizard) use the world, the
    one replacement for today's per-file `patch(...VoipMsClient...)`
    wiring;

### 5.5 State model (additions)

```python
@dataclass
class Account:
    username: str = ""        # empty: accept any credentials
    password: str = ""
    ip_whitelisted: bool = True
    ip: str = "203.0.113.9"   # TEST-NET-3, never a real address
    balance: str = "50.00"

@dataclass
class Registration:
    registered: bool = False
    server_name: str = ""
    register_ip: str = ""

@dataclass
class Inventory:
    states: list[str]
    rate_centers: dict[str, list[str]]        # state or province -> centres
    numbers: dict[tuple[str, str], list[str]] # (state, centre) -> 555 numbers
```

`VoipMsWorld` gains `account`, `inventory`, `registrations: dict[str,
Registration]` (by sub-account name), `auto_register_after: float | None`
(§7.4), `faults` (§7.3) and `plugin_state: dict[str, object]` (§8), plus
the actions `register_line()`, `unregister_line()`, `add_call()` and
`snapshot()`. Existing fields are unchanged.

All example data uses 555 numbers, `example.com`, TEST-NET addresses and
made-up names.

## 6. Scenarios

### 6.1 Files

A scenario is a JSON file in `app/devtools/provider_mocks/voipms/scenarios/`,
validated by a Pydantic model (`ScenarioFile`; unknown keys are an error):

```json
{
  "name": "fresh-account",
  "description": "A new VoIP.ms account: no lines, no numbers, money to spend.",
  "account": {"balance": "50.00"},
  "inventory": {"states": ["CO"], "rate_centers": {"CO": ["DENVER"]},
                "numbers": {"CO/DENVER": ["7205550101", "7205550102"]}},
  "servers": [{"server_pop": "5", "server_name": "Denver", "server_hostname": "denver.voip.ms"}],
  "sub_accounts": [], "dids": [], "e911": {}, "registrations": {},
  "cdrs": [], "mailboxes": [], "time_conditions": [], "filters": [],
  "auto_register_after_seconds": 3,
  "faults": []
}
```

Entity sections use the same shapes as the world's dataclasses and the
response models, so a scenario reads like the API's own data.

### 6.2 Built-in scenarios

| Name | Situation | Exercises |
|---|---|---|
| `fresh-account` | Empty account, balance, numbers for sale; lines register 3 s after creation | The whole wizard |
| `bad-credentials` | Account requires a username and password the developer did not enter | Connect step: `invalid_credentials` |
| `ip-not-whitelisted` | `ip_whitelisted: false` | Connect step: `ip_not_enabled` |
| `account-with-ready-phone` | `app_seed` through `complete`, then a week of calls (answered, missed, voicemail) | Home, Calls, Controls, Settings (§6.5) |
| `unregistered-adapter` | `app_seed` through `complete`, then the line unregisters | Home "not connected" |
| `stuck-registration` | `fresh-account` with `auto_register_after_seconds: null` | The wizard's registration wait, without seeding |
| `low-balance` | Balance `1.25` | Purchase precheck refusal, low-balance warning |
| `no-numbers-in-area` | Inventory has states but no numbers | Number search empty state |
| `e911-rejected` | `e911Validate` returns a validation error | 911 step failure |
| `api-degraded` | Faults: every read slow (2 s), `orderDID` times out once, `setSubAccount` HTTP 500 once | Indeterminate handling, read-back paths |

### 6.3 Loading

- `POST /_mock/scenario/{name}` replaces the world with a fresh one built
  from the scenario (and clears faults and the call log).
- At start-up the mock loads `PROVIDER_MOCK_SCENARIO` (default
  `fresh-account`), or the CLI's `--scenario`.
- An unknown name → 404 listing the available names. A file that fails
  validation fails start-up (built-in) or the request (plugin, §8) with the
  validation error.

### 6.4 Restart

State is memory only. The name of the last loaded scenario is written to
`PROVIDER_MOCK_STATE_DIR/<provider>/last-scenario` (default
`.provider-mocks/` under the working directory; a named volume in compose). On start the mock loads that
name if present, else `PROVIDER_MOCK_SCENARIO`. Only the name is stored, never
world data.

**Known mismatch.** The app's database is not reset with the mock. After a
reset or restart, rows that name lines or numbers the mock no longer has
behave as if they were deleted at the provider. `README` documents "reset
both": `docker compose … down -v` or load the scenario and re-run
`dev_seed_app.py`.

### 6.5 Getting the app into a matching state: `scripts/dev_seed_app.py`

Provider-side state is half the picture: `account-with-ready-phone` also
needs a household in HowdyBox. There is **one route**: the script walks the
app's own API from a fresh account, never writing the database, so the
state is one the app could really be in. A scenario that needs app state
says so in an `app_seed` section:

```json
"app_seed": {
  "through": "complete",
  "after": [
    {"event": "registration", "registered": false},
    {"event": "call", "direction": "incoming", "disposition": "ANSWERED", "seconds": 42, "ago_minutes": 90}
  ]
}
```

- Its provider sections must be ones the wizard can start from (an account,
  inventory and servers; no pre-existing lines or numbers). Lines and
  numbers come from walking the wizard.
- `through` is any wizard step (`account_connection` … `complete`).
- `after` is a list of control-API actions (events, faults, settings)
  applied once the wizard has reached `through`. `account`/`did` default to
  the line and number the walk created.

```
python scripts/dev_seed_app.py --base-url http://localhost:8000 \
  --mock-url http://localhost:8100 --scenario account-with-ready-phone
```

1. Loads the scenario on the mock.
2. Registers a user with a generated `@example.com` address and password,
   written to `.provider-mocks/dev-user.json` (never printed), and signs in.
3. Walks the wizard API: connect (any credentials), line, first number in
   the inventory, 911 with an example address, registration through the
   mock's event, then the test-call answers and complete, stopping at
   `through`.
4. Applies `after`.
5. Prints the sign-in address only (the password stays in the file).

Running it again creates a new user; it never reuses or deletes one.

## 7. Control API (`/_mock`)

JSON in and out, Pydantic models, no authentication (the mock listens only
on localhost or the compose network; §9). Every endpoint has a test.

### 7.1 Lifecycle

| Endpoint | Does |
|---|---|
| `GET /_mock/scenarios` | Names and descriptions (built-in and plugin) |
| `POST /_mock/scenario/{name}` | Load (§6.3) |
| `POST /_mock/reset` | Reload the current scenario from its file |
| `GET /_mock/state` | The world as JSON (credentials omitted) |
| `GET /_mock/health` | 200 |

### 7.2 Call log

The log is the engine's one log (§5.1), the same `world.calls` tests
assert on. `GET /_mock/calls?method=&since=` lists requests in order: `seq`, time,
method, parameters (credentials and passwords removed, §4.3), outcome
(status, fault applied). `DELETE /_mock/calls` clears it. Automation asserts
on it ("orderDID was called once with `billing_type=1`").

### 7.3 Faults

`POST /_mock/faults` with a list of:

```json
{"method": "orderDID", "kind": "timeout", "times": 1, "after": 0, "delay_ms": 0, "status": null}
```

| `kind` | Effect on the next `times` matching calls (after skipping `after`) | Client sees |
|---|---|---|
| `status` | Answer `{"status": <status>}` without touching state | `VoipMsError(status)` |
| `latency` | Sleep `delay_ms`, then answer normally | slow success |
| `timeout` | Sleep `delay_ms` (default 31 000, past the client's 30 s), then close | indeterminate `timeout` (tests use a client with a short timeout and a small `delay_ms`, so no test waits 30 s) |
| `http_500` / `http_503` | HTTP status, no body | indeterminate `server_error` |
| `http_403` | HTTP 403 | `http_error` |
| `empty` / `invalid_json` | Empty body / `not json` | indeterminate `invalid_response` |
| `drop` | Close the connection without a response | indeterminate `connection_lost` |
| `applied_then_timeout` | Apply the call to the world, then time out | the "it happened but we don't know" case (orderDID, createSubAccount read-back) |

Faults are declared the same way in tests (`world.faults.add(...)`) and
through this endpoint; the engine applies them in both cases (§5.2).
`method: "*"` matches every method. `GET /_mock/faults` lists pending ones;
`DELETE /_mock/faults` clears them. Faults in a scenario file load with it.

### 7.4 Simulated events

| Endpoint | Does |
|---|---|
| `POST /_mock/events/registration` `{account, registered, server_name?, register_ip?}` | Sets a line's registration (what the wizard polls) |
| `POST /_mock/events/call` `{did, callerid, direction, disposition, seconds, at?, account?}` | Adds a call record (`at` defaults to now; the app reads it on the next Calls fetch) |
| `PUT /_mock/settings` `{auto_register_after_seconds}` | Lines created from now on register after N seconds (`null`: never) |

Each endpoint calls the world action of the same name (§5.5); tests call
those actions directly.

`auto_register_after_seconds` is how the wizard reaches "connected" without
a physical adapter: in `fresh-account` it is 3.

## 8. Extension seam (`plugins.py`)

A deployment that calls provider methods the core does not (for example a
different provider tenancy) extends the mock the same way it extends the
app:

- **Discovery**: entry-point group `howdybox.provider_mocks`, loaded only
  when named in `PROVIDER_MOCK_PLUGINS` (comma-separated slugs, same slug rule and
  same unknown/duplicate/ambiguous failures as `ENABLED_EXTENSIONS`). None
  by default; the core ships none.
- **Protocol**: a plugin has `name` and `register(registry)`; registration
  happens once at mock start-up.
- **Registry** (typed, with `reset_*` for tests):
  Every registration names the provider it extends (`"voipms"`); naming a
  provider mock that is not registered fails start-up.
  - `register_method(provider, name, handler)`: for `voipms`,
    `handler(world, params) -> BaseModel`, raising `VoipMsError` for error
    statuses (each provider mock defines its handler signature). Registering
    a method the core already serves raises (a plugin adds, never replaces).
  - `register_scenario_dir(provider, path)`: more scenario files. A name clash with a
    built-in or another plugin fails start-up.
  - `register_state(provider, name, factory)`: the plugin's own typed state, kept in
    `world.plugin_state[name]`, rebuilt on every scenario load.
  - `register_scenario_section(provider, name, model, apply)`: lets plugin scenarios
    carry an extra top-level key, validated by the plugin's Pydantic model.
- The registry is the same one tests use: a plugin's handlers and scenarios
  run in its repository's tests through the mock's `testing` helpers exactly as they run in
  the mock server, so a deployment's own fake of its extra methods is
  replaced by its plugin, not kept beside it.
- Plugins never patch core modules (extension-architecture standard).
- The managed-service add-on (its extra methods and scenarios) lives in its
  own repository and is out of this spec.

## 9. Running it

### 9.1 docker-compose (opt-in)

`docker-compose.mock.yml`:

- `voipms-mock`: same backend image, `command: python -m
  app.devtools.provider_mocks voipms --host 0.0.0.0 --port 8100`, a named volume for
  `.provider-mocks/`, port `8100` published on `127.0.0.1` only, healthcheck on
  `/_mock/health`.
- `backend` overrides: `ENVIRONMENT=development`,
  `VOIPMS_API_URL=http://voipms-mock:8100/api/v1/rest.php`, and
  `depends_on: voipms-mock (healthy)`.

```
docker compose -f docker-compose.yml -f docker-compose.mock.yml up
```

Plain `docker compose up` is unchanged and talks to the real VoIP.ms.

### 9.2 Without Docker

```
backend/.venv/bin/python -m app.devtools.provider_mocks voipms --port 8100 [--scenario NAME]
ENVIRONMENT=development VOIPMS_API_URL=http://localhost:8100/api/v1/rest.php \
  backend/.venv/bin/uvicorn app.main:app --reload
```

The CLI binds `127.0.0.1` by default; `--host` is needed to listen wider.

### 9.3 Logging

One INFO line per request: `provider_mock provider=<slug> method=<name>
outcome=<status|fault> duration_ms=<n>`. Never parameters, credentials, numbers, addresses or
names. Control-API calls log their endpoint only.

## 10. Tests

### 10.1 Parity (the guard against drift)

- **Every client method, both front ends.** `tests/provider_mocks/test_voipms_parity.py`
  runs the real `VoipMsClient` through the in-process transport **and**
  through the HTTP app (`httpx.ASGITransport` over `mock_app`, `api_url()`
  pointed at it), and for every public client method asserts the call
  succeeds, parses, and gives the same result both ways. The two front ends
  cannot drift apart.
- **No client method without a handler.** A companion test lists
  `VoipMsClient`'s public methods, the VoIP.ms method each sends, and fails
  if a handler is missing.
- **No wire fault without both mappings.** A test enumerates the `Outcome`
  types and checks each is mapped by the in-process transport and by the
  HTTP app, and that the client classifies each the same way through both.
- **No second fake.** A test fails if any module under `tests/` defines a
  class with `VoipMsClient`'s method names (other than the scripted fake in
  `test_provider_write_reliability.py`, named in an allow-list).

- **Provider-neutral conformance.** `tests/provider_mocks/test_conformance.py`
  is parametrised over every registered `ProviderMock` and checks what the
  framework promises for any provider: each wire fault reaches the client
  as the same failure in-process and over HTTP, secret parameters never
  appear in the call log or logs, a scenario load replaces state and clears
  faults and the log, reset reloads, and the last-scenario file is
  restored on restart. A second provider gets these checks by registering.

### 10.2 Behaviour

- Every §4.2 change, every built-in scenario (loads, and its named
  situation shows through the client), every fault kind (the client raises
  the classification in §7.3), registration and call events, call-log
  redaction, the restart reload, plugin registration rules (duplicate
  method, scenario clash, unknown slug).
- The existing provider tests pass on the real client over the engine, with
  their fault subclasses replaced by fault declarations (§5.3).

### 10.3 Safety

- Settings: override refused in production; refused for a non-local host in
  development; accepted for each allowed host form; default unset changes
  nothing.
- `app/` outside `app/devtools/` never imports `app.devtools` (an import
  scan test).
- Logs from a full wizard run against the mock contain no password, 911
  address or phone number.

### 10.4 Browser happy path (`e2e/`)

- Playwright (TypeScript) in `e2e/` with its own `package.json` and
  lockfile (not part of the frontend build), Prettier-checked like
  `frontend/src`. One test: sign up, walk the
  wizard against `fresh-account` (connect, line, number, 911, adapter page,
  registration reached via auto-register, test call answers, complete),
  then see Home's ready state.
- CI job `e2e`: `docker compose -f docker-compose.yml -f
  docker-compose.mock.yml up -d --wait`, run Playwright, upload the trace on
  failure. Runs on pull requests to `main`.

## 11. Edge cases

| Case | Behaviour |
|---|---|
| Two backends share one mock | Supported; they share one world (as two apps on one real account would). |
| Concurrent requests | Handled in order under one asyncio lock per request, so state changes are atomic per call. |
| `latency`/`timeout` faults and the lock | The sleep happens outside the lock. |
| Scenario load during in-flight calls | Waits for the lock; in-flight calls finish against the old world. |
| Credential checking off (empty `account.username`) | Any credentials accepted, including empty ones (`missing_credentials` only when the parameters are absent). |
| Very large call logs | Capped at 10 000 entries, oldest dropped. |
| Backend started with the override but the mock down | Same as VoIP.ms down: health shows the provider unreachable. |

## 12. Rollout (one PR each; full gate green at each)

1. **One engine for the tests.** `app/devtools/provider_mocks/` (the
   provider-neutral framework) and `provider_mocks/voipms/` with world,
   handlers (today's fake behaviour, unchanged), params, engine, fault
   engine, scenario loader and `testing.py`; the `http_transport` argument
   on `VoipMsTransport`; existing tests moved onto the real client over the
   engine, fault subclasses replaced by declarations; `tests/voipms_world.py`
   deleted. No change to the app's behaviour.
2. **Server and safety.** `api_url()`, `ENVIRONMENT` and `VOIPMS_API_URL`
   with the check, the HTTP front end, the 8 new methods and the §4.2
   fidelity fixes, both-front-end parity tests, CLI,
   `docker-compose.mock.yml`, logging.
3. **Scenarios, control API, seeding.** Scenario files, restart reload,
   `/_mock` routes over the shared pieces, plugin seam, `dev_seed_app.py`,
   docs (`README` "Developing without VoIP.ms",
   `docs/voipms/mock-server.md`).
4. **Browser happy path.** `e2e/` and the CI job.

The managed-service repository then replaces its own fake of the methods it
adds with a plugin, in its own change.

## 13. Non-goals

A second provider's mock (the layout and conformance tests are ready for
one; it comes with that provider's adapter); SIP, audio or real calls; VoIP.ms methods HowdyBox doesn't call; running on
staging or production; persisting world data; more browser tests;
reseller or billing behaviour in this repository; offline server-IP lookup.

## 14. Open questions

None blocking.

- Whether the wizard's complete step needs the line registered is read from
  the code in PR 3; `dev_seed_app.py` registers through the event before
  completing either way.
