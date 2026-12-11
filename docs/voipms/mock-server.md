# The VoIP.ms mock

A stand-in for the VoIP.ms REST API, for local development, automation and
the test suite. The backend talks to it exactly as it talks to VoIP.ms (same
path, method names, parameters, statuses and reply shapes), so the whole app,
the setup wizard included, runs without a VoIP.ms account and without
creating anything there.

The test suite uses the same code in-process (`voipms_world`,
`voipms_client`), so the mock and the tests cannot drift apart. The design is
in `specs/2026-12-10_feature_voipmsMockServer/spec.md`.

## Running it

### With Docker (recommended)

```bash
docker compose -f docker-compose.yml -f docker-compose.mock.yml up
```

| Service | Where | What |
|---|---|---|
| `frontend` | http://localhost:3000 | the app |
| `backend` | http://localhost:8000 | `PROVIDER_MOCK=voipms`, pointed at the mock; email to Mailpit |
| `voipms-mock` | http://localhost:8100 (this machine only) | the mock |
| `mailpit` | http://127.0.0.1:8025 (this machine only) | every email the app sends |
| `db` | volume `pgdata-mock` | a database used only with the mock |

Stop it and delete the mock's data:

```bash
docker compose -f docker-compose.yml -f docker-compose.mock.yml down -v
```

