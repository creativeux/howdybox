# Recombobulate Report — 2026-06-28

**Scope**: `full` (observations + standards drift + philosophy alignment + dead code + consistency + documentation staleness)
**Method**: Phase 1 discovery + 4 parallel read-only audit agents. All findings cite `file:line`.

> **STATUS: Awaiting user review (Phase 3).** Nothing below has been changed. Phase 4 executes only user-approved items.

---

## Observation Promotions

**None.** `observations/observed-standards.md` and `observed-philosophies.md` are empty templates — `pattern-observer` has logged nothing since the 2026-06-14 recombobulate cleared them. No pending observations to promote or discard.

---

## Standards Drift

| Standard | Status | Evidence | Recommendation |
|---|---|---|---|
| quality-gate | ⚪ Process | CI lint/format/test gate, not source-auditable | No action |
| auth-strategy | ✅ Aligned | `jwt.py` HS256/60min, `cookie.py` paths `/` & `/auth`, `config.py` gates all match the spec | No action |
| backend-layered-architecture | ⚠️ Partial | Services call `VoipMsClient` methods directly (`services/balance.py:14-16`, `services/parental_controls.py:230,244`); repos are pure translators; routers import `VoipMsError` from `app/clients/` (`balance.py:8`, `parental_controls.py:10`, +3) | **Update standard** to match the evolved, consistent pattern (repo = translator + DB persistence; restate the leak rule as "external shapes must not reach routers or response schemas"). Optional code fix: move `VoipMsError` → `app/errors.py`. |
| frontend-state-management | ⚠️ Partial | `pages/AuthCallbackPage.tsx:22` fetches via `exchangeCodeForToken` outside any hook (real violation). Type-only/`ApiError` imports from `src/api/` in `DiagnosticsCard.tsx:2`, `SetupWizard.tsx:3`. `AuthContext.tsx:24` fetches `/auth/me` inside a provider. | **Fix code**: wrap `exchangeCodeForToken` in a hook. **Update standard**: permit type-only generated imports + shared `ApiError`; declare `AuthContext` session fetch a sanctioned exception. |
| type-flow | ❌ Drifted | `dict[str, Any]` in `models/snapshot.py:71-73` and **API response** `SnapshotReport.raw_data:172`. 5 hand-written TS API type files in `frontend/src/types/` (`parental-controls.ts:1` has `// TODO: Replace with orval-generated`). orval only generates a subset. | **Fix code** (root cause = CD-007: orval pipeline incomplete; wire `response_model=`, regen, delete `src/types/*` mirrors). **Update standard**: carve a narrow documented `Any` exception for opaque raw-JSON storage columns; fix the API-facing `raw_data`. |
| timezone-strategy | ⚠️ Partial (standard stale) | Standard calls per-DID timezone a "known limitation (CD-006)… resolution is to add a per-DID timezone field." That field shipped 2026-06-27 — `app/schedule_timezone.py`, `SUPPORTED_TIMEZONES`, `timezone` on controls models. | **Update standard** to document the implemented solution and reference `schedule_timezone.py`; reconcile CD-006. |

---

## Philosophy Alignment

**separation-of-concerns** — ✅ Aligned with two localized leaks: `repositories/remediation.py:23` returns a raw `dict` (`model_dump()`) instead of a domain model; `repositories/snapshot.py:634+` builds an internal `dict[str, Any]` consumed by all anomaly checks.

**compliance-awareness** — ⚠️ Mostly aligned (good: env-var secrets, Fernet-encrypted VoIP.ms creds, generic client errors, deliberate httpx-logger suppression in `main.py:34-36`), but **three real leaks**:

| # | Severity | Finding | Location |
|---|---|---|---|
| C1 | **High** | `no_provision` branch surfaces the **raw VoIP.ms error message to the API client** — directly contradicting the comment 3 lines below it that says not to | `wizard.py:79-81` |
| C2 | Medium (latent) | VoIP.ms credentials are sent as **GET query params**; on `raise_for_status()` the `HTTPStatusError` message embeds the full URL incl. `api_password`, and routers log the exception (`logger.error(..., exc)`). Rare in practice (API returns HTTP 200 + JSON status), but a real credential-in-logs path the `main.py` suppression does not cover. | `clients/voipms.py:67-75` + `diagnostics.py:61,147,182,214`, `cdr.py:78`, `balance.py:35`, `parental_controls.py:77,107` |
| C3 | Low | Full upstream response dict logged at DEBUG (PII-adjacent: sub-account names, DIDs, voicemail emails) | `clients/voipms.py:84` |

---

## Dead Code Candidates

- **Dead files**: none (backend or frontend — all modules imported by production code).
- **Orphan tests**: none.
- **Dead frontend exports** (High confidence):
  - `getStepPath` — `frontend/src/utils/wizard.ts:3`
  - `SetTimezoneRequest` — `frontend/src/types/parental-controls.ts:34`
  - `SetContactEmergencyRequest` — `frontend/src/types/parental-controls.ts:38`
  - `SetSchedulesRequest` — `frontend/src/types/parental-controls.ts:63`
  - (Minor) `parseCallerName` `utils/calls.ts:47` — redundant `export`, symbol still used in-file.
- **Stale config**:
  - `backend/uv.lock` — **orphaned**. uv is not wired into CI / Dockerfile / railway.toml (all use pip + requirements). The lock contains only the virtual root with zero deps (`pyproject.toml` declares no `[project.dependencies]`/`[tool.uv]`). Candidate for deletion.
  - `backend/pyproject.toml` — **keep**. Vestigial for deps but actively used for `[tool.ruff]` + `[tool.pytest.ini_options]`.
  - `frontend/src/api/generated/default/default.ts` — generated request fns unused (hooks call `apiFetch` directly). Regenerated by orval, so it's a codegen/architecture mismatch (CD-007), not a deletable file.

