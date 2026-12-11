# Spec — Provider Mock Server (VoIP.ms first)

**Requirements**: [requirements.md](requirements.md) · **Plan**: [plan.md](plan.md)
**Revision 3** (2026-12-10): rewritten after an independent review, then
revised after the persona re-review; see the trace for what changed and
why.

## 0. Constraint coverage

| Requirement (binding input) | Where |
|---|---|
| 1. HTTP server; real client and transport unchanged in behaviour | §2, §3, §5 |
| 2. The API surface HowdyBox uses | §4 |
| 3. Seedable scenarios, control API | §6, §7 |
| 4. Nothing duplicated between tests and mock | §5 (the rule and its guards) |
| 5. State in memory; restart reloads the last scenario | §6.4 |
| 6. docker-compose and a `python -m` command (plus Mailpit for email) | §9 |
| 7. Safety: never reachable from a deployed environment | §3 |
| 8. Extension seam | §8 |
| 9. One browser happy-path test | §10.5 |
| 10. Ready for a second provider | §1.1, §3, §8, §10.2 |

## 1. Shape of the change

```
backend/app/devtools/provider_mocks/   new package (ships in the wheel; inert)
  __init__.py       ProviderMock protocol + registry of provider mocks
  __main__.py       CLI: `serve <provider>` and `seed <provider> <scenario>`
  outcome.py        Outcome: Reply | wire faults (provider-neutral)
  faults.py         fault model and fault engine
  calllog.py        the call log (redaction rule supplied per provider)
  engine.py         MockEngine: the one entry point for every call
  scenarios.py      scenario discovery, name rules, registry, last-scenario
  control.py        /_mock router (lifecycle, calls, faults) + Host check
  server.py         builds one provider's HTTP app; wire faults over HTTP
  plugins.py        extension seam (§8), keyed by provider
  clock.py          injectable clock (auto-register, call times)
  seed.py           drives the app's own API to a scenario's app state (§6.5)
  testing.py        provider-neutral test helpers (§5.4)
  voipms/
    __init__.py     registers the `voipms` ProviderMock
    world.py        VoIP.ms state + world actions
    handlers.py     one handler per VoIP.ms method name (read/write tagged)
    scenario.py     VoIP.ms scenario model (validated JSON)
    wire.py         VoIP.ms request parsing and reply encoding
    events.py       /_mock/events/* for VoIP.ms (registration, calls)
    scenarios/      VoIP.ms scenario model and files (*.json)
    recorded/       sanitised real responses (fidelity checks, §10.3)
    testing.py      voipms_world, voipms_client, use_world
backend/app/providers/base.py           ProviderAdapter.use_local_mock();
                                        ProviderConfigurationError moves here
backend/app/local_origin.py             is_local_mock_origin() (imports nothing
                                        from the app)
backend/app/entry_points.py             load_entry_points(group, enabled)
                                        (imports nothing from app.config)
backend/app/main.py                     PROVIDER_MOCK start-up wiring
backend/app/config.py                   provider_mock, provider_mock_url
backend/app/clients/voipms_transport.py set_api_origin(), reset_api_origin();
                                        per-call re-check
backend/app/clients/voipms.py           VoipMsClient(..., http_transport=)
backend/app/repositories/voipms/client_factory.py  one place clients are made
backend/app/extensions.py               calls load_entry_points()
docker-compose.mock.yml                 opt-in override (own database volume,
                                        Mailpit for email)
e2e/                                    Playwright happy path (§10.5)
```

**Why `app/devtools/provider_mocks/`, and why it ships.** The
managed-service repository installs core as a wheel and must import the
mock to extend it (§8); the wheel ships only `app`, and the Docker image
copies the backend. The package is inert there: nothing in the application
imports it (enforced in `tests/test_architecture.py`, §10.4), and a backend
uses a mock only when `PROVIDER_MOCK` is set and its address is local (§3).

### 1.1 Provider-neutral vs provider-specific

Mirrors the app's split (provider-agnostic services, provider-scoped
repositories). A second provider adds `provider_mocks/<slug>/` and reuses
everything above it.

| Provider-neutral (`provider_mocks/`) | Provider-specific (`provider_mocks/voipms/`) |
|---|---|
| `ProviderMock` protocol and registry | The `voipms` registration |
| Engine: credentials hook, fault engine, call log, locking, dispatch to handlers | Handlers, their read/write tags, parameter models |
| Wire faults and their HTTP and in-process mappings | Request parsing and reply encoding (`wire.py`) |
| Call log (order, cap, redaction mechanism) | Which parameters are secret |
| Scenario discovery, load/reset, last-scenario file, `app_seed` runner | Scenario model and files |
| `/_mock` lifecycle, calls and faults routes; Host check | `/_mock/events/*` |
| Plugins, CLI, logging, clock, server | Recorded responses |
| `is_local_mock_origin()`, `PROVIDER_MOCK` wiring | `VoipMsAdapter.use_local_mock()` |
| `World` protocol (faults, calls, clock, snapshot) | `VoipMsWorld` |

