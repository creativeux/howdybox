# Plan — Provider Mock Server (VoIP.ms first)

## Approach

1. **One engine, shared**: turn the tests' fake into a package in the
   backend (`app/devtools/provider_mocks/`, provider-neutral, with
   `voipms/` for VoIP.ms state and behaviour). Tests reach it through the
   real client, which one client factory builds, over an in-process
   transport; the server reaches it over HTTP. Nothing is
   implemented twice.
2. **Put HTTP in front of it**: a small ASGI app that accepts VoIP.ms's
   request shape (method name, credentials, parameters), dispatches to the
   world, and answers in VoIP.ms's JSON shape (`status` plus payload, or an
   error status).
3. **Point a backend at a mock with `PROVIDER_MOCK=voipms`** (and
   `PROVIDER_MOCK_URL`); the provider's adapter sets its API origin, a
   start-up check refuses a non-local address, and the transport re-checks
   on every call.
4. **Scenarios**: named starting states in data files, loaded through the
   control API or at start-up; the last one loaded is reloaded on restart.
5. **Control API** under `/_mock`: reset, load scenario, state, call log,
   fault injection, simulated events (adapter registers, incoming call).
6. **Run modes**: an opt-in `docker-compose.mock.yml` (mock service, own
   database volume) and `python -m app.devtools.provider_mocks` from the
   backend venv.
7. **Extension seam**: extensions register extra methods and scenarios with
   the mock through the existing entry-point loader, generalised by group.
8. **Browser happy path**: one Playwright test walks the wizard against
   `fresh-account`.

## Delivery (one PR each; full gate green at each)

1. Seams and one engine for the tests: client factory, client transport
   argument; tests and both fakes moved onto the engine (no app behaviour
   change).
2. `PROVIDER_MOCK` wiring and checks; HTTP server with real wire faults
   and the full method surface; recorded-response fidelity checks;
   `fresh-account`; docker-compose override and CLI.
3. Scenarios, control API, fault injection, simulated events, extension
   seam (the entry-point loader shared with `app/extensions.py`); docs.
4. Browser happy-path test and its CI job.

The private managed-service add-on (its extra methods and scenarios) is a
separate change in that repository, built on step 3's seam.

## Risks

- **Fidelity drift** between the mock and the real API. Mitigated by
  sharing one engine with the tests, a parity test that runs every client
  method through both front ends, and checks against sanitised recorded
  responses.
- **Mock reaching a deployed environment.** The package ships in the wheel
  and image (the managed-service repository extends it) but is inert:
  nothing imports it, and a backend uses a mock only with `PROVIDER_MOCK`
  set and a local address, re-checked on every call.
- **Mock data reaching real VoIP.ms.** The mock setup uses its own
  database volume.
- **Scope creep** into a general VoIP.ms simulator. Bounded by "methods the
  client calls" and a per-method checklist.
