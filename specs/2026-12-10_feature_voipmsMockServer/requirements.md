# Requirements — VoIP.ms Mock Server

## Goal

Run HowdyBox locally, end to end, without touching a real VoIP.ms account.
A developer (or an automated test) can walk the whole onboarding wizard,
use every screen, and reproduce a specific provider situation on demand,
while the app's real VoIP.ms client and transport run unchanged.

## Why now

- The only way to try the wizard today is against a real account: every run
  creates real sub-accounts, orders real numbers and files real 911
  addresses. That costs money, leaves debris to clean up, and is slow.
- Situations that matter most are the hardest to reproduce: an adapter that
  never registers, no numbers in an area, a low balance, a 911 address the
  carrier refuses, an API that is slow or failing.
- The tests already have a faithful fake (`backend/tests/voipms_world.py`),
  but nothing lets the running app use it.

## Binding inputs (owner decisions, 2026-12-10)

1. **An HTTP mock server**, not an in-process swap: the app's real client
   and transport (`app/clients/voipms_transport.py`) talk to it over HTTP,
   so request building and response parsing are exercised too.
2. **Covers the API surface HowdyBox uses**: every VoIP.ms method the core
   client calls, with the real method names, parameters, `status` values and
   error codes.
3. **Seedable scenarios** for development and automation: named starting
   states loaded on demand, plus a control API to reset, inspect, inject
   faults and trigger simulated events.
4. **One model with the tests**: the server is built on the test fake's
   state model and real-API behaviours; the tests and the server share it,
   so they cannot drift.
5. **State lives in memory**; a restart reloads the last loaded scenario.
6. **Run modes**: a `voipms-mock` service in `docker-compose`, and a command
   (`python -m …`) for running the backend outside Docker.
7. **Safety**: a backend uses a mock only when `PROVIDER_MOCK=<provider>`
   is set (owner's choice of name, so later providers use the same switch)
   and the mock's address is local; otherwise it refuses to start, so a
   deployed environment cannot use one by accident.
8. **Extension seam**: an extension can register extra API operations and its
   own scenarios (a deployment with a different provider tenancy may call
   methods the core does not), without that detail living in this
   repository.
9. **One end-to-end browser test**: the wizard's happy path, driven in a
   browser against the mock's `fresh-account` scenario, is part of this
   feature.
10. **Ready for a second provider**: the provider-neutral framework lives
   in `app/devtools/provider_mocks/`, VoIP.ms in `provider_mocks/voipms/`.

## Success criteria

1. With `docker-compose up` and the mock enabled, a developer completes the
   onboarding wizard from sign-up to a working phone with no network call
   to `voip.ms`.
2. Every public `VoipMsClient` method is served by the mock with a response
   the real client parses without error; a test proves this method by
   method.
3. The named scenarios load by name, each puts the app into the situation
   it names, and each has a test.
4. The control API can reset, show state, list the calls the app made,
   make an operation fail, hang or slow down (for the next N calls or
   every call), mark an adapter
   registered, and add an incoming call record.
5. A backend uses a mock only when `PROVIDER_MOCK` names a provider and
   the mock's address is local; it refuses to start otherwise, and refuses
   to send a call if the address changes after start-up. Tests prove each
   side.
6. The existing provider tests run on the shared model, unchanged in
   meaning, and the full quality gate passes.
7. The browser happy-path test passes locally and in CI.
8. No credential, phone number, 911 address or other personal data is
   logged by the mock; the repository holds only example data
   (555 numbers, example.com).

## Non-goals

- Simulating SIP, audio or a real phone call. Registration and calls are
  state changes the control API makes.
- Covering VoIP.ms methods HowdyBox does not call.
- Running the mock on staging or production.
- Persisting mock state across restarts beyond reloading the last scenario.
- A browser test suite beyond the one happy path (a later feature).
- Billing or reseller-specific behaviour in this repository (an extension
  adds it).