```python
class ProviderMock(Protocol):
    slug: str                                 # = the app adapter's slug
    wire: WireAdapter                         # routes, parse, encode
    handlers: Mapping[str, Handler]           # operation name -> handler
    scenario_model: type[ScenarioBase]
    secret_params: frozenset[str]
    events: Mapping[str, MockEvent]           # POST /_mock/events/<name>
    settings: MockSettings | None             # PUT /_mock/settings
    def world_from_scenario(self, scenario: ScenarioBase, clock: Clock) -> World: ...

class WireAdapter(Protocol):
    routes: Sequence[WireRoute]                # path + HTTP methods served
    def parse(self, request: RawRequest) -> ProviderRequest: ...
    def encode(self, reply: Reply) -> RawResponse: ...
    def encode_error(self, status: str) -> RawResponse: ...  # `status` fault

class World(Protocol):
    faults: FaultEngine
    calls: CallLog
    clock: Clock
    def snapshot(self) -> BaseModel: ...

@dataclass(frozen=True)
class ProviderRequest:
    operation: str                 # VoIP.ms: the `method` query parameter
    params: Mapping[str, ParamValue]   # str for VoIP.ms; JSON values elsewhere
    credentials: Credentials | None
```

VoIP.ms declares one route (`/api/v1/rest.php`, GET and HEAD); a REST
provider declares several. Error replies go through `encode_error`, so the
neutral `status` fault carries no VoIP.ms shape.

"Operation" (not "method") is the neutral name, so a REST-style provider
fits. The framework builds the HTTP routes from `wire`; providers do not
supply routes for their API. `register_provider_mock()` /
`reset_provider_mocks()` follow `register_provider`; the slug must equal
the app's provider adapter slug.

## 2. Wire contract (VoIP.ms)

From `app/clients/voipms_transport.py` (`_call`, :147-227):

- **Every call is `GET <api url>`**, everything in the query string:
  `api_username`, `api_password`, `method`, then the method's parameters,
  all strings.
- **The body is a JSON object** with `status`; `"success"` carries the
  payload beside it, anything else is an error status.
- **`HEAD <api url>`** must return 200: `/api/health` probes reachability
  with it (`adapter.ping`, `adapter.py:261-271`).
- **How the transport classifies failures** (what faults must reproduce):

| Wire event | Client raises |
|---|---|
| Read/write timeout | `VoipMsIndeterminateError`, reason `timeout` |
| Read/write error, protocol error (connection cut mid-response) | indeterminate, reason `connection_lost` |
| Connect/pool failure (never sent) | the httpx error, credential-free |
| HTTP ≥ 500 | indeterminate, reason `server_error`, status `http_error` |
| HTTP 4xx | `VoipMsError`, status `http_error` |
| Empty body | indeterminate, reason `empty_body`, status `invalid_response` |
| Not JSON / not an object | indeterminate, reason `invalid_body`, status `invalid_response` |
| `status != "success"` | `VoipMsError(status)` |

The mock serves the API at the real path, so only the origin differs.

## 3. Pointing the backend at a mock: `PROVIDER_MOCK`

### 3.1 Settings

- `provider_mock: str | None = None` (env `PROVIDER_MOCK`): the slug of the
  provider whose API is mocked, e.g. `voipms`.
- `provider_mock_url: str | None = None` (env `PROVIDER_MOCK_URL`): the
  mock's origin, e.g. `http://voipms-mock:8100`. Defaults to
  `http://localhost:8100` when `PROVIDER_MOCK` is set.
- No `ENVIRONMENT` setting is introduced (`DEPLOY.md` already documents
  `ENVIRONMENT=staging|production` with another meaning).
- Neither setting is read by the transport: the transport never imports
  `app.config`, so the mock process can import the client without building
  the app's settings (§9.2).

### 3.2 Wiring (in `create_app`, after the extension loop)

1. If `provider_mock` is unset: nothing changes. This is every deployment.
2. Otherwise the adapter is looked up in `PROVIDERS` directly (not
   `get_adapter`, which raises `ProviderAccessUnavailableError`); an unknown
   slug fails start-up with `ProviderConfigurationError`.
3. `is_local_mock_origin(url)` must hold, else start-up fails:
   - scheme `http` or `https`, no credentials, no query or fragment;
   - host is `localhost`, `127.0.0.1`, `::1`, ends in `.localhost`, or is
     a single-label name (a compose service such as `voipms-mock`).
4. `adapter.use_local_mock(url)`. `ProviderAdapter` gains this method with
   a default that raises `ProviderConfigurationError("<slug> has no local
   mock")`. The error class moves to `providers/base.py` (re-exported from
   `registry.py`, which imports `base.py`, so no cycle); `VoipMsAdapter` implements it by calling
   `voipms_transport.set_api_origin(url)`.
