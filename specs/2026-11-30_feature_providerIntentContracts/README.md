# Trace Log — Intent-Level Provider Contracts (WS8b)

**Feature**: `providerIntentContracts`
**Type**: feature (architecture refactor + a reviewed set of behaviour fixes)
**Created**: 2026-11-30
**Status**: Spec drafted, then revised after persona review on 2026-11-30.
The standards gate **passed** (orchestrator, 2026-11-30).
**Parent**: `specs/2026-07-11_feature_openCoreManagedService/` (WS8b, success
criterion 9b)

## Summary

**What parents get.** Today several bugs bite parents:

- Schedules silently stop working after controls are turned off and on
  again (D2).
- Allowed contacts may stop ringing after schedules are removed (D5).
- Turning controls off may not let contacts ring (D3).
- With allow-all off, unknown callers still ring during active hours (D1,
  which needs owner approval).
- A failed change leaves stale provider ids behind, so later retries fail
  (D6, D16).

8b fixes these, each in its own reviewable step.

**What the code gets.** Two contracts that still expose provider mechanism
are replaced:

- `ParentalControlsProviderRepository` becomes `CallPolicyRepository`, which
  takes a HowdyBox `CallPolicy`. Its methods are `attach_line`, a pure
  `check`, `apply` (convergent, scoped by aspect) and `reconcile`. The
  adapter returns opaque handles.
- `WizardProviderRepository` becomes `LineProvisioningRepository`, with typed
  requests. The parent's choices of plan and server stay inputs.

Routing strings, the time-condition chain and names, the reference-clock
conversion, password rules, order codes and the STUN host all move into the
VoIP.ms adapter. The thin-command exception is removed at the end.

**How it is proven.**

- A frozen v0 call-sequence baseline is recorded before any refactor. Every
  difference from it must cite one of 15 deviations on a reviewed list.
- A behaviour suite runs over the VoIP.ms adapter and an in-memory adapter.
  It asserts ring / busy / voicemail through a pure `decide` function and a
  routing interpreter.
- Concurrency is an **accepted limit**.
- The provisioning half can ship later as "8b-2".

## Session Log

- 2026-11-30 — Spec session opened autonomously, without the owner, so no
  clarifying questions were asked. Conservative choices were made, and those
  needing confirmation are listed below.
- Inputs read:
  - parent `spec.md`: WS8 in full, including 8a as built, the 8b direction
    with its ten constraints, the known remainders and "Not in WS8"; also
    the WS6 and WS7 sections and the contracts table;
  - parent `README.md`: the WS8 persona review, "Changed by review", the
    "Learnings for WS8b" lists in WS8a, WS3 and WS6, the WS7 judgement
    calls, and the verification section;
  - parent `requirements.md`: criterion 9b;
  - current code: `protocols.py`, `providers/base.py`,
    `services/parental_controls.py`, `services/wizard.py`,
    `repositories/voipms/{parental_controls,wizard,write_reliability,scope,adapter}.py`,
    `repositories/parental_controls.py`, `models/parental_controls.py`,
    `schedule_timezone.py`, `routers/parental_controls.py`,
    `services/remediation.py`, the snapshot drift check, and the tests
    `test_parental_controls_service.py`, `test_shared_tenancy_isolation.py`,
    `voipms_world.py` and `provider_fakes.py`;
  - `backend-layered-architecture.md`;
  - the original parental-controls and trusted-callers specs, for the
    intended routing model;
  - `docs/voipms/voipms-api-reference.md`.
- Same day: revised after three persona reviews and the orchestrator's decisions (see below).
- Drafted `requirements.md` and `spec.md`. Persona review and the standards
  gate followed the same day (sections below).

## Findings from reading the code (new since the parent spec)

1. **Allow-all is not honoured when schedules exist.**
   `_update_did_routing_for_schedules` routes the DID to the time condition
   whatever `allow_all_callers` says, so unknown callers ring during hours
   with allow-all **off**. That contradicts the confirmed routing model.
   Tracked as deviation D1, which needs owner confirmation.
2. **Three operations can leave contact filters pointing at deleted time
   conditions**: disable (D3), remove schedules (D5) and re-enable (D2). What
   the provider does with such a filter is unverified.
3. **The parent's constraint 10 says "the same 422"**, but
   `ScheduleWrapsMidnightError` is a `ValueError` and the routers map it to
   **400** on `/schedule` and `/timezone`. It is an unmapped 500 on enable and after-hours. The spec maps it to 400 everywhere (D19, Decision 3).
4. **A first enable that fails under shared tenancy leaks a mailbox.** The
   rollback drops the record of the created box, the scoped listing cannot
   see it, and the retry creates another. Tracked as D10.
5. The post-purchase `setSubAccount` omits `max_expiry`. It may undo the 120 s
   set at create. This is unverified and was recorded, not changed.
6. Re-enable routes with a freshly resolved line and with an explicitly
   requested box, but stores neither (D11, D12).

## Decisions made in drafting (for owner confirmation)

1. **`apply` scoped by aspect, plus `reconcile`, with no `previous`
   argument** (spec §3.3–3.4). Same-value re-saves still send what they send
   today. Enable, disable and sync use `reconcile`.
2. **Where handles are stored.** The line handle goes in
   `parental_controls.sub_account_id`, the voicemail box in `voicemail_id`,
   and the rules in `provider_ref`. There is **no migration**.
3. **Window that cannot be represented → 400 with today's message.**
   Schedule and timezone requests already return 400. Enable, after-hours and
   sync change from a 500 to a 400 (D19). The parent spec said "422"; this
   corrects it.
4. **Concurrency is an accepted limit** (orchestrator decision after review).
   The lease as drafted would not produce a 409: on PostgreSQL the second
   request waits and then proceeds, and on SQLite it fails with "database is
   locked". It also cost a migration. The failure mode, and what a future fix
   needs, are in spec §6.
5. **Write model** (orchestrator decision, from the Architect review).
   `desired` stays in memory. After `apply`/`reconcile` the service commits
   desired plus handles once. On failure it commits only `e.handles` for
   existing rows. The one deliberate early write is enable's attachment,
   committed after `attach_line` and before `reconcile` (D10).
6. **The provisioning half is separable** (orchestrator decision). It stays
   in the spec because parent constraint 9 is binding. The owner may ship
   P1–P7 plus the call-policy cleanup as "8b-1" and defer P8–P9 (spec §11.1).
7. **Behaviour changes that need the owner's confirmation**, each its own
   step and each declinable:
   - D1: allow-all is honoured when schedules exist. The D1 rollout steps
     (an affected-line count, a release note, and a decision on whether to
     tell hosted households) come first.
   - D3: disable re-points contacts.
   - D7: sync re-asserts the international lock.
   - D10: a failed enable leaves controls showing off and the line routed
     back to ringing.
   - D13: a timezone change is checked even while controls are off.
8. **Deviations without a gate**, because they are named by the parent or
   are pure consistency fixes: D2, D4, D5, D6, D8, D11, D12, D16, D18, D19.
9. **`decide` lives in `tests/`.** `ProviderAdapter` and `BoundProvider` stay
   provisional until a second adapter exists.
10. **The wizard keeps `provider_factory`** (one client per request already).

## Known limits (accepted)

- **No per-line lock.** Overlapping changes to one line can orphan provider
  objects or point a rule at a deleted time condition until the next save or
  sync (spec §6).
- **A failed schedule rebuild can leave the DID naming a deleted time
  condition until a retry**, as today (no make-before-break, spec §14).

## Learnings from the parent not adopted, and why

- **Unify the balance read** (WS3). It would change the 402 text and the
  401 → 502 mapping on self-host, so it is separate work.
