# Evaluation — Open-Core Managed Service Foundation (release-tag point)

Evaluator: fresh QA pass, 2026-11-30, branch `feat/open-core-managed-service`
(HEAD `015a346`, base `ce8cf90`). WS8b / success criterion 9b are out of scope
per the brief and are expected to be open.

## What was run

| Check | Result |
|---|---|
| `ruff check backend/` | All checks passed |
| `ruff format --check backend/` | 187 files already formatted |
| `pytest backend/tests/ -q` | **1088 passed**, 1 warning (Starlette httpx deprecation, third-party) |
| `prettier --check` (frontend/src) | clean |
| `eslint` (frontend/src) | exit 0, no findings |
| `pnpm run typecheck` | exit 0 |
| `pnpm test` (Vitest) | **44 files, 287 tests passed** |
| `pnpm run build` | built OK (440 kB JS); `dist/` removed afterwards |
| PostgreSQL 16 (Docker, throwaway) — empty DB | `upgrade head` → `downgrade n4o5p6q7r8s9` → `upgrade head`: all clean |
| PostgreSQL 16 — seeded legacy self-host DB (1 account, 1 phone, a legacy parental-controls DID with **no** phone row, contact, schedule, active wizard session with no phone) | Upgrade: every per-DID row got the sole account's id; legacy DID got a backfilled `phone` row (`billing_type` NULL, `status` provisioning, `sub_account_name` from the PC row); `provider_ref` copied from the legacy columns; wizard session attributed and left active. Downgrade: backfilled phone deleted, original row counts restored. |
| PostgreSQL 16 — same seed + a second account | Upgrade aborts with `TenancyBackfillError` naming the orphan DID; DB left at `n4o5p6q7r8s9`, no `account_id` column added |
| Packaging: `pip install ./backend` into a throwaway venv | Installs `howdybox-backend 0.1.0`; `app/alembic/` (19 versions) shipped; running `core_script_location()` + `command.upgrade(cfg,"head")` from outside the repo reached `q7r8s9t0u1v2 (head)` |
| Extension discovery (throwaway `qa-ext` package with a `howdybox.extensions` entry point registering a router, middleware, an edition feature and a `SHARED` provisioning strategy) | Not enabled → no route, no header, self-host edition. `ENABLED_EXTENSIONS=qa PROVISIONING_STRATEGY=qa_managed EDITION=managed` → route live, middleware header present, edition `{"edition":"managed","provisioning_strategy":"qa_managed","provider_tenancy":"shared","features":["qa_feature"]}` |
| Fail-fast start-up | `ENABLED_EXTENSIONS=bogus`, `PROVISIONING_STRATEGY=bogus`, `PROVIDER=bogus` each raise a clear error at import of `app.main` |
| Running app (uvicorn from the installed package so the repo `.env` was never loaded; all outbound HTTP forced through a dead proxy so nothing could reach VoIP.ms) + Vite dev server, driven with Playwright | See below |

### Interactive run (localhost only, no provider credentials entered)

- `/api/health` → `{"status":"ok","database":"connected","provider":"unavailable","voipms":"unavailable"}` (provider unreachable by construction). OpenAPI marks `HealthResponse.voipms` and `UserResponse.has_voipms_credentials` `deprecated: true`; new fields present and equal.
- `/api/v1/meta/edition` (unauthenticated) → self-host defaults, `Cache-Control: public, max-age=300`.
- Registered a throwaway email/password user in the browser → Dashboard renders the "Connect your VoIP.ms account" not-connected state. Wizard → "I already have the hardware" → Step 2 renders the BYO credentials form (nothing entered).
- Second throwaway user (household B) via curl; inserted a phone + parental-controls + contact row for household A. B → `GET /api/v1/phones/{A's DID}/controls`, `/contacts`, `/api/diagnostics?account={A's sub-account}`, `/api/calls?did={A's DID}`, `DELETE …/contacts/{id}` all → **404 `{"detail":"Phone not found"}`**, identical to a DID that exists nowhere. A on its own DID → 403 "not connected" (no provider row).
- Restarted with the QA extension (shared tenancy): `POST /api/v1/wizard/connect-account` and `/continue` → **409** "This deployment does not use manual credentials". Wizard Step 2 renders **ExternalProvisioningStep** ("Your phone service is provisioned automatically…") and polls `/wizard/status` every 5 s — **but only after the browser's cached edition response was forced to refresh** (see Issue 3).

