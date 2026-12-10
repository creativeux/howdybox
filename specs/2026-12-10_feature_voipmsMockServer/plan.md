# Plan — VoIP.ms Mock Server

## Approach

1. **One engine, shared**: turn the tests' fake into a package in the
   backend (state, behaviour keyed by VoIP.ms method name, faults, call
   log, scenarios). Tests reach it through the real client over an
   in-process transport; the server reaches it over HTTP. Nothing is
   implemented twice.
2. **Put HTTP in front of it**: a small ASGI app that accepts VoIP.ms's
   request shape (method name, credentials, parameters), dispatches to the
   world, and answers in VoIP.ms's JSON shape (`status` plus payload, or an
   error status).
3. **Make the API address configurable** on the shared transport
   (`VOIPMS_API_URL`, default the real address), with a start-up check that
   refuses anything else outside local development.
4. **Scenarios**: named starting states in data files, loaded through the
   control API or at start-up; the last one loaded is reloaded on restart.
5. **Control API** under `/_mock`: reset, load scenario, state, call log,
   fault injection, simulated events (adapter registers, incoming call).
6. **Run modes**: a `voipms-mock` docker-compose service (opt-in profile),
   and `python -m` from the backend venv.
7. **Extension seam**: extensions register extra methods and scenarios with
   the mock through the existing extension mechanism.
8. **Browser happy path**: one Playwright test walks the wizard against
   `fresh-account`.

## Delivery (one PR each; full gate green at each)

1. One engine for the tests: shared package, tests on the real client over
   it, fault subclasses replaced (no app behaviour change).
2. Configurable API address + start-up check; HTTP server with the full
   method surface; per-method parity test; docker-compose service and CLI.
3. Scenarios, control API, fault injection, simulated events, extension
   seam; docs.
4. Browser happy-path test and its CI job.

The private managed-service add-on (its extra methods and scenarios) is a
separate change in that repository, built on step 3's seam.

## Risks

- **Fidelity drift** between the mock and the real API. Mitigated by
  sharing one model with the tests and by a parity test that runs every
  client method through HTTP.
- **Mock reaching a deployed environment.** Mitigated by the start-up check
  and by the mock not being part of the production image.
- **Scope creep** into a general VoIP.ms simulator. Bounded by "methods the
  client calls" and a per-method checklist.
