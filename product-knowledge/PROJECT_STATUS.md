# GLaDOS System Status

This document reflects the *current state* of the codebase and project.
It should be updated whenever a significant change occurs in the architecture, roadmap, or standards.

## Project Overview
**Mission**: [MISSION.md](/MISSION.md) — A management application that makes VoIP-based home phones accessible for families, providing screen-free communication for kids with parental controls.
**Current Phase**: Active development — v1.0 MVP complete and deployed to Railway (staging + production); now in post-MVP iteration

## Architecture
**Stack**: FastAPI (Python 3.12+) + React/Vite (TypeScript) + PostgreSQL + SQLModel/Alembic
**Type sharing**: Pydantic → OpenAPI → orval → TypeScript types + React Query hooks
**Auth**: FastAPI authlib — JWT (email/password + Google & Facebook OAuth), tokens in httpOnly SameSite=Lax cookies, refresh-token rotation. No Apple. (Not Auth.js.)
**Deployment**: Docker Compose (local dev), Railway (staging auto-deploy + production manual deploy)
**Full details**: [TECH_STACK.md](/TECH_STACK.md)

## Current Focus
*This section tracks the immediate work stack. Updates here should be specific.*

### 0. Infrastructure
-   [x] **Railway Deploy**: Implemented and verified — `specs/2026-03-08_feature_railwayDeploy/`
    -   Full stack deployment (backend + frontend + Postgres) to Railway. Two environments: staging (auto-deploy on push to `main`) and production (manual `workflow_dispatch` deploying a git tag via Railway CLI). Config-as-code (`railway.toml`), dynamic port binding, nginx template, Alembic pre-deploy migrations, custom domains on production.

### 0. Codebase Boilerplate
-   [x] **Project scaffolding**: Done — `specs/2026-03-04_feature_codebaseBoilerplate/`
    -   Backend (FastAPI + SQLModel + Alembic), Frontend (React + Vite + Tailwind), type generation (orval), Docker Compose (backend + frontend + Postgres), CI (GitHub Actions)

### 0.5. Diagnostic Tooling
-   [x] **VoIP Diagnostic Tool**: Done — `specs/2026-03-05_feature_voipDiagnostic/`
    -   Exhaustive VoIP.ms state snapshot for a DID + sub-account, rendered as a structured configuration report with anomaly flags. Triggered from phone status card on dashboard + dedicated `/diagnostic` page. Forces VoIP.ms client API coverage. Pluggable analyzers (inbound call failure, etc.) are future work on top of this data.

### 1. MVP — "First Dial Tone"
-   [x] **Guided Setup Wizard**: Done — `specs/2026-03-06_feature_guidedSetupWizard/`
    -   8-step wizard: welcome → account connection → hardware guide → DID purchase → sub-account → ATA config → E911 → test call. Full VoIP.ms API automation, inline hardware guide, mandatory E911. Self-hosted only for MVP. 18 API endpoints, 3 DB tables (VoipmsAccount, Phone, WizardSession), Fernet encryption for credentials. Depends on codebase boilerplate.
-   [x] **Balance & Credit Visibility**: Done
-   [x] **Call Log Dashboard**: Done — `specs/2026-03-04_feature_callLoggingDashboard/`
-   *v0.1 "Dial Tone" release point — functional managed home phone*
-   [ ] **Spam & Robocall Protection**: Spec captured (`specs/2026-03-04_feature_spam-protection/`)
-   [x] **Parental Controls**: Done — `specs/2026-03-05_feature_parentalControls/` (allowed contacts + timezone-aware day-of-week schedules + per-contact emergency override; see also `specs/2026-06-28_feature_timezoneAndTrustedCallers/`)
    -   Allowlist-only inbound filtering via CallerIDFiltering, weekday/weekend schedules via TimeCondition, international lock via sub-account. Non-allowlisted → voicemail. Our DB is SoT, VoIP.ms is push-only target. Transactional rollback on push failure.

### 1.5. Account & Family Management
-   [x] **Invite a Family Member**: Done — `specs/2026-03-09_feature_inviteFamilyMember/`
    -   Introduces `Account` entity (household), pivoting tenancy from user-scoped to account-scoped. Invite by email — existing users linked immediately, new users auto-linked on registration (no email delivery yet). Equal-access parents, no permission tiers. 3 new DB tables, 5 API endpoints, 11 new files, 17 modified files. 3 phases: Account migration → Invitation + auto-linking → Frontend.
