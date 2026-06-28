# GLaDOS System Status

This document reflects the *current state* of the codebase and project.
It should be updated whenever a significant change occurs in the architecture, roadmap, or standards.

## Project Overview
**Mission**: [MISSION.md](/MISSION.md) — A management application that makes VoIP-based home phones accessible for families, providing screen-free communication for kids with parental controls.
**Current Phase**: Planning

## Architecture
**Stack**: FastAPI (Python 3.12+) + React/Vite (TypeScript) + PostgreSQL + SQLModel/Alembic
**Type sharing**: Pydantic → OpenAPI → orval → TypeScript types + React Query hooks
**Auth**: Auth.js (OAuth — Google, Facebook, Apple)
**Deployment**: Docker Compose (local dev), Railway (staging auto-deploy + production manual deploy)
**Full details**: [TECH_STACK.md](/TECH_STACK.md)

## Current Focus
*This section tracks the immediate work stack. Updates here should be specific.*

### 0. Infrastructure
-   [x] **Railway Deploy**: Implemented and verified — `specs/2026-03-08_feature_railwayDeploy/`
    -   Full stack deployment (backend + frontend + Postgres) to Railway. Two environments: staging (auto-deploy on push to `main`) and production (manual `workflow_dispatch` deploying a git tag via Railway CLI). Config-as-code (`railway.toml`), dynamic port binding, nginx template, Alembic pre-deploy migrations, custom domains on production.

### 0. Codebase Boilerplate
-   [ ] **Project scaffolding**: Planning — `specs/2026-03-04_feature_codebaseBoilerplate/`
    -   Backend (FastAPI + SQLModel + Alembic), Frontend (React + Vite + Tailwind), type generation (orval), Docker Compose (backend + frontend + Postgres), CI (GitHub Actions)

### 0.5. Diagnostic Tooling
-   [ ] **VoIP Diagnostic Tool**: Planning — `specs/2026-03-05_feature_voipDiagnostic/`
    -   Exhaustive VoIP.ms state snapshot for a DID + sub-account, rendered as a structured configuration report with anomaly flags. Triggered from phone status card on dashboard + dedicated `/diagnostic` page. Forces VoIP.ms client API coverage. Pluggable analyzers (inbound call failure, etc.) are future work on top of this data.

### 1. MVP — "First Dial Tone"
-   [ ] **Guided Setup Wizard**: Spec complete, ready for implementation — `specs/2026-03-06_feature_guidedSetupWizard/`
    -   8-step wizard: welcome → account connection → hardware guide → DID purchase → sub-account → ATA config → E911 → test call. Full VoIP.ms API automation, inline hardware guide, mandatory E911. Self-hosted only for MVP. 18 API endpoints, 3 DB tables (VoipmsAccount, Phone, WizardSession), Fernet encryption for credentials. Depends on codebase boilerplate.
-   [ ] **Balance & Credit Visibility**: Not started
-   [ ] **Call Log Dashboard**: Spec complete, ready for implementation — `specs/2026-03-04_feature_callLoggingDashboard/`
-   *v0.1 "Dial Tone" release point — functional managed home phone*
-   [ ] **Spam & Robocall Protection**: Spec captured (`specs/2026-03-04_feature_spam-protection/`)
-   [ ] **Parental Controls**: Spec complete, ready for implementation — `specs/2026-03-05_feature_parentalControls/`
    -   Allowlist-only inbound filtering via CallerIDFiltering, weekday/weekend schedules via TimeCondition, international lock via sub-account. Non-allowlisted → voicemail. Our DB is SoT, VoIP.ms is push-only target. Transactional rollback on push failure.

### 1.5. Account & Family Management
-   [ ] **Invite a Family Member**: Spec complete, ready for implementation — `specs/2026-03-09_feature_inviteFamilyMember/`
    -   Introduces `Account` entity (household), pivoting tenancy from user-scoped to account-scoped. Invite by email — existing users linked immediately, new users auto-linked on registration (no email delivery yet). Equal-access parents, no permission tiers. 3 new DB tables, 5 API endpoints, 11 new files, 17 modified files. 3 phases: Account migration → Invitation + auto-linking → Frontend.

### 2. Backlog / Upcoming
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

Tracked in `product-knowledge/compliance-debt.md`. Philosophy: `product-knowledge/philosophies/compliance-awareness.md`.
- CD-001: No auth/RBAC (P1)
- CD-002: Plaintext secrets in .env (P2)
- CD-003: No structured logging/audit (P1)
- CD-004: No encryption at rest (P2)
- CD-005: No data retention/deletion (P2)

## Known Issues / Technical Debt
- Auth.js integration with Vite SPA may need evaluation — fallback to Lucia Auth or FastAPI authlib if awkward
- Nomorobo API access/pricing needs research before spam protection implementation

## Recent Changes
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