5. One WARNING: `Provider API mocked for local development
   (provider=<slug> host=<host>)`.

The check is a function in `app/local_origin.py`, which imports nothing
from the app, so the transport can use it without depending on a higher
layer, and a second provider reuses it unchanged.

### 3.3 Failing closed

- `set_api_origin()` validates with `is_local_mock_origin()` and raises
  otherwise. `reset_api_origin()` restores the real address; an autouse
  test fixture calls it, so an origin set by one test (e.g. through
  `create_app` with `PROVIDER_MOCK`) cannot leak into the next.
- The transport re-checks the stored origin on **every call** and refuses
  to send (raising a credential-free error) if it is not local, so
  changing state after start-up cannot redirect real credentials.
- The checks do not sit behind `TESTING` (unlike `_validate_secrets`,
  `config.py:109`).
- `adapter.ping` asks the transport for the current API URL instead of its
  own copy of `BASE_URL`.

**What this guards against.** Accidents: a deployment that inherits a
developer's variables, or a typo. It is not a defence against someone who
controls a deployment's settings and network (a single-label host can
resolve inside some platforms); the trace and docs say so.

### 3.4 Tests keep working

`BASE_URL` stays a module constant (today's value) and is the default
origin. Nothing in the OSS tests patches it; the managed-service
repository's test guard patches it with `hasattr`, which keeps protecting
because the transport reads the module attribute when no override is set.

### 3.5 Not covered

`GET /wizard/server-ip` asks `api.ipify.org` (`services/wizard.py:457`);
left alone (harmless with internet access). Running fully offline is a
non-goal.

## 4. Method surface

### 4.1 Served methods

`VoipMsClient`'s public methods send **40 distinct VoIP.ms method names**
(`getBalance` twice, once with `advanced=true`). Today's fake implements
every client method except **8**, which this feature adds: `getBalance
advanced=true`, `getRingGroups`, `getIVRs`, `getForwardings`,
`getCallHuntings`, `getQueues`, `getDISAs`, `getSIPURIs`. The diagnostics
reads answer their documented "none" status unless a scenario lists items.
Each handler is tagged `read` or `write` (writes: set/del/create/order,
e911 provision/update).

### 4.2 Behaviour changes from today's fake

Each is a fidelity fix needed by a running app; each gets a test.

| Change | Why |
|---|---|
| `getRegistrationStatus` reads per-line registration (default not registered) | The wizard polls it (every 5 s, `useWizardRegistration`). |
| `setSubAccount` applies the fields it is given | Screens read them back. |
| `getStates`/`getProvinces`/rate centres/`getDIDsUSA/CAN` come from the world's inventory, with prices | Scenarios decide what can be bought. |
| `getDIDsInfo` with no matching numbers returns `no_did` | Real status; the client maps it to empty. |
| `getCDR`/`getResellerCDR` honour `date_from`/`date_to`, stored disposition and duration, and `call_logs` | Calls screen, voicemail detection, overnight-hours checks. |
| `getCDR` reproduces VoIP.ms's time base: stored in true UTC; at `timezone=0` returned as UTC plus the US-Eastern DST amount (`cdr.py:65-102`) | Exercises the app's correction; a summer and a winter test. |
| Credentials and IP refusals (`invalid_credentials`, `ip_not_enabled`) from the world | Connect step failure paths. |

(`getCallerIDFiltering` already answers `no_filter`; unchanged.)

### 4.3 Requests and replies

- Handlers read the query strings with the API's names (`filter`, not the
  client's `filtering`); a missing required parameter answers
  `missing_<name>`. (Revised in PR 2: no per-method `params.py` models;
  see the trace.)
- **Replies are built in VoIP.ms's own JSON types** by the handlers (ints
  where VoIP.ms sends ints, strings where it sends strings), not by dumping
  the app's response models: the app's models coerce (`wizard.py:85` turns
  int ids into strings), and a mock that echoed them would agree with the
  app's beliefs instead of the provider. Fidelity is pinned by recorded
  responses (§10.3) and the real client parses every reply in every test.
- A handler's `VoipMsError(status)` becomes `{"status": <status>}`, HTTP
  200. Unknown method → `invalid_method`; missing `method` →
  `missing_method`; missing credentials → `missing_credentials`.

## 5. One implementation for tests and mock

### 5.1 The rule

Every piece of mock behaviour exists **once**, below the point where tests
and the HTTP server meet. HTTP-specific code reads a request and writes a
response; test-specific code wires the real client to the engine
in-process. Nothing else is written twice.

