# Requirements — Intent-Level Provider Contracts (WS8b-1)

**Parent**: `specs/2026-07-11_feature_openCoreManagedService/` — spec section
"WS8b — Intent-level contracts", requirements success criterion **9b**.

**Created**: 2026-11-30 (drafted autonomously).

**Revised**: 2026-12-17 after the re-evaluation
([`respec-2026-12-17.md`](respec-2026-12-17.md)). The owner chose **Path A**:
the call-policy half (8b-1) plus cheap call-time enablers. The provisioning
half is **8b-2** and needs its own redraft.

## Goal

Finish the call-policy half of the provider adapter boundary that WS8a
started. The parental-controls service says what the household wants; the
provider adapter decides how its provider achieves it. Afterwards, the
parental-controls service holds no provider mechanism:

- no routing strings;
- no time-condition names or chains;
- no reference-clock conversion.

The layering standard's thin-command exception then covers provisioning
only.

The contract must also admit a provider that **decides calls as they
arrive**, through a webhook with no stored rules. That provider would be
prototyped outside this repository, without editing core services. The
project stays on VoIP.ms, and self-hosters see no change apart from a
short, reviewed list of deliberate fixes.

## Why now

`ParentalControlsProviderRepository` exposes caller-ID filters, time
conditions and routing strings. The service builds:

- the `tc:` / `account:` / `vm:` / `sys:busy` strings;
- the weekday→weekend chain and the 15-character name;
- the reference-clock ranges.

A provider that decides calls as they arrive keeps no stored rules, so it
cannot implement this contract. The rule that decides a call
("ring / voicemail / busy") exists today only as a diagnostic helper. The
test oracle planned in version 1 would have lived in `tests/`, out of reach
of any adapter.

Since version 1, four of the parent-facing fixes have shipped (D1, D2, D3,
D5). Failure paths still store stale handles (D6, D8), and the fixes that
remain are listed in the spec's deviation table.

## Binding inputs

The parent spec's ten WS8b constraints are binding. Constraint 9
(provisioning) moves with the provisioning half to 8b-2.

| # | Requirement (from parent constraint) |
|---|---|
| R1 | The call-policy contract has a convergent `apply` **and** an explicit `reconcile`, for sync and for recovery after a failure. Operations that send provider calls today without a policy change (re-saves, sync, schedules) must not become silent no-ops by accident. |
| R2 | Parity is measured against provider call sequences **recorded before the move**. They are recorded at the client boundary, in both tenancies, with one failure path per operation. Every later difference must be on a reviewed list of deliberate deviations. |
| R3 | The policy carries everything the provider calls use: the contact label, numbers in the stored bare-digit format, and the line's identity. The spec states where the line handle is stored. |
| R4 | Enable must not reorder side effects. The line is resolved before any voicemail box is listed or created. |
| R5 | Failure semantics are stated per operation: what policy is stored afterwards, which handles are stored, and what a retry does. Handles returned on failure are the full authoritative set. |
| R6 | Concurrency: a per-line lock or version check with a test, or an explicitly accepted limit. |
| R7 | The test strategy is a restructure, and says so. A behaviour-level suite runs over the VoIP.ms adapter and an in-memory adapter. |
| R8 | The fake has an observable: a pure ring / busy / voicemail decision from the stored policy, a caller and a time. The behaviour suite asserts on it. |
| R9 | *Deferred to 8b-2 with the provisioning half.* |
| R10 | Provider limits surface as domain errors before any write. **Met with nothing to check:** since overnight hours, VoIP.ms represents every policy the API accepts. The check returns when a provider has a real limit. |

## Additional requirements

- **R11 — WS6 and WS7 move without change.** Shared-tenancy scoping and
  write reliability keep their behaviour and their unit tests.
  `tests/test_shared_tenancy_isolation.py` passes **unedited** at every step.
- **R12 — Incremental rollout.** The work lands as small steps, each with the
  full quality gate green. Behaviour changes land separately from
  refactors.
- **R13 — No schema change.** No migration.
- **R14 — Public repo hygiene.** No pricing, no reseller economics, no named
  alternative providers.
- **R15 — The decision is core code.** The rule that decides a call
  (`decide`), and the "in ringing hours" rule it shares with diagnostics,
  live in `app/` as pure functions. Both follow the line's own timezone.
  They cover overnight windows, the start and end minute, withheld and
  anonymous caller IDs, and NANP-only matching.
- **R16 — A policy can be read per call.** One database-only function
  builds the `CallPolicy` for a provider account and number. It is scoped by
  both, so a number alone never reaches another household's policy. It
  makes a bounded number of queries and no provider call.
- **R17 — Capabilities, not assumptions.** An adapter can declare that it
  stores no rules, and core then never treats its empty handles as
  degraded. An adapter can also declare that it has no registration tuning
  (remediation → 409). A call-time adapter must set its provider's fallback,
  for when HowdyBox is unreachable (a connection failure, a timeout, or a
  5xx or malformed answer), to **ring the line** (owner decision,
  2026-12-17). During an outage the household's rules stop applying; that
  trade-off is accepted.

## Success criteria (refines parent 9b, call-policy half)

1. `app/services/parental_controls.py` contains no provider routing
   literal, no time-condition naming, no reference-clock conversion and no
   provider host. A guard test enforces this.
2. `ParentalControlsProviderRepository` is deleted. `BoundProvider` hands out
   `call_policy()`, which returns the intent contract.
3. A behaviour-level suite drives the HTTP API over:
   - the VoIP.ms adapter on the devtools mock;
   - an in-memory adapter that stores no rules.

   It asserts ring / busy / voicemail decisions, API responses and stored
   state, and it passes on both.
4. Call sequences and stored state equal the frozen v0 baseline, except
   where a scenario cites a reviewed deviation id.
5. Concurrency is recorded as an **accepted limit**.
6. The standards doc's thin-command exception covers provisioning only.
7. The full quality gate is green, backend and frontend, at every step.
8. Every failure path returns a `detail` string that the frontend shows. No
   parental-controls mutation is retried automatically.
9. **Success measure:** the in-memory adapter passes the behaviour suite the
   way a provider prototyped outside this repository would:
   - it registers through `register_provider` from an extension;
   - it imports only the listed contract names, which a guard test
     enforces;
   - it needs no core edit after the last behaviour step.

   A pass shows the contract is enough. It says nothing about a real
   provider's speed or reliability; that needs a hands-on spike.

## Non-goals

- No second provider adapter, and no webhook endpoint. An extension can mount
  one later through WS2's `register(app)`.
- No provisioning change (8b-2).
- No hosted-voicemail capability, neutral number catalog, adapter-settings
  profile or promised extension contract. These are Path B, decided when a
  provider is chosen.
  Already decided for then: a provider without hosted voicemail offers
  **busy only** after hours. A line that uses voicemail keeps it on VoIP.ms,
  and moving a line asks the parent to choose again.
- No outbound call decisions (who the child may dial). The international
  lock is the only outbound aspect.
- No UI or copy change, and no API request or response schema change.
- No column renames.
- No concurrency lock.
- No live provider verification. Items that need one are open checks.
