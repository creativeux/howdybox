# Trace Log — VoIP.ms Mock Server

**Feature**: `voipmsMockServer`
**Type**: feature (developer tooling)
**Created**: 2026-12-10
**Status**: Spec written and revised after persona review; standards gate passed (2026-12-10). Awaiting owner review before `/glados:implement-feature`.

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
  balance) and always reports lines unregistered; no setting identifies a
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

## Persona review (spec)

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

## Standards Gate Report (pre-implementation)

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