| Capability | Lives in | Tests use it via | Server uses it via |
|---|---|---|---|
| State and actions (`register_line`, `add_call`, …) | `voipms/world.py` | direct calls | `/_mock/events/*` |
| Behaviour | `voipms/handlers.py` | engine | engine |
| Parameter parsing, reply encoding | `voipms/handlers.py`, `voipms/wire.py` | in-process transport | HTTP routes |
| Credentials, IP | `voipms/handlers.py` hook, run by the engine | engine | engine |
| Faults | `faults.py` | `world.faults.add(...)` | `/_mock/faults` |
| Call log | `calllog.py` (`world.calls`) | assertions | `/_mock/calls` |
| Scenarios | `scenarios.py` + `voipms/scenarios/` | `voipms_world("low-balance")` | `/_mock/scenario/{name}` |
| Plugin operations and scenarios | `plugins.py` registry | registered in test setup | loaded at start |
| Entry-point loading | `app/extensions.py` loader (generalised, §8) | — | plugins |

### 5.2 The engine

```python
class MockEngine:
    async def handle(self, request: ProviderRequest) -> Outcome
```

Checks credentials (provider hook), records the call, matches faults, runs
the handler (or not, §7.3), and returns an `Outcome`: `Reply(body)` or a
wire fault (`HttpStatus(code)`, `EmptyBody`, `InvalidJson`, `Hang`,
`Drop`). One `asyncio.Lock` per engine, created lazily in the running loop
(so `TestClient`'s loop and uvicorn's both work), serialises handler runs;
latency and `Hang` wait outside the lock.

### 5.3 What happens to today's fakes

- `tests/voipms_world.py`: state → `voipms/world.py`; `FakeVoipMs` methods
  → `voipms/handlers.py`, keyed by VoIP.ms method name, same behaviour.
  **No client-shaped fake remains.** Its unit tests
  (`tests/test_voipms_world.py`) move to `tests/provider_mocks/voipms/`.
- Tests that injected `FakeVoipMs` get the **real `VoipMsClient`** over the
  engine (§5.4).
