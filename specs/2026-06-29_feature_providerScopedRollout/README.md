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

## Handoff

Wave 1 ready to commit + PR off `main`. Next: `/glados:verify-feature`, then
`/glados:spec-feature` for Wave 2 (remediation — first real write command).
