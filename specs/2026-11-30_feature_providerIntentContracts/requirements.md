# Requirements — Intent-Level Provider Contracts (WS8b)

**Parent**: `specs/2026-07-11_feature_openCoreManagedService/` — spec section
"WS8b — Intent-level contracts", requirements success criterion **9b**.
**Created**: 2026-11-30 (autonomous drafting; owner decisions are listed in
`README.md`).

## Goal

Finish the provider adapter boundary that WS8a started. Services say what the
household wants. The provider adapter decides how its provider achieves it.
After this work, the parental-controls and wizard services hold no provider
mechanism: no routing strings, no time-condition names or chains, no
reference-clock conversion, no provider order parameters, no password rules.
The layering standard's "thin-command" exception is removed.

The project stays on VoIP.ms. This work does not change what a self-hoster
sees, apart from a short, reviewed list of deliberate fixes (see the spec's
deviation list).

## Why now

WS8a made the provider swappable at the composition level, but two contracts
are still VoIP.ms mechanism:

- `ParentalControlsProviderRepository`. It exposes caller-ID filters, time
  conditions and routing strings. The service builds `tc:` / `account:` /
  `vm:` / `sys:busy` strings, the weekday→weekend chain, the 15-character name
  and the US-Eastern conversion.
- `WizardProviderRepository`. It takes `**params` for sub-accounts and
  `pop` / `dialtime` / `cnam` / `billing_type` codes for orders. The service
  holds the VoIP.ms password rules and STUN host.

A provider that decides calls as they arrive keeps no stored rules, so it
cannot implement either contract. Implementing the parent's WS6 and WS7 also
showed that today's parental-controls sequences leave stale handles and
orphan provider objects after a failure, and three operations can leave
contact rules pointing at deleted provider objects.

## Binding inputs

The parent spec's ten WS8b constraints are binding. Each is restated here as a
requirement. The spec maps each one to the section that meets it.

| # | Requirement (from parent constraint) |
|---|---|
| R1 | The call-policy contract has a convergent `apply` **and** an explicit `reconcile` (for sync and for recovery after a failure). Operations that send provider calls today even though the stored policy did not change (re-saves, sync, schedules) must not become silent no-ops by accident. |
| R2 | Parity is measured against provider call sequences **recorded before the move**. They are recorded at the client boundary, in both tenancies, with one failure path per operation. Every later difference must be on a reviewed list of deliberate deviations. Exact parity with today's quirks is not the goal. |
| R3 | The policy carries everything the provider calls use: the contact label (sent as the filter note), numbers in the stored bare-digit format (not E.164), and the line's identity. The spec states where the line handle is stored. |
| R4 | Enable must not reorder side effects. The line is resolved before any voicemail box is listed or created. No separate voicemail step runs ahead of line resolution. |
| R5 | Failure semantics are stated for each operation: what policy is stored afterwards, which handles are stored (including destroyed handles and handles for a row that was rolled back), and what a retry does. Handles returned on failure are the full authoritative set, not a delta. |
| R6 | Concurrency: a per-line lock or version check, with a test, or an explicitly accepted limit. |
| R7 | The test strategy is a restructure, and says so. Mechanism assertions move to adapter tests. A new behaviour-level suite (real SQLite session, `get_provider` overridden) runs over the VoIP.ms adapter and an in-memory fake. |
| R8 | The fake has an observable: a pure ring / busy / voicemail decision from the stored policy, a caller and a time. The behaviour suite asserts on it. |
| R9 | Provisioning gets the same treatment: typed requests, plus recorded sequences for number order, line create/configure and E911, because these spend money. The parent's billing-plan and registration-server choices stay request inputs. Only values the code hard-codes today become adapter internals. |
| R10 | Provider limits surface as domain errors before any write. `ScheduleWrapsMidnightError` becomes an adapter-raised `PolicyNotRepresentableError` with today's status and message, tested under both adapters. |

## Additional requirements

- **R11 — WS6 and WS7 move without change.** Shared-tenancy scoping (scoped
  listings, owned-ref filtering, mailbox allocation, name-only sub-accounts)
  and write reliability (read-back confirmation, single retry of idempotent
  writes, never re-ordering a number) keep their behaviour and their existing
  unit tests. `tests/test_shared_tenancy_isolation.py` passes **unedited** at
  every step.
- **R12 — Incremental rollout.** The work lands as small, reviewable steps.
  Each step leaves the full quality gate green. Behaviour changes land in
  steps separate from refactors. The last step removes the thin-command
  exception from `product-knowledge/standards/backend-layered-architecture.md`.
- **R13 — No schema change.** Handles keep their current columns. 8b adds
  no migration. (A first draft added an additive concurrency lease; review
  dropped it, see spec §6.)
- **R14 — Public repo hygiene.** No pricing, no reseller economics, no named
  alternative providers.

## Success criteria (refines parent 9b)

1. `app/services/parental_controls.py` and `app/services/wizard.py` contain no
   provider routing literal (`tc:`, `account:`, `vm:`, `sys:busy`), no
   time-condition naming, no reference-clock conversion, no provider order
   codes and no STUN host. A guard test enforces this.
2. `ParentalControlsProviderRepository` and `WizardProviderRepository` are
   deleted. `BoundProvider` hands out `call_policy()` and `provisioning()`,
   which return the new intent contracts.
3. A behaviour-level suite drives the HTTP API over (a) the VoIP.ms adapter on
   the recording fake account and (b) an in-memory adapter that stores no
   provider objects. It asserts ring / busy / voicemail decisions, API
   responses and the stored state. For VoIP.ms it also asserts that no
   provider objects are orphaned. It passes on both.
4. Parental-controls and provisioning call sequences, plus the stored state
   after each scenario, equal the frozen v0 baseline. The exceptions are
   scenarios whose baseline entry cites a deviation id from the reviewed list.
5. Concurrency is recorded as an **accepted limit** (parent constraint 6
   allows this). Spec §6 states the failure mode and what a future fix
   needs.
6. The standards doc no longer contains the thin-command exception. Its
   "Adding a provider" section no longer says a second provider must
   implement mechanism-shaped contracts.
7. Full quality gate green (backend and frontend) at every step.
8. User-visible errors: every failure path returns a `detail` string that
   the existing frontend shows. No parental-controls mutation is retried
   automatically.


## Non-goals

- No second provider adapter. The in-memory adapter lives in `tests/` only.
- No inbound call-decision endpoint or webhook for a provider that decides
  calls as they arrive. An extension can mount one later through WS2's
  `register(app)`.
- No UI or copy change. Frontend text that names VoIP.ms stays as it is.
- No change to the API request or response schemas. One status changes:
  a window that cannot be represented returns 400 instead of an unmapped
  500 on enable and after-hours (D19).
- No unification of the balance read, no real per-number fees in
  `PurchaseRequest`, no diagnostics-API change (`routing_target`).
- No column renames (`parental_controls.sub_account_id` stays the line-handle
  column).
- No concurrency lock (accepted limit).
- No live provider verification. Items that need one are listed as open
  checks.