- Fault subclasses in `tests/test_provider_scope.py` become fault
  declarations: `Rejecting`, `Lossy` (:778, uses a `before` hook to add the
  other household's line mid-call), `AlwaysTaken` (:962, `times: null`),
  `_LostOrder` (:1012) and `BoughtButLost` (:1046, `apply: true` + empty
  body).
- `tests/test_provider_write_reliability.py`: its client-shaped fake
  (:227-283, provider rules such as `did_not_available`/`no_did`, injected
  through `VoipMsAccess`) moves onto the engine; its `order_outcome` /
  `order_buys` become "applied, then …" faults. Only
  `TestTransportClassification` (:118), which tests the transport's
  classification of raw wire events, keeps hand-built httpx responses.
- `world.calls` records full parameters (secrets removed) instead of
  today's per-method subsets; assertions are updated, not their meaning.
- The test helper counts client closes (`test_provider_scope.py:452`
  asserts one).
- **Patches that would silently stop working.** Ten tests patch
  `app.repositories.voipms.adapter.VoipMsClient` or
  `...voipms.wizard.VoipMsClient`
  (`test_provider_scope.py` :320, :338, :361, :370, :419, :502;
  `test_tenancy_isolation.py:113`; `test_provider_adapter.py:127`;
  `test_shared_tenancy_isolation.py:296`). Once construction moves to
  `make_client`, those patches would intercept nothing, and an
  `assert_not_called()` would pass vacuously. Each moves to
  `set_client_factory` / `use_world`; a recording factory replaces
  `assert_not_called()`. An architecture assertion fails if `adapter.py`
  or `wizard.py` names `VoipMsClient` again, and one fails if any test
  patches a `VoipMsClient` attribute.
- `AsyncMock` stand-ins for the client in service and repository unit
  tests (e.g. `test_provider_write_reliability.py:559` onward) stay: they
  are not fakes of VoIP.ms behaviour.

### 5.4 Reaching the engine

**One place builds VoIP.ms clients.** New
`app/repositories/voipms/client_factory.py`:

```python
def make_client(username: str, password: str) -> VoipMsClient
def set_client_factory(factory: ClientFactory) -> None   # tests and mocks
def reset_client_factory() -> None
```

`adapter.py:137`, `adapter.py:242` and `wizard.py:199` call
`make_client`. This is a registry seam like `register_provider`, not
patching.

**The client accepts a transport.** `VoipMsClient(username, password, *,
http_transport: httpx.AsyncBaseTransport | None = None, timeout: float =
DEFAULT_TIMEOUT_SECONDS)` passes both to `VoipMsTransport`, which passes
`http_transport` to its `httpx.AsyncClient`. Defaults unchanged.

**In-process** (`provider_mocks/testing.py`): `engine_transport(engine)`
is an `httpx.MockTransport` that parses the request with the provider's
`wire`, calls the engine, and maps wire faults to what httpx raises:
`Hang` → `httpx.ReadTimeout` (immediately, no waiting), `Drop` →
`httpx.RemoteProtocolError`, `HttpStatus` → that status, `EmptyBody` /
`InvalidJson` → those bodies. In-process `latency` advances the injectable
clock instead of sleeping.

**VoIP.ms helpers** (`provider_mocks/voipms/testing.py`, for both
repositories):

- `voipms_world(scenario: str | None = None) -> VoipMsWorld`
- `voipms_client(world, *, timeout=…) -> VoipMsClient` (real client)
- `use_world(world)`: a context manager that sets the client factory to
  real clients over the world's engine and resets it after, counting
  closes.

**HTTP** (`server.py`): routes from `wire.api_path` (GET, HEAD) to the
engine; wire faults over a real connection:

- `HttpStatus`, `EmptyBody`, `InvalidJson`: as named.
- `Hang`: hold the response until the client disconnects, the server shuts
  down, or 10 minutes pass, so the client's own timeout fires: `timeout`
  over HTTP as in-process. Held requests are released on shutdown, so a
  test server stops promptly.
- `Drop`: send headers with a `content-length`, part of the body, then
  abort, so the client sees a truncated response (`RemoteProtocolError`,
  `connection_lost`) rather than the server's 500.

`mock_app(mock, world)` gives the HTTP app for tests.

### 5.5 State model (additions)

```python
@dataclass
class Account:
    username: str = ""          # empty: accept any credentials
    password: str = ""
    ip_whitelisted: bool = True
    ip: str = "203.0.113.9"     # TEST-NET-3

@dataclass
class Registration:
    registered: bool = False
    server_name: str = ""
    register_ip: str = ""

@dataclass
class NumberForSale:
    did: str                    # 555 numbers only
    monthly: str = "0.85"
    setup: str = "0.00"
    minute: str = "0.01"

@dataclass
class Inventory:
    rate_centers: dict[str, list[str]]           # "CO" -> ["DENVER"]
    numbers: dict[str, list[NumberForSale]]      # "CO/DENVER" -> numbers
```

`VoipMsWorld` gains `account`, `inventory`, `registrations` (by
sub-account name), `auto_register_after: float | None`, `faults`,
`plugin_state: dict[str, PluginState]` (`PluginState` is a Pydantic
`BaseModel` subclass each plugin defines), a `clock`, and the actions
`register_line`, `unregister_line`, `add_call`, `snapshot`. Balances stay
where they are today (`operator_balance`, `balances`); no second balance
field. The inventory key is the same string (`"CO/DENVER"`) in Python and
JSON.

Example data: 555 numbers, `example.com`, TEST-NET addresses, made-up
names.

## 6. Scenarios

### 6.1 Files

JSON in `voipms/scenarios/`, validated by `VoipMsScenario` (unknown keys
are an error):

```json
{
  "name": "fresh-account",
  "description": "A new account: no lines, no numbers, money to spend.",
  "operator_balance": "50.00",
  "inventory": {
    "rate_centers": {"CO": ["DENVER"]},
    "numbers": {"CO/DENVER": [{"did": "7205550101"}, {"did": "7205550102"}]}
  },
  "servers": [{"server_pop": "5", "server_name": "Denver",
               "server_hostname": "denver.voip.ms"}],
  "auto_register_after_seconds": 3,
  "faults": []
}
```

Entity sections (`sub_accounts`, `dids`, `e911`, `cdrs`, …) are optional
and use the world's shapes.

### 6.2 Built-in scenarios

| Name | Situation | Exercises |
|---|---|---|
| `fresh-account` | Empty account, balance, numbers for sale; lines register 3 s after creation | The whole wizard |
| `bad-credentials` | Account requires credentials the developer did not enter | Connect: `invalid_credentials` |
| `ip-not-whitelisted` | `ip_whitelisted: false` | Connect: `ip_not_enabled` |
| `stuck-registration` | `fresh-account`, `auto_register_after_seconds: null` | The wizard's registration wait |
| `low-balance` | Balance `1.25` | Purchase precheck refusal |
| `no-numbers-in-area` | States and centres, no numbers | Number search empty state |
| `e911-rejected` | `e911Validate` refuses the address | 911 step failure |
| `api-degraded` | Reads slow (2 s), `orderDID` hangs once, `setSubAccount` HTTP 500 once | Indeterminate handling, read-back |
| `account-with-ready-phone` | `app_seed` through `complete`, then a week of calls (`repeat`) | Home, Calls, Controls, Settings |
| `unregistered-adapter` | `app_seed` through `complete`, then the line unregisters | Home "not connected" |

### 6.3 Loading

- `POST /_mock/scenario/{name}` replaces the world (and clears faults and
  the call log). Start-up loads `--scenario`, else `PROVIDER_MOCK_SCENARIO`,
  else the last-scenario file, else `fresh-account`. (An explicit choice
  always wins, so automation is not overridden by a persisted file.)
- Unknown name → 404 with the available names. An invalid file fails
  start-up, a plugin's included (they are all known at start-up; a
  failing load request would leave a broken scenario to find later). A
  scenario must also name only operations, events and settings the
  provider has, and an `app_seed.through` on its path.

