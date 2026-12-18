# Tasks — WS8b-1 (spec version 2)

One PR per step (spec §11). Every PR keeps the full quality gate green.

## P1 — Harness and v0 baseline (tests only; no behaviour change)

Branch `feature/ws8b-p1-parity-harness` off `origin/main`.

### Mock additions (spec §8.1)

- [x] `set_caller_id_filtering` (create, no `filter`) returns
  `used_filter` when a filter with the same callerid and DID exists.
- [x] Mock tests that pin each behaviour:
  - `used_filter` on create;
  - an in-place update changes only `routing`;
  - `delTimeCondition` with an unknown id succeeds;
  - `setSubAccount` keeps `lock_international` in `settings`.
- [x] Run the full backend suite. Nothing outside the mock may depend on the
  mock accepting duplicate filters.

### Fixtures (`tests/parity/conftest.py`)

- [x] `frozen_clock(at)`: monkeypatches the `datetime` name in
  `app.schedule_timezone`, `app.services.diagnostics` and
  `app.repositories.voipms.scope` with a subclass whose `now()` returns `at`
  in the requested zone.
- [x] Every armed fault has `fired == times`, asserted in each parity test
  before the comparison (inline, not a teardown fixture).
- [x] Environments (`dedicated`, `shared`):
  - each is a file-backed SQLite engine and a `VoipMsWorld` for **one**
    household;
  - `use_world`, the `get_session` override and the auth override, as the
    isolation suite does;
  - from `tests/test_shared_tenancy_isolation.py` it imports **unedited**
    only `_key`, `OperatorResolver`, `ManagedStrategy` and `RESOLVER`;
  - seeding is done by the harness's own `seed_*` helpers: line and number
    in the world; phone and provider-account rows; optional controls,
    contacts and windows with their world objects.

### Recorder and storage (`tests/parity/harness.py`)

- [x] For each scenario, record:
  - the calls (secrets already removed by the world);
  - the HTTP status and body;
  - the stored controls, contacts and windows (with `provider_ref`);
  - the household's world objects: number routing, filters, TCs (raw
    ranges), mailboxes, and line settings including `lock_international`.
- [x] Normalise:
  - world ids → `<id#n>`, in first-seen order (see README);
  - passwords, uuids and timestamps → `<random>` / `<ts>`.
- [x] Write JSON, sorted and stable, to `tests/parity/baseline/{v0,current}/`.
- [x] `tests/parity/deviations.py`: the reviewed ids D4, D6, D7, D8, D10,
  D11, D12, D16, D18, with one-line descriptions.
- [x] `REGENERATE_PARITY=v0`: writes v0 (P1 only) and `v0.sha256`, holding a
  hash per file plus the base SHA.
- [x] `REGENERATE_PARITY=D<n>`: rewrites `current/` and stamps `D<n>` on each
  changed scenario. An unknown id is refused.

### Scenarios (`tests/parity/test_call_policy_parity.py`; spec §8.2)

- [x] Every row of §8.2, in both tenancies. Each row covers:
  - its happy paths;
  - its failure injection, with the effect and `after=` stated;
  - the teardown check that the fault fired.
- [x] Clock pinned (Eastern and Denver; a summer date).

### The check (spec §8.3)

- [x] Each scenario equals its `current/` file.
- [x] Where `current/` differs from v0, the scenario's `deviations` list is
  non-empty and every id in it is known.
- [x] A hash test: the v0 files and `v0.sha256` match, and no file was added
  or removed.

### Close-out

- [x] Record v0 at the branch's base (`origin/main` ≥ `99b76a2`), stamping
  the SHA.
- [x] Run the full gate: ruff check, ruff format, pytest. No frontend change.
- [x] Trace: files and decisions in `README.md`.
- [x] PR.

## Later steps (detailed when each starts)

- [x] **P2** — `app/call_decision.py`: `in_ringing_hours` (moved),
  `decide`, `CallOutcome`; table test.
  - [x] `app/models/call_policy.py`: `PolicyContact`, `PolicyWindow`,
    `CallPolicy` only (the rest of the domain types are P4).
  - [x] Diagnostics keeps `_is_in_active_window` as a thin wrapper over
    `in_ringing_hours` (its clock read and signature), so its tests stay
    as they are.
  - [x] `tests/test_call_decision.py`: every §2.1 cell for both after-hours
    actions; hours edges and overnight; matching; Denver, Phoenix and
    Honolulu on pinned dates.
  - [x] Gate; trace; PR.
- [x] **P3** — oracle and behaviour suite on today's code (VoIP.ms), with
  xfails D6, D7, D8, D10, D12, D16 and D18.
  - [x] `tests/voipms_routing_oracle.py` and its unit tests, including the
    end minute (inclusive) and reference midnight.
  - [x] `tests/behaviour/`: B1–B13 and B16–B20 on `voipms-dedicated`; the
    smoke subset (B1, B4, B13 routing sync) on `voipms-shared`.
  - [x] The policy HowdyBox means comes from the rows (`held_policy`); P4
    swaps in `policy_for`.
  - [x] Xfails (strict) cite D6, D7, D8, D10, D12, D16, D18 and CD-006, and
    each one's failure was checked against its reason.
  - [x] Every injected failure answers with a `detail` string.
  - [x] Gate; trace; PR.
- [x] **P4** — domain types, `CallPolicyRepository`, `policy_for`, the
  VoIP.ms adapter, the write model, the service switch and the interim
  mapping. Deviations D4, D6, D8, D16.
  - [x] Domain types; `CallPolicyRepository`; `BoundProvider.call_policy()`.
  - [x] Adapter with `plan`, wrapping and compensation, D16; the
    reference-clock move to `repositories/voipms/reference_clock.py`.
  - [x] `policy_for` (scoped like `get_provider`, ≤5 queries, DB only).
  - [x] §4.2 write model and the service switch, with the §3.6 interim
    mapping.
  - [x] Parity: 42 recordings re-cited (D4, D6, D8, D16 only).
  - [x] Behaviour suite on `policy_for`; the D6, D8 and D16 xfails removed.
  - [x] Gate; trace; PR.
- [x] **P5** — test restructure; capabilities and the remediation gate;
  memory adapter.
  - [x] `stores_rules`, `registration_tuning`; `remediation()` gated (409).
  - [x] `VoipMsPolicyCommands`, `VoipMsCallPolicyRepository` renames.
  - [x] Memory provider via a test extension; each flag tested.
  - [x] Behaviour suite on memory; per-variant xfails.
  - [x] Service tests on `RecordingCallPolicy`; client assertions moved to
    the adapter tests; mapping in `p5-test-mapping.md`.
  - [x] Gate; trace; PR.
- [x] **P6** — D11, D12, D18; drift check through `plan()`.
- [ ] **P7** — D7 and D10; remove the interim mapping; draft the release note.
- [ ] **P8** — removal and the §12 checks; standards updates.
