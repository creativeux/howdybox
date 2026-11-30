# Trace Log — Open-Core Managed Service Foundation

**Feature**: `openCoreManagedService`
**Type**: feature (architecture foundation + licensing)
**Created**: 2026-07-11
**Status**: Spec — amended 2026-11-29 (provider tenancy)

## Summary

Establish the open-core split: this repo stays the complete, AGPL-3.0,
self-hostable product and gains the extension seams a private
`howdybox-cloud` package plugs into to deliver a paid, shared multi-tenant
managed service (operated by the project owner). Five workstreams: WS1 tenancy
hardening (account-scope the per-DID tables, hard-fail unowned DIDs), WS2 app
factory + `HowdyBoxExtension` protocol, WS3 pluggable `ProvisioningStrategy`
for the wizard's account-connection step, WS4 edition config endpoint +
frontend seam, WS5 LICENSE/CLA/MISSION reconciliation. Reseller client,
Stripe billing, and admin console are explicitly private-repo work — only
their contracts are specified here.

**Amended 2026-11-29**: now seven workstreams. WS3 revised; WS6 (provider
scope — correctness when several accounts share one provider account) and
WS7 (provider write reliability) added. See "Amendment — 2026-11-29" below.

**Amended 2026-11-30**: now eight workstreams. WS8 (provider portability —
the adapter boundary) added. See "Amendment — 2026-11-30" at the end.

## Decisions (user-confirmed, 2026-07-11)

- **Split model**: open-core plugin (OSS extension points + private Python
  extension package). Rejected: private fork (merge drift), separate
  control-plane service (two backends, awkward wizard integration).
- **License**: AGPL-3.0, with CLA so the closed cloud package stays legal.
- **Topology**: shared multi-tenant deployment (extends existing `Account`
  tenancy), not instance-per-customer.

## Active Personas

- **Architect** — extension seam design, schema changes, contract stability.
- **Product Manager** — OSS/paid boundary, scope guard, self-host promise.
- **QA** — cross-tenant isolation, migration safety, behavior preservation.

## Prior analysis (from conversation, 2026-07-11)

- Codebase survey confirmed the tenancy spine (`Account`/`AccountMembership`,
  per-account encrypted `provider_account` creds, per-request `VoipMsClient`)
  already exists; the managed service *extends* rather than retrofits.
- The wizard analysis found the load-bearing seam: only the
  `account_connection` step is BYO-credentials-specific; DID purchase,
  sub-account, ATA, and E911 steps only read `provider_account` and work
  unmodified under reseller provisioning.
- Known isolation gap: `parental_controls` / `allowed_contact` /
  `phone_schedule` keyed on bare `did`, plus the account-client fallback in
  `dependencies.py::get_voipms_client_for_phone` — WS1.
- MISSION.md "no intermediary" positioning conflicts with the reseller model
  — reconciled as a two-track privacy stance in WS5.

## Session Log

- 2026-07-11 — Spec session opened (no prior plan-feature run; planning was
  done in conversation and is captured in `requirements.md`). Drafted
  `spec.md`; ran persona review + standards gate (below).

## Persona Review — Spec

**Architect**: The five-workstream split is well-factored and each seam lands
in the right layer: strategies in `app/services/`, the extension protocol as
a thin `Protocol` over FastAPI's own composition surface, no new runtime
dependencies (`importlib.metadata` is stdlib). Endorses: plain `account_id`
column (not FK→phone) for consistency with `provider_account`/`phone` and
backfill feasibility; 404-not-403 for unowned DIDs; explicit
`ENABLED_EXTENSIONS` gating over install-time auto-load; per-extension
Alembic version tables; the decision to keep `connect-account` as the BYO
strategy's surface instead of a generic untyped payload endpoint. Concerns
(non-blocking): (1) module-level registries (`PROVISIONING_REGISTRY`,
`EDITION_FEATURES`) are global mutable state — require a reset fixture for
test isolation and document that registration happens only at import/startup;
(2) the WS1 phone-row backfill is the riskiest piece — `Phone`'s required
columns must be verified at implementation time and the migration must abort
rather than fabricate values it can't derive; (3) the "semver-stable"
contract promise presumes tagged releases, which don't exist yet — cut a
`v1.x` tag when WS2 merges so the promise is anchored. **Approves.**