### 6.4 Restart

Memory only. The last loaded scenario's **name** is written to
`PROVIDER_MOCK_STATE_DIR/<provider>/last-scenario` (default
`.provider-mocks/`, a named volume in compose) and reloaded on start.

**Separate database.** The app's database is not reset with the mock, and
rows created against a mock must never reach real VoIP.ms:
`docker-compose.mock.yml` gives `db` its own volume (`pgdata-mock`), and
the docs say to use a separate `DATABASE_URL` when running outside Docker.
A test asserts the merged compose config mounts `pgdata-mock`.

### 6.5 App state: `python -m app.devtools.provider_mocks seed voipms <scenario>`

One route, through the app's own API, never writing the database.

```json
"app_seed": {
  "path": "full",
  "through": "complete",
  "after": [
    {"event": "registration", "registered": false},
    {"event": "call", "direction": "incoming", "disposition": "ANSWERED",
     "seconds": 42, "ago_minutes": 90,
     "repeat": {"count": 7, "every_minutes": 1440}}
  ]
}
```

`repeat` applies an `after` entry `count` times, `every_minutes` apart
(further back in time for calls).

Arguments: `--app-url` (default `http://localhost:8000`) and `--mock-url`
(default `http://localhost:8100`).

1. Loads the scenario on the mock.
2. Registers a user (generated `@example.com` address and password,
   written to `.provider-mocks/dev-user.json`, never printed) and signs in.
3. Walks the wizard API in its real order (`models/wizard.py:102-124`):
   welcome (choose `path`: `full` or `has_hardware`) → account connection
   (any credentials) → hardware guide (full path only) → line → number
   (first in inventory) → adapter settings → 911 (example address) → test
   call (answers yes; registration through the mock's event first, though
   `complete_wizard` does not require it, `services/wizard.py:1012`) →
   complete; stopping at `through`.
4. Applies `after` (events, faults, settings through the control API;
   `account`/`did` default to what the walk created).
5. Prints the sign-in address only.

Re-running creates a new user. Living in `app/devtools/`, it is linted and
tested like the rest of the backend.

## 7. Control API (`/_mock`)

Pydantic models, no authentication. Requests whose `Host` is not local
(same rule as §3.2) are refused, which blunts DNS rebinding from a
browser. Every endpoint has a test.

### 7.1 Lifecycle

`GET /_mock/scenarios`, `POST /_mock/scenario/{name}`, `POST
/_mock/reset`, `GET /_mock/state` (credentials omitted), `GET
/_mock/health`.

### 7.2 Call log

`GET /_mock/calls?operation=&since=` (seq, time, operation, params with
secrets removed, outcome); `DELETE /_mock/calls`. Capped at 10 000.

### 7.3 Faults

A fault has three independent parts plus a selector:

```json
{
  "match": {"operations": ["orderDID"]},
  "apply": false,
  "effect": {"kind": "hang"},
  "times": 1,
  "after": 0
}
```

- `match`: `{"operations": [...]}`, `{"kind": "read" | "write"}`, or
  `{"all": true}`.
- `apply`: whether the call changes the world before the effect (`true`
  models "it happened, but the reply was lost").
- `effect.kind`: `reply` (normal), `status` (`{"status": "<value>"}`),
  `latency` (`ms`, then the normal reply), `hang`, `drop`, `http`
  (`code`), `empty`, `invalid_json`.
- `times`: an int, or `null` for every matching call; `after` skips that
  many matches first.

In tests, `world.faults.add(Fault(..., before=callable))` also accepts a
**test-only** `before(world, request)` hook, run under the lock just
before the call with the parsed request (`Lossy` reads the sub-account
from it); it cannot be sent over HTTP.
`GET`/`POST`/`DELETE /_mock/faults`. Faults in a scenario load with it.

### 7.4 Events (VoIP.ms)

| Endpoint | World action |
|---|---|
| `POST /_mock/events/registration` `{account?, registered, server_name?, register_ip?}` | `register_line` / `unregister_line` |
| `POST /_mock/events/call` `{did?, callerid, direction, disposition, seconds, at?, account?}` | `add_call` |
| `PUT /_mock/settings` `{auto_register_after_seconds}` | sets it |

Auto-register uses the injectable clock, so tests advance it instead of
sleeping.

## 8. Extension seam

