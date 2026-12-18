# GLaDOS System Status

This document reflects the *current state* of the codebase and project.
It should be updated whenever a significant change occurs in the architecture, roadmap, or standards.
History lives in the dated `specs/` directories and `git log`; this page keeps only the current picture and the last few changes.

## Project Overview
**Mission**: [MISSION.md](MISSION.md) — A management application that makes VoIP-based home phones accessible for families, providing screen-free communication for kids with parental controls.
**Current Phase**: v1.0 MVP complete and released (latest tag `v1.10.0`); post-MVP iteration. The core is AGPL-3.0 and self-hostable, with default-inert extension hooks (`backend/app/extensions.py`, `create_app(extensions=...)`).

## Architecture
**Stack**: FastAPI (Python 3.12+) + React/Vite (TypeScript) + PostgreSQL + SQLModel/Alembic
**Type sharing**: Pydantic → OpenAPI → orval → TypeScript types and request functions (hooks are hand-written; some older types are still hand-written, CD-007)
**Auth**: FastAPI authlib — JWT (email/password + Google & Facebook OAuth), tokens in httpOnly SameSite=Lax cookies, refresh-token rotation. Google requires a verified email. No Apple.
**Extensions**: `howdybox.extensions` entry-point group, enabled explicitly via `ENABLED_EXTENSIONS`; provisioning strategies, edition features, provider tenancy (DEDICATED / SHARED), registration policy (`open` / `invitation_only`). See `standards/extension-architecture.md`.
**Deployment**: Docker Compose (self-host and local dev); the reference deployment runs on Railway (staging auto-deploys from `main`; production deploys a release tag). See `DEPLOY.md`.
**Full details**: [TECH_STACK.md](TECH_STACK.md)

## Current Focus
- **VoIP.ms mock server** — specced (`specs/2026-12-10_feature_voipmsMockServer/`): run the app and the onboarding wizard locally against an HTTP mock of the VoIP.ms API, with seedable scenarios, a control API and one browser happy-path test. Awaiting owner review; then `/glados:implement-feature` in four PRs.
- **Line provisioning contract (WS8b-2)** — spec approved 2026-12-18; building P1–P2 now, P3–P5 wait for a second adapter (`specs/2026-12-18_feature_lineProvisioningContract/`, §14 Q1–Q9): replace the VoIP.ms-shaped `WizardProviderRepository` with a typed `LineProvisioningRepository`, exact parity. Persona review of draft 1 and two code-checking reviews (drafts 2 and 3) all addressed; standards gate passed.
- **VoIP.ms API reliability** — every provider call logs `voipms_call method=… outcome=… duration_ms=…` (logger `app.metrics.voipms`, since v1.3.0); summarise with `scripts/voipms_api_stats.py`.

## Backlog
- [ ] Follow-ups from the onboarding-seams verification: a PostgreSQL-backed test for the S5 household row lock; hide the invited-register link when password auth is off; tighten `HouseholdNotFoundError`'s type.
- [ ] Provider reliability follow-ups: retry idempotent reads after a timeout; proxy timeout during long writes; empty sub-account search in diagnostics; resolving a partially applied enable (part of WS8b).
- [ ] Package version (`0.1.0`) does not match release tags.
- [ ] Edit contact name — planned (`specs/2026-07-01_feature_editContactName/`); next `/glados:spec-feature`.
- [ ] Spam & robocall protection — captured (`specs/2026-03-04_feature_spam-protection/`); Nomorobo access needs research.
- [ ] Voicemail management
- [ ] Multiple phone support — stays the direction (single-number-only was raised 2026-11-29 and set aside).
- [ ] Apple OAuth

## Architectural Standards (Enforced)

See `product-knowledge/standards/` (index: `standards/index.yml`). All severity `must`:

- **Backend layered architecture** — services are provider-agnostic; repositories are provider-scoped translators owning their client
- **Frontend state management** — TanStack Query + React Context + custom hooks only
- **Type flow** — Python is the source of truth; TypeScript API types generated via orval
- **Auth strategy**, **timezone strategy**, **extension architecture**, **quality gate**

See `product-knowledge/philosophies/separation-of-concerns.md` for the guiding principle.

## Compliance Debt

Tracked in `product-knowledge/compliance-debt.md` (source of truth); philosophy in `product-knowledge/philosophies/compliance-awareness.md`. Open P1 items: CD-003 (structured audit trail), CD-012 (auth-event audit logging), CD-020 (diagnostic snapshots keep call records indefinitely; P1 for shared deployments), CD-021 (invitation email ownership; P1 where unknown households onboard). See the file for the full P2/P3 list.

## Recent Changes
- 2026-12-18: **Provider intent contracts (WS8b-1) released in v1.9.0** (PRs #101–#108): parental controls go through `CallPolicyRepository`; memory provider proves it; architecture guards; v1.9.0 also shipped v1.8.1–v1.8.5 to production.
- 2026-12-07: **Overnight ringing hours**: hours may end at or before they start (7 PM to 7 AM the next morning), and hours that cross midnight only on the carrier's US Eastern clock are no longer refused. Pushed as evening + morning ranges in one VoIP.ms time condition; `ScheduleWrapsMidnightError` removed. Branch `feature/overnight-hours`.
- 2026-11-30: **Invitation onboarding seams** merged (PR #46) and verified PASS by a fresh evaluator (1247 backend / 312 frontend tests). Registration policy, `create_household`, `register_member` + `session_response`, wizard `externalProvisioningStep` slot, `store_external_connection`, shared-tenancy 409. Google sign-in now requires `email_verified`. `specs/2026-11-30_feature_invitationOnboardingSeams/`
- 2026-11-30: **v1.3.0** released — VoIP.ms call metrics (#45), tolerant response parsing and failing-call logging (#44).
- 2026-11-30: **Provider intent contracts (WS8b)** specced as its own feature. `specs/2026-11-30_feature_providerIntentContracts/`
- 2026-11-30: **Extension seams** merged (PR #40; WS1–WS7, WS8a): tenancy hardening, app factory + extension protocol, provisioning strategies, edition config, provider scope, provider write reliability, provider adapter registry. Verified PASS. `specs/2026-07-11_feature_openCoreManagedService/`
- 2026-11-30: Licence drafts (#41), upcoming specs (#42); market and business material moved out of this repository (#43).