- **Real fees in `PurchaseRequest`** (WS3). This is strategy and money
  policy. WS6 `DidFees` already covers shared tenancy.
- **Inject `BoundProvider` instead of `provider_factory`** (WS8a). It brings
  no behavioural gain (Decision 10).
- **Rename `sub_account_id` and the DB repository method names** (WS8a). The
  rename needs expand/contract, so it is deferred to the `provider_ref`
  contract release.
- **Replace `routing_target` in the diagnostics API, and the
  `FILTERED_ONLY` heuristic** (WS8a). This is a diagnostics API change, which
  is out of scope.
- **Tenancy as an adapter setting rather than a `bind` argument** (WS6).
  8b does not need it.
- **ipify `get_server_ip`, the `MONTHLY_COST` display, the
  `IpNotWhitelistedError` naming, and wizard error copy naming VoIP.ms.**
  These are BYO-only surfaces or UI wording, which are non-goals.

**Adopted**:

- neutral `connect_account` credentials;
- password, order and STUN details moved into the adapter;
- mailbox numbers treated as provider-allocated;
- stored identifiers filtering listings kept inside the adapter;
- `voipms_world` and the isolation fixtures reused for parity and behaviour
  tests;
- `RemediationService.sync` → `reconcile`;
- the snapshot drift check fed by `plan()`;
- `close()` dropped from the two new ABCs.

## Files created / modified

- Created: [`requirements.md`](requirements.md), [`spec.md`](spec.md), this
  `README.md`.
- Revised after persona review: `spec.md` (largely rewritten),
  `requirements.md` (R13, success criteria 5 and 8, non-goals).
- Modified:
  - parent `spec.md`: a one-line pointer in the WS8b section;
  - parent `README.md`: a respec line;
  - `product-knowledge/PROJECT_STATUS.md`: a status line.
- No application code or tests were changed.

## Persona Review — Spec (2026-11-30)

Three independent reviewers read the spec against the code. All three
**approved with required changes**. Every required change is folded into
`spec.md`.

**Architect.**

- *The lease would not give a 409.* The DB repository flushes inside the
  request transaction. Resolved: dropped; concurrency is now an accepted
  limit (§6).
- *Simplify the write model.* Resolved: `desired` stays in memory and there
  is one commit (§4.2).
- *`plan(policy)` cannot name `tc:<entry>`.* Resolved: it is now
  `plan(policy, window_refs)`. The empty-entry fallback is pinned to today's
  `account:`. A new self-heal (D18) forces `HOURS` when a desired window has
  no handle. The drift check uses the same rule.
- *Undocumented sequence changes.* Resolved:
  - `ADMISSION` with windows sends nothing until D1;
  - `set_timezone` on with no windows keeps routing and the contact refresh;
  - after-hours and timezone while off send nothing;
  - after-hours without windows touches the database only.
- *The wrapping-window error is a 500 on after-hours and enable.* Resolved:
  an app-level handler, recorded as D19, and the "keeps today's 400" claims
  are corrected.
- *Wrap every exception after the first write.* Resolved (§4.1).
- *Non-blocking.* An indeterminate delete keeps its old ref. The `ENABLED`
  aspect is dropped (disable is now `reconcile`). Keys that have no row and
  are not desired are dropped. Two factual slips are fixed: the assertion
  count, and the claim about `check_scope`/`from_credentials`.

**QA.**

- *Failure injections that would not fire.* Resolved:
  - re-enable is now injected at `setSubAccount`;
  - schedules now use two windows;
  - allow-all is injected only without windows;
  - `world.fail` asserts that it fired.
- *The fake needs more control.* Resolved: `times=` and `applied=` on
  injections, `used_filter`, the filter note, and the lock state in the
  world.
- *The baseline could drift.* Resolved: the v0 hash test,
  `REGENERATE_PARITY=D<n>` stamping, and symbolic ids.
- *The P2 invariants need xfails.* Resolved: D8 after disable, D6 after
  failures.
- *R11 contradicted P1.* Resolved: the fixtures are imported, not moved, and
  the isolation suite stays unedited.
- *Non-blocking, all addressed:*
  - remediation-sync error handling;
  - `recorded_voicemail=""` means none;
  - disabled lines with unrepresentable windows are refused at enable;
  - what happens to the oracle when a deviation is declined;
  - what memory-green proves;
  - P10's exact 9b checks.

**Product Manager.**

- *Say what parents notice.* Resolved: a "What the parent notices" column in
  the deviation table.
- *D10 showed the wrong state.* Resolved: a failed enable routes the line
  back to ringing as a best effort; the remaining mismatch is stated.
- *The D1 rollout needs a plan.* Resolved: an affected-line count, a
  release note, and an owner decision on telling hosted households.
- *D16 relied on a live check.* Resolved: it now verifies absence with a
  read, whatever status the provider returns, so no live check is needed.
- *User-visible errors.* Resolved: a success criterion (shows `detail`, no
  automatic retry).
- *Non-blocking.* The summary now leads with what parents get, and the
  provider contracts stay provisional.

**Synthesis.** No reviewer blocks the revised spec. The reviewers have not
re-read the revision.

## Standards Gate Report (pre-implementation)

Run by the orchestrator, 2026-11-30, against the revised spec.

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES — services stop composing provider routing; mechanism moves into the VoIP.ms adapter behind intent-level ABCs; the thin-command exception is deleted at P10 and a guard test keeps provider strings out of the two services |
| extension-architecture | backend/frontend | must | ✅ PASSES — no new extension contract; `ProviderAdapter`/`BoundProvider` stay provisional; WS6 scoping and WS7 read-back move unchanged inside the adapter (§10); identifier-ownership rule unaffected |
| type-flow | api/backend/frontend | must | ✅ PASSES — no API schema change; `CallPolicy`/`PolicyHandles` are internal frozen domain dataclasses, not API models; one status change (500 → 400, D19) recorded as a deviation |
| timezone-strategy | backend | must | ✅ PASSES — the line-local → reference-clock conversion moves into the adapter unchanged; windows stay line-local wall-clock times in the domain |
| quality-gate | all | must | ✅ PASSES — every rollout step is one PR with the full gate green; P1–P2 are tests only |
| auth-strategy | backend/api | must | ✅ PASSES — no auth surface touched; DIDs still reach the service only through `get_provider`'s ownership check |
| frontend-state-management | frontend | must | ✅ PASSES — no frontend change beyond the user-visible-error criterion, which uses the existing mutation hooks |
| compliance-awareness | all | core philosophy | ✅ PASSES — handle/orphan logs carry the DID and the opaque ref, never contact numbers or labels; the policy object holds contact numbers in memory only |
| separation-of-concerns | all | core philosophy | ✅ PASSES — this spec is the philosophy applied to the provider boundary |

ℹ️ Note: the concurrency limit (§6) is a known gap, accepted under constraint 6
and awaiting owner confirmation. No `❌ VIOLATION`, no `⚠️ WARNING`. Gate
**passes**. Implementation still waits on the owner's answers to the
Decisions above (P1–P2 can start before).

## Handoff

After the persona review and gate pass, and the owner has answered the
decisions above, run `/glados:implement-feature` starting at **P1**
(harness and v0 baseline). P1 and P2 are tests only and can start before the
owner answers.

## Note (2026-12-07): `ScheduleWrapsMidnightError` is gone

Overnight ringing hours shipped on `feature/overnight-hours`: windows that
cross midnight on the carrier's clock are split into an evening and a
morning range in one time condition, so `ScheduleWrapsMidnightError` and its
router handling were removed. R10's `PolicyNotRepresentableError` mapping,
the 400-everywhere part of D19 and Decision 3 no longer have an error to
carry; revisit them before implementing. The only schedule refusal left is
an empty window (start == end), which the request model rejects (422) and
the service guards with `EmptyWindowError` (a `ValueError`).