- **Loader, not copied**: the entry-point logic in `app/extensions.py`
  (:85-149) moves to `app/entry_points.py` as `load_entry_points(group,
  enabled)`, keeping its slug, unknown, duplicate and ambiguous rules.
  `extensions.py` imports `app.config` (which builds `Settings()` and
  demands the app's secrets), so the shared loader must not:
  `entry_points.py` imports nothing from `app.config`. `extensions.py`
  calls it with `ENABLED_EXTENSIONS`; the mock calls it with
  `PROVIDER_MOCK_PLUGINS` (group `howdybox.provider_mocks`).
- **Registry** (typed, `reset_*` for tests), every call naming its
  provider; an unregistered provider fails start-up:
  - `register_operation(provider, name, handler, kind)`: adds, never
    replaces.
  - `register_scenario_dir(provider, path)`: name clashes fail start-up.
  - `register_state(provider, name, model: type[PluginState])`.
  - `register_scenario_section(provider, name, model, apply)`.
- The registry is the one tests use, so a deployment's own fake of its
  extra operations is replaced by its plugin, not kept beside it.
- No patching of core modules. The managed-service add-on is a separate
  change in its own repository.

## 9. Running it

### 9.1 docker-compose (opt-in)

```
docker compose -f docker-compose.yml -f docker-compose.mock.yml up
```

`docker-compose.mock.yml`:

- `voipms-mock`: backend image, `python -m app.devtools.provider_mocks
  serve voipms --host 0.0.0.0 --port 8100`, volume for `.provider-mocks/`,
  port published on `127.0.0.1:8100` only, healthcheck `/_mock/health`.
- `backend`: `PROVIDER_MOCK=voipms`,
  `PROVIDER_MOCK_URL=http://voipms-mock:8100`, depends on the mock.
- `db`: volume `pgdata-mock` instead of `pgdata` (§6.4).
- `mailpit` (image `axllent/mailpit`, pinned): a local SMTP server that
  keeps every email it receives and shows them in a web inbox. SMTP on
  port 1025 inside the compose network only; the inbox on
  `127.0.0.1:8025` only. The backend gets core's existing SMTP settings:
  `SMTP_HOST=mailpit`, `SMTP_PORT=1025`, `SMTP_TLS=none` (allowed without a
  username or password), `SMTP_FROM=HowdyBox <howdybox@example.com>`.

Plain `docker compose up` is unchanged.

**Email in development (no app change).** Mailpit is a development option,
not a code path: core already sends through SMTP when it is configured
(`app/email.py`), so with Mailpit every email the app sends (confirmation,
password reset, account notices) is delivered to the local inbox, where a
developer reads it and follows its links. Nothing leaves the machine, and
`email_available()` is true, so the email-based flows are the ones offered.
Without the override, email stays off exactly as today. The managed
service's Postmark templates are rendered by Postmark and are not
previewed locally; there, leaving its Postmark token unset lets core's SMTP
reach Mailpit with the plain-text emails.

### 9.2 Without Docker

From `backend/`:

```
.venv/bin/python -m app.devtools.provider_mocks serve voipms --port 8100
PROVIDER_MOCK=voipms DATABASE_URL=<a dev-only database> \
  .venv/bin/uvicorn app.main:app --reload
```

For email, run Mailpit too (`docker run -p 127.0.0.1:1025:1025 -p
127.0.0.1:8025:8025 axllent/mailpit`) and add `SMTP_HOST=localhost
SMTP_PORT=1025 SMTP_TLS=none SMTP_FROM="HowdyBox <howdybox@example.com>"`.

The mock does not import `app.config` or build the app's settings, so it
needs no secrets. The CLI binds `127.0.0.1` unless `--host` is given.

### 9.3 Logging

`provider_mock provider=<slug> operation=<name> outcome=<status|fault>
duration_ms=<n>`; never parameters, credentials, numbers, addresses or
names.

## 10. Tests

### 10.1 Parity

- **Every client method, both front ends**: the real `VoipMsClient` runs
  every public method in-process and over HTTP, with the same result.
- **No client method without a handler**: lists the client's methods and
  the VoIP.ms names they send.

### 10.2 Provider-neutral conformance (parametrised over registered mocks)

- Each wire fault reaches the client as the same failure **in-process and
  over a real uvicorn** bound to port 0 (the bound port is read back), not
  `ASGITransport`, which ignores timeouts and re-raises app errors. The
  client timeout in these tests is 0.2 s.
- Secret params never appear in the call log or logs.
- Load replaces state and clears faults and log; reset reloads; the
  last-scenario file is restored on restart.
- `apply`/`times`/`after`/`match` semantics.

### 10.3 Fidelity

`voipms/recorded/` holds sanitised real responses for the methods the app
reads most (`getBalance`, `getSubAccounts`, `getDIDsInfo`, `getCDR`,
`getRegistrationStatus`, `getServersInfo`, `getTimeConditions`,
`getCallerIDFiltering`, `e911Info`, plus documented examples for
`createSubAccount` and `orderDID`). Sanitising replaces numbers with 555
numbers, ids and accounts with made-up values, names and addresses with
examples; a test refuses any non-555 ten-digit number in the folder. A
test checks each handler's reply has the recorded keys with the same JSON
types. Recording uses read-only calls only.

### 10.4 Behaviour and safety

- Every §4.2 change, every scenario, every event, `before` hooks, the
  migrated provider tests (same assertions in meaning).
- `PROVIDER_MOCK`: unknown slug fails; non-local origin fails for each
  rejected form; each allowed form passes; unset changes nothing; the
  per-call re-check refuses a non-local origin set after start-up; the
  check runs with `TESTING` set.
- Architecture (`tests/test_architecture.py`, extended): no module in `app/`
  outside `app/devtools/` imports `app.devtools`; the transport does not
  import `app.config`, `app/local_origin.py`, or `app/entry_points.py`;
  `app.devtools` never imports `app.config`. The models package docstring
  (`repositories/voipms/models/__init__.py`) is updated to allow the mock.
- No class under `tests/` defines three or more of `VoipMsClient`'s method
  names (no second client-shaped fake).
- The mock's logger emits no parameter values in a full wizard run.
  (Separately, `repositories/voipms/routing.py:82` stops logging the DID.)

### 10.5 Browser happy path (`e2e/`)

- Playwright (TypeScript) in `e2e/` with its own `package.json`,
  lockfile, Prettier and `tsc --noEmit` checks; Chromium pinned
  (`playwright install --with-deps chromium`).
- One test, real step order: sign up → confirm the email (the link read
  from Mailpit's API, `GET /api/v1/search?query=to:<address>` then the
  message) → welcome (full path) → connect
  (any credentials) → hardware guide → line → number → adapter settings →
  911 → test call (auto-registered; answers yes) → complete → Home ready.
- CI job `e2e`: writes a `.env` from `.env.example` with generated
  `JWT_SECRET`, `SESSION_SECRET`, `ENCRYPTION_KEY` and
  `SECURE_COOKIES=false`; `docker compose -f docker-compose.yml -f
  docker-compose.mock.yml up -d --wait`; runs Playwright; uploads the
  trace on failure. Pull requests to `main`.
- The wizard's server-IP lookup calls `api.ipify.org`
  (`services/wizard.py:457`); when it fails, the account step hides the
  IP panel and connecting still works (`AccountStep.tsx:145`). The test
  does not assert on the IP, so an ipify outage cannot fail the run.
- `quality-gate.md` and the root `lint-staged` config gain the `e2e/`
  Prettier and `tsc` checks.

## 11. Edge cases

| Case | Behaviour |
|---|---|
| Two backends share one mock | One world, as two apps on one real account |
| Concurrent calls | Serialised by the engine's lock; waits happen outside it |
| Scenario load during calls | Waits for the lock; in-flight calls finish on the old world |
| No credential checking (`account.username` empty) | Any credentials, including empty; `missing_credentials` only when absent |
| Mock down while `PROVIDER_MOCK` is set | As VoIP.ms down: health shows the provider unreachable |
| `Hang` and the client never times out | Released after 10 minutes |

## 12. Rollout (one PR each; full gate green at each)

1. **Seams and one engine for the tests.** `make_client` factory (and the
   ten patch sites moved); `http_transport`/`timeout` on `VoipMsClient`;
   `provider_mocks/` framework (engine, outcome, faults, call log,
   clock, testing helpers) and `voipms/` (world, handlers with today's
   behaviour, wire); existing tests and the
   write-reliability fake moved onto the engine; `tests/voipms_world.py`
   deleted. No change to the app's behaviour.
2. **Server, safety and a usable default.** `PROVIDER_MOCK` wiring and
   checks, `use_local_mock`, `set_api_origin` with the per-call re-check;
   HTTP front end with real wire faults; the 8 new methods and §4.2 fixes;
   recorded responses; the scenario loader, `fresh-account` and the last-scenario reload; CLI
   `serve`; `GET /_mock/health` (the compose healthcheck);
   `docker-compose.mock.yml` with its own database volume and Mailpit;
   parity and conformance tests; the `routing.py:82` log fix.
3. **Scenarios, control API, seeding.** Remaining scenarios,
   `World.snapshot()`, other `/_mock` routes, events, Host check, `entry_points.py` loader and the
   plugin registry, `seed`, docs (`README`
   "Developing without VoIP.ms", `docs/voipms/mock-server.md`).
4. **Browser happy path.** `e2e/` and its CI job.

The managed-service repository then replaces its own fake of its extra
operations with a plugin.

## 13. Non-goals

A second provider's mock (the layout and conformance tests are ready);
SIP, audio or real calls; VoIP.ms methods HowdyBox doesn't call; running on
staging or production; persisting world data; more browser tests;
reseller or billing behaviour in this repository; offline server-IP
lookup.

## 14. Open questions

None.