The override names its own Compose project (`howdybox-mock`), so its
containers and volumes are separate from the plain stack's: nothing done to
the mock stack, `down -v` included, acts on the plain stack or its database.
The two stacks publish the same ports, so run one at a time. A mock stack
started before the override named its project shared the plain stack's
project: stop it with plain `docker compose down` (no `-v`, which would
delete the plain stack's database), and remove its `…_pgdata-mock` volume
with `docker volume rm` if you no longer need it.

### Services in Docker, the app with hot reload

`up -d db voipms-mock mailpit` with the same two compose files starts the
database, the mock and Mailpit only; the backend and frontend then run on
this machine. The settings and commands are in the README, "Hot reload
against the mock".

### Without Docker

From `backend/`:

```bash
.venv/bin/python -m app.devtools.provider_mocks serve voipms --port 8100

# in another terminal, with a database used only for this:
PROVIDER_MOCK=voipms DATABASE_URL=<a dev-only database> \
  .venv/bin/uvicorn app.main:app --reload
```

For email, run Mailpit too
(`docker run -p 127.0.0.1:1025:1025 -p 127.0.0.1:8025:8025 axllent/mailpit`)
and add `SMTP_HOST=localhost SMTP_PORT=1025 SMTP_TLS=none
SMTP_FROM="HowdyBox <howdybox@example.com>"`.

The mock needs none of the app's settings or secrets. It listens on
127.0.0.1 unless you pass `--host`.

### Settings

| Variable | Read by | Meaning |
|---|---|---|
| `PROVIDER_MOCK` | backend | the provider to mock (`voipms`); unset in every deployment |
| `PROVIDER_MOCK_URL` | backend | the mock's address (default `http://localhost:8100`) |
| `PROVIDER_MOCK_SCENARIO` | mock | the scenario to start in |
| `PROVIDER_MOCK_STATE_DIR` | mock, `seed` | where the last scenario and `dev-user.json` are kept (default `.provider-mocks/`) |
| `PROVIDER_MOCK_PLUGINS` | mock, `seed` | plugins to load (see [Plugins](#plugins)) |
| `SECURE_COOKIES` | backend | must be `false` when the app is served over plain http, as here (the mock stack sets it; `.env.example` has it) |

**Safety.** With `PROVIDER_MOCK` set, the backend refuses to start unless
`PROVIDER_MOCK_URL` is a local address, meaning one of:

- `localhost`, `127.0.0.1` or `::1`;
- a `*.localhost` name;
- a one-word service name such as `voipms-mock`.

The backend also looks the name up at start-up and refuses any name that
resolves to something other than a loopback or private address. Before
every call it checks the address again, and on a refusal it sends nothing.
These checks matter because VoIP.ms calls carry the API username and
password in the URL.

## Scenarios

A scenario is the account's starting state, from a JSON file in
`backend/app/devtools/provider_mocks/voipms/scenarios/`. The mock starts in:

1. `--scenario`;
2. else `PROVIDER_MOCK_SCENARIO`;
3. else the last one loaded (remembered across restarts);
4. else `fresh-account`.

Loading a scenario replaces the mock's state and clears its faults and call
log. The app's database is not reset with it.

| Scenario | Situation | Try it on |
|---|---|---|
| `fresh-account` | No lines or numbers; $50; numbers for sale in Denver, Boulder and Toronto; a new line registers 3 s after it is made | the whole wizard |
| `bad-credentials` | Only `mock@example.com` / `mock-api-password` is accepted | the account step's refusal |
| `ip-not-whitelisted` | Every call refused: this IP is not enabled for the API | the account step's IP advice |
| `stuck-registration` | Lines never register on their own | the test-call wait |
| `low-balance` | $1.25 on the account | the purchase precheck |
| `no-numbers-in-area` | Places to choose, nothing for sale | the number search's empty state |
| `e911-rejected` | Every 911 address refused | the 911 step's failure |
| `api-degraded` | Every read takes 2 s; the first number order hangs (and goes through); the first line update fails with HTTP 500 | slow and lost replies |
| `account-with-ready-phone` | For `seed`: the whole wizard, then a week of calls | Home, Calls, Controls, Settings |
| `unregistered-adapter` | For `seed`: the whole wizard, then the adapter drops off | Home's "not connected" |

Every phone number in a scenario must be in 555-0100 to 555-0199 (reserved
for fiction); the files are checked into a public repository.

## Skipping the wizard: `seed`

From `backend/`, with the app and the mock running:

```bash
.venv/bin/python -m app.devtools.provider_mocks \
  seed voipms account-with-ready-phone \
  [--app-url http://localhost:8000] [--mock-url http://localhost:8100]
```

`seed` works through the app's own API and never writes to the database
itself. Both addresses must be local; it refuses anything else.

1. It checks the whole scenario first, so a mistake never leaves a
   half-seeded user.
2. It loads the scenario on the mock.
3. It signs up a new user (`dev-xxxx@example.com`).
4. It walks the setup wizard as the scenario's `app_seed` says, buying the
   first number for sale that the app accepts. The app keeps one owner per
   number, and an earlier run's number is still in its database.
5. It applies the scenario's `after` steps.

It prints the sign-in address. The password is in
`backend/.provider-mocks/dev-user.json` (or under
`PROVIDER_MOCK_STATE_DIR`), which only you can read. Each run makes
a new user. A scenario without `app_seed` gets a user and no wizard.

Sign-up must be open (not invitation-only) with password sign-in on, as in
a default local setup. Over plain http the app needs `SECURE_COOKIES=false`:
a Secure session cookie never comes back, and `seed` says so.

```json
"app_seed": {
  "path": "full",
  "through": "complete",
  "after": [
    {"event": "registration", "registered": false},
    {"event": "call", "callerid": "3035550100", "seconds": 42,
     "ago_minutes": 90, "repeat": {"count": 7, "every_minutes": 1440}},
    {"fault": {"match": {"operations": ["getCDR"]}, "effect": {"kind": "hang"}}},
    {"settings": {"auto_register_after_seconds": null}}
  ]
}
```

- `path` is `full` or `has_hardware`.
- `through` is the last wizard step to do.
- `through` is the last wizard step to do; it must be on `path`.
- `after` events default to the line and number the wizard made.
- `repeat` (events with `ago_minutes` only, so `call`) sends the event
  `count` times, each `every_minutes` further back. A missing `ago_minutes`
  counts as 0; `at` cannot be combined with it.

## The control API (`/_mock`)

The control API has no authentication. To keep web pages open in your
browser from driving it, it refuses:

- a `Host` that is not a local address (403);
- an `Origin` that is not local, or `Sec-Fetch-Site: cross-site` (403);
- a body that is not `application/json` (415).

curl, `seed` and tests send none of these, so they are unaffected. The
VoIP.ms API path itself is not checked (the backend reaches it by its
Compose name), so a page could read the mock's made-up data through it.

| Request | Does |
|---|---|
| `GET /_mock/health` | provider and current scenario |
| `GET /_mock/scenarios` | the current scenario and every one available |
| `POST /_mock/scenario/{name}` | load a scenario (404 lists the names) |
| `POST /_mock/reset` | reload the current scenario |
| `GET /_mock/state` | everything the mock holds, credentials left out |
| `GET /_mock/calls?operation=&since=` | the calls received (`since` is a sequence number); secrets never recorded |
| `DELETE /_mock/calls` | clear the call log |
| `GET` / `POST` / `DELETE /_mock/faults`, `DELETE /_mock/faults/{id}` | simulated failures (below) |
| `POST /_mock/events/registration` | `{account?, registered, server_name?, register_ip?}`: a line's adapter registers or drops off |
| `POST /_mock/events/call` | `{callerid, did?, direction?, disposition?, seconds?, at? or ago_minutes?, account?}`: a call record (`callerid` is the other party) |
| `PUT /_mock/settings` | `{auto_register_after_seconds}` (`null`: never on their own) |

Leaving out `account` or `did` means the only line or number. An event
that cannot apply (no such line, say) is 409. A malformed body is 422, and
so is a fault naming an operation the mock does not serve.

### Faults

```bash
curl -X POST localhost:8100/_mock/faults -H 'content-type: application/json' -d '{
  "match": {"operations": ["orderDID"]},
  "apply": true,
  "effect": {"kind": "hang"},
  "times": 1,
  "after": 0
}'
```

- **`match`** says which calls a fault applies to. Give exactly one of:
  - `{"operations": [...]}`
  - `{"kind": "read"}` or `{"kind": "write"}`
  - `{"all": true}`
- **`apply: true`**: the call still changes the mock's state ("it happened,
  but the reply was lost").
- **`effect.kind`**:
  - `reply`: the normal answer;
  - `status`: needs `status`;
  - `latency`: needs `ms`, then the normal answer;
  - `hang`: no answer until the client gives up;
  - `drop`: a truncated reply;
  - `http`: needs `code`;
  - `empty`: an empty body;
  - `invalid_json`: a body that isn't JSON.
- **`times`**: how many matching calls are affected (`null`: all of them).
  **`after`**: how many matching calls to let through first.

Faults are tried in the order they were added. Latency adds up and does not
stop the search, so `api-degraded`'s slow reads never hide a fault you add
on one of those reads. The first fault with any other effect decides the
answer.

## Plugins

Another package can add to the mock without changing it. It advertises an
entry point in the group `howdybox.provider_mocks` and is named in
`PROVIDER_MOCK_PLUGINS`. The entry point is a function that registers what
it adds, using these functions from `app.devtools.provider_mocks.plugins`:

- `register_operation("voipms", name, handler, kind)`: a method the mock
  does not serve. A plugin can only add methods, never replace one.
- `register_scenario_dir("voipms", path)`: more scenarios. A name that is
  already taken, or an invalid file, fails start-up.
- `register_state("voipms", name, Model)`: a Pydantic model kept in every
  world as `world.plugin_state[name]`, and shown in `/_mock/state`.
- `register_scenario_section("voipms", name, Model, apply)`: the plugin's
  own key in scenario files.

Tests use the same registry, with `reset_plugins()` between them.

## Logs

The mock writes one line per call:

```
provider_mock provider=voipms operation=getBalance outcome=success duration_ms=0
```

It never logs parameters, credentials, numbers, addresses or names. It
keeps no access log, because a request URL carries the API password.