## Re-evaluation before implementation (2026-12-17)

Session resumed with `/glados:spec-feature`, in re-evaluation mode. The owner
asked what must change in WS8b before implementation. Three inputs drove it:

- code drift since `58f2baf`;
- whether the contracts admit a call-time provider (a webhook decides each
  call; no stored rules or hosted mailboxes);
- the pending owner decisions.

`spec.md` and `requirements.md` are **not edited yet**. They wait on the owner
questions.

- Created: [`respec-2026-12-17.md`](respec-2026-12-17.md). It covers drift,
  call-time gaps A1–A8, every pending decision re-assessed, the owner
  questions and the required spec edits.
- Method: a read-only code audit of `HEAD` (`e276ec0`, tree-identical to
  `origin/main` `99b76a2`), with the key claims re-checked by hand.

**Headline findings**

- D1, D2, D3 and D5 already shipped. P7's D1 rollout is gone, and P5 shrinks.
- Overnight hours (`17c62d8`) removed every unrepresentable policy, so
  `check`, `PolicyNotRepresentableError`, D13, D19 and B11 are dropped
  (engineering call).
- Contact filters update in place. Schedule saves still delete the time
  condition before creating the new one.
- The harness must move to the devtools mock's `FaultEngine` and gain
  `used_filter`.
- §7 (provisioning) needs a redraft after the v1.8.x wizard work.
- Call-time readiness splits in two:
  - **Path A**: 8b-1 plus A1–A4 — `decide` in `app/`, a DB-only
    `policy_for`, a `stores_rules` capability, and remediation behind a
    capability.
  - **Path B**: adds 8b-2 and A5–A8 — hosted voicemail, a neutral catalog,
    an adapter settings profile, and a promised extension contract.
  - Path A is recommended now.

### Persona Review — Re-evaluation (2026-12-17)

All three reviewers **approved with required changes**. Every change is
folded into `respec-2026-12-17.md`.

**[Architect]**: 10/10 drift claims verified. Required changes:

- A3 was wrong. `""` handles would read as "missing" and loop through
  rebuilds; fixed with a `stores_rules=False` capability.
- A1/A2 must define the hot path: DB-only reads, scoped by provider account
  plus number via the webhook signature, the line's timezone, and a latency
  budget.
- Add the webhook-failure fallback as an owner question and a contract field.
- Make `decide` placement consistent with Q1/Q6.
- Add the `**params` bags to A6.

Notes: avoid capability-flag sprawl (group the flags); declare matching
NANP-only.

**[QA]**: 8/10 drift claims verified; two were wrong and are now corrected.

- Route-before-delete holds for disable and remove-schedules only. Schedule
  saves delete first, so a route-first save is a new deviation.
- PR #99 is merged, so the v0 baseline is pinned to `99b76a2`+.

Required changes:

- list the FaultEngine gaps;
- re-derive the §8.2 injections;
- add overnight, morning-tail, offset-split, busy, anonymous-caller, DST
  and `start == end` scenarios;
- pin the `decide` end-minute semantics against the oracle.

**[Product Manager]**: Required changes:

- state the parent impact of D7 and D10;
- restate what parents still get, now that D1–D5 shipped;
- rewrite the owner questions for a non-engineer, ordered by impact, each
  with a recommendation;
- add Path A/B effort and sequencing;
- add the fail-open/closed and self-host reachability risks;
- reframe voicemail around the caller and the parent;
- add a success measure.

Public-repo hygiene is clean: no provider names, prices or reseller detail.

**Synthesis.** No reviewer blocks the revision. The reviewers have not
re-read it.

### Standards Gate Report (re-evaluation, pre-implementation)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES — `decide` and `policy_for` are provider-neutral domain/service code; mechanism stays in the VoIP.ms adapter; the guard test is extended to `phones.py`/`e911.py` |
| extension-architecture | backend/api/frontend | must | ✅ PASSES — `policy_for` is scoped by provider account + number (identifier ownership preserved); contracts stay provisional on Path A; promotion is an owner decision (Q6) |
| type-flow | api/backend/frontend | must | ✅ PASSES — Path A has no API schema change. ℹ️ Path B capabilities may reach the API, so re-gate then |
| timezone-strategy | backend | must | ✅ PASSES — `decide` works in the line's zone and shares `_is_in_active_window`; CD-006 DST quirk kept as accepted xfail. ℹ️ The standard names `_is_in_active_window`'s location; update it if `decide` moves it |
| auth-strategy | backend/api | must | ✅ PASSES — no auth surface in 8b. ℹ️ Webhook signature verification is a new surface for whoever mounts the endpoint |
| quality-gate | all | must | ✅ PASSES — documentation only; each future step keeps the full gate |
| frontend-state-management | frontend | must | ✅ PASSES — no frontend change |
| compliance-awareness | all | core philosophy | ✅ PASSES. ℹ️ `policy_for` handles contact numbers per call: in memory only, never logged |
| separation-of-concerns | all | core philosophy | ✅ PASSES |

No `❌ VIOLATION` and no `⚠️ WARNING`. The gate **passes** for the
re-evaluation. `spec.md` is re-gated after it is edited.

### Handoff

1. The owner answers Q1–Q6 in `respec-2026-12-17.md` §0.
2. Edit `spec.md`/`requirements.md` per §4 there, then re-run the persona
   review and the gate on the edited spec.
3. Run `/glados:implement-feature` from P1.

### Owner decisions (2026-12-17)

The owner chose **Path A** and accepted every recommendation in
`respec-2026-12-17.md` §0:

1. **Path A.** The scope is 8b-1 (the call-policy half) plus A1–A4.
   Provisioning is 8b-2, which needs its own redraft before it is built.
2. **Fallback when HowdyBox is unreachable: ring for everyone.** Path A
   records this as an adapter-contract requirement (`stores_rules=False`
   adapters).
3. **Providers without hosted voicemail: busy only for now.** This is Path
   B and not built in 8b-1. Record-and-store becomes its own feature later.
4. **D7 approved.** Sync re-asserts the international lock.
5. **D10 approved.** A failed first enable keeps the row off and routes back
   to ringing.
6. **Adapter contracts stay provisional.** They are promoted only on Path B,
   once a second adapter exists.

Engineering calls recorded with them:

- `check`, `PolicyNotRepresentableError`, D13 and D19 are dropped;
- v0 is recorded at `origin/main` `99b76a2` or later.

### Spec version 2 (2026-12-17)

`spec.md` and `requirements.md` were re-drafted for Path A. The version 1
spec is in git history.

**Removed:**

- the provisioning half (§7 is now a pointer to 8b-2);
- D1, D2, D3 and D5 (shipped);
- D13 and D19 (moot);
- `check` and `PolicyNotRepresentableError`;
- the D1 rollout.

**Rewritten:**

- the §2.1 semantics: overnight windows, the held target, inclusive end
  minute, withheld callers, NANP-only matching;
- the §3.6 sequences, now matching today's code: contacts routed in place,
  and saving schedules still deletes before it re-routes;
- the §8 harness, on the devtools mock;
- the §8.2 injections;
- the deviation table;
- the rollout, now P1–P8.

**Added:**

- `app/call_decision.py` (`in_ringing_hours`, moved from diagnostics, and
  `decide`);
- `CallPolicyService.policy_for` (database-only, scoped by provider account
  and number);
- the capabilities `stores_rules` and `registration_tuning`, with the
  ring-on-unreachable rule;
