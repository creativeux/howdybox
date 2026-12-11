# Tasks — Provider Mock Server (VoIP.ms first)

Spec: [spec.md](spec.md) (revision 3). One PR per phase (§12); the full
quality gate is green at the end of each phase.

## PR 1 — Seams and one engine for the tests (no app behaviour change)

Branch `feat/provider-mocks-1-engine`.

- [x] **1.1 Client accepts a transport.** `VoipMsTransport(...,
      http_transport=None)` passes it to `httpx.AsyncClient`;
      `VoipMsClient(username, password, *, http_transport=None,
      timeout=DEFAULT_TIMEOUT_SECONDS)` passes both on. Unit test: a
      `MockTransport` receives the request; defaults unchanged.
- [x] **1.2 One client factory.** `app/repositories/voipms/client_factory.py`
      (`make_client`, `set_client_factory`, `reset_client_factory`);
      `adapter.py:137`, `adapter.py:242`, `wizard.py:199` call
      `make_client`; autouse fixture resets it.
- [x] **1.3 Framework core** in `app/devtools/provider_mocks/`:
      `outcome.py` (Reply, HttpStatus, EmptyBody, InvalidJson, Hang, Drop),
      `clock.py`, `calllog.py` (redaction by `secret_params`), `faults.py`
      (match/apply/effect/times/after, test-only `before(world, request)`),
      `engine.py` (`MockEngine.handle`; the lock is the world's
      `LoopLock`, one per running loop), the
      `ProviderMock`/`WireAdapter`/`World` protocols and registry
      (`__init__.py`). Unit tests for each. *`scenarios.py` moved to PR 2,
      where the first scenario file arrives (a loader with nothing to load
      cannot be tested).*
- [x] **1.4 VoIP.ms package** `provider_mocks/voipms/`: `world.py` (state
      from `tests/voipms_world.py`, plus `before`-hook access), `handlers.py`
      (every `FakeVoipMs` method as a handler keyed by VoIP.ms name,
      read/write tagged, same behaviour, answering in VoIP.ms's own JSON),
      `wire.py` (query parsing, `{status, …}` encoding, `encode_error`),
      credentials hook. *Per-method `params.py` models moved to PR 2 with
      the other fidelity fixes; PR 1 handlers read parameters through a
      small `Params` helper.*
- [x] **1.5 Test helpers.** `provider_mocks/testing.py`
      (`engine_transport`, maps wire faults to httpx exceptions);
      `provider_mocks/voipms/testing.py` (`voipms_world`, `voipms_client`,
      `use_world` with a close counter and recording factory).
- [x] **1.6 Move the tests.** `test_provider_scope.py`,
      `test_shared_tenancy_isolation.py`, `test_phone_settings.py` onto the
      real client over the engine; fault subclasses (`Rejecting`, `Lossy`,
      `AlwaysTaken`, `_LostOrder`, `BoughtButLost`) become faults; the ten
      `VoipMsClient` patch sites (`test_provider_scope.py`,
      `test_tenancy_isolation.py`, `test_provider_adapter.py`,
      `test_shared_tenancy_isolation.py`) move to the factory; assertions
      on `world.calls` updated, not their meaning.
- [x] **1.7 Write-reliability fake onto the engine.**
      `test_provider_write_reliability.py`'s client-shaped fake → engine
      plus "applied, then …" faults; `TestTransportClassification` keeps
      hand-built responses.
- [x] **1.8 Retire the old fake.** Delete `tests/voipms_world.py`; move
      `tests/test_voipms_world.py` to `tests/provider_mocks/voipms/`.
- [x] **1.9 Guards** (extend `tests/test_architecture.py`): nothing in
      `app/` outside `app/devtools/` imports `app.devtools`;
      `app.devtools` never imports `app.config`; `adapter.py`/`wizard.py`
      do not name `VoipMsClient`; no test patches a `VoipMsClient`
      attribute; no class under `tests/` defines three or more
      `VoipMsClient` method names. Update the models package docstring.
- [x] **1.10 Gate + PR.** Full quality gate (backend and frontend), and
      pytest with CI's environment (no local `.env`). Trace updated.

## PR 2 — Server, safety and a usable default

- [x] `scenarios.py` (loader, name rules, last-scenario file) and
      `voipms/scenarios/` with `fresh-account`; `voipms_world(scenario)`.
- [~] `voipms/params.py`: **not built** (deviation, see the trace). The
      handlers already answer `missing_<name>` for a missing required
      parameter; forty parameter models would be upkeep with no check the
      handlers and the recorded shapes do not already make.
- [x] `ProviderConfigurationError` → `providers/base.py` (re-exported);
      `ProviderAdapter.use_local_mock()`; `app/local_origin.py`.
- [x] Settings `provider_mock`, `provider_mock_url`; `create_app` wiring.
- [x] Transport `set_api_origin`/`reset_api_origin`, per-call re-check, no
      `app.config` import; `adapter.ping` asks the transport for its URL.
- [x] `server.py` with real-connection Hang and Drop; `/_mock/health`.
- [x] The 8 new methods; §4.2 fidelity fixes; replies in VoIP.ms JSON
      types; `voipms/recorded/` (sanitised, read-only) and the type check.
- [x] `fresh-account` scenario, last-scenario file, precedence;
      CLI `serve`.
- [x] `docker-compose.mock.yml` (own `pgdata-mock`; Mailpit with core's
      SMTP settings, inbox on `127.0.0.1:8025`); compose test.
- [x] Parity (every client method, both front ends) and provider-neutral
      conformance over real uvicorn; `routing.py:82` log fix.
- [x] Gate + PR.

## PR 3 — Scenarios, control API, seeding

- [x] `World.snapshot()` (for `GET /_mock/state`).
- [x] Remaining built-in scenarios; `/_mock` lifecycle, calls, faults,
      events, settings; Host check.
- [x] `app/entry_points.py` (shared loader; `extensions.py` uses it);
      plugin registry and `PROVIDER_MOCK_PLUGINS`.
- [x] CLI `seed` (`--app-url`, `--mock-url`, `repeat`).
- [x] Docs: README "Developing without VoIP.ms",
      `docs/voipms/mock-server.md`.
- [x] Gate + PR.

## PR 4 — Browser happy path

- [ ] `e2e/` (Playwright, own package, Prettier, `tsc`); one test,
      including confirming the email through Mailpit's API.
- [ ] CI job `e2e`; `quality-gate.md` and `lint-staged` updated.
- [ ] Gate + PR.