---

## Consistency Issues

1. **Router error handling — 2 forms.** Canonical `@asynccontextmanager` wrapper (`parental_controls.py:51-113`, `wizard.py:51-104`) vs. inline copy-pasted try/except/finally (`diagnostics.py`, `cdr.py:63-89`, `balance.py`). → adopt the wrapper in diagnostics/cdr/balance.
2. **Catch-all `except Exception` → 500** present in `cdr.py:83`, `balance.py:41` but absent in `parental_controls.py`, `account.py`, most of diagnostics. → all-or-none.
3. **`exc_info=True`** on the httpx-failure log included in diagnostics, omitted in cdr/balance/parental_controls. (Also widens C2's leak surface.)
4. **Domain-error signaling** mixes typed exceptions with bare `raise ValueError` (`services/parental_controls.py` ×11), mapped inconsistently by routers → **404** in `diagnostics.py:153,188` vs **400** in `parental_controls.py:262`. Canonical = typed domain exceptions (`account.py` is the clean exemplar).
5. **Repository return shape** — `remediation.py:23` + `snapshot.py:634+` leak raw `dict`/`Any` vs. the typed-domain-model norm (balance/cdr/diagnostics).
6. **Frontend query keys — 3 forms**: inline simple, inline compound, and `queryKeys.ts` factories (used by only 2 hooks). Canonical = factory functions (best for invalidation coordination).
7. **`queryFn` style** — inline `apiFetch` (~20 hooks) vs. `useAuthConfig.ts:2` indirection through `../api/auth`.
8. **Query-hook return shape** — raw `useQuery` result vs. hand-wrapped `{config,isLoading,error}` (wizard hooks). Mutation hooks are uniform; only query hooks diverge.
9. **Phone digit-strip** duplicated: `utils/phone.py:4` and `models/parental_controls.py:302` both reimplement `re.sub(r"\D","",raw)`. Minor.

---

## Documentation Staleness

| Doc | Status | Specifics |
|---|---|---|
| `compliance-debt.md` | ✅ Current | Freshest doc; CD-006 updated 2026-06-28, CD-014 added. **Source of truth** to reconcile others against. |
| `MISSION.md` | ✅ Current | Evergreen; value props match shipped features. |
| `PROJECT_STATUS.md` | ❌ **Severely stale** | `:8` Phase = "Planning" (app is deployed); `:13` Auth = "Auth.js (Google, Facebook, Apple)" (actually authlib JWT, no Apple); `:25-43` feature checkboxes all `[ ]` but shipped; `:64` compliance list frozen at old CD-001–005; `:71` stale Auth.js "known issue". |
| `ROADMAP.md` | ❌ Stale | `Last Updated 2026-03-04`; Wizard `:14-21`, Balance `:23-26`, Call-Log `:29-33`, CallerID filter `:40` marked `[ ]` but done; OAuth login sits in v2.0 `:85` but already shipped. Project is at v1.0 MVP complete, not v0.1. |
| `standards/timezone-strategy.md` | ⚠️ Stale section | Describes CD-006 per-DID timezone as open future work; it shipped. |
| `standards/type-flow.md` + `frontend-state-management.md` | ⚠️ Aspirational | Present orval-generated types as current fact; orval pipeline incomplete (CD-007). Add "not yet implemented (CD-007)" notes. |

---

## Proposed Phase 4 actions (grouped)

**A. Documentation reconciliation (low risk, high value — pure docs):**
- A1. Rewrite `PROJECT_STATUS.md` header + feature checkboxes + compliance summary to match reality.
- A2. Refresh `ROADMAP.md` checkboxes + Last-Updated stamp + current-milestone marker.
- A3. Update `timezone-strategy.md` to document the shipped solution; reconcile CD-006.
- A4. Add CD-007 "not yet implemented" notes to `type-flow.md` + `frontend-state-management.md`; update `backend-layered-architecture.md` to the evolved repo pattern; add the type-only/`ApiError`/`AuthContext` exceptions to `frontend-state-management.md`.

**B. Dead code removal (low risk):**
- B1. Remove the 4 dead frontend exports + redundant `parseCallerName` export.
- B2. Delete `backend/uv.lock` (orphaned).

**C. Compliance fixes (higher priority — these are latent security/PII issues, arguably their own bugfix branch, not housekeeping):**
- C1. Fix `wizard.py:79-81` raw-error leak (use the generic message like the fallback).
- C2. Stop credentials reaching logs — POST body for VoIP.ms creds or scrub the URL before logging the exception.
- C3. Drop/guard the DEBUG full-response log.

**D. Consistency refactors (medium effort — implementation plans, not blind edits):**
- D1. Adopt the context-manager error wrapper in diagnostics/cdr/balance (covers issues 1–3).
- D2. Replace bare `ValueError` with typed domain exceptions + consistent router mapping (issue 4).
- D3. Fix the two repository raw-dict leaks (issue 5; overlaps separation-of-concerns).
- D4. Standardize frontend query-key factories + hook return shape (issues 6–8) — likely defer/bundle with the CD-007 orval work.

**E. index/formalize (Phase 5):** mark observations processed (n/a — empty), add a Recombobulate entry to `PROJECT_STATUS.md` Recent Changes, update `standards/index.yml` if any standard changes, create `philosophies/index.yml` if needed.
</content>