- behaviour scenarios B16–B20;
- success measure 9;
- R15–R17.

### Persona Review — Spec version 2 (2026-12-17)

All three reviewers **approved with required changes**. Each change was
checked against the code and folded into `spec.md` and `requirements.md`.

**[Architect]** confirmed that most of §3.6 matches today's code. Required:

- disable routes **every** contact, emergency ones included, and makes no
  international call (§3.4, §3.6);
- the self-heal is scoped to an empty **entry** ref, for allow-all and
  contacts (D18);
- an interim mapping lets P4 reproduce v0. Sync =
  `apply({HOURS}, contacts=all)` until D7. The re-enable restore =
  `ADMISSION` off with the resolved line until D10. The stored line is used
  until D11;
- `policy_for` scoping mirrors `get_provider`'s legacy fallback, with a
  budget of 5 queries;
- D16 gets a stale-ref scenario.

Notes adopted:

- the drift check keeps its empty-weekday skip, and the service passes the
  policy in;
- the empty-window backstop becomes a plain check;
- the types move to `models/call_policy.py`;
- the fate of `close()` is stated;
- the trailing loop's routing is stated;
- D16's "otherwise the error stands" is restored.

**[QA]** Required:

- **The end-minute contradiction.** `_is_in_active_window` is half-open;
  VoIP.ms is inclusive except at reference midnight. Resolved: `decide`
  keeps the half-open rule unchanged (no diagnostic change, P2 stays
  behaviour-neutral), and the one-minute VoIP.ms difference is observed and
  kept. §9.3 is corrected: the rules **disagree** at the end minute.
- **Isolation wiring.** It is imported from the module unedited, and
  scenarios seed their own state.
- **The clock.** A `frozen_clock` monkeypatch, with no new dependency.
- **Faults.** The teardown check is `fired == times`, each row states its
  effect and `after=`, and the add/remove-contact injection rows are fixed.
- **Xfails.** They are listed per variant; D16 joins P3; D12 joins B6.
- **B20.** It is split into same-side (pass) and across-DST (xfail).
- **Oracle matching** is pinned to §2.1.

**[Product Manager]** Required:

- the busy-only voicemail decision is binding on 8b-2 (§7, non-goals);
- the success measure means "registered and imported as an outside package
  would", with an import-list guard and a stated limit (no claim about a
  real provider);
- plainer D6, D11 and D16 wording;
- a release note for P4–P7.

Notes adopted:

- the fallback covers timeouts and 5xx;
- the outage trade-off is stated;
- D7's extra calls are checked against the per-call metrics.

B11 is reused for the `start == end` case (422, zero writes); its version 1
meaning (unrepresentable window) is gone.

**Synthesis.** No reviewer blocks the revision.

### Standards Gate Report (spec version 2, pre-implementation)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES — the service keeps no mechanism; `policy_for` is a service, `decide` and `in_ringing_hours` are pure core; the snapshot service passes the policy into the repository (no repository→service call); the guard test covers both services |
| extension-architecture | backend/api/frontend | must | ✅ PASSES — `policy_for` mirrors `get_provider`'s ownership and legacy fallback; contracts stay provisional; the memory adapter registers through `register_provider` as an extension would |
| type-flow | api/backend/frontend | must | ✅ PASSES — no API schema change; the new types are internal frozen dataclasses |
| timezone-strategy | backend | must | ✅ PASSES — `decide` uses the line's zone; the in-hours rule moves unchanged; the standard's paths are updated in P8; CD-006 is kept as an accepted xfail |
| auth-strategy | backend/api | must | ✅ PASSES — no auth surface. ℹ️ Webhook signature verification belongs to whoever mounts the endpoint |
| quality-gate | all | must | ✅ PASSES — every step is one PR with the full gate green; P1–P3 are tests and a pure move |
| frontend-state-management | frontend | must | ✅ PASSES — one frontend test only (no automatic retry) |
| compliance-awareness | all | core philosophy | ✅ PASSES — `policy_for` keeps contact numbers in memory and logs none; handle and orphan logs carry the DID and the ref only |
| separation-of-concerns | all | core philosophy | ✅ PASSES |

No `❌ VIOLATION` and no `⚠️ WARNING`. The gate **passes**.

### Handoff (2026-12-17)

The spec is ready for `/glados:implement-feature`, starting at **P1**:

- the mock additions;
- the `frozen_clock` fixture;
- the v0 baseline at `origin/main` `99b76a2` or later.

8b-2 (provisioning) needs its own spec session when Path B is chosen.

## Implementation (started 2026-12-17)

Session opened with `/glados:implement-feature`, starting at P1.

**Active capabilities.** The session can use:

- subagents, for context-isolated review and verification;
- the GitHub CLI, for PRs and CI;
- the devtools VoIP.ms mock, in-process.

No browser or DB tools are needed for P1. Breakdown:
[`tasks.md`](tasks.md).

**Decision (P1).** The isolation suite's `_env` always seeds its own two
households with controls already on. The harness therefore imports only
`_key`, `OperatorResolver`, `ManagedStrategy` and `RESOLVER`, unedited, and
builds and seeds its own single-household environments. This follows the
spec's §8.1 rule (import, never edit); R11 holds.

### P1 delivered (2026-12-17): parity harness and v0 baseline

**Files**

- `backend/app/devtools/provider_mocks/voipms/handlers.py`: a second filter
  for the same number and DID is refused with `used_filter`, as on VoIP.ms.
  The full suite stayed green, so nothing depended on the old behaviour.
- `backend/tests/provider_mocks/voipms/test_behaviour.py`: four pin tests
  covering `used_filter`, an in-place update changing only `routing`,
  deleting an unknown time condition, and the lock kept in `settings`.
- `backend/tests/parity/`:
  - `harness.py`: the environments, recorder, normaliser and check;
  - `conftest.py`: `frozen_clock`, the tenancy parameter and the v0 hash
    stamp;
  - `deviations.py`;
  - `test_call_policy_parity.py`: 58 scenarios, 112 recordings;
  - `test_baseline.py`: v0 frozen, one file per scenario, and the check's
    own self-tests;
  - `baseline/{v0,current}/`;
  - `v0.sha256`, with base `c869c5b`.

**Decisions**

- **Shared households own their boxes.** A scoped listing shows only boxes
  HowdyBox recorded for the household or that one of its numbers routes to.
  Each scenario box is therefore the voicemail of another of the household's
  numbers. A neighbour's box (`foreign_boxes`) appears in two shared-only rows:
  the number clash on auto-create, and choosing a box that is not ours (400).
- **Random mailbox numbers are pinned.** Shared tenancy draws mailbox digits
  from `secrets.randbelow`. The parity conftest replaces it with a fixed
  sequence; without that, the shared recordings differed on every run.
- **The fault check is inline, not a teardown fixture** (spec §8.1 named
  `faults_fired_exactly`). Each recording keeps
  each fault's `fired` count. The test asserts `fired == times` before the
  baseline comparison, so a fault that never fired fails the scenario.
- **The clock is frozen** wherever a recorded value reads it: the schedule
  reference clock, the diagnostic and the provider's date (a shared line's
  next billing date). It is Wednesday 15 July 2026, 12:00 Eastern (summer,
  inside weekday hours); Denver keeps its two-hour offset. A recording that
  contains the real date fails.
- **Ids are `<id#n>`, not `<tc#n>`/`<filter#n>`.** The mock allocates one id
  sequence, and the kind is visible from the `tc:` prefix and the field names.
  Spec §8.1 is updated to match.