**Product Manager**: The why/who is crisp — self-hosters keep the full free
product unchanged (explicit success criterion #6), managed customers get
zero-VoIP.ms onboarding, and the closed-source surface is minimized to what
is genuinely the paid service (provisioning, billing, admin). Scope guard is
respected: billing/reseller internals correctly pushed to the private repo;
this spec is pure foundation. Watch items: (1) keep the frontend `src/lib.ts`
export surface to exactly what the cloud app consumes — an over-broad library
entry becomes an accidental public API; (2) WS5's CLA adds contributor
friction — accepted consequence of the chosen model, but the CONTRIBUTING.md
should say plainly why it exists; (3) success metric for the whole effort is
"cloud package can drive wizard-to-dial-tone without patching core" — worded
in the contracts table, keep it as the acceptance bar. **Approves.**

**QA**: Unhappy paths are specified where they matter most: cross-tenant DID
access (404 both directions, DB untouched), migration abort on
multi-account+orphan ambiguity, startup failure on unknown
extension/strategy slugs, 409 on `connect-account` under a non-BYO strategy,
unowned `provider_account_id` in `complete_account_connection`. The
acceptance-critical tests are named in-spec: two-account isolation suite,
migration round-trip including the phone-row backfill and the abort path,
full-suite behavior preservation over the `create_app()` refactor, and the
edition-driven `AccountStep` render switch. Additional requirements
(accepted into the spec's test lists): the existing parental-controls suite
must pass **unchanged** post-WS1 as the single-account oracle; the
`ExternalProvisioningStep` polling behavior needs a Vitest timer test; the
migration must be exercised against a seeded copy of a realistic self-host
DB (legacy DID with no `phone` row) not just fresh fixtures. **Approves.**

Synthesis: no blocks. Architect notes folded into `spec.md` (registry reset
fixture, migration abort-over-guess, release tagging).

## Standards Gate Report (pre-implementation)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES — strategies live in services; extensions must write core tables through core services (rule captured in the new `extension-architecture.md` standard); no router→repo/client shortcuts introduced |
| frontend-state-management | frontend | must | ✅ PASSES — `EditionContext` is one-context-per-concern; components consume `useEditionContext()`/custom hooks only; TanStack Query for the server state |
| type-flow | api/backend/frontend | must | ✅ PASSES — `EditionResponse` is a typed Pydantic schema (StrEnum edition, `list[str]` features, no `Any`); strategy seam deliberately avoids generic untyped payloads; TS types generated |
| auth-strategy | backend/frontend/api | must | ✅ PASSES — WS1 strengthens the "resource queries must filter to prevent IDOR" rule at account level. `GET /api/v1/meta/edition` is deliberately unauthenticated (deployment flavor only, no tenant data — same class as `/api/health`); noted, not a violation |
| quality-gate | all | must | ✅ PASSES — full gate + migration round-trips required per workstream |
| timezone-strategy | backend | must | ➖ N/A |
| compliance-awareness | all | core philosophy | ✅ PASSES — WS1 closes an isolation gap (data minimization of exposure); 404 responses leak no cross-tenant existence; deferrals (per-tenant encryption keys → **P2** "must fix before paid users", managed-service DPA/ToS → P2) logged in `compliance-debt.md` per the register format |
| separation-of-concerns | all | core philosophy | ✅ PASSES — the entire spec is a boundary-drawing exercise; core/extension responsibilities are explicit |

No `❌ VIOLATION`. Gate **passes** → cleared for implementation.

## Handoff (2026-07-11 — superseded by the amendment handoff below)

Spec approved by all personas; standards gate green. Suggested next step:
`/glados:implement-feature` starting with **WS1 (tenancy hardening)** — it is
independently valuable and unblocks nothing else if it slips. WS5's LICENSE
file should land before any public promotion of the repo.

---

# Amendment — 2026-11-29 (provider tenancy)

## Why

- Setting up a real reseller account showed the original topology assumption
  was wrong: a household is a *client* inside one provider account with a
  single API credential, not an account with credentials of its own. The
  provider's own API examples, the absence of any client-side API surface,
  and the fact that a client's sub-account is named after the reseller's
  account all point the same way. Inference from consistent evidence, not a
  statement from the provider.
- A live spike on that account confirmed the single-account model end to end
  at the API level: a line assigned to a client, a number ordered and
  assigned in one call, and a caller-ID filter and time condition applied to
  it with the same calls the core uses today.
- A static audit of the core's provider calls (not executed) classified them:
  9 reference-data methods safe as-is; 14 safe once WS1's ownership rule
  holds; **7 call patterns that expose or over-read other households' data on
  a shared account**; 3 writes needing client parameters.
- The spike also hit five transient provider failures in one session,
  including an empty body on a successful number order.

## Decisions (user-confirmed, 2026-11-29)

- Work to the single-provider-account understanding (provisional until the
  provider confirms; spike supports it).
- One provider client per household, as the unit of scoping and cost.
- The self-hosted product stays multi-number.

## Decisions made in drafting (for user confirmation)

1. **Deployment credential is not copied into each household's row.** Rows
   are `delegated`: they name a resolver and carry the household's scope; the
   secret lives with the extension and rotates in one place.
2. **Tenancy is per deployment**, declared by the active provisioning
   strategy; mixed direct/delegated rows are unsupported.
3. **The whole-account diagnostic snapshot is refused (409) under shared
   tenancy**; an operator-level equivalent is extension work.
4. **The wizard's balance precheck moves into the strategy**
   (`authorize_purchase`), so a shared deployment's purchase policy is the
   extension's, and self-host behavior is unchanged.
5. **A number order is never retried automatically**; an unconfirmed order is
   a 503 the user can re-submit.
6. **The first contract-anchoring release tag moves from "after WS2" to
   "after WS6".**

## Session Log

- 2026-11-29 — `/glados:spec-feature` resumed on this feature (no `plan.md`;
  planning inputs were the reseller setup notes, spike results and call audit
  from this session). Amended `spec.md` and `requirements.md`; ran persona
  review + standards gate (below).

## Files modified

- [`spec.md`](spec.md) — intro (provider tenancy), WS1 (+ request-supplied
  identifier rule), WS3 (revised), WS4 (+ `provider_tenancy`, tenancy-gated
  UI), WS5 (+ two compliance-debt entries), WS6 (new), WS7 (new), contracts
  table, rollout, amendment log.
- [`requirements.md`](requirements.md) — current-state correction, gaps 6–7,
  success criteria 7–8, non-goals.
- `product-knowledge/PROJECT_STATUS.md` — hosted-service line and recent
  changes.

## Persona Review — Amendment

**Architect**: The amendment fits the existing shape: tenancy-specific
behavior lands in the provider-scoped repositories (which already own their
client and translate provider vocabulary), services and routers stay
provider-agnostic, and the client gains parameters without logic. No new
dependency. No schema migration — the credential union rides the existing
opaque blob, with un-tagged blobs read as `direct`. Found and folded in:
(1) `authorize_purchase` as first drafted had no way to read a balance
without the strategy reaching for a client — it now receives the
`BalanceRepository` protocol, keeping strategies in the service layer;
(2) `getResellerCDR` must pass through the existing UTC normalization, and
whether it shares `getCDR`'s "UTC + Eastern DST" behavior is unverified — the
spec now requires a controlled-call check before WS6 merges. Non-blocking
concerns, recorded in the spec as known limits: the unscopable
`getTimeConditions` read grows with the number of households; one credential
means deployment-wide rate limits. API contract: `get_voipms_client*` are
replaced by `get_voipms_access*` and every `VoipMs*Repository` constructor
changes — internal, but wide; land it as one mechanical commit ahead of the
behavior changes. **Approves.**

**Product Manager**: The "why" is concrete and evidenced rather than
speculative, and the self-host promise is protected by an explicit oracle
(existing suite unmodified, no scoping parameter ever sent by default). Scope
check: WS7 is not managed-service work — it is a reliability fix self-hosters
benefit from, correctly separated and independently shippable. Success
criteria 7 and 8 are testable as written. Watch items: (1) moving the release
tag to after WS6 delays the private repo's first milestone — accepted, since
a contract known to be incomplete is worse than a later one; (2) whether a
household on a shared deployment should *see* a balance at all is a pricing
question this spec rightly does not answer — it only makes the number shown
the household's own; (3) the 409 on the snapshot removes a support tool for
those households until the extension provides an operator equivalent.
**Approves.**

**QA**: Unhappy paths are specified where the risk is: unregistered resolver,
scope the provider rejects, kind/tenancy mismatch, request-supplied
sub-account owned by someone else, snapshot under shared tenancy (zero
provider calls asserted), and every indeterminate-write branch including a
failed read-back. Found and folded in — **a real isolation bug in the first
draft of WS7**: confirming a lost `orderDID` by "is the number present?"
would, on a shared account, let one household adopt a number belonging to
another, because the lookup sees every household's numbers. The read-back now
requires that no other account holds the DID and, when scoped, that it is
assigned to the line this session created; a test covers the cross-household
case. Remaining requirement accepted into the spec: the shared-tenancy
isolation suite must drive **every** router against a fake provider holding
both households' data, not a hand-picked subset — it is the acceptance bar
for WS6. Open item at review time, since resolved (see post-review correction): whether
voicemail listing can be filtered provider-side; the spec's fallback is
fail-closed (own mailboxes only). **Approves.**

Synthesis: no blocks. Three findings folded into `spec.md` during review
(strategy/balance layering, CDR timezone verification, `orderDID` read-back
ownership).

## Standards Gate Report (pre-implementation, amendment)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES — scoping decisions live in provider-scoped repositories; client additions are raw API coverage; strategies depend on a repository protocol, never a client; routers/services never read the scope |
| frontend-state-management | frontend | must | ✅ PASSES — tenancy-gated UI reads `provider_tenancy` via `useEditionContext()`; no new store |
| type-flow | api/backend/frontend | must | ✅ PASSES — credential kinds are a Pydantic discriminated union; `ProviderTenancy` is a `StrEnum`; `PurchaseRequest`, `VoipMsScope`, `DidFees` typed, money as strings; no `Any`; `EditionResponse.provider_tenancy` flows to generated TS |
| auth-strategy | backend/frontend/api | must | ✅ PASSES — strengthens the IDOR rule: closes the unchecked `account` parameter and makes provider-identifier ownership an explicit `must` |
| quality-gate | all | must | ✅ PASSES — full gate per workstream; existing suite is the dedicated-tenancy oracle |
| timezone-strategy | backend | must | ✅ PASSES — scoped call history goes through the existing UTC normalization; provider behavior to be verified by a controlled call before merge (stated in WS6) |
| compliance-awareness | all | core philosophy | ✅ PASSES — closes seven cross-household exposures; delegated rows store no secret; refusals leak no cross-tenant existence; two deferrals logged for `compliance-debt.md` (shared provider credential; unscoped time-condition read) |
| separation-of-concerns | all | core philosophy | ✅ PASSES — tenancy is declared once (strategy), resolved once (access object), applied in one layer (repositories) |

No `❌ VIOLATION`, no `⚠️ WARNING`. Gate **passes** → cleared for
implementation.

## Handoff

Amendment approved by all personas; standards gate green. Suggested next
step: `/glados:implement-feature`, starting with **WS1** (unchanged in scope
apart from the request-supplied identifier rule, and now the isolation
boundary rather than a hardening measure). **WS7** is independent and can run
alongside it. WS6 needs WS1 and WS3 first.

Before WS6 merges, `getResellerCDR` timestamp behavior must be checked
against a real shared provider account, not assumed.

**Post-review correction, 2026-11-29 (same session):** the voicemail question
was checked against the WSDL, the portal API reference and read-only live
calls. `getVoicemails client=` is honoured, but `createVoicemail` documents no
client parameter, so API-created mailboxes cannot be given a client owner.
WS6 now scopes the voicemail list by the account's own recorded mailboxes and
no longer sends `client` on `createVoicemail`. The same check found that
`getTimeConditions` and `getCallerIDFiltering` ignore an unknown `client`
parameter and return the whole account; WS6 records that an unsupported
filter fails open. Persona and gate verdicts are unaffected (the change
narrows to the fail-closed fallback QA had already required).

---

# Amendment — 2026-11-30 (provider portability)

## Why

A provider evaluation (held in the private repo) found that the realistic
alternatives to the current provider store no call rules: they ask the
application what to do as each call arrives. The decision taken was to stay on
VoIP.ms, which works today, and keep a later switch cheap.

## Decisions (user-confirmed, 2026-11-30)

1. Continue with VoIP.ms; it can be replaced later if need be.
2. The core must have an adapter pattern that lets another provider implement
   the same behaviors.

## Trace — what the core has today

- Contracts exist: `app/repositories/protocols.py` (ABCs), services take them
  by injection, VoIP.ms implementations under `app/repositories/voipms/`.
- Composition is hard-wired: five routers and `dependencies.py` construct
  `VoipMs*Repository` directly.
- `ParentalControlsProviderRepository` is filters / time conditions / routing
  strings; `services/parental_controls.py` composes `tc:`/`account:`/`vm:`
  strings, the weekday/weekend chain and the Eastern-time conversion.
- `WizardProviderRepository` passes `**params` and VoIP.ms order parameters;
  `services/wizard.py` imports concrete VoIP.ms classes.
- Name leaks: `protocols.py` imports `VoipMsError`; two `voipms_*` columns;
  two API fields; `VoipMs*` wire models in `app/models/`.

## Decisions made in drafting (for user confirmation)

1. **Two parts.** WS8a (registry, `get_provider`, leak clean-up, architecture
   test) lands before WS3 and WS6 so their code is written inside the adapter.
   WS8b (intent-level call policy and provisioning contracts, dual-adapter
   test suite) lands after the release tag, because extensions do not consume
   those contracts and it should not delay a deployment on the current
   provider. It must merge before any second adapter is started.
2. **Declarative call policy.** `CallPolicyRepository.apply(previous, desired,
   refs)` replaces the incremental filter/time-condition methods. Parity is
   held by characterization tests of the client-call sequence.
3. **Columns renamed** `voipms_filtering_id` / `voipms_tc_id` → `provider_ref`,
   folded into WS1's migration if WS1 has not merged.
4. **Old API fields kept one release** (`has_voipms_credentials`,
   `HealthResponse.voipms`) alongside the neutral ones.
5. **No second provider, no webhook endpoint, no UI rewording** in this spec.
   The proof of portability is an in-memory fake adapter in the test suite.
6. **Registry keyed by string**, so an extension can register a provider
   without a core enum change.

## Files modified

- `spec.md`: status and intro; WS4 (`provider_capabilities`); WS5 (one
  compliance-debt entry); WS6 (resolver returns an opaque mapping; access
  helpers adapter-private); WS8 (new); contracts table; standards note;
  rollout; amendment log.
- `requirements.md`: gap 8, success criterion 9.

## Persona Review — WS8 (2026-11-30)

Run as three independent reviews, each reading the spec and checking it
against the code. All three: **approves with required changes**. The required
changes are folded into `spec.md`; the "Decisions made in drafting" list above
is superseded where it conflicts (see "Changed by review").

**Architect**: WS8a's shape (adapter, registry, `get_provider`, architecture
test) is sound and every G1–G4 code citation checks out at `ce8cf90`. Required
and folded in: (1) no way to pick an adapter before a `provider_account` row
exists (wizard connect, `/health`), and no adapter path for the wizard status
label or WS3's stored-row verification → `Settings.provider`,
`check_connection`, `describe_connection`, `ping`; (2) the snapshot handler
had no route to a client through `BoundProvider`, and an import-level test
cannot allow-list one handler → `account_snapshot()` + `SnapshotCaptureError`,
no router on the allow-list; (3) 8b changes ABCs that 8a called semver-stable
→ adapter ABCs marked provisional; (4) `apply(previous, desired, refs)` cannot
reproduce today's calls: `sync_config`, same-value re-saves and
`set_schedules` act when the policy is unchanged, the contact label is
missing, and a separate voicemail step reorders enable. Also folded in:
`build_parental_controls_summary` moves to core (it is DB-only), three leaks
the draft missed, the `Provider`-typed signatures, `CredentialResolver` out of
`app/services/`, client ownership, the rename in its own revision, and
dropping `routers()` and the enforcement-mode capability as unused.

**Product Manager**: 8a is proportionate; 8b is rightly later but overclaimed.
Required and folded in: (1) the provisioning draft would have turned the
parent's billing-plan and server choices into adapter settings, breaking the
self-host promise → those stay request inputs; (2) parity must cover
provisioning, which spends money; (3) success criterion 9 mixed 8a and 8b,
could not be met at the tag, and said "enforces at call time" of a fake with
no endpoint → split into 9a/9b and reworded, with webhook and UI wording named
as remainders; (4) the split's risk was understated → Rollout item 7 now says
the spec is incomplete at the tag; (5) deprecated fields had no removal point
→ named. No private business detail found in the public spec. Cut as
speculative on PM advice: `prepaid_balance`, `display_name`, capabilities on
the edition endpoint, and `register_provider` as a promised contract.

**QA**: 8a is implementable; 8b's three acceptance mechanisms were not.
Required and folded in as constraints on 8b: (1) parity impossible with the
contract as typed (label, number format, no reconcile mode, sub-account
identity); (2) "persist refs then re-raise" contradicts today's
rollback-on-failure, pinned by existing tests, and was undefined for deletes
→ a per-operation failure table is required; (3) the dual-adapter suite is a
restructure, not a parametrization: router suites mock the service classes
and service suites carry about 200 VoIP.ms client assertions; (4) no
concurrency rule for two requests on one line; (5) the rename edge case was
mis-stated (atomic DDL does not cover old code on a new schema) → own
revision plus a deploy note the plan must confirm. 8a test list extended:
registry reset fixture, architecture-test self-test, zero-provider-call
assertion on the snapshot 409, deprecated-field agreement.

**Synthesis**: no persona blocks **WS8a** as revised. **WS8b is not cleared**:
it is kept in the spec as a direction with ten constraints and must go
through its own spec and review before implementation. The reviewers have not
re-read the revised text.

## Changed by review (supersedes drafting decisions above)

- Decision 2 (declarative `apply(previous, desired, refs)`): withdrawn as a
  design; direction only.
- Decision 3 (rename folded into WS1's migration): now its own revision.
- Decision 4 (old fields kept "one release"): kept through the first tag,
  removed in the following minor release.
- Decision 5: also no adapter `routers()` hook.
- Decision 6 (extensions may register providers): possible, not promised.

## Standards Gate Report (pre-implementation, WS8a)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES — removes every provider import from routers, services and the contracts file and enforces it by test. The standard's "adding a provider" steps and credentials paragraph are updated in the same change (string slug, registry). The "thin-command" exception is untouched until 8b |
| type-flow | api/backend/frontend | must | ✅ PASSES — `VerifiedConnection`, `ConnectionSummary`, `ProviderCapabilities` typed; raw credential input is `Mapping[str, str]`, not `Any`; two added response fields are mirrored in the hand-written TS types (CD-007 unchanged) |
| auth-strategy | backend/frontend/api | must | ✅ PASSES — `get_provider` is the single point carrying the ownership check; `/health` and `ping()` disclose reachability only |
| frontend-state-management | frontend | must | ✅ PASSES — field switch only, through existing hooks and context |
| timezone-strategy | backend | must | ✅ PASSES — 8a moves no time handling. ℹ️ 8b must keep the per-line timezone conversion intact when it moves into the adapter |
| quality-gate | all | must | ✅ PASSES — full gate; existing suite unchanged apart from the rename and wiring |
| compliance-awareness | all | core philosophy | ✅ PASSES — no new data stored; `describe_connection` returns the same label shown today, no secret; resolver output stays out of the database |
| separation-of-concerns | all | core philosophy | ✅ PASSES — this is the philosophy applied to composition |

No `❌ VIOLATION`, no `⚠️ WARNING`. Gate **passes for WS8a**. WS8b is not
gated: it has no implementable design yet.

## Handoff

`/glados:implement-feature` can start with **WS1** (WS7 alongside). **WS8a**
is cleared and sits after WS2, before WS3 and WS6. **WS8b** needs
`/glados:spec-feature` of its own after the release tag. The implementation
plan for 8a must confirm how migrations are applied on deploy before choosing
the single-step rename.

## Implementation kickoff — 2026-11-30 (user-confirmed)

- All twelve drafting decisions (2026-11-29 ×6, 2026-11-30 ×6, as amended by
  review) confirmed as written.
- Work stays on the local branch `feat/open-core-managed-service`; nothing is
  pushed, no tag or release is cut.
- No live provider calls during implementation; mocked tests only. Live
  checks (`getResellerCDR` timezone, a real call) remain open for the owner.
- WS5 legal and positioning text is drafted and marked for owner and legal
  review; no specific CLA text is adopted.
- Scope of this run: WS1 → WS7 → WS2 → WS8a → WS3 → WS6 → WS4 (+ WS5), up to
  the point the release tag would be cut; then a refined WS8b spec.


## Implementation — WS1

Tenancy hardening (spec "WS1", incl. "Request-supplied provider
identifiers"). Uncommitted on `feat/open-core-managed-service`.

**Added**
- `backend/alembic/versions/o5p6q7r8s9t0_account_scope_per_did_tables.py`
- `backend/tests/test_migration_tenancy.py` (6 tests)
- `backend/tests/test_tenancy_isolation.py` (12 tests)
- `product-knowledge/standards/extension-architecture.md` (WS1 rules only;
  later workstreams extend it)

**Modified**
- Models: `models/parental_controls.py` (`account_id` on the three per-DID
  tables), `models/wizard.py` (`PhoneNotOwnedError`; `Phone.billing_type`
  nullable)
- `repositories/parental_controls.py` (scoped by constructor `account_id`),
  `repositories/phone.py` (`get_by_sub_account`)
- `dependencies.py` (hard-fail, `require_owned_sub_account`), `main.py`
  (404 handler)
- Services: `parental_controls.py`, `contacts.py`, `diagnostics.py`,
  `snapshot.py`; routers: `parental_controls.py`, `diagnostics.py`, `cdr.py`
- `product-knowledge/standards/index.yml`, `tasks.md`

**Tests**: 793 passed before → 811 passed after (+18); 818 after review fixes. ruff check/format
clean. Frontend untouched. The migration was also run against a throwaway
PostgreSQL 16 container (round trip, multi-account abort, empty-DB head).

**Existing tests changed**
- `test_parental_controls_repository.py`, `test_parental_controls_service.py`,
  `test_contacts_service.py`: constructor call sites only (pass
  `TEST_ACCOUNT_ID`); no assertion or test body changed — the single-account
  oracle holds.
- `test_diagnostics_router.py::test_200_with_account_param`,
  `test_remediation_router.py::test_passes_account_param`: stub
  `require_owned_sub_account` — these sent an unchecked sub-account through a
  mock session, which WS1 now (intentionally) rejects.

**Judgement calls / deviations**
1. *Repository scoping via the constructor* (`ParentalControlsRepository(
   session, account_id)`), not an `account_id` argument on every method. Same
   SQL predicate on every query (by-id lookups included), no unscoped query can
   be written, and existing test bodies stay unchanged. Services take
   `account_id` likewise.
2. *`phone.billing_type` made nullable.* It is NOT NULL with no default and
   cannot be derived for legacy lines, so the spec's "never fabricate" and
   "keep legacy self-host working" conflicted. NULL means "not recorded" and
   marks backfilled rows for the downgrade. Nothing reads it after creation.
3. *`parental_controls.sub_account_id` → `phone.sub_account_name`.* That
   column holds the sub-account **name** (`100000_kid`), not the numeric id;
   `phone.sub_account_id` stays `""`. Other backfilled columns take the
   wizard's own model defaults (`status='provisioning'`, so the wizard's
   "existing phones" count is unchanged; `e911_configured=False`).
4. *Extra abort case:* a DID whose `phone` rows span two accounts aborts too
   (`phone.did` is not unique).
5. *Own-check extended to the registration-interval remediation endpoints*,
   which also pass a request-supplied `account` to the provider (the spec's
   "all present and future endpoints" rule). The frontend never sends
   `account`, so self-host UI behaviour is unchanged.
6. `DiagnosticsService` raises if given a session without `account_id`;
   `SnapshotService` builds no PC context without `account_id`.

### Review fixes (Architect/QA/PM persona review)

1. **Invitation migration (blocking defect).**
   `AccountRepository.migrate_account_resources` now moves `parental_controls`,
   `allowed_contact` and `phone_schedule` rows with the phones. Without this a
   sole member accepting an invitation left their controls under a deleted
   account, and re-enabling hit the global `unique(did)`. Tests:
   `test_account_repository.py::…::test_moves_per_did_parental_controls_rows`,
   `test_account_service.py::…::test_accept_keeps_moved_line_controls_readable`.
2. **Line adoption (self-host regression).** A DID that is in the household's
   own provider account but has no `phone` row (e.g. bought directly on
   voip.ms) used to show in the picker and then 404. Listing
   (`GET /api/v1/account/dids`) now goes through `LineDirectoryService`. A
   listed DID with no `phone` row in any account is adopted, using
   `PhoneRepository.create_adopted`: NULL `billing_type`, `provider_account_id`
   = the provider account whose credentials produced the listing,
   `sub_account_name` from `account:` routing else empty, status
   `provisioning`. A listed DID owned by another account is neither adopted
   nor listed. The provider repository only lists: a new `list_lines()`
   method returns the routed sub-account. **This relies on the listing being
   the household's own; WS6 must keep that true under shared tenancy**
   (scoped `getDIDsInfo client=`). A WS6 task records this. Tests: adopt on
   list, other account's DID not adopted or listed, idempotent listing,
   `list_lines` routing mapping.
   - Adoption writes during a GET. Two concurrent first listings could each
     create a row, because `phone.did` has no unique constraint. This is
     accepted for now.
3. Spec WS1 "Edge cases" records both behaviours.

**Additional existing test changed**: `test_account_router.py`. The fixture
now uses a real in-memory SQLite session and stubs
`get_voipms_provider_account_id`, because listing now reconciles ownership in
the DB. `TestListDIDs::test_200` sets `did_obj.routing`, which the repository
now reads.

**Non-blocking note**: DIDs present only in `allowed_contact` /
`phone_schedule` (no `parental_controls` row) get `account_id` from the
migration but no `phone` row. They are unreachable through the API anyway:
the service raises NotConfigured without a controls row.

**Tests after review fixes**: 811 → 818 passed.

### Persona review — WS1 code (2026-11-30)

Architect, QA, PM (one reviewer, three personas, read against the diff): all
**approved with required changes**. Required and fixed before commit:
(1) invitation acceptance moved `phone` rows but orphaned the per-DID
controls under the deleted account (Architect, verified; regression tests
added); (2) a DID in the household's own provider account with no `phone` row
would show in the picker but 404 everywhere, with no wizard path to adopt it
(PM) — such DIDs are now adopted on listing, and another account's DIDs are
hidden; (3) both recorded in spec WS1 edge cases. Fixes checked by the
orchestrator: gate green, 818 passed.

## Implementation — WS7

Provider write reliability (spec "WS7"; requirements gap 7, success
criterion 8). Uncommitted on `feat/open-core-managed-service`, on top of WS1
(`2a1ba80`). No live provider calls; all tests fake the provider.

**Added**
- `backend/app/repositories/voipms/write_reliability.py` — the policy
  helpers: `create_confirmed` (create → indeterminate → read back → adopt, or
  one retry if absent, then `ProviderWriteUnconfirmedError`),
  `retry_once_if_indeterminate` (idempotent writes), `read_back_or_unconfirmed`
- `backend/tests/test_provider_write_reliability.py` (34 tests)

**Modified**
- `clients/voipms.py`: `VoipMsIndeterminateError(VoipMsError)` with an
  `IndeterminateReason` (`StrEnum`) for post-send timeout, connection lost,
  empty body, non-JSON body, HTTP 5xx; `is_provider_timeout()`. 4xx and
  non-success JSON remain `VoipMsError`. Messages stay credential-free
  (`from None`).
- `repositories/protocols.py`: `ProviderWriteUnconfirmedError` (provider-
  agnostic, not a `ProviderLookupError`); `WizardProviderRepository.order_did`
  returns `DIDOrderResult`; new `find_did`. `classify_provider_error` treats an
  indeterminate timeout as `"timeout"`.
- `models/wizard.py`: `ProvisionedDID`, `DIDOrderResult`.
- `repositories/voipms/wizard.py`: `orderDID` never retried; indeterminate →
  `getDIDsInfo did=` read-back; `createSubAccount` read-back via
  `getSubAccounts`; `setSubAccount`/`delSubAccount` retried once.
- `repositories/voipms/parental_controls.py`: `setCallerIDFiltering` and
  `setTimeCondition` creates confirmed by read-back; `setDIDRouting`,
  `setSubAccount`, filter/TC deletes retried once.
  `repositories/voipms/remediation.py`: `setSubAccount` retried once.
- `repositories/wizard.py`: `set_pending_did_order` (`step_data` key
  `pending_did_order`).
- `services/wizard.py` (`purchase_number`, `_assert_did_adoptable`): see
  below. `main.py`: app-level 503 handler.
- Timeout classification kept for the new error: `repositories/voipms/cdr.py`,
  `repositories/voipms/snapshot.py`, `services/snapshot.py` (read retry),
  `routers/diagnostics.py` (snapshot SSE).
- `tasks.md` (WS7 checklist; WS6 line for the scoped read-back check).

**Tests**: 818 passed before → 854 after (+36: 34 in the new file, plus one
each in `test_snapshot_service.py` and `test_snapshot_router.py` for the
reclassified timeout). ruff check/format clean. Frontend untouched: the 503
carries a `detail` string, which the number step already shows.

**Existing tests changed**: none. Two existing files got one new test each;
no existing test body or assertion was edited.

**Judgement calls / deviations**
1. *Pre-send failures unchanged.* `ConnectTimeout`/`PoolTimeout`/`ConnectError`
   still propagate as raw httpx errors (the request never left), so their
   existing classification ("timeout"/"unreachable") is unchanged. Only
   post-send `ReadTimeout`/`WriteTimeout`, `ReadError`/`WriteError`/
   `RemoteProtocolError` become indeterminate.
2. *5xx keeps `status="http_error"`* (and the same message) so callers and
   tests keyed on it are unaffected; the indeterminacy is the subclass +
   `reason`.
3. *Pending-order marker.* "Re-submission performs the read-back first"
   needs to know an order was unconfirmed, so the session's `step_data`
   records `pending_did_order` on `ProviderWriteUnconfirmedError` (committed
   before re-raising). The next submission reads back the **pending** number
   before the balance check and before ordering; if it is present it is
   adopted even when the user now asked for a different number (a bought
   number is always recorded; buying a second would spend money). If absent
   the marker is cleared and the normal order runs.
4. *Cross-household gate on every read-back confirmation* (late or
   immediate): adopt only if no `phone` row for the DID exists under another
   `account_id`; otherwise `DIDNotAvailableError` (existing 409 "taken" path)
   and the marker is cleared. The WS6 scoped check (assignment = this
   session's sub-account) is a single commented hook in
   `WizardService._assert_did_adoptable`; tracked under WS6 in `tasks.md`.
   `ProvisionedDID.routed_sub_account` already carries the input it needs.
5. *Existing own row reused.* If this household already has a `phone` row for
   the DID (e.g. WS1 line-listing adoption ran while the order was
   unconfirmed) the purchase completes that row instead of duplicating it.
6. *Read-back "absent" is only a definite answer*: success without the DID,
   or `no_did`/`invalid_did` (`getDIDsInfo`), `no_account` (`getSubAccounts`),
   `no_filter`/`no_timecondition` (already handled by the client). Any other
   read failure is "unknown" → `ProviderWriteUnconfirmedError` → 503.
7. *Sub-account read-back lists all sub-accounts and matches the
   `<main>_<username>` suffix* rather than `getSubAccounts account=<username>`
   as the spec table says: the create takes the bare username and the
   repository does not know the main-account prefix, so a filtered call with
   the bare name could miss a real create and cause a duplicate. Two matches
   → unconfirmed (never guess). WS6 must scope this read-back.
8. *Time-condition read-back matches name **and** every value sent*
   (routing, hours/minutes compared numerically, weekdays), not name alone,
   so a stale same-named condition (e.g. from another environment sharing the
   account) is never adopted in place of a create that did not apply; more
   than one match → unconfirmed. Names compare against the provider's
   15-character truncation.
9. *Indeterminate on an idempotent write's retry* propagates as before (a
   `VoipMsError`, translated to the existing 502/504 paths), not as the 503.
   Known limitation: if a delete's first attempt applied, the retry may get a
   definite "not found" status (only `delTimeCondition` is already tolerant);
   that surfaces as the existing upstream error. Not observed in the spike;
   left for a follow-up if it appears.
10. `createVoicemail` (a create not in the spec table) and `e911Provision`
    are not retried or read back; their indeterminate outcomes surface
    through the existing error paths. Cancel at the number step is unchanged;
    a number bought by an unconfirmed order that is then cancelled is picked
    up by WS1's line-listing adoption.

### Review fixes (Architect / PM / QA)

1. **No adoption of a pre-existing object (Architect).** `createSubAccount`
   and `setTimeCondition` now list their ids *before* the create
   (`write_reliability.snapshot_ids`) and adopt only a read-back match whose
   id is new since then. Previously a lost `used_username` rejection could
   adopt another live line's sub-account and the wizard's follow-up
   `setSubAccount` would have reset its SIP password. If the pre-create
   listing fails, the create still runs, but an indeterminate outcome is
   never adopted (`ProviderWriteUnconfirmedError`, no retry). Time
   conditions get the same rule: an identical condition left by another
   environment sharing the account could be deleted by that environment
   later. Cost: one extra listing call per sub-account/time-condition
   create. **Filters are left as they were.** Adopting a pre-existing
   filter for the same caller ID on the same DID is exactly what the
   existing `used_filter` reconciliation already does when that rejection
   arrives (non-destructive reuse, the filter is not modified). A filter is
   keyed to a DID that this household owns (WS1), so another household
   cannot hold one.
2. **Tests (QA):** a same-named pre-existing sub-account is not adopted
   (falls through to `used_username` → new name, `setSubAccount` never
   called; alone → unconfirmed); a failed pre-create listing never adopts;
   an identical pre-existing time condition is not adopted (the retry
   creates a new one); a definite 4xx on each of the three creates triggers
   no read-back.
3. **Read-side classification restored (QA).** A dropped connection after
   send (`IndeterminateReason.CONNECTION_LOST`) is still indeterminate for
   writes. Reads classify it as before WS7: `"unreachable"`
   (`classify_provider_error`, the CDR classifier), the snapshot SSE
   message "Unable to reach phone service", and the snapshot collection
   error "Network error while contacting phone service". Snapshot
   `_friendly_error` never returns raw exception text for indeterminate
   outcomes (5xx → "Phone service returned a server error", empty/non-JSON
   body → "Phone service returned an unreadable response"). Plain
   `VoipMsError` keeps its previous text.
4. **Purchase-specific signalling (PM).**
   - New `NumberOrderUnconfirmedError(ProviderWriteUnconfirmedError)`,
     raised by `order_did` and `find_did`, maps to a 503 that says "We
     couldn't confirm your number purchase. Try again — we'll check first
     and won't buy it twice." Other unconfirmed writes keep the generic
     503.
   - `PurchaseNumberResponse.adopted_earlier_order` (default `false`) is
     true when a re-submission recorded the earlier order's number instead
     of the one just picked. `did`/`display_number` are then the adopted
     number, and `step_data.did_purchase.adopted_earlier_order` records it.
     The key is only added when true, so the normal path's step data is
     unchanged.
   - Frontend: the number step never shows the purchase result. It
     invalidates the wizard status and moves on, and later steps read the
     number from server state (`step_data.did_purchase.did`, the phone
     row), which already holds the adopted number. So the only frontend
     change is the type: `src/api/generated/models/PurchaseNumberResponse.ts`
     (regenerated with orval from the current OpenAPI spec; the rest of the
     generated client was already in sync) and `src/types/wizard.ts`. An
     on-screen notice for adoption is a possible follow-up.
5. **Documented, non-blocking.**
   - `create_confirmed` retries once after an empty read-back. If the
     provider's listing lags a create that did apply, the retry can create a
     duplicate. For time conditions that is an unreferenced orphan (routing
     uses the adopted/returned id). For sub-accounts the retry would most
     likely be rejected as `used_username` → the service picks a new name,
     leaving an orphan sub-account. Both need manual cleanup and were not
     observed in the spike.
   - A delete retried after an indeterminate first attempt that did apply
     may get a definite "not found". Only `delTimeCondition` tolerates that
     today; the others surface the existing upstream error.

**Tests after review fixes**: backend 854 → 873 passed (+19; 18 in
`test_provider_write_reliability.py`, now 52 tests, and one in
`test_snapshot_router.py`). Frontend gate run: prettier, eslint and `tsc -b`
clean; vitest 260 passed (40 files). No existing test changed.

### Persona review — WS7 code (2026-11-30)

Architect, QA, PM: all **approved with required changes**, fixed before
commit: (1) an indeterminate sub-account create could adopt a pre-existing
same-named sub-account and reset its SIP password — adoption now requires an
id that is new since a pre-create listing (also for time conditions);
(2) tests for that and for definite 4xx skipping read-back; (3) read-side
connection-lost classification restored ("unreachable", no raw exception
text); (4) purchase-specific 503 message and an `adopted_earlier_order` flag.
Verified `orderDID` is never retried on any path (call-count tests). Gate
green: backend 873 passed, frontend 260 passed.

## Implementation — WS2

App factory + extension protocol (spec "WS2"). Uncommitted on
`feat/open-core-managed-service`, on top of WS7 (`7a775bd`).

**Added**
- `backend/app/extensions.py`: the `HowdyBoxExtension` protocol
  (`runtime_checkable`), `ExtensionLoadError`, `validate_extensions`,
  `load_extensions(names)`, `load_configured_extensions(settings=None)`, and
  `ENTRY_POINT_GROUP = "howdybox.extensions"`.
- `backend/app/migrations.py`: `core_script_location()` finds core's Alembic
  directory in a source checkout (`backend/alembic`) or an install
  (`app/alembic`).
- `backend/tests/test_extensions.py` (28 tests) and
  `backend/tests/test_packaging.py` (4 tests).

**Modified**
- `app/main.py`: `create_app(extensions=())`. Exception handlers are now
  module-level functions registered inside the factory. The order is the same
  as before: handlers, CORS, CSRF, Session, routers. Extensions come after
  that. Then `app = create_app(load_configured_extensions())`.
- `app/config.py`: `enabled_extensions: Annotated[list[str], NoDecode]`
  (env `ENABLED_EXTENSIONS`, comma-separated or JSON list, default `[]`).
- `app/__init__.py`: `__version__ = "0.1.0"` (one source for FastAPI's
  `version` and the hatch dynamic version).
- `backend/pyproject.toml`: `[build-system]` hatchling, `dynamic = ["version"]`,
  runtime `dependencies` (the same as `requirements.txt`), wheel
  `packages = ["app"]`, `force-include` `alembic` → `app/alembic`, sdist
  include list.
- `backend/requirements.txt`: `pydantic-settings>=2.7.0` (was `>=2.0.0`).
- `product-knowledge/standards/extension-architecture.md`: added sections for
  the extension protocol and gating, the database contract and packaging,
  plus an example and reference files.
- `tasks.md`.

**Tests**: 873 passed before, 905 after (+32). ruff check and format are
clean. Frontend untouched. `uvicorn app.main:app` was started from `backend/`
and served `/openapi.json` with a 200.

**Packaging verification**: run in a throwaway venv in the session
scratchpad, not the project venv. `pip install ./backend` built and installed
`howdybox-backend 0.1.0`. The wheel contains `app/alembic/**`, with no
`__pycache__` and no tests. From the installed package (`python -I`, outside
the repo), `create_app` loaded with `extensions == ()`.
`core_script_location()` pointed at `site-packages/app/alembic`, and
`alembic upgrade head` on a SQLite file reached `o5p6q7r8s9t0`. A throwaway
`demo-ext` package with a `howdybox.extensions` entry point served its route
with `ENABLED_EXTENSIONS=demo`, and `ENABLED_EXTENSIONS=nonexistent` raised
`ExtensionLoadError` at import. pip fetched hatchling from the index, so the
network was available.

**Existing tests changed**: none. The suite imports `app.main.app`, which is
now `create_app()` output. A new test asserts that it has no extensions and
the same OpenAPI paths and methods as a fresh `create_app()`.

**Judgement calls / deviations**
1. *Dependency floor raised*: `pydantic-settings>=2.7.0`, for `NoDecode`.
   Without it, `ENABLED_EXTENSIONS=nonexistent`, the spec's own example,
   would fail as a JSON parse error rather than a clear unknown-extension
   error. The installed version is 2.16. A JSON list is still accepted. No
   other dependency changed; the `sqlmodel<0.0.45` pin is kept.
2. *`register(app)` signature kept exactly as specified*, with no
   registration-context object. Later registries (WS8a `register_provider`,
   WS3 `register_strategy`, WS4 edition contributions) are module-level
   functions that an extension calls from `register()`, as the spec describes.
   A context argument would have changed the stated contract.
3. *Entry-point semantics, which the spec leaves open*: the value is a
   zero-argument factory (usually the class), and the entry-point name must
   equal `ext.name`. Two distributions that provide the same name fail
   startup, as does an import error. The error names the exception type only,
   with the cause chained, so a path or secret in the message is never
   echoed.
4. *Slug validation* (`^[a-z][a-z0-9_]{0,31}$`) and duplicate rejection in
   `create_app`. The slug becomes a table prefix and
   `alembic_version_<slug>`, so it must be a safe SQL identifier.
5. *Migrations are force-included, not moved.* `backend/alembic/` stays where
   it is, so `alembic.ini`, the Dockerfile, Railway's `preDeployCommand`,
   Compose and the existing migration tests are untouched. Only the wheel maps
   it to `app/alembic`. `core_script_location()` hides the difference.
6. *Drift guard*: `requirements.txt` remains the Docker install source, and a
   test fails if it and `[project].dependencies` diverge. The test uses
   `packaging`, which is a transitive dependency of pytest.
7. *FastAPI 0.165 keeps included routers as `_IncludedRouter` entries in
   `app.routes`.* Route-order assertions therefore use the OpenAPI path order.
8. The standard also records that extension tables must stay out of core
   autogenerate (own `MetaData` or an `include_object` filter). This is a
   practical consequence of the shared `SQLModel.metadata` that the spec did
   not state.

**Not done**: no Docker image build (the Dockerfile is unchanged, and the
only requirements change is the floor raise). The `v1.x` contract tag is
deferred to after WS6, per the spec's rollout.

### Persona review — WS2 code (2026-11-30)

Architect, QA, PM: all **approve**, no required changes. Wheel build,
installed `alembic upgrade head`, and entry-point gating independently
re-checked by the reviewer. Non-blocking notes applied by the orchestrator:
`packaging` declared in `requirements-dev.txt`; a comment in `create_app`
marking where start-up registry checks go (after the extension loop), with a
task under WS8a and WS3; three author pitfalls added to the
extension-architecture standard. Gate: backend 905 passed.

## Implementation — WS8a

Provider adapter composition (spec "WS8a", G1 + G4; requirements gap 8,
success criterion 9a). Uncommitted on `feat/open-core-managed-service`, on top
of WS2 (`f23da8c`). No live provider calls; WS8b not started.

**Added**
- `backend/app/providers/base.py` — `ProviderCapabilities`,
  `VerifiedConnection`, `ConnectionSummary`, `AccountSnapshotSource`,
  `BoundProvider`, `ProviderAdapter` (marked provisional),
  `ProviderAccessUnavailableError` (→ 503), `CapabilityUnavailableError`
  (→ 409), `SnapshotCaptureError`.
- `backend/app/providers/registry.py` — composition root: `PROVIDERS`,
  `register_provider`, `get_adapter`, `check_provider_configuration`,
  built-in registration, `reset_registry` (tests).
- `backend/app/repositories/voipms/adapter.py` (`VoipMsAdapter`,
  `VoipMsBoundProvider`), `errors.py` (`classify_provider_error`),
  `snapshot_source.py` (`VoipMsSnapshotSource`), `models/` (wire models from
  `app/models/{balance,cdr,diagnostics,parental_controls,voipms_wizard}.py`).
- `backend/alembic/versions/p6q7r8s9t0u1_provider_ref_expand.py`.
- Tests: `test_architecture.py` (10) + `fixtures/architecture/forbidden_imports.py`,
  `test_provider_adapter.py` (25), `test_migration_provider_ref.py` (3),
  `test_provider_neutral_api.py` (10), helper `provider_fakes.py`.

**Modified**
- `dependencies.py`: `get_provider` replaces `get_voipms_client`,
  `get_voipms_client_for_phone`, `get_voipms_provider_account_id` (removed).
- `config.py` (`provider`), `main.py` (503/409 handlers; start-up check after
  the extension loop).
- Routers: balance, cdr, diagnostics, parental_controls, wizard, health.
- Services: wizard (adapter for connect/status label), diagnostics (summary
  moved in; routing kind), snapshot (`owns_client`), auth
  (`has_provider_connection`, `Settings.provider`).
- Models: provider (`str` slug), diagnostics (`RoutingTargetKind`,
  `LineDiagnostics.routing_target_kind`), parental_controls (`provider_ref`
  + mirror), user / health (new fields, deprecated aliases).
- Repositories: all VoIP.ms translators take `owns_client`; protocols imports
  no provider module; provider_account typed `str`; credentials `to_payload`.
- Frontend: generated `UserResponse.ts` / `HealthResponse.ts` (orval run
  against a dumped OpenAPI into scratch; only these two differed), `AuthUser`,
  readers in `Dashboard`, `CallLog`, `Diagnostic`, `ParentalControls`.
- Standards: `backend-layered-architecture.md` (intent/mechanism rule,
  adapter + composition, enforced import rule, wire models, adding a
  provider), `extension-architecture.md` (get_provider, adapters section,
  examples). `tasks.md`.

**Counts**: backend 905 → 953 passed (+48). Frontend 260 → 260 (40 files).
ruff check/format, prettier, eslint, `tsc -b` clean. Autogenerate comparison
at head shows no model/schema drift for the touched tables.

**Deploy-migration conclusion (spec "Deploy note")**
- *Self-host Compose*: the backend's `command` is `alembic upgrade head &&
  uvicorn …` in the same container; `docker compose up` stops the old
  container first → stop → migrate → start. No window.
- *Hosted (Railway)*: `backend/railway.toml` runs `preDeployCommand =
  "alembic upgrade head"` in a separate container after build, and the
  previous deployment keeps serving until the new one passes
  `healthcheckPath = "/api/health"` (no volume, so zero-downtime overlap
  applies; `Dockerfile` CMD runs only uvicorn). Old code therefore serves
  against the migrated schema for the start-up/health-check window. **It
  rolls**, so the single-step rename was not used.
- *Implemented*: the spec's safe path, split into expand / switch / contract.
  This release is **expand**: revision `p6q7r8s9t0u1` adds `provider_ref`
  (`server_default ''`, so the previous release's inserts still work) and
  copies; the code's attribute is `provider_ref` everywhere but is still
  stored in the legacy column (the one the previous release writes during the
  window) and an ORM listener mirrors every write into the new column. Switch
  and contract are tracked as follow-up releases in `tasks.md` (each a
  separate hosted deploy; a self-hoster may take both at once).

**Existing tests changed** (no assertion changed except for the renamed
column; everything else is wiring)
- Router suites `test_{balance,cdr,diagnostics,parental_controls,remediation,
  snapshot}_router.py`, `test_account_router.py`, `test_exception_handlers.py`:
  the autouse fixture / patch target is `get_provider` (via
  `patch_get_provider`) instead of `get_voipms_client*`.
- `test_snapshot_router.py`: capture tests patch `SnapshotService` where the
  VoIP.ms snapshot source builds it (`app.repositories.voipms.snapshot_source`).
- `test_health.py`: httpx patched at `app.repositories.voipms.adapter`.
- `test_tenancy_isolation.py`: `VoipMsClient` patched at the adapter (the
  WS1 suite re-pointed at `get_provider`).
- `test_wizard_service.py`, `test_provider_write_reliability.py`:
  `WizardService(..., adapter=VoipMsAdapter())`; `classify_provider_error`
  imported from `voipms.errors`.
- `test_auth_router.py`: `UserResponse(...)` gets `has_provider_connection`.
- `test_diagnostics_service.py`: `_line` helper sets `routing_target_kind`
  (the repository's job now); mock attributes renamed.
- `test_diagnostics_repository.py`, `test_schedule_timezone.py`: import the
  summary helpers from `app.services.diagnostics`; renamed kwargs.
- `test_parental_controls_repository.py` (2 asserts),
  `test_snapshot_pc_anomalies.py` (18 keys): renamed column / context key.
- `test_migration_tenancy.py`: upgrades to head before the ORM reads (the
  models now map `provider_ref`); assertions unchanged.
- Wire-model import paths in 12 test files.
- Frontend fixtures (7 test files) add `has_provider_connection` /
  `provider` beside the old fields.

**Judgement calls / deviations**
1. Rename split (above) instead of one revision with a rename.
2. `VerifiedConnection.credential_payload` is the plaintext JSON
   (`repr=False`); the service encrypts it without reading it.
   `provider_native_id` stays `""` for VoIP.ms (unchanged stored row).
3. `WizardService` takes a required keyword `adapter` (3 test constructors);
   services do not import the registry. The wizard router builds one
   `BoundProvider` lazily per request and closes it after the service.
4. Snapshot: `VoipMsSnapshotSource` (in the VoIP.ms package) wraps
   `SnapshotService` with `owns_client=False`; that upward import is inside
   the snapshot exemption. The router no longer imports httpx or VoIP.ms
   errors.
5. Deprecated fields use `json_schema_extra={"deprecated": True}` (OpenAPI
   flag without runtime warnings); a model validator rejects disagreement.
6. `routing_target_kind` is on `LineDiagnostics`, not on `DIDRoutingInfo`,
   so the diagnostics API response is unchanged.
7. The architecture test scans all of `app/providers/` (stricter than
   `base.py`), discovers provider packages as sub-packages of
   `app/repositories/` plus `app.clients`, and fails on a stale allow-list
   entry so the list can only shrink.
8. SHARED-tenancy start-up check deferred to WS3 (no strategy yet);
   `check_connection` handles direct rows only (delegated in WS6). Tasks added.
9. The 503 for an unknown stored slug has a generic detail; the slug is logged.
10. DB repository method names (`update_contact_filtering_id`,
    `update_schedule_tc_id`) kept to limit churn; candidates for 8b.
11. `get_provider` treats an empty `did` like none (as the old `if did`).

**Learnings for WS8b**
- *Wizard contract*: `WizardService` still gets a `provider_factory` called
  several times per request; 8b should inject the provisioning repository
  (or `BoundProvider`) directly. `connect_account(api_username, api_password)`
  and `ConnectAccountRequest` are VoIP.ms-shaped — the adapter takes a
  `Mapping[str, str]`, but the API/service signature needs a neutral credential
  input. `_generate_password` encodes VoIP.ms complexity rules, purchase
  hard-codes `monthly_cost = "0.85"`, `get_server_ip` exists for VoIP.ms IP
  whitelisting, `_PROVIDER_FAILURES` lists VoIP.ms-flavoured domain errors
  (`IpNotWhitelistedError`), and the wizard router's error copy names VoIP.ms.
  E911 still passes `**addr: str`.
- *Parental controls*: provider identifiers persist in core columns beyond
  `provider_ref`: `parental_controls.sub_account_id` (holds the sub-account
  *name*) and `voicemail_id`. 8b's "line handle" constraint should decide
  where those live, and any column change needs the same expand/contract
  sequence as `provider_ref` (Railway rolls).
- The snapshot anomaly checks (`_check_routing_config_drift`) rebuild the
  expected `tc:`/`account:`/`vm:` routing and the weekday-first chain from
  `pc_context`; they must move with the call-policy mechanism (same package,
  so no layering problem, but the policy must feed them).
- `DIDRoutingInfo.routing_target` still sends the raw VoIP.ms routing string
  to the frontend; the new `routing_target_kind` could replace it in the API.
  `RoutingMode.FILTERED_ONLY` is a VoIP.ms heuristic (vm routing + contacts).
- `RemediationService.sync_parental_controls` builds a
  `ParentalControlsService` — the natural caller of 8b's `reconcile`.
- Router suites mock the service classes, so they only prove wiring; the
  behaviour oracle is the service suites' client assertions (confirms 8b
  constraint 7). The new `tests/provider_fakes.py` and `FakeAdapter` in
  `test_provider_adapter.py` are a starting point for the dual-adapter suite.
- Once every repository is obtained through `BoundProvider`, the ABCs'
  `close()` can go (today only `from_credentials` and tests own clients).
- A provider without `account_snapshot` gets a 409 from the snapshot
  endpoint; the frontend opens it with `EventSource` (`useSnapshot.ts`), which
  cannot read a non-200 body, so it would show "Connection lost during
  diagnostic capture" instead of the 409 detail. Unreachable today (VoIP.ms
  has the capability); WS6's scoped access will make it reachable.

### Persona review — WS8a code (2026-11-30)

Architect approves with one required (documentation) change; QA and PM
approve. Reviewer verified: no provider imports outside the allow-list; WS1
ownership 404 preserved on every path; one client per request, closed once,
including the SSE snapshot stream (checked with a throwaway test); ORM mirror
listener correct for inserts/updates; only the renamed-column assertions
changed. Applied by the orchestrator: the switch release must **reverse** the
mirror (new → legacy) rather than unmap the legacy column, since the expand
release still serves during the switch window; Core `update()` warning in the
model comment; registry-reset fixture moved to `conftest.py`; snapshot-page
409 handling carried as a WS6 task.

## Implementation — WS3

Pluggable provisioning strategy (spec "WS3"). Uncommitted on
`feat/open-core-managed-service`, on top of WS8a (`74d77d2`). No live provider
calls; frontend untouched.

**Added**
- `backend/app/models/provisioning.py` — `ProviderTenancy` (StrEnum),
  `PurchaseRequest` (`did`, `billing_type`, `monthly_cost: str`,
  `setup_cost: str`), `PurchaseNotAuthorizedError` (→ 402),
  `ProviderAccountNotOwnedError` (→ 404).
- `backend/app/services/provisioning.py` — `ProvisioningStrategy` protocol,
  `PROVISIONING_REGISTRY`, `register_strategy` (duplicate raises),
  `get_strategy`, `active_strategy`, `check_provisioning_configuration`,
  `reset_strategies` (tests), `ByoCredentialsStrategy` (`DEDICATED`, holds
  the moved balance precheck), `BYO_CREDENTIALS_SLUG`.
- `backend/tests/test_provisioning_strategy.py` (32 tests).

**Modified**
- `app/config.py`: `provisioning_strategy` (env `PROVISIONING_STRATEGY`,
  default `byo_credentials`).
- `app/services/wizard.py`: `purchase_number` calls
  `strategy.authorize_purchase(...)` where the inline balance check was;
  `complete_account_connection`; optional `strategy=` constructor keyword
  (default: the active strategy); `_ProvisioningBalance`.
- `app/routers/wizard.py`: `connect-account` and `/continue` → 409 under a
  non-BYO strategy (checked before body validation and before any service is
  built).
- `app/main.py`: 404 / 402 app-level handlers; start-up runs
  `check_provisioning_configuration` then
  `check_provider_configuration(settings.provider, strategy.provider_tenancy)`
  after the extension loop.
- `app/providers/registry.py`: `check_provider_configuration` takes the
  tenancy; `SHARED` requires `capabilities.shared_tenancy`.
- `tests/conftest.py`: autouse `reset_strategies` fixture.
- `tests/test_provider_adapter.py`: 3 tenancy start-up tests (added, none
  changed).
- `product-knowledge/standards/extension-architecture.md`: "Provisioning
  strategy (WS3)" section, example, reference files.
- `tasks.md` (WS3 ticked; WS6 delegated-row task; WS4 tenancy note).

**Counts**: backend 953 → 988 passed (+35), also green with
`-p no:randomly`. ruff check / format clean. Frontend not touched (the veto's
string `detail` is already handled by `api/client.ts`).

**Existing tests changed**: none. The existing wizard suite passes
unmodified. There was no existing test of the insufficient-balance path, so
WS3 adds characterisation tests (raw balance string in the error, unparseable
→ 402, a credential failure on the balance read stays a 401, the 402 body
shape) to pin today's behaviour.

**Judgement calls / deviations**
1. *Balance precheck kept byte-identical.* The BYO strategy reads the balance
   through a `BalanceRepository`, as the spec requires. The wizard does not
   pass `BoundProvider.balance()` (`VoipMsBalanceRepository`), because that
   repository formats the balance to two decimals, raises on an unparseable
   value and maps a credential error to a generic lookup error. Each of those
   would change self-host behaviour (402 message text, 402 → 500, 401 → 502).
   Instead, the wizard wraps its own provisioning access in
   `_ProvisioningBalance`, which keeps the same call, the same error
   translation and the raw string. It reads only `current_balance`. The call
   counters are reported as zero, as documented in the class. Under WS6 the
   provisioning access is scoped too, so the protocol's "already
   tenancy-scoped" promise holds.
2. *`ProviderTenancy` lives in `app/models/provisioning.py`* (re-imported by
   the services module) rather than in `app/services/provisioning.py` as the
   spec sketch shows. This is so `app/providers/registry.py` (the tenancy
   check) and WS4's `EditionResponse` can use it without importing upward
   into services.
3. *Registration*: `ByoCredentialsStrategy` is registered at import of
   `app.services.provisioning`. `app.services.wizard` imports that module, so
   the spec's "at import of `app.services.wizard`" holds transitively. Keeping
   it in the registry module lets `reset_strategies()` restore it without a
   circular import.
4. *`WizardService(strategy=None)`* defaults to `active_strategy()`, read per
   construction (per request). Existing constructors needed no change.
5. *Fees in `PurchaseRequest`*: `monthly_cost="0.85"` (today's hard-coded
   value, now `MONTHLY_COST`) and `setup_cost="0.00"`. Real per-number fees
   are WS6 (`DidFees`) or WS8b territory.
6. *`complete_account_connection`* advances exactly like `connect_account`:
   set the current step to `account_connection`, advance, then move to the
   next step. It does not record a balance in `step_data`, because a shared
   balance is the operator's. A row whose `provider` is not the deployment's
   adapter is `ProviderAccessUnavailableError` (→ 503). This stands in for
   the spec's "unregistered resolver → 503" until WS6 adds delegated rows
   (task added under WS6). Own-check failures (foreign **or** non-existent
   id) are the same 404 and make no provider call.
7. *Error mapping is app-level* (`PurchaseNotAuthorizedError` → 402 with the
   generic detail "This number purchase is not available right now.";
   `ProviderAccountNotOwnedError` → 404 "Provider account not found"). This
   means an extension's own endpoint gets the mapping too. `NoActiveSessionError`
   was **not** given a global handler, because existing endpoints map it with
   different texts and an uncaught case would silently turn from 500 into
   404. Extension endpoints map it themselves (documented in the standard and
   shown in the test extension).
8. *The 409 check runs before the 400 body check* on `connect-account`, so a
   non-BYO deployment never hints at the credential form.
9. *`authorize_purchase` runs only when an order will actually be placed.*
   When a pending unconfirmed order is resolved by read-back, there is no new
   purchase, so there is nothing to authorise. This matches where the balance
   check used to sit.

**Not done**: delegated-row verification and its 503 test (WS6, task
added); `EditionResponse.provider_tenancy` (WS4, task added).

**Learnings for WS8b**
- The composition an extension needs to call `complete_account_connection`
  is the wizard router's `wizard_service(session)` context manager (service,
  adapter, lazy `BoundProvider`, and error mapping). Extensions importing a
  router module is awkward. 8b should expose a public, non-HTTP way to build
  the wizard service (or move the error mapping to app-level handlers) as
  part of the provisioning contract.
- The strategy receives `_ProvisioningBalance` because the wizard's
  provisioning repository and `BalanceRepository` translate errors and format
  money differently. 8b should unify the balance read (one domain error
  vocabulary, the raw-vs-formatted decision made once) so the wizard can pass
  `BoundProvider.balance()` directly.
- `PurchaseRequest` fees are placeholders (`0.85` / `0.00`). The intent-level
  provisioning contract should return the real fees from availability or
  order lookup so a strategy's policy sees the true cost.
- `ConnectAccountRequest` / `connect_account(api_username, api_password)`
  remain VoIP.ms-shaped. They are the BYO strategy's surface, so 8b can
  neutralise them without affecting other strategies.

### Review fixes (Architect / PM, 2026-11-30)

1. **`complete_account_connection` is idempotent** (Architect). When
   `account_connection` is already recorded and the session has moved past it
   (or is `complete`), a repeat call returns the current status unchanged:
   no rewind, no `check_connection`, no provider call. The own-check still
   runs first, so a foreign row is still 404 on a retry. Tests: retry at
   `hardware_guide` (FULL path) and at `did_purchase` (HAS_HARDWARE path, with
   a recorded sub-account) leave the step and `step_data` unchanged, with zero
   provider calls and no `create_sub_account`; a retry with a foreign row is
   still 404. The BYO `connect_account` is **left as is**: it is UI-driven and
   still resets to `account_connection` and re-advances when the user
   re-submits credentials. That is the existing self-host behaviour, and
   changing it would be a behaviour change.
2. **Public composition** (Architect). `app/dependencies.py::open_wizard_service(session)`
   is an async context manager. It builds the service with the deployment's
   adapter and active strategy, makes one `BoundProvider` lazily on first
   provider use, closes it once on exit (also on error), and does no HTTP
   mapping. The wizard router's helper is now the internal `_wizard_service`,
   which wraps it and adds the router's HTTP mapping. Both the standard and
   the test extension use `open_wizard_service`. Added to the spec's
   "Explicit contracts" table with the same semver promise as
   `complete_account_connection`. Tests: lazy build plus a single close; close
   on error with the domain error propagating unmapped.
3. **Fees** (PM). The fee fields in `PurchaseRequest` are now
   `str | None = None`, and the wizard sends `None` for both. Sending `0.85`
   for FLAT would have been wrong, and empty-string sentinels are ambiguous. I
   chose this over a per-billing-type placeholder because the wizard has no
   real flat price to send. The `PurchaseRequest` docstring, the standard and
   the spec contract table all say the fields are provisional until WS6
   `DidFees` and must not drive money decisions. The purchase **response**
   still shows `monthly_cost="0.85"`, so the display is unchanged.
4. **Veto 402 text** (PM). It is now "This number purchase isn't available on
   your account. Contact support if you think this is wrong." The
   insufficient-balance 402 body is unchanged; a test pins it.

**Existing tests changed (wiring only)**: in `test_wizard_router.py` (19),
`test_provider_write_reliability.py` (2) and `test_provisioning_strategy.py`
(3), the `@patch` target moved from `app.routers.wizard.WizardService` to
`app.dependencies.WizardService`, because the service is now constructed in
`open_wizard_service`. No assertion changed.

**Counts**: backend 988 → 993 passed (+5). ruff check and format are clean.
The frontend is untouched.

### Persona review — WS3 code (2026-11-30)

QA passes; Architect and PM approved with required changes, fixed before
commit: (1) `complete_account_connection` could rewind a household past
account connection and later create a second sub-account — now idempotent;
(2) extensions had to import a router helper — public
`open_wizard_service(session)` factory added to the contracts table;
(3) placeholder fees on `PurchaseRequest` are now `None` and documented as
provisional until WS6 `DidFees`; (4) neutral veto 402 wording (the
insufficient-balance 402 is unchanged and pinned). Gate: backend 993 passed.

## Implementation — WS6

Provider scope (spec "WS6", as amended 2026-11-30; requirements gap 6,
success criterion 7). Uncommitted on `feat/open-core-managed-service`, on top
of WS3 (`fa3c2ee`). No live provider calls; all provider traffic is faked.

**Added**
- `backend/app/clients/voipms_transport.py` — `VoipMsTransport` (credential
  injection, base URL, httpx lifecycle, credential-free error conversion, WS7
  indeterminate classification; `repr` never shows credentials).
  `VoipMsError` / `VoipMsIndeterminateError` / `IndeterminateReason` /
  `BASE_URL` live here and are re-exported from `app.clients.voipms`.
- `backend/app/providers/credentials.py` — `CredentialResolver` (Protocol:
  `slug`, `resolve() -> Mapping[str, str]`), `CREDENTIAL_RESOLVERS`,
  `register_credential_resolver` (duplicate raises),
  `resolve_credentials` (unregistered / failing resolver →
  `ProviderAccessUnavailableError`, resolver text never echoed),
  `reset_credential_resolvers` (tests).
- `backend/app/repositories/voipms/scope.py` — `DidFees`, `VoipMsScope`,
  `ZERO_DID_FEES`, `OwnedProviderRefs`, `VoipMsAccess`.
- Tests: `test_provider_scope.py` (54), `test_shared_tenancy_isolation.py`
  (11), helper `tests/voipms_world.py` (a recording fake VoIP.ms account
  holding several households; fails open where the real API does).
- Frontend: `GET /api/diagnostics/snapshot/availability` client
  (`src/api/generated/default/default.ts` + one params model, regenerated with
  orval from a dumped OpenAPI; only these differed).

**Modified**
- `clients/voipms.py`: composes the transport (`_http` kept as a property for
  the existing client tests); `get_reseller_cdr`, `get_reseller_balance`,
  `client` on `get_dids_info`, `reseller_client`/`reseller_package`/
  `reseller_nextbilling` on `create_sub_account`, `account`/`monthly`/
  `setup`/`minute` on `order_did`. `models/balance.py`:
  `VoipMsResellerBalanceResponse`.
- `repositories/voipms/credentials.py`: `VoipMsDirectCredentials` /
  `VoipMsDelegatedCredentials` / `VoipMsStoredCredentials` (discriminated on
  `kind`; kind-less = direct; **no migration**), `parse_stored_credentials`,
  `load_stored_credentials`, `delegated_credentials_payload`;
  `VoipMsCredentials` still writes the identical kind-less JSON, gains
  `from_mapping` and a password-free `repr`, and refuses a delegated row.
- `repositories/voipms/adapter.py`: `shared_tenancy=True`;
  `get_voipms_access(session, row, tenancy)` enforces scope-is-None iff
  `DEDICATED` (mismatch → 503, no client built), resolves delegated rows
  through the registry, attaches the household's `OwnedProviderRefs`; a
  scoped binding has `account_snapshot=False`; `check_connection` handles
  delegated rows (one `getResellerBalance client=` read); `describe_connection`
  labels a delegated row "Managed phone service".
- `providers/base.py`: `bind` / `check_connection` take keyword-only
  `tenancy`; `ProviderAccessUnavailableError` gains a logged-only `reason`.
  `dependencies.get_provider` passes `active_strategy().provider_tenancy`;
  `WizardService.complete_account_connection` passes its strategy's.
- Every `VoipMs*Repository` takes `VoipMsAccess`. Scoped behaviour per the
  spec table: line directory `getDIDsInfo client=`; voicemail listings
  limited to owned mailboxes; sub-account fallback scan and WS7 sub-account
  read-back/snapshot `getSubAccounts account=<client_id>`; call history
  `getResellerCDR client=` through `_cdr_datetime_to_utc`; balance and the
  wizard's purchase balance `getResellerBalance client=`; `createSubAccount`
  `+ reseller_client/reseller_package`; `orderDID` `+ account/monthly/setup/
  minute`. `invalid_client` → `ProviderAccessUnavailableError`
  (`errors.raise_if_scope_rejected`).
- `repositories/voipms/routing.py`: `owned_time_conditions` — the
  time-condition filter (CDR + diagnostics routing); shared tenancy only
  since the PR #40 review fixes.
- `repositories/parental_controls.py`: `stored_time_condition_ids`,
  `recorded_voicemail_ids`. `protocols.py`: `create_voicemail` returns the
  mailbox actually created; `services/parental_controls.py` records it.
- `services/wizard.py::_assert_did_adoptable`: under `SHARED` tenancy the
  read-back number must be routed to this session's sub-account.
- `routers/diagnostics.py`: `GET /api/diagnostics/snapshot/availability`
  (204 / the same 409, no provider call). `routers/{cdr,balance}.py`:
  `ProviderAccessUnavailableError` re-raised before the generic 500.
  `main.py`: 503 handler logs slug + reason.
- `services/provisioning.py` (docstring: the balance is the household's
  scoped ledger).
- Frontend `hooks/useSnapshot.ts`: on a data-less stream error, probe the
  availability endpoint and show its 409 detail instead of "Connection lost".
- Standards: `extension-architecture.md` ("Provider scope under shared
  tenancy (WS6)", SHARED-balance and fee bullets updated, references);
  `timezone-strategy.md` (provider CDR normalization + the open check).

**Counts**: backend 993 → 1058 passed (+65). Frontend 260 → 262 (40 files).
ruff check / format, prettier, eslint, `tsc -b` clean.

**Existing tests changed** (wiring unless stated)
- Constructor sites wrap the mock client in `VoipMsAccess(...)`:
  `test_{balance,cdr,diagnostics,line_directory,remediation}_repository.py`,
  `test_voipms_{parental_controls,wizard_provider}_repository.py`,
  `test_parental_controls_service.py`, `test_wizard_service.py`,
  `test_provider_write_reliability.py`, `test_provisioning_strategy.py`,
  `test_provider_adapter.py`; `provider_fakes.py` likewise.
- `test_provider_adapter.py`: `FakeAdapter.bind/check_connection` take
  `tenancy`; `check_connection` calls pass `tenancy=DEDICATED`. **Sanctioned
  behaviour change**: the built-in capability assertion now expects
  `shared_tenancy=True`, and the two "SHARED needs a shared-capable adapter"
  start-up tests use the non-capable `FakeAdapter` (VoIP.ms now qualifies).
- `test_diagnostics_repository.py::test_time_condition_reevaluation`:
  **sanctioned behaviour change** (the always-on time-condition filter) — the
  access now declares TC `42` as stored for the account.
- `conftest.py`: autouse resolver-registry reset.

**Judgement calls / deviations**
1. *`VoipMsAccess` carries the household's recorded refs*
   (`OwnedProviderRefs`: stored TC ids, recorded mailboxes; read lazily from
   the account-scoped tables) besides client and scope — the TC filter and
   the scoped voicemail listing need them and repositories hold no session.
2. *One access builder.* `get_voipms_access(session, row, tenancy)` takes the
   row `get_provider` already chose; the DID ownership hard-fail stays in
   `get_provider` (no separate `_for_phone` variant).
3. *Tenancy is passed in*, keyword-only, to `bind` / `check_connection`
   (provisional contract) instead of the adapter importing services; no
   default, so nothing binds without stating it.
4. *Shared adoption gate* keys on `strategy.provider_tenancy == SHARED`
   (services never see scope); an empty session sub-account is refused too.
5. *WS7 read-backs*: sub-accounts scoped (`account=<client_id>`); time
   conditions and filters are **not** given a `client` parameter (ignored by
   the provider). Filters are keyed by an owned DID; TC names embed the DID
   (`HBwd_<did>`) and the read-back matches name + every value + "new since
   the pre-create snapshot", so another household's object cannot match.
6. *Scoped voicemail listing* reads `getVoicemails` whole and filters in
   memory to recorded mailboxes ∪ `vm:` targets (routing and failovers) of
   the household's own numbers — same accepted limit as time conditions.
7. *Mailbox allocation* (both tenancies; dedicated's first attempt is
   unchanged): any `used_*` status = taken, retry with a random 4-digit
   number, 3 attempts, then the usual provider error.
8. *Reseller balance mapping*: `calls_in_progress=0` (not reported),
   `time_played=time_total`.
9. *Scoped `orderDID`* takes `account` from the `account:` routing; no
   `did_fees` → `0.00` ×3 (ordered and assigned at no charge).
10. *Delegated `check_connection`*: `InvalidCredentialsError` /
    `IpNotWhitelistedError` from the deployment credential → 503.
11. *Snapshot page*: the hook still opens the stream immediately (existing
    behaviour and tests); only a data-less stream failure probes the new
    availability endpoint and swaps in its 409 detail. WS4 still hides the
    action on `provider_tenancy === "shared"`.
12. *`PurchaseRequest` fees stay `None`*: the per-number fees are the
    strategy's own `DidFees` in the scope, which services never see.
13. A malformed stored blob is now a 503 (`ProviderAccessUnavailableError`,
    no content echoed) on bind/describe instead of an unhandled `KeyError`.

**Found by the isolation suite**: `GET /api/diagnostics` without a DID read
the whole account's `getDIDsInfo` and checked its first number — possibly
another household's. Scoped, it now lists `getDIDsInfo client=`.

**Open live checks (required before shared tenancy is used in production;
not done)** — tracked in `tasks.md` "WS6 open live checks":
- **`getResellerCDR` timezone is UNVERIFIED.** It is routed through
  `_cdr_datetime_to_utc` (code comment in `repositories/voipms/cdr.py`);
  establish it with a controlled call and a future-dated-row check.
- `getResellerBalance` response shape; `createVoicemail` "taken" status; one
  scoped wizard run (create line with reseller params, order with
  `account` + fees).

**Known limits (accepted)**: `getTimeConditions` and `getVoicemails` read
the deployment's whole list per use (memory only, never returned or logged);
one credential carries every household's traffic (deployment-wide rate
limits/outages).

**Learnings for WS8b**
- The VoIP.ms-shaped knobs a call policy needs are now adapter-internal
  (`VoipMsAccess.scope`, `OwnedProviderRefs`); 8b's intent-level contracts
  should keep "stored identifiers filter unscoped listings" inside the
  adapter rather than in the service.
- `ParentalControlsProviderRepository.create_voicemail` returning the
  allocated mailbox is the first contract method shaped by a fleet-wide
  namespace; the line-handle work should treat mailbox numbers (and
  `parental_controls.voicemail_id`) as provider-allocated.
- `bind(..., tenancy=)` is the seam for per-deployment behaviour; when the
  adapter contract stops being provisional, decide whether tenancy stays a
  call argument or becomes adapter configuration.
- `tests/voipms_world.py` + `test_shared_tenancy_isolation.py` are a ready
  base for 8b's dual-adapter suite: the route list and the (a)–(d)
  assertions are provider-neutral apart from the method names.
- `_ProvisioningBalance` now reads the scoped ledger; unifying the balance
  read (WS3 learning) is still open.

### Review fixes (Architect / QA / PM + adversarial shared-tenancy review)

Architect approved; QA and PM approved with required changes. An adversarial
review proved two cross-household leaks with throwaway tests against
`tests/voipms_world.py`. All fixed, each with an isolation-suite regression.

1. **Voicemail box takeover (blocking).** `enable_controls` trusted a
   request-supplied `voicemail_id`: as A, enabling with B's mailbox routed
   A's line to it, recorded it as A's, and then listed B's box to A.
   `_resolve_voicemail` now requires a supplied box to be in the household's
   own listing (`list_voicemails()`, scoped under shared tenancy), in both
   tenancies; otherwise `UnknownVoicemailError` → **400 "Voicemail box not
   found"**, identical for "another household's" and "nonexistent" (no
   oracle). `enable` was the only request-supplied mailbox. Self-host
   behaviour change: a supplied box now costs one `getVoicemails` read and a
   box not in the account is refused.
2. **Wizard session belonged to the user, not the household (blocking).**
   A user who started the wizard in B and accepted an invitation into A
   could, as A, read B's sub-account and decrypted SIP password
   (`ata-config`) and `cancel` → `delSubAccount` B's line. Now:
   `WizardSession.account_id` (revision `q7r8s9t0u1v2`, own and reversible;
   backfill phone → sole account → abort naming the sessions, WS1's rule;
   see the re-check below for sessions attributable only by membership); `WizardRepository.get_active_session(user_id, account_id)`
   and `create_session(user_id, account_id, path)`; `_get_phone` rejects a
   phone outside the session's account; `get_ata_config` / `complete_wizard`
   take `account_id`; `AccountService.accept_invitation` and `remove_member`
   deactivate the user's active sessions (`deactivate_user_sessions`). The
   only other membership writes are at registration (new user, no session).
   Residual (closed by the re-check below): pre-release sessions without a
   phone cannot be attributed from the database when it has several
   accounts; they are deactivated, never resumed in another household.
3. **Numeric sub-account id (plausible).** `require_owned_sub_account` /
   `PhoneRepository.get_by_sub_account` accept only the line name.
   `VoipMsRemediationRepository._get_config` and
   `VoipMsParentalControlsRepository.get_sub_account_config` treat a reply
   whose `accounts[0].account` is not the requested name as not found.
4. **Isolation suite** now also drives `GET /wizard/ata-config` and
   `POST /wizard/configure-e911` (valid address, after the purchase); new
   regressions: mailbox takeover (400, no `setDIDRouting`, listing
   unchanged), invitation scenario (404 everywhere, zero provider calls,
   B's sub-account intact), session left active by a bypassing membership
   change (still 404), member removal deactivates, numeric sub-account id →
   404 with zero calls. Migration tests: `test_migration_wizard_session.py`.
5. **Spec amendments (owner to confirm):** the `getResellerCDR` timezone
   check gates shared tenancy *in production*, not the WS6 merge (OSS
   registers no resolver, so `SHARED` is unreachable without the private
   extension); the contracts table says `PurchaseRequest` fees remain `None`
   after WS6, with per-number fees in `VoipMsScope.did_fees`. Both logged in
   the spec's amendment log.
6. **Transport (Architect).** Pre-send httpx errors (connect/pool timeout,
   connect error, any `RequestError`) are re-raised as the same type with a
   fixed message, **no `request`** (its URL carries the password) and no
   chained original; classification is unchanged. The docstring warns
   extension authors never to log `exc.request` from other httpx errors.
7. Standard `extension-architecture.md`: name-only sub-accounts, owned
   mailboxes, household-scoped wizard sessions.

**Release note (self-host behaviour change, PM):** a line routed through a
time condition that HowdyBox did not create (made by hand at VoIP.ms, or
left from another tool) now resolves to no sub-account: diagnostics show the
line as not routed to its sub-account, and its outgoing call history is no
longer filtered by sub-account. Re-saving the line's schedule in HowdyBox
recreates a time condition HowdyBox knows about. Also: choosing a voicemail
box that is not in the VoIP.ms account is now refused.

**Existing tests changed (wiring unless stated):**
`test_wizard_repository.py`, `test_wizard_service.py`,
`test_provider_write_reliability.py`, `test_provisioning_strategy.py`,
`test_provider_scope.py` — `get_active_session` / `create_session` /
`complete_wizard` take the account id. `test_parental_controls_service.py`
— **sanctioned behaviour change**: the test service's mock account owns
mailbox `101` (`_mock_voicemails` numbers from 101), and
`test_enable_with_explicit_voicemail` now expects the ownership read instead
of asserting none.

**Counts after review fixes:** backend 1058 → 1074 passed. Frontend not
touched by the fixes (262). Gate green.

### Adversarial re-check follow-ups

All three fixes held for new activity; two follow-ups fixed:

1. **Migration `q7r8s9t0u1v2`.** The membership fallback attributed an
   active, phone-less session of a user who had already moved household to
   their *current* household (proven: `cancel` then sent `delSubAccount` for
   the old household's line). Now a session is attributed only through its
   `phone_id`, or to the sole account when the database has exactly one.
   Any other session is stored under the user's membership only to keep the
   column non-null and is **deactivated** (never resumable); no membership
   and several accounts still aborts. Migration test updated (phone →
   active; membership-only → deactivated; sole account → stays active).
   Cost: such an in-progress wizard (multi-household databases only) must
   be restarted; its sub-account, if any, needs manual cleanup.
2. **`resolve_sub_account` fast path** trusted `accounts[0]`; it now
   requires the returned line's name to equal the routed sub-account (as
   `get_sub_account_config`), else falls through to the scoped callerid
   scan. Unit test added.

**Note — stored voicemail ids:** boxes recorded in
`parental_controls.voicemail_id` before the voicemail-ownership fix are
trusted by `recorded_voicemail_ids` (they feed the scoped listing). No
shared-tenancy deployment exists yet, so no stored id can name another
household's box and no cleanup is needed; a dedicated deployment's boxes
are all its own.

**Counts:** backend 1075 passed; frontend unchanged (262). Gate green.

### Persona + adversarial review — WS6 code (2026-11-30)

Persona review: Architect approves; QA and PM approved with required changes
(isolation suite missed `configure-e911`; spec gate wording for the
`getResellerCDR` check; stale fee row in the contracts table). A separate
adversarial shared-tenancy review **proved two cross-household leaks** with
throwaway tests: (1) a request-supplied `voicemail_id` could route a line into
another household's mailbox and expose its name; (2) the wizard session
followed the user, not the household, so after an invitation a user could read
the other household's SIP password and delete its line. A third risk
(numeric sub-account id read as a reseller client id) was closed
pre-emptively. All fixed with regression tests in the isolation suite; a
re-attack passed all three and found a migration-backfill bypass and an
unchecked fast path, both then fixed. Gate: backend 1075, frontend 262.

**Owner confirmation needed:** the `getResellerCDR` timezone check now gates
production use of shared tenancy rather than merging WS6 (spec amended).

## Implementation — WS4

Edition config + frontend seam (spec "WS4"). Uncommitted on
`feat/open-core-managed-service`.

**Backend**

- `app/models/edition.py` — `Edition` (`self_hosted` | `managed`),
  `EditionResponse` (`edition`, `provisioning_strategy`, `provider_tenancy`,
  `features: list[str]`); no `Any`.
- `app/config.py` — `Settings.edition` (env `EDITION`, default
  `self_hosted`; an unknown value fails settings validation).
- `app/extensions.py` — `EDITION_FEATURES`, `register_edition_feature(slug)`
  (lower-case slug, max 64; idempotent), `reset_edition_features()` (tests).
- `app/services/edition.py::describe_edition()` — reads
  `active_strategy()` (slug + tenancy) and the feature registry.
- `app/main.py` — `meta` router included; `app.state.edition =
  describe_edition()` after the extension loop and the start-up checks (WS2
  rule: registries read only after `register()`).
- `app/routers/meta.py` — `GET /api/v1/meta/edition`, no auth dependency,
  `Cache-Control: public, max-age=300`. No provider capabilities (WS8
  review).
- `tests/conftest.py` — autouse `_edition_features` reset fixture (wiring).
- `tests/test_edition.py` (13): default shape, cache header, unauthenticated
  on a fresh `create_app()` (no overrides), extension-contributed feature +
  `SHARED` strategy appear, frozen at start-up, idempotent registration,
  malformed slugs (5), `EDITION` env default/parse/reject.

**Frontend**

- Generated (orval from a dumped OpenAPI; only these differed):
  `api/generated/models/{Edition,EditionResponse,ProviderTenancy}.ts`,
  `models/index.ts`, `api/generated/meta/meta.ts`.
- `hooks/useEdition.ts` (TanStack Query, `staleTime`/`gcTime: Infinity`,
  `retry: false`, 3 s request timeout),
  `contexts/edition-context-value.ts` (`EditionContext`,
  `SELF_HOSTED_EDITION`, `BYO_CREDENTIALS_STRATEGY`, `editionContextValue`),
  `contexts/EditionContext.tsx` (`EditionProvider`),
  `hooks/useEditionContext.ts` (throws outside the provider, like
  `useAuth`). Context value: `edition`, `isLoading`, `isFallback`,
  `hasFeature` (deny-by-default), `isDedicatedTenancy`.
- `App.tsx` — `EditionProvider` above `BrowserRouter`; `NavBar` moved
  unchanged to `components/NavBar.tsx` (exported layout component).
- `pages/wizard/AccountStep.tsx` — strategy switch: loading placeholder →
  BYO form (`byo_credentials`, body unchanged as internal
  `ByoCredentialsStep`) or `ExternalProvisioningStep`.
- `pages/wizard/ExternalProvisioningStep.tsx` + `useWizardStepPolling` in
  `hooks/useWizard.ts` (shares the status cache; 5 s interval; stops once
  `current_step` leaves `account_connection`, and the wizard renders the
  next step from the same cache).
- Tenancy gating on `isDedicatedTenancy`: `Diagnostic.tsx` (run button,
  `?trigger=true` prompt, "Try again"; history still listed),
  `DiagnosticsCard.tsx` ("Full Diagnostic" link), `TestCallStep.tsx`
  (incoming-call tip that sends the user to VoIP.ms DID routing → a
  portal-free tip).
- `src/lib.ts` library entry (API client, generated models, contexts, hooks,
  components, pages, wizard steps); `package.json`: `private` kept (see
  review fixes), name
  `howdybox-frontend`, `exports` `.` → `./src/lib.ts`, `./index.css` →
  `./src/index.css`. `main.tsx` does not import `lib.ts`, so the app bundle
  is unchanged in content.
- `test/edition.tsx` — `TestEditionProvider` (fixed edition, no fetch).
- New tests: `useEdition.test.ts` (3: endpoint, fetched once/cached across
  remount and concurrent consumers, error), `EditionContext.test.tsx` (6:
  wiring, loading, fallback on network failure and on 502, deny-by-default
  features, throws outside provider), `ExternalProvisioningStep.test.tsx` (3,
  fake timers: neutral copy, polls until advance then stops, interval),
  `DiagnosticsCard.test.tsx` (3), plus 3 in `AccountStep.test.tsx`, 4 in
  `Diagnostic.test.tsx`, 2 in `TestCallStep.test.tsx`.

**Existing tests changed (wiring only, no assertion changed):**
`Diagnostic.test.tsx`, `Dashboard.test.tsx`, `wizard/TestCallStep.test.tsx`,
`wizard/AccountStep.test.tsx` — render wrapped in `TestEditionProvider`
(self-host default) because the rendered components now read
`useEditionContext()`; `AccountStep.test.tsx`'s `useWizard` module mock also
gains `useWizardStepPolling` (the module now exports it and the account step
imports it). Backend: none (conftest gains a reset fixture).

**Fallback (unreachable edition endpoint):** `EditionProvider` serves
`SELF_HOSTED_EDITION` (BYO, dedicated, no features) with `isFallback: true`
on any fetch error — self-host UI is identical to today. While loading,
dedicated-only surfaces and the account step wait (placeholder) so a managed
household never sees the BYO form or snapshot action flash. In a managed
deployment a fallback degrades safely: the BYO endpoints answer 409 and the
snapshot answers 409 (WS6 availability probe shows the message).

**Judgement calls**

- Response frozen at start-up in `app.state.edition` rather than computed
  per request: matches "static" and the start-up-only registration rule; a
  late `register_edition_feature` is ignored (tested).
- Feature registration idempotent (a flag is on/off) whereas strategy
  registration raises on duplicates; malformed slugs raise.
- `Cache-Control: public, max-age=300` — conservative because the value only
  changes on redeploy; spec said "cacheable" without a number.
- `useEditionContext` throws without a provider (repo convention) instead of
  silently defaulting — a managed app that forgets the provider fails loudly
  rather than showing the BYO form.
- Tenancy gate is "dedicated and loaded" (deny-by-default), not "not shared".
- Only the incoming-call tip was treated as provider-portal copy. VoIP.ms
  naming elsewhere (welcome step, `SetupRequired`, Dashboard status label,
  BYO form) is left: it is either BYO-only or naming, not a portal
  instruction; the managed frontend owns its own copy.
- `lib.ts` resolves the `InviteResponse` name clash (hand-written mirror in
  `useAccount.ts`, CD-007) by exporting the generated type explicitly.
- Package renamed `frontend` → `howdybox-frontend` (mirrors
  `howdybox-backend`; nothing referenced the old name; lockfile unaffected).
- `EDITION` not added to `.env.example` — WS5 is editing that file
  concurrently; add it when the two land.

**Not done:** no consuming app was built against `lib.ts` (no cloud repo
here); verified by `tsc -b` only. `pnpm run build` byte-identity with the
previous commit was not diffed (the app's import graph changed: `NavBar`
moved, new provider), so the bundle is functionally but not byte-identical
to the pre-WS4 build.

**Counts:** backend 1088 passed (1075 + 13); frontend 286 passed (262 + 24),
44 files. Gate green: ruff check, ruff format, pytest, prettier, eslint,
typecheck, vitest, `pnpm run build`.

### Review fixes (Architect / QA, 2026-11-30)

- **Spec deviation:** `"private": true` is **kept** in
  `frontend/package.json` (the spec said to drop it). It only blocks registry
  publishing; git, workspace and file installs, which is how the managed
  frontend consumes the package, are unaffected. Spec WS4 wording amended.
- **Loading gate could hang:** a request that never answered kept the
  account step and dedicated-only surfaces hidden indefinitely. `useEdition`
  now uses `retry: false` and aborts after `EDITION_TIMEOUT_MS` (3 s, an
  `AbortController` + timer passed through `apiFetch`'s `signal`, fakeable in
  tests), so any failure — including a hang — falls back to the self-host
  defaults within 3 s. New test: hanging request → fallback after the
  timeout, one fetch (no retry).
- **`"prepare": "husky"` on a git-subdirectory install:** checked, no change
  needed. husky 9 exits 0 with ".git can't be found" when the package dir has
  no `.git` (verified by running its bin in an empty directory), and pnpm
  installs devDependencies before running `prepare` for git dependencies.
  `HUSKY=0` also skips it.

**Counts after fixes:** frontend 287 passed (44 files); backend unchanged
(1088). Frontend gate green (prettier, eslint, typecheck, vitest, build).

### Persona review — WS4 code (2026-11-30)

QA and PM pass; Architect required restoring `"private": true` on the
frontend package (it does not block git/workspace installs) — done, spec
wording amended. QA note fixed: the edition query no longer retries and gives
up after 3 s, so self-host surfaces cannot stay hidden on a hanging request.
Gate: backend 1088, frontend 287, build green.

## Implementation — WS5 (2026-11-30)

Drafted for owner and legal review, per the kickoff decision:
- `LICENSE`: unmodified GNU AGPL-3.0 text from gnu.org (661 lines, sha256
  `0d96a4ff…abcb0`), cross-checked against the SPDX copy.
- Root `README.md` license section (the stray `</content></invoke>` at the
  end of the file removed). `CONTRIBUTING.md` requiring a CLA, marked DRAFT,
  **no CLA text adopted**. `SECURITY.md`, marked DRAFT, pointing at GitHub
  private vulnerability reporting — **not yet enabled on the repo**.
- `MISSION.md` two-track privacy stance and a COPPA/FERPA posture note in
  `compliance-awareness.md`, both marked drafts.
- `compliance-debt.md` CD-016 to CD-019 (per-tenant keys; managed
  DPA/ToS/privacy; shared provider credential; unscoped time-condition read).
- `.env.example`: no real values found; comments updated and the new
  settings (EDITION, ENABLED_EXTENSIONS, PROVIDER, PROVISIONING_STRATEGY)
  added.
- Repo-hygiene audit: nothing safe to rewrite automatically. For the owner:
  the home line's DID and sub-account name appear in older specs, a
  migration and tests; two other possibly real numbers in docstrings/tests;
  Railway service IDs in the deploy workflow; removing any of them leaves
  them in git history.

### Persona review — WS5 (2026-11-30)

Architect and QA pass. PM required one wording change in `CONTRIBUTING.md`
("stays legal" → "is only sustainable", which is the spec's claim, not a
legal conclusion) — done. No private business detail in the public files.

## Verification — 2026-11-30

**Evaluator verdict** (`evaluation.md`, fresh QA pass at `015a346`): **PASS**.
In-scope criteria 1–8 and 9a are met, and 9b (WS8b) is out of scope. The gate
was green (backend 1088, frontend 287). Migrations round-trip on PostgreSQL
16, including a seeded legacy database and the multi-account abort. Packaging
works from a clean install. Live probes show cross-tenant 404 parity.

**Issues raised by the evaluator, and where each stands:**
1. *Warning:* the NOT NULL `account_id` additions (`o5p6…`, `q7r8…`) break the
   previous release's writes during a rolling deploy. **Owner decision** before
   the tag: add an expand step, or deploy with a maintenance window.
2. *Warning:* there is no frontend slot to replace the wizard's account step,
   so the cloud app would have to fork `SetupWizard`. **Owner decision**, part
   of the frontend contract.
3. *Note:* the edition response is cached for 5 minutes, so a strategy change
   shows late. **Accepted** (the value is static); revisit if it hurts.
4. *Warning:* the edition UI fails open to self-host defaults on error.
   **Later work** (UX only; the backend still returns 409).
5. *Warning:* an adopted earlier order was recorded with the new request's
   billing type and name. **Fixed here** (below).
6. *Note:* the WS1 downgrade deletes lines adopted after the upgrade. **Later
   work** / accepted; recorded in spec WS1.
7. *Warning:* private identifiers are in tracked files and git history.
   **Owner decision** before the repo goes public.
8. *Warning:* the package version `0.1.0` does not match the `v1.2.x` tags.
   **Owner decision**: bump it before cutting the tag.
9. *Note:* an installed package looks for `.env` under the venv. **Later
   work**.
10. *Note:* managed users see copy that names VoIP.ms. **Accepted non-goal**;
    on the cloud launch checklist.
11. *Note:* pre-existing (not from this branch): the register page shows a raw
    Pydantic error. **Later work**.

**Fix — warning 5 (adopted earlier order records the earlier order's terms).**
`WizardRepository.set_pending_did_order` now also records `billing_type` and
`friendly_name` (keyword-only and optional, so older calls are unaffected).
`WizardService.purchase_number` stores both when an order is unconfirmed. When
a re-submission reads back the pending number and finds it bought,
`_earlier_order_terms` chooses what to record:
- the **billing type** is always the earlier order's, because that is what the
  provider charges;
- the **friendly name** is the earlier order's when a *different* number is
  adopted;
- a re-submission of the **same** number keeps the new name unless the new
  name is empty.

The phone row, `step_data.did_purchase.billing_type` and the response all use
these values. A marker that holds only `did`, or one with an unknown billing
type, falls back to the request's values (today's behaviour, logged). Tests in
`test_provider_write_reliability.py`:
- a different number adopts the earlier billing type and name;
- the same number keeps the earlier billing type and takes the new name;
- the same number with no new name keeps the earlier name;
- a legacy marker falls back (×2: no terms, unknown billing type);
- the existing unconfirmed-order test asserts the stored terms.

**Spec retrospection.** `spec.md` now carries "(as built, 2026-11-30)" notes
throughout WS1–WS7 and WS8a, plus a status line, contracts-table rows
(`register_edition_feature`, `core_script_location`, the `lib.ts` gap) and an
amendment-log entry. The WS8b direction section is untouched. Notes by
workstream:
- **WS1:** `get_provider` / `PhoneNotOwnedError` handling,
  `require_owned_sub_account`, name-only sub-accounts, the voicemail ownership
  rule, constructor-scoped repositories, nullable `billing_type`, and
  migration and downgrade details.
- **WS2:** slug validation, the order of start-up checks, entry-point rules,
  `force-include` / `core_script_location`, and `__version__`.
- **WS3:** `ProviderTenancy` in `models/provisioning.py`, fees `None`,
  `open_wizard_service`, idempotent completion, the 409 placement and
  app-level 402/404.
- **WS4:** frozen edition with `max-age=300`, the 3 s timeout with fail-open
  fallback, the `isDedicatedTenancy` gate, `"private": true`, the package
  rename and the missing step slot.
- **WS5:** draft status; hygiene findings.
- **WS6:** credential helpers, the single `get_voipms_access`,
  `OwnedProviderRefs`, `tenancy=` on `bind` / `check_connection`, the
  voicemail listing and mailbox allocation, reseller balance mapping, the
  shared adoption gate, the snapshot availability endpoint,
  `WizardSession.account_id`, and the transport's pre-send errors.
- **WS7:** read-back matching, "absent" semantics,
  `NumberOrderUnconfirmedError`, the pending-order marker with terms,
  `adopted_earlier_order`, and reuse of an existing phone row.
- **WS8a:** the `provider_ref` expand/switch/contract plan, `tenancy` on the
  ABCs, the architecture-test scope, and the G4 details.

**Standards audit.**
- `backend-layered-architecture.md`: repositories reach the client through the
  access object (`VoipMsAccess`; `owns_client=False` under a `BoundProvider`);
  the CDR worked example is now `VoipMsCdrRepository(access)` with the scoped
  `getResellerCDR`; the credential union and parser are documented; "Adding a
  provider" now covers `tenancy=` and `shared_tenancy`.
- `frontend-state-management.md`: `EditionContext` is documented as a
  sanctioned exception (the query lives in `useEdition`, and the context only
  exposes it).
- `extension-architecture.md`, `timezone-strategy.md`: checked against the
  code; no stale examples.

**Test synchronisation.**
- *Stale references:* none. The legacy column names left in tests are in
  migration tests' pre-upgrade SQL, and the deprecated API fields left in
  frontend fixtures are still served.
- *Fake vs real.* `voipms_world.FakeVoipMs` silently accepted writes the real
  API rejects. It now:
  - updates in place for `setTimeCondition` with an id (it used to append a
    duplicate), and rejects an unknown id with `invalid_timecondition`;
  - rejects ordering a number already in the account (`did_not_available`);
  - rejects `delCallerIDFiltering`, `delSubAccount` and `setDIDRouting` on an
    unknown id (`invalid_*`).

  Pinned by a new `tests/test_voipms_world.py` (7 tests).

  Other fakes:
  - The WS7 `FakeVoipMs` also refuses to re-order a number it already holds.
  - `FakeAdapter` (in `test_provider_adapter.py`) now refuses `bind` /
    `check_connection` under `SHARED` tenancy, as the ABC requires of an
    adapter without `shared_tenancy`.
  - `provider_fakes.patch_get_provider` binds a row owned by the requested
    account. It deliberately does not repeat the ownership hard-fail; its
    docstring says so and points at the suites that cover it.
  - `TestEditionProvider` uses the real `editionContextValue`, so it matches.
- *Coverage of new public code.* A call-recording run of the suite showed that
  every new concrete function on the branch is executed. Only abstract and
  protocol stubs are not. Direct unit tests were added where none existed:
  - `WizardRepository`: household-scoped `get_active_session`,
    `deactivate_user_sessions`, and `set_pending_did_order` with and without
    terms;
  - `PhoneRepository`: `create_adopted`, `owners_by_did`, and name-only
    `get_by_sub_account`;
  - `ParentalControlsRepository`: `stored_time_condition_ids` /
    `recorded_voicemail_ids` scoped per account.

**Gate:** all green.
- `ruff check` and `ruff format --check` (188 files): clean.
- `pytest`: **1108 passed** (1088 + 20), 1 third-party warning.
- prettier: clean.
- eslint: exit 0.
- `tsc -b`: clean.
- vitest: **44 files, 287 passed**.

## PR #40 review fixes (2026-11-30)

Fixes from an independent review of PR #40:

- **Time-condition filter only under shared tenancy.**
  `routing.owned_time_conditions` filters to HowdyBox-recorded ids only when
  access is scoped. Under `DEDICATED` tenancy the whole provider account is
  the household's, so a DID routed through a portal-made (or drifted) time
  condition resolves to its sub-account again: the call log sends `account=`
  on outgoing CDRs, and diagnostics keep TC routing. The standard
  (`extension-architecture.md`), `scope.py` and the spec (WS6 text, marked
  "amended 2026-11-30, PR review") were updated. Tests: dedicated-tenancy
  resolution, call log and diagnostics through an unrecorded condition;
  shared tenancy still filters.
- **CallerID filter read-back never adopts a pre-existing filter.**
  `set_caller_id_filter` snapshots the DID's filter ids before the create. On
  an indeterminate outcome it adopts only a matching filter that is new since
  the snapshot. If the only match existed before, the create is retried once,
  and the provider's definite `used_filter` takes the existing
  non-destructive reuse path, which is unchanged. Tests: late-applied create
  adopted; pre-existing match not adopted (unconfirmed after two
  indeterminate outcomes); indeterminate then `used_filter` reuses; failed
  snapshot stays unconfirmed.
- **Unique `phone.did`; race-safe adoption.** Migration `r8s9t0u1v2w3`
  (after `q7r8…`) replaces the plain `ix_phone_did` with a unique index. If
  any DID has more than one row, it aborts and names the row ids (never
  numbers), with nothing changed. Downgrade restores the plain index. The
  migration is additive and safe while the old release still serves.
  `PhoneRepository` inserts run in a savepoint (`begin_nested`). A lost race
  raises `DidAlreadyRecordedError(owner)`. The line listing keeps its own
  row or skips another account's. The wizard completes a row its own
  household recorded first, and now refuses to order a number another
  household already holds a row for, before any money is spent. Tests:
  stale-read adoption (same account → one row; other account → not
  listed); savepoint keeps earlier work; wizard race; migration round trip
  and duplicate abort (SQLite). Also checked by hand on PostgreSQL 16.
- **Frontend: no line selected before the DID list loads.** `PhoneProvider`
  exposes a DID only once `/account/dids` has loaded. The DID is validated
  against that list and falls back to the first line, so a stored but
  not-yet-adopted DID no longer 404s per-line queries on first load. Tests:
  `PhoneContext.test.tsx` (4).
- **CI builds the wheel.** The backend job runs `pip wheel . --no-deps` and
  asserts the wheel contains `app/alembic/env.py` and
  `app/alembic/versions/*.py`.
- **Hygiene.** Removed the WS5 persona-review sentence that described an
  untracked local folder.

## Respec — WS8b (2026-11-30)

WS8b was respecified as its own feature in `specs/2026-11-30_feature_providerIntentContracts/`. That spec maps the ten constraints, seeds the deviation list and proposes a 10-step rollout. The parent spec's WS8b section now carries a one-line pointer to it, and is otherwise unchanged.

## Related spec — invitation onboarding seams (2026-11-30)

Six generic seams an extension needs to onboard households by invitation (registration policy, empty household creation, registering into an existing household, the wizard's external-provisioning slot, a service-layer provider connection write, and a 409 for sole-member invitation acceptance under shared tenancy) are specified in `specs/2026-11-30_feature_invitationOnboardingSeams/`. Their rows join this spec's contracts table when they are implemented.
