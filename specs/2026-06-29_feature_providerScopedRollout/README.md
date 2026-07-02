# Trace Log — Complete the Provider-Scoped Repository Rollout

**Feature**: `providerScopedRollout`
**Type**: refactor (architectural consistency)
**Created**: 2026-06-29
**Status**: Planning

## Summary

CDR was migrated to the provider-scoped layering as the reference vertical
(spec `2026-06-28_feature_providerScopedRepositories`, shipped on
`feat/provider-scoped-repositories` / PR #27). The enforced standard
(`backend-layered-architecture.md`) has already been rewritten to the new model.
The codebase is now in an **interim state**: CDR conforms, the standard says one
thing, and six other service/repository pairs still follow the old "service owns
the client" layering. This effort finishes the rollout so the standard is
applied consistently everywhere.

## Active Personas

- **Architect** — layer boundaries, the write/command repository pattern (CDR
  was read-only and left this undefined), ABC/protocol design, DI wiring.
- **QA** — behavior-preservation strategy: provider-free service tests,
  mocked-client repository tests, regression coverage for write-heavy paths.

## Capabilities / Tools

- No browser/UI work — backend-only refactor. `/api/*` contracts unchanged.
- Quality gate per project memory: `ruff check` + `ruff format --check` + full
  `pytest` suite must pass per wave (non-negotiable).

## Key Decisions

- **2026-06-29** — Scope: convert **all** remaining pairs (no permanent
  deferral), sequenced **easy→hard in waves**, each wave its own PR. Chosen over
  "defer the giants" and "all-at-once".
- **2026-06-29** — `snapshot.py` stays **exempt** (deliberate raw-capture of
  verbatim provider state), as already documented in the standard.
- **2026-06-29** — The standard doc is already reconciled; this effort only
  *extends* it with a write/command subsection and trims the migration note as
  pairs convert.

## Session Log

- 2026-06-29 — Planning session opened. Inventoried interim state (6 pairs +
  snapshot exemption). Personas: Architect, QA. Scope: phased easy→hard.
  Drafted `requirements.md` and `plan.md`. Next: `/glados:spec-feature` per wave.
- 2026-06-29 — Spec session: drafted `spec.md` for **Wave 1** (balance,
  voipms_account→rename, diagnostics). Corrected the plan's framing — Wave 1 is
  all reads, so the write/command pattern is *designed* here and *implemented* in
  Wave 2. Surfaced the `AccountService` name collision. Ran persona review +
  standards gate (below).

## Persona Review — Wave 1 Spec

**Architect**: Spec fits the established CDR pattern; ABCs in `protocols.py`,
client-owning repos, provider-free services — consistent. One gap found and
**fixed in-spec**: the diagnostics conversion must split the existing
`DiagnosticsRepository` translation helpers by data source — *provider*
translation moves into the VoIP.ms repo, but *DB-domain* translation
(`to_parental_controls_summary` / timezone-aware `_is_in_active_window`) must
stay on the service/DB side, not in a provider translator. Naming collision
(`AccountService` ×2) correctly flagged for rename. `ProviderLookupError` vs
`CallLookupError` overlap accepted as a documented follow-up (no CDR churn this
wave). **Approves** with the fix applied.

**QA**: Behavior-preservation strategy is sound — existing router tests as the
regression oracle, unchanged. Correctly identifies the **coverage gaps**
(no balance service/router tests, no voipms_account tests) and requires filling
them. Highest-risk behavior — diagnostics graceful degradation under partial
gather failure — is explicitly called out for an assertion. Adds: ensure a test
covers `close()` firing on the error/`finally` path for each converted service.
**Approves**; the `close()`-on-error assertion folded into the test plan intent.

## Standards Gate Report (pre-implementation)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES — this spec's purpose is to extend conformance; adds the writes/commands subsection |
| timezone-strategy | backend | must | ✅ PASSES — diagnostics tz logic kept on DB/service side (per Architect fix), not moved into a provider repo |
| quality-gate | all | must | ✅ PASSES — full ruff+pytest gate mandated per wave |
| type-flow | api/backend/frontend | must | ✅ PASSES — no API types or response schema change; Python source of truth unchanged |
| auth-strategy | backend/frontend/api | must | ✅ PASSES — not touched |
| frontend-state-management | frontend | must | ➖ N/A — backend-only |

No `❌ VIOLATION`. Gate **passes** → cleared for implementation.

## Implementation Log — Wave 1 (2026-06-29)

Implemented on `feat/provider-scoped-wave1`. Full backend suite **689 passed**
(was 661; +28 net), `ruff check` + `ruff format --check` clean.

Files changed:
- `repositories/protocols.py` — added `ProviderLookupError(kind)` +
  `classify_provider_error()`; `CallLookupError` now subclasses it; added
  `BalanceRepository`, `LineDirectoryRepository`, `DiagnosticsRepository` ABCs.
- **balance**: `repositories/balance.py` → `VoipMsBalanceRepository` (owns
  client, error translation); `services/balance.py` → depends on ABC;
  `routers/balance.py` maps `ProviderLookupError`. Tests: repository (rewritten,
  mock client), + new `test_balance_service.py`, `test_balance_router.py`.
- **line directory** (rename of voipms-account): new
  `repositories/line_directory.py`, `services/line_directory.py`; deleted
  `services/voipms_account.py`; rewired `routers/parental_controls.py`
  (context manager `voipms_account_service` → `line_directory_service`). New
  repo + service tests.
- **diagnostics**: `models/diagnostics.py` +`LineDiagnostics`;
  `repositories/diagnostics.py` → `VoipMsDiagnosticsRepository` (owns client +
  gather + degradation + tc re-eval) with translation as pure module functions;
  DB-summary translation kept as `build_parental_controls_summary` /
  `_is_in_active_window` module functions for the service; `services/diagnostics.py`
  → depends on ABC; `routers/diagnostics.py` drops the (unreachable) provider
  `except` clauses. Repo test converted to module-function calls + orchestration
  tests; service test rewritten with a fake repo; router test's three
  impossible provider-error-mapping tests removed. `test_schedule_timezone.py`
  updated to the module `_is_in_active_window`.
- **standard**: `backend-layered-architecture.md` gained the *Repository writes /
  commands* subsection; migration note trimmed to parental_controls, remediation,
  wizard (snapshot exempt).

Notable decisions:
- Provider translation for diagnostics lives as **pure module functions** (like
  the pre-existing `build_pop_map`), not private methods — keeps the granular
  translation unit tests as plain function calls.
- Diagnostics degrades gracefully and never raises provider errors, so the route
  no longer maps them; the removed router tests exercised an unreachable path.

## Deferred follow-ups (from PR #28 review)

Captured from the Wave 1 code review; not blocking, to be picked up in a later
wave or the close-out:

- **Deduplicate provider-error classification.** `repositories/cdr.py::_classify_error`
  duplicates `protocols.py::classify_provider_error`. Left as-is this wave ("no
  CDR churn"); fold CDR onto the shared helper (wrapping the kind in
  `CallLookupError`) when CDR is next touched.
- **Diagnostics route defense-in-depth.** `routers/diagnostics.py` dropped its
  provider `except` clauses because the service degrades and never raises. Valid
  today, but a future unguarded provider call on that path would surface as a
  generic 500 rather than 502/504. Revisit if the diagnostics service grows a
  new provider call outside the graceful-degradation gather.

(PR #28 review nit #1 — repo-level graceful-degradation coverage — was addressed
in this PR: `test_diagnostics_repository.py::TestFetchLineDiagnostics` now covers
sub-account-fail, did-routing-fail, servers-info-fail, and all-four-fail.)

## Wave 2 — Spec session (2026-06-29)

Wave 1 shipped (PR #28, merged). Spec'd **Wave 2 (remediation)** in
`spec-wave2.md` — the first vertical with a real write, exercising the
write/command pattern. Branch `feat/provider-scoped-wave2` off the merged `main`.

Key design: `VoipMsRemediationRepository` owns the client and exposes
`ensure_max_expiry(sub, target)` — an idempotent set-then-verify **command**
(the already-at-target no-write check lives in the command to preserve provider
call counts). Service maps a `MaxExpiryOutcome` → `RemediationResult`.

**The wrinkle** (surfaced by reading the code): `sync_parental_controls`
delegates into `ParentalControlsService`, a Wave 3 giant still coupled to the
client. Resolution: **inject** the PC service (service→service composition) so
`RemediationService` is provider-free now; only the router wiring changes when
Wave 3 lands.

### Persona Review — Wave 2 Spec

**Architect**: Fits the established pattern — repo owns client, intent-named
`ensure_max_expiry` command owns the choreography, service provider-free, API
shaping (`RemediationResult`) kept in the service via an intermediate
`MaxExpiryOutcome`. Endorses putting the idempotency check in the command (call
counts preserved). The service→service injection for the sync path is a sound
transitional seam; flags it as a **NOTE** (a service depending on a concrete
service is acceptable here but Wave 3 should consider moving the sync capability
behind the PC repository's command interface). No blockers. **Approves.**

**QA**: Behavior-preservation strategy sound; the three-outcome `RemediationResult`
mapping (already-set / updated / verify-failed) must reproduce the exact current
detail strings — spec enumerates them. Requires: repo test asserting
`set_sub_account` is **not** called on the already-at-target path (the
idempotency guarantee), verify-mismatch and verify-empty both → `success=False`,
the no-`pc_service` session-missing result, and the injected-service
close-once/no-leak lifecycle. **Approves** with those in the test plan (they are).

### Standards Gate Report (pre-implementation, Wave 2)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES — repo owns client + write command; service provider-free. ℹ️ NOTE: service→service injection for the sync path (transitional; Wave 3 may refine) |
| quality-gate | all | must | ✅ PASSES — full ruff+pytest gate required |
| type-flow | api/backend/frontend | must | ✅ PASSES — API response models unchanged; `MaxExpiryOutcome` is internal domain |
| timezone-strategy | backend | must | ➖ N/A — not touched |
| auth-strategy | backend/frontend/api | must | ➖ N/A — not touched |

No `❌ VIOLATION`. Gate **passes** → cleared for implementation.

## Implementation Log — Wave 2 (2026-06-29)

Implemented on `feat/provider-scoped-wave2`. Full backend suite **707 passed**
(was 689; +18 net), `ruff check` + `ruff format --check` clean.

Files:
- `models/remediation.py` — `MaxExpiryOutcome` domain model.
- `protocols.py` — `RemediationRepository` ABC (`get_max_expiry`,
  `ensure_max_expiry`, `close`).
- `repositories/remediation.py` — `VoipMsRemediationRepository` owns the client;
  `ensure_max_expiry` is the idempotent set-then-verify command (no write when
  already at target); provider errors → `ProviderLookupError`, `ValueError`
  (unknown sub) propagates. `NoReturn`-typed `_raise_domain` helper.
- `services/remediation.py` — provider-free registration-interval logic
  (`MaxExpiryOutcome` → `RemediationResult`, three outcomes); `sync_parental_controls`
  uses the **injected** `pc_service`.
- `routers/diagnostics.py` — registration endpoints build
  `RemediationService(repo=VoipMsRemediationRepository(client))` and map
  `ProviderLookupError`; sync endpoint injects `ParentalControlsService` and
  drops its (dead) provider `except` clauses.
- Tests: all three remediation test modules rewritten (fake repo + stub
  pc_service); added `sync_parental_controls` coverage that didn't exist before.
- Standard migration note: remediation removed; transitional exception noted.

**Honest correction to the spec's leak-gate claim.** `services/remediation.py`
is *not* fully provider-free: `sync_parental_controls` still catches
`VoipMsError`/`httpx` because it delegates to the **unconverted**
`ParentalControlsService` (Wave 3), which raises those directly — catching only
`ProviderLookupError` would have silently changed behavior. The
**registration-interval concern (the actual Wave 2 conversion) is fully
provider-free**; the residual sync-path import is documented in-code and in the
standard, and clears when parental controls converts. This is the real shape of
the injection approach — the service doesn't construct a client, but it must
still handle the exceptions its unconverted collaborator raises.

### PR #29 review (2026-06-29)

Review found one **behavior-preservation defect** (fixed): the empty-accounts
verification path collapsed two distinct detail strings into one, emitting
`"...max_expiry is still  after update"` (double space) instead of the original
`"...could not retrieve sub-account after update"` — an observable `/api` change.
Fix: `MaxExpiryOutcome.actual` is now `str | None` (None = read-back returned no
account); the service maps None → the "could not retrieve" string, mismatch →
the "still {actual}" string. Restored the service-level empty-verify detail test
(should-fix #2) and fixed the repo assertion. Nit: restored `exc_info=True` on
the router's unreachable/upstream remediation log lines. Everything else
confirmed correct (idempotency no-write, field exclusion, `verified` logic,
error translation, sync-path catch equivalence, lifecycle). Full suite 708.

## Wave 3a — Spec session (2026-06-29)

Wave 2 shipped (PR #29, merged). Spec'd **Wave 3a (parental controls)** in
`spec-wave3a-parental-controls.md`. Branch
`feat/provider-scoped-wave3-parental-controls`.

User decisions (via clarifying questions):
- **Boundary = thin commands** (lower risk): new `VoipMsParentalControlsRepository`
  wraps each VoIP.ms op as a command; the service keeps orchestration,
  routing-string encoding, tz conversion, and DB round-trips. Provider-*type*-free
  service; accepted provider-*encoding* leak (routing strings) in the service.
- **Scope = behavior-preserving only**.
- Bonus: clears the Wave 2 remediation transitional exception (PC service now
  raises `ProviderLookupError`).

### Persona Review — Wave 3a Spec

**Architect**: Thin-commands boundary is coherent and matches the lower-risk
intent — provider commands own client calls + translation, the service owns the
battle-tested routing algorithm. Endorses keeping transaction management in the
service (it owns the DB transaction spanning DB-repo + provider writes; provider
commands are individual calls). NOTEs: (1) the accepted routing-string encoding
leak and the tz→reference-clock conversion staying service-side are direct
consequences of the chosen design — document them; (2) the opaque `SubAccountConfig`
shuttled through the service is a minor smell but preserves call counts; (3) two
similarly-named repos (`ParentalControlsRepository` DB vs
`ParentalControlsProviderRepository`) — lean on clear docstrings. No blockers.
**Approves.**

**QA**: Behavior-preservation via the existing PC tests as oracle; the large
service-test rewrite must re-express *every* existing assertion against a
recording fake provider repo. Requires explicit sequence assertions for the
highest-risk paths (del-before-set, 2-schedule TC chaining in
`_update_did_routing_for_schedules`, `enable_controls`), a rollback-on-mid-
choreography-failure assertion, and that the remediation sync tests replace the
raw-exception cases with `ProviderLookupError` (removed, not left dangling).
**Approves** with those in the plan (they are).

### Standards Gate Report (pre-implementation, Wave 3a)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES — repo owns client; service provider-type-free. ℹ️ NOTE: thin-commands variant leaves provider routing-string encoding in the service (deliberate, documented) |
| timezone-strategy | backend | must | ✅ PASSES — tz→reference-clock conversion stays service-side business logic (consequence of thin-commands; correct behavior unchanged) |
| quality-gate | all | must | ✅ PASSES — full ruff+pytest required |
| type-flow | api/backend/frontend | must | ✅ PASSES — no API/schema change |
| auth-strategy | backend/frontend/api | must | ➖ N/A |

No `❌ VIOLATION`. Gate **passes** → cleared for implementation.

## Implementation Log — Wave 3a (2026-06-29)

Implemented on `feat/provider-scoped-wave3-parental-controls`. Full suite **718
passed** (was 707; +11 net — a new repo test module, minus one collapsed
parametrize case), `ruff check` + `ruff format --check` clean. Both leak gates
clean: `services/parental_controls.py` **and** `services/remediation.py` are now
fully provider-type-free.

Files:
- `protocols.py` — `ParentalControlsProviderRepository` ABC + `SubAccountConfig`
  alias.
- **New** `repositories/voipms_parental_controls.py` —
  `VoipMsParentalControlsRepository`: thin command per VoIP.ms op
  (`resolve_sub_account`, `apply_did_routing`, `set_lock_international`,
  `list_voicemails`/`create_voicemail`, `set/delete_caller_id_filter`,
  `create/delete_time_condition`), `NoReturn` error translation.
- `services/parental_controls.py` — constructor now `(session, provider)`; every
  `self._client.*` → `self._provider.*` command; all orchestration, routing-string
  encoding, tz conversion, transactions, and helpers unchanged. Provider-free.
- `routers/parental_controls.py` — context manager builds the provider repo and
  maps `ProviderLookupError`; dropped `VoipMsError`/`httpx` imports.
- `routers/diagnostics.py` — sync endpoint injects the provider-repo-backed PC
  service.
- **`services/remediation.py` — transitional exception CLEARED**: `sync_parental_controls`
  now catches only `ProviderLookupError`; raw `VoipMsError`/`httpx` imports gone.
- Tests: `test_parental_controls_service.py` injects the real thin provider repo
  over a mock client and keeps a `service._client` handle — the existing ~55
  behavioral assertions pass unchanged (thin commands pass through); only the 3
  rollback tests now expect `ProviderLookupError`. New
  `test_voipms_parental_controls_repository.py` (11 tests). `test_parental_controls_router.py`
  error cases inject `ProviderLookupError`. Remediation sync tests reduced to
  `ProviderLookupError` kinds.
- Standard migration note updated; thin-command variant documented; transitional
  paragraph removed.

Notable decision (behavior-preservation over purity): the PC **service tests**
were kept as integration-style tests routing through the *real* thin provider
repo (+ mock client), rather than rewriting ~55 detailed assertions against a
fake. This preserves exact behavioral coverage at low risk; the provider repo
also has its own isolated unit test. A future cleanup could migrate them to a
recording fake if a fully provider-free service-test suite is wanted.

### PR #30 review (2026-06-29)

Behavior-preservation review found **no correctness defect** — provider call
counts verified to map exactly (e.g. `set_time_condition`×4 → `create_time_condition`×4),
sequences/orderings and the 2-schedule TC chaining preserved, error mapping and
rollback semantics unchanged, remediation cleanup confirmed genuinely obsolete.
Findings were coverage gaps, addressed:
- **Should-fix**: strengthened `test_weekday_weekend_tc_chaining` — was asserting
  only `len==2`; now asserts the weekday TC's `routing_nomatch` chains to the
  weekend TC id, the DID routes to the *weekday* TC, and del-before-set on the
  re-created weekday TC. Guards the two misrouting failure modes.
- **Nit**: added repo tests for `get_sub_account_config` (found + not-found
  `ValueError`), the delete commands' error translation, and `create_voicemail`.
- Router log-detail nit: left as-is (aligns with the no-provider-detail-in-logs
  compliance guidance). Standalone `set_lock_international` not-found → 500 is
  identical to `main` (behavior-preserving, out of scope).

Full suite 722 passed.

## Wave 3b — Spec session (2026-06-29)

Wave 3a shipped (PR #30, merged). Spec'd **Wave 3b (wizard)** — the final pair —
in `spec-wave3b-wizard.md`. Branch `feat/provider-scoped-wave3-wizard`.

User decisions (clarifying questions), given the wizard's lazy/per-request client:
- **Injected provider factory** — `WizardService(session, provider_factory)`;
  fully provider-type-free service.
- **from-credentials variant** + `validate_credentials()` for `connect_account`'s
  transient unsaved-creds validation.
- Scope: behavior-preserving only.

### Persona Review — Wave 3b Spec

**Architect**: Factory injection cleanly resolves the lazy/per-account_id client
without leaking a client into the service. Endorses moving `to_*` translation
into the provider repo (deleting the stateless `VoipmsProvisioningRepository`)
and keeping wizard orchestration/transactions in the service. Key call it
validates: provider-status-specific behavior stays correct by having commands
raise **domain** errors — `order_did` → `DIDNotAvailableError`,
`create_sub_account` → new `SubAccountUsernameTakenError` — while the service
keeps the *retry policy*. NOTE: `connect_account` importing the concrete repo for
`from_credentials` is a minor, documented seam (constructs no client). **Approves.**

**QA**: Behavior-preservation via existing wizard tests. Requires: the retry loop
tested via a fake that raises `SubAccountUsernameTakenError` once then succeeds;
best-effort swallow paths (cancel del-sub, post-purchase CallerID, e911-provision
failure) asserted to NOT lose DID/state; call-count preservation for the
create→configure(max_expiry) pair; and the moved `to_*` mapping covered in the
new provider-repo test. **Approves** with those in the plan.

### Standards Gate Report (pre-implementation, Wave 3b)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES — provider repo owns client; service type-free via injected factory. ℹ️ NOTE: documented `from_credentials` repo reference in connect_account |
| quality-gate | all | must | ✅ PASSES — full ruff+pytest required |
| type-flow | api/backend/frontend | must | ✅ PASSES — no API/schema change |
| compliance-awareness | backend | (philosophy) | ✅ PASSES — credential handling unchanged; encrypted at rest; no creds in logs |
| auth-strategy / timezone-strategy | backend | must | ➖ N/A |

No `❌ VIOLATION`. Gate **passes** → cleared for implementation.

## Implementation Log — Wave 3b (2026-06-29)

Implemented on `feat/provider-scoped-wave3-wizard`. Full suite **739 passed**
(was 714; +25 net — two new provider-repo tests, router error-mapping tests,
minus the deleted stateless-provisioning test). `ruff check` + `format` clean.
Leak gate clean for `services/wizard.py` (only the documented
`VoipmsWizardProviderRepository.from_credentials` reference remains).

Files:
- `models/wizard.py` — `SubAccountCreateResult`, and domain errors
  `SubAccountUsernameTakenError`, `InvalidCredentialsError`,
  `IpNotWhitelistedError`, `E911NotActivatableError`.
- `protocols.py` — `WizardProviderRepository` ABC.
- **New** `repositories/voipms_wizard_provider.py` —
  `VoipmsWizardProviderRepository` (owns client; `from_credentials` classmethod;
  reads + write commands; absorbs the deleted `VoipmsProvisioningRepository`
  `to_*` translation; status-aware `_translate` maps `not_available`/`used_username`/
  `invalid_credentials`/`ip_not_enabled`/`no_provision` to domain errors, logs
  provider detail server-side).
- `services/wizard.py` — `WizardService(session, provider_factory)`; `_get_client`
  → `_provider_for` (lazy, cached); every `client.*`+`to_*` → provider command;
  `connect_account` uses `from_credentials` + `validate_credentials`; retry loop
  now catches `SubAccountUsernameTakenError`. Provider-type-free.
- `routers/wizard.py` — injects the factory; context manager maps the domain
  errors + `ProviderLookupError` to the identical 401/422/502/504 responses.
- **Deleted** `repositories/voipms_provisioning.py` +
  `test_voipms_provisioning_repository.py`.
- Tests: `test_wizard_service.py` injects the factory over a mock client with a
  `service._client` handle (behavioral assertions unchanged; connect uses the
  `from_credentials` patch); new `test_voipms_wizard_provider_repository.py` (20);
  `test_wizard_router.py` adds context-manager error-mapping tests.

Same behavior-preservation-over-purity call as Wave 3a: wizard **service** tests
route through the real thin provider repo (+ mock client) rather than a rewrite
against a fake; the provider repo has its own isolated test.

## Rollout complete

All service/repository pairs are provider-scoped. Snapshot remains the sole
(documented) exemption. Standard migration note updated to "complete".

| Wave | Pairs | PR |
|---|---|---|
| Reference | cdr | #27 (merged) |
| 1 | balance, line directory, diagnostics | #28 (merged) |
| 2 | remediation | #29 (merged) |
| 3a | parental controls | #30 (merged) |
| 3b | wizard | this branch |

### PR #31 review (2026-06-29)

Behavior-preservation review caught a **blocking regression** and a should-fix —
both in status-specific error paths introduced by the domain-error mapping, both
fixed:
- **Blocking**: `configure_e911`'s provision step caught only `ProviderLookupError`,
  so a status-specific provision failure (`no_provision` →
  `E911NotActivatableError`, etc.) escaped and hit the router as **422/401**
  instead of the origin's `E911ProvisioningError` (**502**). Fixed by broadening
  the provision catch to wrap the status-specific domain errors too (validate's
  mapping stays untouched). This is safety-relevant (E911).
- **Should-fix**: an exhausted `used_username` retry re-raised
  `SubAccountUsernameTakenError`, which nothing caught → **500** (origin: 502).
  Fixed by mapping it → 502 in the router context manager.
- **Nits**: `no_provision` reverted to `==` (byte-identical to origin); reworded
  the misleading "cached" comment in `_provider_for`.
- Added the two missing regression tests (E911 provision status-failure →
  `E911ProvisioningError`; create-sub-account retry exhausted → propagates) plus
  a router test for the exhausted-retry → 502 mapping.

Full suite 742 passed. Both reviewers across the rollout confirmed no other
behavior change survived.

### PR #31 second-pass review (2026-06-29)

Independent second reviewer confirmed both first-pass fixes are correct/complete
(including that the E911 fix did **not** over-wrap the validate path, and that a
provision *timeout* still → 502-E911 not 504). It found **one more instance of
the same bug class** the first pass and I missed: the other two best-effort
swallow blocks (`cancel_wizard` del-sub-account, `purchase_number` post-purchase
CallerID) were narrowed to `ProviderLookupError` only, so a status-specific
domain error would escape — worst case, cancel aborts and leaves the session
active. Fixed by introducing a `_PROVIDER_FAILURES` tuple (all four
provider-failure types) and using it in all three best-effort/wrap sites. Added
two regression tests (status-specific delete error still cancels; status-specific
CallerID error doesn't fail the purchase). Full suite 744 passed.

The recurring lesson across #31: splitting provider failures into a coarse
`ProviderLookupError` **plus** status-specific domain errors means every blanket
`except VoipMsError` had to become an except of all of them — three sites, two
found only on review.

## Handoff

Wave 3b implemented + two review passes' fixes (PR #31). Merging it **closes the
provider-scoped rollout**.