-   [x] **Invitation onboarding seams**: Verified (PASS) on `feat/invitation-onboarding-seams`, PR #46 — `specs/2026-11-30_feature_invitationOnboardingSeams/`
    -   S1 `REGISTRATION_POLICY` (`open` default / `invitation_only`, bootstrap for the first user, password + OAuth, `registration_open` in `/auth/config`); S2 `create_household`; S3 `register_member` + `session_response`; S4 `externalProvisioningStep` wizard slot; S5 `store_external_connection`; S6 409 for a sole member's accept under shared tenancy. All inert by default.

### 2. Backlog / Upcoming
-   [x] **Provider-scoped repositories** — **rollout complete** (`specs/2026-06-29_feature_providerScopedRollout/`). CDR reference (#27) → Wave 1 balance/line-directory/diagnostics (#28) → Wave 2 remediation (#29) → Wave 3a parental controls (#30) → Wave 3b wizard (in PR, 739 tests green). Every service/repository pair is now provider-scoped; the diagnostics snapshot is the sole documented exemption. `backend-layered-architecture.md` migration note marked complete.
-   [x] **Provider account credentials** — generic `provider_account` table (provider discriminator + encrypted-JSON opaque creds) replacing `voipms_account`; `Phone` has one FK to it; provider-agnostic `ProviderAccountRepository` + per-provider `VoipMsCredentials` value object. Adding a provider now needs no schema migration. **Implemented** on `feat/provider-account-credentials` (`specs/2026-07-01_feature_providerAccountCredentials/`; 754 tests, reversible migration round-trip green). Foundation-only / behavior-preserving.
-   [ ] **Edit contact name** — rename an allowed contact's `display_name` from the contact-row ⋮ menu (inline edit). **Planned / deferred** (`specs/2026-07-01_feature_editContactName/`): small full-stack slice (repo `update_contact_display_name` → service `rename_contact` with tenant isolation + validation → `PUT /contacts/{id}/name` → `useRenameContact` hook). No rename support exists today. Open decision carried to spec: VoIP.ms filter-`note` sync (recommend DB-only; note is portal-only, self-heals on next emergency toggle). Sits on top of the in-flight contacts-row redesign. Next: `/glados:spec-feature`.
-   [ ] Voicemail management
-   [ ] Multiple phone support — stays on the roadmap. Limiting the self-hosted product to one number per deployment was raised 2026-11-29 and set aside: multi-number remains the direction for now and can be revisited later.
-   [ ] **Hosted service (multi-tenant, Stripe billing)** — **foundation spec ready, amended 2026-11-29 and 2026-11-30** (`specs/2026-07-11_feature_openCoreManagedService/`). Open-core split: this repo stays the complete AGPL-3.0 self-hostable product and gains extension seams; a private `howdybox-cloud` Python package plugs in via `create_app(extensions=...)`. Eight workstreams: WS1 tenancy hardening (account-scope per-DID tables, hard-fail unowned DIDs and other request-supplied provider identifiers), WS2 app factory + extension protocol, WS3 provisioning strategy (now declares provider tenancy and owns purchase authorization), WS4 edition config + frontend seam, WS5 LICENSE/CLA/MISSION, **WS6 provider scope** (correctness when several accounts share one provider account: delegated credentials, scoped reads/writes, snapshot refused), **WS7 provider write reliability** (indeterminate outcomes resolved by read-back; a number order is never re-sent automatically), **WS8 provider portability** (8a: adapter registry, `get_provider`, no provider imports outside a provider package; 8b: intent-level call-policy and provisioning contracts — direction and constraints only, needs its own spec). WS1–WS7 and WS8a passed persona review + standards gate; **WS8b is not cleared**. Next: `/glados:implement-feature` starting with WS1; WS7 can run alongside.

## Architectural Standards (Enforced)

See `product-knowledge/standards/` for full details. All severity `must`:

- **Backend layered architecture** — service → repository → client for all external integrations
- **Frontend state management** — TanStack Query + React Context + custom hooks only
- **Type flow** — Python is source of truth, TypeScript types always generated via orval

See `product-knowledge/philosophies/separation-of-concerns.md` for the guiding principle.

## Compliance Debt

Tracked in `product-knowledge/compliance-debt.md` (source of truth). Philosophy: `product-knowledge/philosophies/compliance-awareness.md`. Summary as of 2026-06-28:

Open:
- CD-003: No structured logging/audit trail (P1)
- CD-004: No encryption at rest (P2)
- CD-005: No data retention/deletion policy (P2)
- CD-007: TS API types hand-written, not yet orval-generated (P2)
- CD-012: No audit logging for auth events (P1)
- CD-013: No password reset/change flow (P2)
- CD-014: Test-stack deprecation + CI/local dependency drift (P3)
- CD-021: Invitation acceptance does not verify email ownership (P1, COPPA) — added 2026-11-30

Partially resolved:
- CD-002: `ENCRYPTION_KEY` still in `.env` (per-user VoIP.ms creds now Fernet-encrypted in DB) (P2)
- CD-006: Schedule timezone — backend + management selector shipped; onboarding capture deferred (P2)

Resolved: CD-001 (JWT auth/RBAC), CD-008 (placeholder user id), CD-009 (token revocation/refresh rotation), CD-010 (auth rate limiting), CD-011 (JWT moved to httpOnly cookie).

## Known Issues / Technical Debt
- Auth resolved: FastAPI authlib JWT (httpOnly cookies, Google/Facebook OAuth) shipped — the earlier Auth.js/Lucia evaluation is closed. Apple OAuth not implemented.
- orval TS codegen pipeline incomplete — API types are hand-written in `frontend/src/types/` (CD-007)
- Nomorobo API access/pricing needs research before spam protection implementation

## Recent Changes
- 2026-11-30: **Invitation onboarding seams verified** (PR #46). Fresh evaluator: PASS, all 17 criteria, gate green (1247 backend / 312 frontend). Google sign-in now requires `email_verified` (the only default-behaviour change; in spec S1, `auth-strategy.md`, CD-021). Follow-ups: a Postgres-backed test for S5's row lock; hide the invited-register link when password auth is off; tighten the `HouseholdNotFoundError` type. Next: merge #46, then the cloud workstreams.
- 2026-11-30: **Invitation onboarding seams implemented** (`specs/2026-11-30_feature_invitationOnboardingSeams/`, branch `feat/invitation-onboarding-seams`). Six default-inert seams: registration policy with bootstrap and one choke point (S1), flush-only `create_household` (S2), `register_member` with a savepoint insert and the public `session_response` (S3, Set-Cookie snapshot unchanged), the wizard's `externalProvisioningStep` slot (S4), `store_external_connection` (S5; extension standard and parent spec now say services-only), and the shared-tenancy accept 409 (S6). `fetchAuthConfig` now returns the generated `AuthConfigResponse`; dead `fulfill_pending_invitation` removed; CD-021 added. New contracts listed in the parent spec's contracts table. Next: `/glados:verify-feature`.
- 2026-11-30: **Invitation onboarding seams specced** (`specs/2026-11-30_feature_invitationOnboardingSeams/`): S1 registration policy (`REGISTRATION_POLICY=open|invitation_only`, first user may always register, every sign-up path incl. OAuth, `registration_open` in `/auth/config` via generated types), S2 `AccountService.create_household` (flush only; one household-creation path), S3 `AuthService.register_member` + shared `_create_password_user` in a savepoint + public `session_response`, S4 `externalProvisioningStep` slot on the wizard, S5 `ProviderConnectionService.store_external_connection` (idempotent, household-exists check; extension-architecture standard rewritten to services-only), S6 409 on sole-member invitation accept under shared tenancy. All inert by default. Personas (Architect/PM/QA): approve with changes, folded in; standards gate PASS after fixes (generated auth-config type, standard edits, no emails in logs, P1 invitation-email-verification debt). Next: implement on `main`.
- 2026-11-30: **WS8b respecified** as its own feature (`specs/2026-11-30_feature_providerIntentContracts/`): `CallPolicyRepository` (attach_line / check / aspect-scoped convergent `apply` / `reconcile`, opaque handles stored by the service, authoritative handles persisted after a failure), typed `LineProvisioningRepository`, frozen v0 call-sequence baseline + 15 reviewed deviations (incl. a found bug: allow-all is ignored when schedules exist), behaviour suite over the VoIP.ms adapter and an in-memory adapter with a ring/busy/voicemail oracle; concurrency recorded as an accepted limit; 10-step rollout (provisioning half separable as 8b-2) ending with removal of the thin-command exception. Drafted autonomously and revised after persona review (Architect/QA/PM: approve with changes, all folded in); standards gate passed; owner decisions pending.
- 2026-11-30: Open-core managed service spec — **amended for provider portability**. Decision: stay on the current provider, keep a switch cheap. The repository contracts already exist, but composition is hard-wired in routers and the parental-controls and wizard contracts expose the provider's mechanism. WS8 added in two parts: 8a (`ProviderAdapter` / `BoundProvider` / registry, `get_provider` as the single access point, `provider_ref` column rename, neutral API fields, architecture test) before WS3/WS6; 8b (declarative `CallPolicyRepository.apply`, typed provisioning, dual-adapter test suite) after the release tag. WS6 adjusted so its provider-specific types stay inside the adapter. Reviewed the same day by Architect, PM and QA (independent reads against the code): all approved with required changes. WS8a revised and cleared (adapter selection before a row exists, connection lifecycle, snapshot access, rename in its own revision, deprecated-field removal point; speculative hooks cut). The first WS8b design could not meet its own parity and failure-handling tests, so WS8b is now a direction with ten constraints and requires its own spec after the release tag.
- 2026-11-29: Open-core managed service spec — **amended for provider tenancy** (`specs/2026-07-11_feature_openCoreManagedService/`). The original draft assumed each account has its own provider account; a reseller deployment has one provider account and one credential, with each household a client inside it. A static audit of the core's provider calls found seven call patterns that would expose or over-read other households' data on a shared account, three writes needing client parameters and one unchecked request parameter. WS3 revised (`ProviderTenancy`, `authorize_purchase`); WS6 added (delegated credentials + `CredentialResolver`, `VoipMsScope`, `VoipMsAccess`, call-by-call scoped behavior, snapshot → 409 under shared tenancy, `VoipMsTransport` extraction); WS7 added (`VoipMsIndeterminateError`, confirm-by-read-back, no automatic re-order). No schema migration added. Self-host behavior unchanged by default. Contract-anchoring release tag moves to after WS6. Personas: Architect, PM, QA — all approve (three findings folded in during review, including a cross-household adoption bug in the first draft of the order read-back); standards gate green. Also noted: multi-number support stays on the roadmap (single-number-only raised and set aside). Next: `/glados:implement-feature` (WS1; WS7 alongside).
- 2026-07-11: Open-core managed service foundation — **spec complete** (`specs/2026-07-11_feature_openCoreManagedService/`). User-confirmed decisions: open-core plugin split (OSS core + private `howdybox-cloud` extension package), AGPL-3.0 + CLA, shared multi-tenant topology. Spec covers OSS-side seams only: tenancy hardening (`account_id` on `parental_controls`/`allowed_contact`/`phone_schedule`, DID-ownership hard-fail replacing the account-client fallback), `create_app()` app factory + `HowdyBoxExtension` protocol (entry-point group `howdybox.extensions`, explicit `ENABLED_EXTENSIONS` gating, per-extension Alembic version tables), `ProvisioningStrategy` registry + `WizardService.complete_account_connection` contract, `GET /api/v1/meta/edition` + frontend `EditionContext`/library entry, LICENSE + MISSION privacy-positioning reconciliation. Reseller client/billing/admin are private-repo work; only contracts specced. Personas: Architect, PM, QA — all approve; standards gate green. Next: `/glados:implement-feature` (WS1 first).
- 2026-07-01: Edit contact name — **planned / deferred** (`specs/2026-07-01_feature_editContactName/`). Rename an allowed contact's `display_name` from the contact-row ⋮ menu (inline edit). No rename support exists today; plan is a thin full-stack slice (repo → service `rename_contact` with tenant isolation + validation → `PUT /contacts/{id}/name` → `useRenameContact`). Open decision for the spec: VoIP.ms filter-`note` sync (recommend DB-only — note is portal-only, self-heals on next emergency toggle). Personas: Architect, Product Manager, QA. Next: `/glados:spec-feature`.
- 2026-07-01: Provider account credentials — generalized credential storage from the VoIP.ms-specific `voipms_account` table to a single `provider_account` table (provider discriminator + opaque Fernet-encrypted JSON blob); `Phone.provider_account_id` is one real FK. New provider-agnostic `ProviderAccountRepository` + per-provider `VoipMsCredentials` value object; reversible Alembic migration (id-reuse, decrypt→re-encrypt, aborts on decrypt failure). Foundation-only/behavior-preserving — no second provider. Verified PASS by a fresh context-isolated evaluator (755 tests, migration round-trip green). Adding a provider now needs no schema migration. See `specs/2026-07-01_feature_providerAccountCredentials/`.
- 2026-06-29: Provider-scoped rollout — **planned** the effort to finish the conversion the CDR vertical started. CDR conforms and the `backend-layered-architecture.md` standard is already reconciled, but six other service/repository pairs still own their client (old layering). Plan: convert all of them (snapshot exempt) phased easy→hard in waves — Wave 1 read-only (balance, voipms_account, diagnostics) + establish the write/command repository pattern the read-only reference left undefined; Wave 2 remediation; Wave 3 the giants (parental_controls, wizard). Personas: Architect, QA. See `specs/2026-06-29_feature_providerScopedRollout/`. **Wave 1 spec ready** (`spec.md`: balance, voipms_account→rename, diagnostics; passed persona review + standards gate). Note: Wave 1 is all reads, so it *designs* the write/command pattern; Wave 2 (remediation) implements the first write. Next: `/glados:implement-feature` for Wave 1.
- 2026-06-28: Provider-scoped repositories — spec drafted (`specs/2026-06-28_feature_providerScopedRepositories/`). Restructures Service → Repository → Client so repositories are *provider-scoped translators* (own their client + provider→HowdyBox translation incl. timezone normalization, behind a `CdrRepository` protocol) and services are HowdyBox-centric/provider-agnostic. CDR is the reference vertical; behavior-preserving. **Revises the enforced `backend-layered-architecture.md` standard** (inverts "service owns I/O"). Relocates `cdr_datetime_to_utc` from the VoIP.ms client into the VoIP.ms CDR repository. To be implemented in a subsequent PR.
- 2026-06-28: Recombobulate (documentation reconciliation) — reconciled this status doc, `ROADMAP.md`, and the `standards/` set against the deployed codebase: corrected the project phase, auth strategy (authlib JWT, no Apple), feature checkboxes, and compliance-debt summary; documented the shipped per-DID timezone solution; flagged orval/type-flow as aspirational (CD-007); updated the backend layered-architecture standard to the evolved repo-as-translator pattern. See `specs/2026-06-28_recombobulate/report.md`
- 2026-06-28: Line timezone UI & emergency callers — per-contact `emergency` flag (rings any hour; allowed contacts subject to operating hours), per-tier CallerID routing (verified VoIP.ms `tc:` filter support), `PUT /timezone` + `GET /timezones` + management timezone selector. Completes CD-006 frontend selector. Onboarding timezone capture deferred (needs `Phone.timezone` plumbing). See `specs/2026-06-28_feature_timezoneAndTrustedCallers/`
- 2026-06-27: Fixed schedule timezone bug — in-hours calls went to voicemail because naive schedule windows were pushed to VoIP.ms (which evaluates Time Conditions in US Eastern). Added per-line IANA `timezone`, conversion to Eastern before push, unique 15-char TC names, and tz-aware/overnight `_is_in_active_window`. Resolves CD-006 (backend). Production stopgap applied + migration verified on local DB. See `specs/2026-06-27_bugfix_scheduleTimezone/`
- 2026-03-09: Invite a Family Member feature spec complete — Account entity, invitation + auto-linking, member management. Standards gate passed. See `specs/2026-03-09_feature_inviteFamilyMember/`
- 2026-03-08: Railway Deploy implemented and verified — Dockerfiles (dynamic port), nginx template, railway.toml configs, production deploy workflow, DEPLOY.md guide. All quality checks pass. See `specs/2026-03-08_feature_railwayDeploy/`
- 2026-03-07: Removed VoIP.ms environment variable credentials — all API calls now use per-user DB-stored credentials via `get_voipms_client()`. Health check uses unauthenticated reachability. See `specs/2026-03-07_chore_removeEnvVarCredentials/`
- 2026-03-06: Guided Setup Wizard spec complete — 8-step wizard, 18 API endpoints, 3 DB tables, Fernet encryption, 2 wizard paths (full/has-hardware), auto-advance for returning users, E911 with skip-with-warning. See `specs/2026-03-06_feature_guidedSetupWizard/`
- 2026-03-05: Parental Controls feature spec complete — allowlist, weekday/weekend schedules, international lock, transactional VoIP.ms push. See `specs/2026-03-05_feature_parentalControls/`
- 2026-03-05: Manual VoIP.ms diagnostic performed — root cause: NAT binding expiration. Report at `docs/voipms/diagnostic-report-2026-03-05.md`
- 2026-03-05: VoIP Diagnostic Tool feature planned — `specs/2026-03-05_feature_voipDiagnostic/`
- 2026-03-04: Product planning — MISSION.md, TECH_STACK.md, ROADMAP.md created
- 2026-03-04: Market research completed (kept outside this repository)
- 2026-03-04: VoIP.ms API reference consolidated — see `docs/voipms/`
- 2026-03-04: Spam protection feature captured — see `specs/2026-03-04_feature_spam-protection/`
- 2026-03-04: Architectural standards established — backend layering, frontend state management, type flow. See `product-knowledge/standards/`
- 2026-03-04: Call Logging Dashboard feature planned and spec'd — `specs/2026-03-04_feature_callLoggingDashboard/`