---

### Acceptance Criteria

| Criterion | Verdict | Evidence |
|-----------|---------|----------|
| 1. Per-DID tables carry `account_id`; queries scoped; unowned DIDs hard-fail; reversible backfilling migration | ✅ PASS | Columns + indexes present on PG; seeded backfill (phone join, sole-account fallback, phone-row backfill) and multi-account abort observed on PG; downgrade restores shape. `get_provider` raises `PhoneNotOwnedError` before any client exists (no fallback). Live cross-tenant probes all 404. `migrate_account_resources` moves the per-DID rows. |
| 2. `create_app(extensions=...)`; `uvicorn app.main:app` works; extensions register routers/middleware/startup/handlers; entry-point discovery gated by config | ✅ PASS | `main.py` factory; uvicorn ran unchanged. Real installed entry-point extension registered router + middleware + registries; installed-but-unlisted did nothing; unknown slug fails start-up. Exception-handler and lifespan registration covered by `test_extensions.py`. |
| 3. `ProvisioningStrategy` seam; `byo_credentials` behaviour-identical; second strategy can drive account-connection via documented core API | ✅ PASS | `app/services/provisioning.py`; `WizardService.complete_account_connection` + `open_wizard_service`; BYO endpoints 409 under a non-BYO strategy (observed live); 842-line `test_provisioning_strategy.py` covers 404/503/402 and veto-before-order. Completion against a live provider not exercisable (no provider calls allowed). |
| 4. `GET /api/v1/meta/edition` typed payload; frontend hook + context; account step per strategy | ✅ PASS (with warning) | Endpoint typed (`EditionResponse`, `Edition`, `ProviderTenancy` generated via orval). `useEdition` → `EditionProvider` → `useEditionContext`; AccountStep switches on strategy (observed both variants in the browser). Caching/fallback behaviour is a warning (Issues 3, 4). |
| 5. LICENSE AGPL-3.0; README license section; MISSION reconciled; contribution policy decided & documented; compliance debt logged | ✅ PASS | LICENSE 661 lines, verbatim AGPL-3.0 header; README §License; CONTRIBUTING requires a CLA (marked DRAFT, no CLA text — per owner decision); SECURITY.md drafted; MISSION two-track stance; CD-016…CD-019 in `compliance-debt.md`. |
| 6. Self-host unchanged end-to-end; full quality gate green | ✅ PASS (with notes) | All gates green. Same wizard flow and endpoints with defaults; docker-compose unchanged. Additive API changes beyond the two renamed fields: `GET /api/diagnostics/snapshot/availability` and `PurchaseNumberResponse.adopted_earlier_order` (both additive, spec-driven by WS6/WS7). |
| 7. Shared-tenancy isolation: listings scoped, no foreign data in responses or provider calls, snapshot refused; dedicated sends no scope params | ✅ PASS | `test_shared_tenancy_isolation.py` (every router, recording fake with two households, snapshot 409 with zero calls, dedicated sends no `client`/`reseller_*`), `test_provider_scope.py` (1098 lines). Live: snapshot action hidden under `shared`. Not verifiable against a real shared account (expected open live checks). |
| 8. Lost number order resolved by read-back; bought number always recorded; never ordered twice; nothing recorded on a guess | ✅ PASS (with warning) | Transport classifies timeout/empty/non-JSON/5xx as indeterminate; `order_did` never retries, reads back; pending order persisted in the session and read back before any re-order; `_assert_did_adoptable` blocks adoption of another household's number. See Issue 5 (adopted earlier order is recorded with the *new* request's billing type). |
| 9a. No provider import outside provider package + composition root (architecture test); routers use `get_provider`; API unchanged apart from two added fields | ✅ PASS | `test_architecture.py` (AST, relative + importlib, fixture self-test); allow-list exactly the three spec'd modules; grep confirms no router/service import of `app.clients`/`app.repositories.voipms` outside the allow-list. Two added fields present, old ones deprecated and validated equal. |
| 9b. (WS8b) | n/a — out of scope | Expected open. |

### Standards Compliance

