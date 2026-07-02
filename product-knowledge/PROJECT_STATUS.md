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

### 2. Backlog / Upcoming
-   [x] **Provider-scoped repositories** — **rollout complete** (`specs/2026-06-29_feature_providerScopedRollout/`). CDR reference (#27) → Wave 1 balance/line-directory/diagnostics (#28) → Wave 2 remediation (#29) → Wave 3a parental controls (#30) → Wave 3b wizard (in PR, 739 tests green). Every service/repository pair is now provider-scoped; the diagnostics snapshot is the sole documented exemption. `backend-layered-architecture.md` migration note marked complete.
-   [x] **Provider account credentials** — generic `provider_account` table (provider discriminator + encrypted-JSON opaque creds) replacing `voipms_account`; `Phone` has one FK to it; provider-agnostic `ProviderAccountRepository` + per-provider `VoipMsCredentials` value object. Adding a provider now needs no schema migration. **Implemented** on `feat/provider-account-credentials` (`specs/2026-07-01_feature_providerAccountCredentials/`; 754 tests, reversible migration round-trip green). Foundation-only / behavior-preserving.
-   [ ] **Edit contact name** — rename an allowed contact's `display_name` from the contact-row ⋮ menu (inline edit). **Planned / deferred** (`specs/2026-07-01_feature_editContactName/`): small full-stack slice (repo `update_contact_display_name` → service `rename_contact` with tenant isolation + validation → `PUT /contacts/{id}/name` → `useRenameContact` hook). No rename support exists today. Open decision carried to spec: VoIP.ms filter-`note` sync (recommend DB-only; note is portal-only, self-heals on next emergency toggle). Sits on top of the in-flight contacts-row redesign. Next: `/glados:spec-feature`.
-   [ ] Voicemail management
-   [ ] Multiple phone support
-   [ ] Hosted service (multi-tenant, Stripe billing)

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

Partially resolved:
- CD-002: `ENCRYPTION_KEY` still in `.env` (per-user VoIP.ms creds now Fernet-encrypted in DB) (P2)
- CD-006: Schedule timezone — backend + management selector shipped; onboarding capture deferred (P2)

Resolved: CD-001 (JWT auth/RBAC), CD-008 (placeholder user id), CD-009 (token revocation/refresh rotation), CD-010 (auth rate limiting), CD-011 (JWT moved to httpOnly cookie).

## Known Issues / Technical Debt
- Auth resolved: FastAPI authlib JWT (httpOnly cookies, Google/Facebook OAuth) shipped — the earlier Auth.js/Lucia evaluation is closed. Apple OAuth not implemented.
- orval TS codegen pipeline incomplete — API types are hand-written in `frontend/src/types/` (CD-007)
- Nomorobo API access/pricing needs research before spam protection implementation

## Recent Changes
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
- 2026-03-04: Competitive research completed (Tin Can, Pinwheel, ISP providers) — see `docs/market-analysis/`
- 2026-03-04: VoIP.ms API reference consolidated — see `docs/voipms/`
- 2026-03-04: Spam protection feature captured — see `specs/2026-03-04_feature_spam-protection/`
- 2026-03-04: Architectural standards established — backend layering, frontend state management, type flow. See `product-knowledge/standards/`
- 2026-03-04: Call Logging Dashboard feature planned and spec'd — `specs/2026-03-04_feature_callLoggingDashboard/`