- **v0 is recorded once.** A `REGENERATE_PARITY=v0` run refuses to start while
  `baseline/v0` or `v0.sha256` exists. The hash file's base is the merge base
  with `origin/main` (`c869c5b`), and the test pins it. A scenario added later
  has only a `current/` file and must cite a deviation.

**v0 facts the later phases change** (now recorded, not assumed):

- A stale filter on removal gives 502 (D16).
- A failed re-enable routes back to `account:` and stores controls off (D10).
- Sync while off makes no calls.
- Disable stores the time-condition refs it just deleted (D8).
- Re-enable with an explicit box routes to the box already stored (D12).

**Review (PR #101).** An independent review found:

- *critical:* the shared lines' next billing date held the real date, which
  would have failed 7 recordings the next day;
- v0 could be re-recorded silently;
- the file-set test blocked new scenarios;
- `enable_first_one_box` (shared) recorded a number clash;
- the schedules failure had no delete before it.

All are fixed above. v0 was re-recorded before merge (the base is unchanged).

### P2 delivered (2026-12-17): `decide` in core

**Files**

- `backend/app/models/call_policy.py`: `PolicyContact`, `PolicyWindow` and
  `CallPolicy` (§2.1). `decide` needs them now; the handles, aspects and
  errors come with the contract in P4.
- `backend/app/call_decision.py`: `CallOutcome`, `in_ringing_hours` (moved
  from diagnostics, behaviour unchanged) and `decide` (the §2.1 table).
- `backend/app/services/diagnostics.py`: `_is_in_active_window` is now a
  wrapper. It converts the schedule rows to windows, keeps the clock read
  and its signature, and calls `in_ringing_hours`.
- `backend/tests/test_call_decision.py`: the table test, with 67 cases.

**Decisions**

- **A naive `at` is the line's wall clock.** `in_ringing_hours` converts a
  timezone-aware `at` to the line's zone and reads a naive one as already
  local. That is today's behaviour, and the existing diagnostic tests pass
  both kinds. `decide` refuses a naive `at`, because a call always has a
  real instant.
- **Diagnostics keeps a wrapper instead of calling `in_ringing_hours`
  inline.** The spec asks for its boundary tests to stay as they are, and
  they import `_is_in_active_window`. The diagnostic and the decision still
  share one rule.
- **Matching strips non-digits from the caller ID** before taking the last
  10, so `+1 (303) …` matches and `anonymous` is unknown. A stored number
  shorter than 10 digits never matches, even as an emergency contact. The
  API refuses such numbers anyway (10–15 digits).
- **The parity baseline is unchanged.** It records no diagnostic, and the
  parental-controls path does not read the rule.

**Review (PR #102).** An independent review compared the old and new hours
rule on 20,000 random cases and found 0 mismatches. It found `decide`
agreeing with today's push in every §2.1 cell, apart from the documented end
minute. It found no blocking issue. These follow-ups are applied:

- §15 gains open check 3: how VoIP.ms matches caller IDs, last 10 digits or
  exact. Until it is checked, P3 keeps its contacts and callers to 10
  digits.
- §3.7 now states the time handling as built.
- §3.7 now notes that `resolve_zone` falls back to US Eastern for an
  unknown zone.
- A Denver comment in the table test is corrected.

### P3 delivered (2026-12-17): oracle and behaviour suite

**Files**

- `backend/tests/voipms_routing_oracle.py`: what VoIP.ms does with a call,
  read off the mock's world (§9.4). A matching filter, else the number's
  routing; `tc:` read on the reference clock with the end minute
  inclusive; followed to depth 4; a missing target is `BROKEN`.
- `backend/tests/test_voipms_routing_oracle.py`: 9 unit tests, among them
  the one minute where the oracle and `decide` differ, and reference
  midnight, where they agree.
- `backend/tests/behaviour/`: `conftest.py` (variants, the clock),
  `suite.py` (the API helpers, `held_policy`, `agree`, `expect`, the
  invariants) and `test_call_policy_behaviour.py` (B1–B20). That makes 58
  tests: 48 pass and 10 are strict xfails.
- `backend/tests/parity/harness.py`: `_send` is now `send`, shared with
  the behaviour suite. The baseline is unchanged.

**How it checks.** `agree` compares, for six callers at two probes an hour
over a whole week (2,016 decisions):

- **meant:** `decide` over the policy HowdyBox holds;
- **done:** the oracle over the world.

The callers are a contact, an emergency contact, an unknown caller, a
withheld caller, `anonymous`, and a short number. The probes fall at :17
and :43, never on an end minute. `expect` pins chosen cells on both sides.

**Xfails on today's code, each checked for its stated reason:**

| Test | Deviation | Fails because |
|---|---|---|
| B5 stale refs | D8 | disable keeps refs to the TCs it deleted |
| B6 explicit box | D12 | the re-enable keeps 101; 102 was asked for |
| B12 first enable fails | D10 | the number stays on voicemail, with no row (2,016 decisions differ) |
| B12 schedules failure, refs | D6 | the refs name the deleted TCs |
| B12 after-hours failure, orphan | D6 | the TC created before the failure is never stored and outlives the retry |
| B12 remove contact, applied and lost | D16 | the retry gets 502 for ever |
| B13 international lock | D7 | sync leaves the lock off |
| B13 empty entry ref | D18 | the new contact rings at every hour |
| B20 across a DST change (Phoenix, Honolulu) | CD-006 | an hour off, 20 decisions each |

**Decisions**

- **The policy comes from the rows in P3.** `policy_for` is P4. Until then,
  `suite.held_policy` builds the `CallPolicy` from the household's rows the
  way §3.8 describes. P4 replaces it, and the suite must stay green.
- **Re-enable with windows is not a deviation.** It heals on today's code,
  so it is a plain test.
- **A failure's message is checked at the API.** §9.4 says the frontend
  shows the response's `detail`. In fact the parental-controls screens show
  their own wording ("We couldn't add Theo."), and
  `Controls.test.tsx` already pins that for a failed add. P3 checks the API
  half instead: every injected failure in the suite answers with a
  non-empty `detail` string. Mutations are not retried automatically: they
  use TanStack Query's default of no retry for mutations.
- **Contacts and callers stay at 10 digits** until open check §15.3 is
  answered.

**Review (PR #103).** An independent review made 13 deliberate code changes
in a scratch copy. The suite caught 9. It missed:

- routing to a box or line that does not exist;
- ends pushed 10 minutes late;
- a wrong reference zone (the oracle had read the app's constant).

It confirmed every xfail fails for its stated reason. Fixes:

- **The oracle checks targets.** An `account:` or `vm:` target must exist
  in the world, or it is `BROKEN`, and `route` returns the final target.
  `agree` checks that a call reaches the household's own line
  (`line_ref`) or box (`voicemail_ref`).
- **It holds its own US Eastern.** It does not import the app's constant.
- **It refuses ambiguity.** A day span that wraps the week, or two
  filters for one caller, is `BROKEN`.
- **`agree` adds edge probes.** Each window's start minute and the minute
  before it, and the minutes either side of its end, every day of the
  week, on the line's clock. The end minute itself stays skipped.
- **The three missed mutations are now caught.** The wrong box failed 30
  tests, ends 10 minutes late failed 31, and another line failed 38.
- **B12 gains three operations:**
  - remove windows (heals);
  - re-enable (heals, plus a D6 orphan xfail);
  - sync (reports `success: false` with a 200, heals, plus a D6 orphan
    xfail).
- **Retries check both invariants where they hold.** After-hours checks
  refs only, because its orphan is D6. Disable checks orphans only,
  because its stale refs are D8.
- **§9.4 is corrected.** It now states the frontend wording as it is, and
  the oracle's stricter rules.
- **Nits.** The D10 xfail says "no row" (there is none after a failed
  first enable), and its test is named for what it checks.

Counts after review: 54 behaviour tests (42 pass, 12 strict xfails) and 12
oracle unit tests. That replaces the "58 tests" figure above, which had
counted the 9 oracle tests in with the 49 behaviour tests.

### P4 delivered (2026-12-17): the contract and the service switch

**Files**

- `backend/app/models/call_policy.py`: adds `PolicyHandles`,
  `LineAttachment`, `PolicyAspect`, `PolicyChange` and `PolicyApplyError`
  (§2.2, §2.4, §3.1).
- `backend/app/repositories/protocols.py`: `CallPolicyRepository`
  (`attach_line`, `apply`, `reconcile`).
- `backend/app/providers/base.py`: `BoundProvider.call_policy()`.
- `backend/app/repositories/voipms/call_policy.py`: the adapter. `plan` is
  pure and is the only place a routing string is built. `VoipMsCallPolicy`
  sends today's calls through the WS7-hardened commands in
  `voipms/parental_controls.py` (confirmation, retry, `used_filter` reuse
  unchanged). After its first write, every failure becomes
  `PolicyApplyError`: the handles that exist now for the keys of `current`,
  a best-effort delete of what it made for other keys, and anything it
  could not delete as an orphan. A filter delete that fails definitely is
  followed by a `getCallerIDFiltering` read (D16); an outcome still
  unknown after the WS7 retry keeps the old ref.
- `backend/app/repositories/voipms/reference_clock.py`: `to_reference_ranges`,
  `to_reference_hhmm`, `reference_offset_minutes`, `WeeklyRange`, `Weekday`
  and `VOIPMS_REFERENCE_TZ`, moved out of `app/schedule_timezone.py`. Core
  keeps `resolve_zone` (with its own US Eastern fallback) and
  `EmptyWindowError`.
- `backend/app/services/call_policy.py`: `build_policy` (rows →
  `CallPolicy`, shared with the service) and `CallPolicyService.policy_for`.
- `backend/app/repositories/parental_controls.py`: `handles`,
  `store_handles`, `contact_exists`, `insert_contact`.
- `backend/app/services/parental_controls.py`: the §4.2 write model. The
  service takes the `BoundProvider` (its `close()` closes it, as §3.1
  says) and states the policy; no routing string or reference-clock import
  is left in it.
- Tests: `test_voipms_call_policy.py` (`plan`, the failure contract,
  compensation and orphans, D16, `attach_line`, one `getSubAccounts` per
  enable) and `test_call_policy_service.py` (`policy_for` scoping, at most
  5 queries, no provider access).

**Interim mapping (§3.6), as built.** Sync is `apply({HOURS},
contacts=all)`. A failed re-enable stores the handles, then restores with
`apply(off, {ADMISSION})` on the resolved line. Re-enable uses the stored
line and box. A failed first enable rolls back, with no restore.

**Parity.** 42 recordings changed (21 scenarios × 2 tenancies; v0 untouched), each
reviewed and citing only P4's deviations:

| Deviation | Scenarios |
|---|---|
| D4 | `schedules_one_window`, `_overnight`, `_two_windows`, `_add_second_kind`, `_while_off`; with D6: `schedules_fail_at_second_time_condition`, `schedules_first_save_fails_at_second_time_condition`, `after_hours_fails_at_weekday_time_condition`, `sync_fails_at_first_contact` (setup ids renumber: one create per save) |
| D6 | `disable_fails_at_second_time_condition_delete`, `timezone_fails_at_first_time_condition`; with D8: `reenable_fails_at_weekday_time_condition` |
| D8 | `disable_two_windows_two_contacts`, `reenable_two_windows_and_contacts`, `remove_schedules_while_off`, and the `*_while_off` setups for add contact, after-hours, sync and timezone (disable leaves `""`, so nothing stale is deleted later) |
| D16 | `remove_contact_already_gone`, `remove_contact_applied_but_answer_lost` (204, contact removed, one `getCallerIDFiltering` read) |

No other recording changed, and none changed with the reference-clock
move.

**Behaviour suite.** `held_policy` is now `CallPolicyService.policy_for`.
The xfails for D6 (×4), D8 and D16 pass and are removed. The disable
retry now checks both invariants. 54 tests: 48 pass and 6 are strict xfails
(D7, D10, D12, D18, CD-006 ×2).

**Old service tests.** Wiring only (`bound_provider` over the mocked
client; `_tc_name`/`_tc_ranges` imported from the adapter), plus two
D4-cited edits: a first two-window save makes two creates and no delete.

**Decisions and departures from the spec text**

- **`update_contact_filtering_id` and `update_schedule_tc_id` stay
  public.** §2.3 makes them private helpers of `store_handles`, but
  `tests/test_shared_tenancy_isolation.py` calls both and must not be
  edited (R11). Nothing in `app/` calls them any more.
- **`store_handles` does not log an unplaced key.** The repository cannot
  tell a removed contact from any other missing row. In the service, every
  missing row is a removal or a kind the failed save never wrote, which
  §2.3 says to ignore.
- **The old ABC loses its two time-condition methods now.** After the move,
  `protocols.py` could not import `WeeklyRange` (the architecture guard
  forbids a provider import there). The adapter calls the concrete
  commands class, so nothing used them through the ABC. The rest of
  `ParentalControlsProviderRepository` goes in P8.
- **Gate:** backend 2470 passed, 2 skipped, 6 xfailed; ruff clean.

**Review (PR #104).** An independent review found nothing blocking. It
re-derived every parity re-citation, checked each service method against
v0, and made 21 deliberate mutations: 14 were caught. Fixes:

- **The lock goes on the line `attach_line` found.** On re-enable the
  adapter had looked up the *stored* line for the international lock, an
  extra `getSubAccounts` and a different line from v0 when they differ.
  It now always uses the config `attach_line` read (§3.2), as v0 did.
- **Error chains are kept.** A failure before the first write was
  re-raised as its own cause; it is now re-raised unchanged. The service
  re-raises `PolicyApplyError.cause` with its provider chain, instead of
  `from None`. `_indeterminate` guards against a cycle.
- **`_apply` builds the contact plan only when contacts changed**, so an
  aspect-only apply makes no conversion after its writes.
- **Tests for the surviving mutations:** a disable with no window refs
  makes only `setDIDRouting`; hours while off delete refs no longer
  wanted; a duplicate add makes no provider call; re-enable locks the
  found line with no second `getSubAccounts`; an early failure keeps its
  own chain. Each was checked to fail on its mutation.
- **Nit:** the unused logger in the DB repository is gone.

Accepted as is: `policy_for`'s phone and contacts account predicates are
defence in depth (the controls query is account-scoped and a DID has one
owner); compensating a new window kind after routing can leave the number
naming a deleted TC until a retry, which §4.1 and §14 accept. Gate after
review: backend 2474 passed, 2 skipped, 6 xfailed; parity unchanged.

### P5 delivered (2026-12-17): capabilities, the memory provider, the test restructure

**Capabilities (§3.9).** `ProviderCapabilities` gains `stores_rules` and
`registration_tuning` (both default `True`, so VoIP.ms is unchanged).
`BoundProvider.remediation()` is now concrete and raises
`CapabilityUnavailableError` (→ 409) before any provider call;
`_remediation_repository()` is the abstract builder. Both remediation
routes now close the bound provider when that happens (they built the
repository outside their `try`). With `stores_rules=False` the service
stores no handle, on success or failure, including a new contact's, and
logs no orphans.

**Renames (§10).** `VoipMsParentalControlsRepository` is
`VoipMsPolicyCommands` in `voipms/policy_commands.py`; the adapter is
`VoipMsCallPolicyRepository`. The commands still implement the old ABC,
which P8 removes.

**Memory provider (§9.2).** `tests/fakes/memory_provider.py`:
`MemoryAdapter` (slug `memory`; no snapshot, shared tenancy, no stored
rules, no registration tuning), registered by `MemoryProviderExtension`
through `register_provider`. `MemoryCallPolicy` answers `""` for every
handle, has configurable boxes and `fail_next()`. `test_memory_provider.py`
checks each flag end to end: no handles stored, the remediation and
snapshot routes answer 409, and the provider is closed on the 409.

**Behaviour suite.** `memory` runs every scenario except the three that
read or edit the VoIP.ms world (`voipms_only`: a `BROKEN` window after a
failure, and two hand-edited drift syncs) and the lock test (D7, VoIP.ms
state). On memory, `done` is `decide` over `policy_for`, the invariants are
"no handle stored", and faults are `fail_next()`. A `deviation` marker
gives a strict xfail per variant. 101 tests: 93 pass, 8 strict xfails.

**Service tests (§9.1).** `test_parental_controls_service.py` is rewritten
against `RecordingCallPolicy` (`tests/fakes/recording_call_policy.py`): the
desired policy, handles and change per operation, the write contract on
every operation, the interim enable paths, the duplicate check and
`stores_rules=False`. The VoIP.ms call assertions moved to
`test_voipms_call_policy.py` (five `*Sends` classes). The recount found 94
call-assertion lines in 42 of the 78 old tests; every old test is mapped in
`p5-test-mapping.md`, none dropped.

**Departures**

- **D12 is xfail on memory too.** §9.4 lists D12 as VoIP.ms only, but its
  test's first assertion is service behaviour (the stored box stays 101
  when 102 is asked for), which no adapter can change. The routing half
  runs on VoIP.ms only.
- **The D10 test now checks the stored row.** On memory, "the line still
  rings" holds trivially after a failed first enable, so the test first
  asserts what D10 adds: a row showing controls off. It fails today on
  both variants, as §9.4 expects.

- **On memory, every injected fault is a plain failure.** `inject()` arms
  `fail_next()` whatever the VoIP.ms fault says, so the memory runs of the
  four `change_fails_then_retry` cases are alike, and the D16 lost-answer
  test is a plain failure there. That is intended: a call-time provider has
  no lost-answer case, and the runs still check rollback and retry.
- **§12 check 7 can't pass as written yet.** The memory fake must also
  import names the check doesn't list. `BoundProvider` and
  `ProviderAdapter` still declare the other repositories as abstract
  methods (cdr, balance, the old parental-controls and wizard ABCs and
  others), and binding needs `ProviderAccount` and `ProviderTenancy`. P8
  narrows this: once the old ABCs go, the guard test lists what remains,
  or the check is amended.

**Review fixes (#105).**
- On memory, `done` now decides from `MemoryProviderState.held` (the last
  policy a write succeeded with) and no longer from the database, so a
  row the provider was never told about disagrees.
  - Checked: committing instead of rolling back on failure now fails 11
    memory tests (none before).
  - `_retry_heals` also asserts that a failed request leaves the stored
    policy unchanged.
- `RecordingCallPolicy.apply` makes refs only for what `change` names. A
  disabled reconcile keeps contacts as they are.
- The storing test answers fresh refs for touched keys, so a skipped store
  is caught for every operation that has something to store.
- `stores_rules=False`: a re-enable test, plus a check that no orphan is
  logged. Both are mutation-checked.
- Close-on-409 is tested on both remediation routes.

**Gate:** backend 2595 passed, 2 skipped, 8 xfailed; ruff clean.

### P6 delivered (2026-12-17): routing consistency and the drift check through `plan()`

- **D11.** Re-enable records the line `attach_line` resolves now
  (`ParentalControlsRepository.update_attachment`). The new line is routed
  to throughout and stored on success. A failed re-enable rolls it back,
  and the restore still uses the resolved line. There is no parity change,
  because the mock's line never moves; service tests cover it.
- **D12.** A requested box on re-enable is routed to and stored on success
  (parity `reenable_explicit_box` regenerated with `REGENERATE_PARITY=D12`;
  the diff is only `vm:101` → `vm:102` and the stored box). The B6 xfail is
  removed on both variants.
- **D18.** In `apply`, a contact change now triggers the §3.3 self-heal as
  `ADMISSION` does: on, with windows, and an empty entry ref rebuild the
  hours. `TestContactSelfHeal` covers add, remove and an emergency toggle,
  and checks that known hours and the lock do not rebuild. Without the
  change those tests fail. The B13 xfail is removed.
- **Drift check.** `_check_routing_config_drift` expects
  `plan(policy, window_refs).number_routing`. `_build_pc_context` puts
  `policy` and `window_refs` in the context. The skip for an unknown entry
  ref (anyone allowed, hours set) is kept as an explicit rule, so nothing
  new is flagged. A context without a policy is not checked.

**Departure.** `_build_pc_context` uses `build_policy` (the function
`policy_for` serves) over the household's own scoped rows, not `policy_for`
itself. The snapshot service has the account but not the provider account
id, and the rows are already tenant-scoped (`test_tenancy_isolation`). The
policy is the same.

The only interim mapping left (§3.6) is D7 (sync) and D10 (restore), both
for P7.

**Review fixes (#106).**
- A legacy row with start == end (refused by `plan`) no longer hides drift
  while the list is enforced: the check expects the held target, which
  doesn't depend on the windows. With anyone allowed it still skips. Both
  are tested and mutation-checked.
- Removed the stale interim comment, added D18 to the adapter docstring,
  and dropped the context key nothing reads now (`sub_account_id`).

**Gate:** backend 2610 passed, 2 skipped, 5 xfailed (D7, D10×2,
CD-006×2); ruff clean.

### P7 delivered (2026-12-17): enable and sync robustness, interim mapping removed

- **D10.** `enable_controls` follows §4.2. `attach_line` runs first; if it
  fails, nothing is stored. Next, the row is created or updated with
  **enabled=False**, holding the line and the box, and committed. Then
  `reconcile(on)` runs. On success, `enabled=True` and the handles are
  committed.
  On failure: roll back (the row stays off); store `e.handles`; run a
  best-effort `reconcile(off, e.handles)` and store what it answers. If
  that also fails, log it (did only) and keep its handles. Then the
  original cause is raised.
  A retry reuses the recorded box. The `create_controls` repository method
  gains `enabled=` (keyword, default True).
  Parity: `enable_first_fails_at_set_sub_account` (the row is kept off; the
  number goes back to the phone, where v0 stranded it at `vm:101`) and
  `reenable_fails_at_weekday_time_condition` (the reconcile re-points the
  filters at the phone and deletes the leftover weekend TC). Both were
  regenerated with `REGENERATE_PARITY=D10`.
- **D7.** `sync_config` = `reconcile` while on, so the lock is re-asserted.
  Parity `sync_two_windows_and_contacts` was regenerated with
  `REGENERATE_PARITY=D7`; the diff is only the appended `getSubAccounts`
  and `setSubAccount`.
  - **Metrics check (§14).** Sync's only caller is the remediation
    endpoint `POST /api/diagnostics/remediate/parental-controls-sync`.
    No page in the app calls it, so the two extra calls per sync are low
    volume. Both go through
    `VoipMsTransport.call`, so `app.metrics.voipms` logs them per method
    like any other call.
- **Interim mapping removed (§3.6).** No interim code path or comment
  remains (grep for "interim" in `app/` and `tests/` finds nothing). The
  D7 and D10 xfails are removed on every variant. The suite's only
  remaining xfails are CD-006 ×2 (accepted).
- **Release note** drafted in `release-note.md`. There is no changelog
  file: release notes go on the GitHub release, and publishing the release
  deploys production, which is an owner action. P8 checks the draft rather
  than a changelog entry.

**Review fixes (#107).**
- **Lock after a failed first enable.** The new row records the
  household's default lock (on), while the failed write may have been the
  lock itself, and the page shows the lock while off. So after a failed
  **first** enable, the best-effort restore also applies `{INTERNATIONAL}`
  as the row records it. "Off" then means what it means after a disable:
  ringing for everyone, with the lock shown.
  - Departure from §3.4/§4.2, where the restore is `reconcile(off)` only.
  - Parity: one `setSubAccount` (lock on) is appended to
    `enable_first_fails_at_set_sub_account` (re-recorded under D10).
  - B12 now starts the line unlocked and asserts that the line's lock
    matches the row.
  - Not done: creating the row unlocked would make a retry quietly drop the
    safe default.
- **A database failure after a successful push.** The restore now starts
  from the handles the push returned, not the ones before it, so nothing it
  made is orphaned.
- **D7, line not listed.** A sync for a line VoIP.ms no longer lists now
  fails at `getSubAccounts`, where before it reported success. A mismatched
  answer raises `ValueError`, which remediation now maps to a failed result
  instead of a 500. This is in the release note.
- **Frontend.** `useEnableControls` invalidates the controls `onSettled`,
  so a failed first enable shows "off" straight away.
- **Tests.**
  - Both `_keep_handles` paths, the restore's handles and the lock step are
    pinned. Each was mutation-checked.
  - The release note no longer promises a "fix" button (no page calls
    sync) and avoids jargon.
- **Accepted limit (§6, concurrency).** Now that enable commits early, a
  second enable that overlaps a first one takes the re-enable path and
  pushes as well. On a first enable the policy has no contacts or windows,
  so both pushes are idempotent. But if A fails and A's restore lands after
  B succeeds, the row says on while the line rings for everyone, until the
  next save or sync. This is the same class as §6's "concurrent writes to
  one line", and it is left as is.

**Gate:** backend 2618 passed, 2 skipped, 2 xfailed (CD-006); frontend 824
passed; ruff clean.

### P8 delivered (2026-12-17): removal and the §12 checks

**Removed.**
- The `ParentalControlsProviderRepository` ABC, `BoundProvider.parental_controls()`,
  and the VoIP.ms adapter's `parental_controls()`.
- `VoipMsPolicyCommands` is now a plain class behind
  `VoipMsCallPolicyRepository`.
- The test fakes' stubs and the ABC conformance test.

**Standards.**
- `backend-layered-architecture.md`:
  - the thin-command variant now covers provisioning only (until WS8b-2);
  - call policy points at `CallPolicyRepository` plus the behaviour suite;
  - a new "Call-policy contract" section covers aspects, handles,
    `stores_rules`, ring-on-unreachable, the failure contract (and D10's
    early commit), and concurrency.
- `extension-architecture.md`: one line saying `ProviderAdapter`,
  `BoundProvider`, `register_provider`, `CallPolicyRepository`, `decide` and
  `policy_for` stay provisional (Q6).
- `timezone-strategy.md`: the conversion now lives in
  `repositories/voipms/reference_clock.py`, and the in-hours rule in
  `app/call_decision.py::in_ringing_hours`.

**Guard tests** (`tests/test_architecture.py`):
- `services/parental_controls.py` and `services/call_policy.py` contain no
  `tc:`/`account:`/`vm:`/`sys:busy` literal, no `voip.ms` host, and no
  reference-clock name (import or use).
  - Self-test: `fixtures/architecture/provider_shapes.py` must be flagged
    for each kind.
  - A literal planted in `call_policy.py` fails it.
- No module outside `repositories/voipms/` names `VOIPMS_REFERENCE_TZ`.
- The memory fake imports only `MEMORY_ALLOWED`, with a self-test that the
  check flags other core names.

**The §12 checks.**
1. **Pass.** `ParentalControlsProviderRepository` appears 0 times in `app/`.
2. **Pass.** The guard test passes, and its self-test flags the fixture.
3. **Pass.** The behaviour suite gives 99 passed and 2 xfailed:
   `voipms-dedicated` (every scenario), `memory` (every scenario except the
   4 that are `voipms_only`), and `voipms-shared` (smoke, 3). The only
   xfails are B20 × 2 on `voipms-dedicated` (CD-006); B20 passes on
   memory.
4. **Pass.** Parity gives 123 passed and 2 skipped (two shared-only
   scenarios on dedicated). `test_v0_is_frozen` checks the v0 hashes at
   base `c869c5b`, and every changed scenario cites ids in `deviations.py`.
5. **Pass.** `git log c869c5b..HEAD -- backend/tests/test_shared_tenancy_isolation.py`
   is empty.
6. **Pass.** The thin-command text covers provisioning only.
7. **Pass, with the recorded departure.**
   - The memory adapter is registered by `MemoryProviderExtension.register(app)`
     through `register_provider`.
   - Its core imports are pinned by the guard test.
   - Beyond the spec's list, they include the names `BoundProvider` and
     `ProviderAdapter` still force on any adapter: their other abstract
     repositories, `ProviderAccount`/`ProviderTenancy` for `bind`, the
     connection types, and the voicemail outcomes of `attach_line`. This
     was first recorded at P5.
   - After P7 it needed no core change to work. P8 removed a core
     abstract method, and the fake only lost its stub for it.
8. **Pass.** See the gate below.

**Release note.** The draft is in `release-note.md`. There is no changelog
file: the note goes on the GitHub release that first ships P4–P8. Publishing
that release deploys production, so it is the owner's step.

**Review fixes (#108).**
- **Stale references removed.** `extension-architecture.md` now names
  `provider.call_policy()`, and the provisional note in `providers/base.py`
  cites Q6 and WS8b-2.
- **The standard no longer states "ring on unreachable" as fact.** It is
  now a requirement a call-time adapter must meet (§3.9, Q2), and the
  standard says no call-time adapter exists yet. Its "enforced" sentence is
  now scoped to the two call-policy services; the wizard and snapshot
  exemptions still build routing strings.
- **Guards tightened.**
  - A bare routing stem (`"tc"`, `"vm"`, `"account"`, `"sys"`) is flagged,
    which catches `%`, `.format` and `.join` construction.
  - Any `voip.ms` string is flagged, with no scheme needed.
  - The memory-provider import check also catches
    `importlib.import_module`, `__import__` and any `tests.*` import (a
    re-export path).
  - Fixture and self-tests were extended to cover each of these, and a
    planted `":".join(["vm", ...])` in a service fails the guard.
  - Remaining limits are documented in the test: a stem split across
    literals, and a constant imported from another module.
  - `MEMORY_ALLOWED` is kept at the spec's list plus the forced names; a
    comment says some of them are permitted but unused.
- **`SubAccountConfig`** moved from `repositories/protocols.py` to
  `repositories/voipms/policy_commands.py`. It is a VoIP.ms shape, used
  only there and in `voipms/call_policy.py`.
- **Trace corrected.** Four scenarios are `voipms_only`, not three.
- **Not changed.** `VoipMsPolicyCommands` keeps `owns_client`/`close()`.
  The tests in `test_provider_scope.py` use the default, and the
  production path passes `owns_client=False`.

**Gate:** backend 2623 passed, 2 skipped, 2 xfailed (CD-006); frontend 824
passed; ruff, prettier, eslint, typecheck and e2e tsc clean.