| Standard | Verdict | Notes |
|----------|---------|-------|
| backend-layered-architecture | ✅ | Routers → services → repositories via `get_provider`; enforced by architecture test. Service still composes `account:{sub}` routing strings (accepted thin-command exception until WS8b). |
| frontend-state-management | ✅ | Edition is server state in TanStack Query, exposed via one context; components use `useEditionContext()` only. Pre-existing sanctioned type-only imports from `api/generated`. |
| type-flow | ✅ | `EditionResponse`, `ProviderTenancy`, deprecated fields all generated; no hand-written API types added. |
| quality-gate | ✅ | All seven gate commands + build green; migration round-trip green on PostgreSQL. |
| auth-strategy | ✅ | Edition endpoint intentionally unauthenticated and discloses only flavour; all tenant endpoints still cookie-JWT gated; CSRF header middleware unchanged. |
| timezone-strategy | ✅ (unverified live) | Scoped CDR goes through `_cdr_datetime_to_utc`; `getResellerCDR` timezone quirk is an expected pre-production live check. |
| extension-architecture (new) | ⚠️ | Rules implemented and tested. Gaps: no frontend seam to substitute the wizard's account step (Issue 2); edition UI fails open to self-host defaults (Issue 4). |
| compliance-awareness | ⚠️ | Generic 404/503/402 details, no identifiers echoed, credential-free transport errors. But the household's real DID/sub-account and Railway service IDs remain in tracked files (owner-flagged in README, not fixed) — must be resolved before the repo is made public (Issue 7). |
| separation-of-concerns | ✅ | Provider vocabulary confined to `repositories/voipms/`; generic `CredentialResolver` in `app/providers/`. |

### Persona Reviews

**Architect.** The composition is sound: one access point (`get_provider`), a string-keyed adapter registry, start-up checks after the extension loop, and an AST test that actually fails on a fixture. Extension DB rules and packaging (migrations shipped in the wheel, `core_script_location`) work from a real install. Two architectural concerns. First, the deploy-window analysis was applied only to the `provider_ref` rename: the WS1 and wizard-session migrations add `NOT NULL` `account_id` columns with no server default, and Railway's `preDeployCommand` keeps the previous release serving against the new schema, so the old release's inserts into `parental_controls`, `allowed_contact`, `phone_schedule` and `wizard_session` will fail for the length of the deploy window. Second, the frontend composition contract says the cloud app "owns only its shell … and imports everything else", but `SetupWizard` hard-codes `AccountStep`, so a managed `ManagedProvisioningStep` can only be mounted by copying `SetupWizard`. The package version (`0.1.0`) also does not match the repo's release tags (`v1.2.9`), which matters once extensions pin core by version.

**Product Manager.** For the self-hoster nothing visibly changed, which is the goal; the wizard and dashboard behave as before. The managed path is only a seam, and that is in scope. The legal text is properly marked draft with no CLA adopted, matching the owner decision. Before any public promotion, the private household number in tracked files and the unenabled private vulnerability reporting are must-dos; they are flagged but still open. Under shared tenancy the dashboard still says "connect your VoIP.ms credentials" — acceptable under the non-goal of provider-neutral wording, but it will confuse managed customers and should be on the cloud launch checklist.

**QA.** The test suite is large and targeted: two-household recording fakes, call-log assertions, migration tests that model a real legacy DB. I reproduced the migrations on PostgreSQL rather than SQLite and they hold, including the abort path. Live probes confirmed 404 parity between "another household's" and "nonexistent". Edge cases I found: the edition response is browser-cached for 5 minutes, so after switching strategy the old account step rendered until I forced a refresh; on a fetch failure the UI falls back to self-host defaults and shows BYO/snapshot UI on a managed deployment (backend still refuses, so it is UX, not a leak); re-submitting a purchase after an unconfirmed order adopts the earlier number but records the new request's billing type; downgrading `o5p6…` deletes *every* phone with NULL `billing_type`, which includes lines adopted from the DID listing after upgrade, not only migration backfills.

### Issues Found

1. **Rolling-deploy window breaks writes on the previous release.** `o5p6q7r8s9t0` adds `account_id NOT NULL` (no server default) to `parental_controls`, `allowed_contact`, `phone_schedule`; `q7r8s9t0u1v2` does the same to `wizard_session`. `backend/railway.toml` runs `preDeployCommand = "alembic upgrade head"` while the old deployment serves (the README's own deploy analysis at README.md:917–935 says "It rolls"), so the old code's inserts (add contact, set schedule, enable controls, start wizard) fail until cut-over. Only the rename was split into expand/contract. Where: `backend/alembic/versions/o5p6q7r8s9t0_account_scope_per_did_tables.py:150-165`, `q7r8s9t0u1v2_wizard_session_account.py:96-107`. Severity: **warning** (short window, single hosted household today; fix with a nullable/expand step or an explicit maintenance deploy).
2. **No frontend seam to replace the wizard's account step.** `frontend/src/pages/SetupWizard.tsx:10,186` imports and renders `AccountStep` directly; `lib.ts` says "a managed app swaps the account step" but there is no prop/slot/registry, so the cloud app must fork `SetupWizard`, contrary to the spec's "imports everything else". Severity: **warning** (contract gap before the anchoring tag; `lib.ts` is only "best-effort until v2.0").
3. **Edition response cached for 5 minutes by the browser.** `backend/app/routers/meta.py:11` (`public, max-age=300`). Observed: after restarting with a different strategy, the browser served the old `self_hosted` response from cache and rendered the BYO form. Severity: **note** (only on strategy change; spec says "static, cacheable").
4. **Edition UI fails open.** `frontend/src/contexts/EditionContext.tsx:21-27` falls back to `SELF_HOSTED_EDITION` on any error/3 s timeout (`useEdition.ts:8`), so a managed deployment shows the BYO credentials form and the Full Diagnostic action during an edition outage. Backend still returns 409, so no data leak. Severity: **warning**.
5. **Adopted earlier order recorded with the wrong plan.** `backend/app/services/wizard.py:568-581,627-643`: when a re-submission finds the *earlier* unconfirmed number was bought (`adopted_earlier_order`), the phone row is written with the new request's `billing_type`/`friendly_name`; the pending marker stores only the DID. Severity: **warning** (money-adjacent record can disagree with what was ordered).
6. **WS1 downgrade deletes post-upgrade adopted phones.** `o5p6q7r8s9t0…py:171` deletes every `phone` with `billing_type IS NULL`; `repositories/phone.py:67-74` adopts listed DIDs with `billing_type=None` after upgrade, so those rows (and any name the user gave them) are lost on downgrade. Severity: **note**.
7. **Private identifiers in tracked files before going public.** Railway service IDs in `.github/workflows/deploy-production.yml:22-23`; the household's DID/sub-account in older specs, a migration and tests (owner-flagged at README.md:1686-1690, unresolved; also in git history). Severity: **warning** (must be handled before the repo is published, not before the tag).
8. **Package version does not match release tags.** `backend/app/__init__.py:3` is `0.1.0`; repo tags are `v1.2.x` and the contract table expects a `v1.x` anchor. An extension cannot express a version constraint on core. Severity: **warning** (bump before cutting the tag).
9. **Installed package looks for `.env` under the venv.** `backend/app/config.py:10,93` derives `PROJECT_ROOT` from the file path; installed, it resolves to `<venv>/lib/python3.12/.env`. Harmless, surprising. Severity: **note**.
10. **Managed users see "connect your VoIP.ms credentials" copy.** `frontend/src/components/SetupRequired.tsx:9-10` is used by the Dashboard regardless of tenancy. Accepted non-goal (provider-neutral wording); log for cloud launch. Severity: **note**.
11. Pre-existing, not from this branch: registration with a reserved-domain email shows the raw Pydantic error JSON on the register page. Severity: **note**.

### Overall Verdict

**PASS** — all in-scope acceptance criteria (1–8, 9a) are met, the full quality gate is green, migrations round-trip on PostgreSQL with real legacy data, packaging works from a clean install, and live probes confirm cross-tenant 404s and gated extension loading. There are no blocking issues. Before cutting the release tag, fix warnings 1 (deploy-window `NOT NULL` adds), 5 (billing type on adopted order) and 8 (package version). Decide on 2 (wizard step seam) as part of the frontend contract, and resolve 7 before the repo is made public.

Cleanup: the Postgres container, uvicorn, Vite, the browser, the build output and the Playwright files were all stopped or removed. The throwaway venv and extension were deleted.
