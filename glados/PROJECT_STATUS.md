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
**Deployment**: Docker Compose (self-hosted), Vercel + Railway (hosted service)
**Full details**: [TECH_STACK.md](/TECH_STACK.md)

## Current Focus
*This section tracks the immediate work stack. Updates here should be specific.*

### 1. MVP — "First Dial Tone"
-   [ ] **Guided Setup Wizard**: Not started — hardware prep, account connection (self-hosted/hosted fork), DID purchase, sub-account, HT801 config
-   [ ] **Balance & Credit Visibility**: Not started
-   [ ] **Call Log Dashboard**: Not started
-   *v0.1 "Dial Tone" release point — functional managed home phone*
-   [ ] **Spam & Robocall Protection**: Spec captured (`specs/2026-03-04_feature_spam-protection/`)
-   [ ] **Parental Controls**: Needs spec — contact filtering (mode TBD), time-of-day restrictions

### 2. Backlog / Upcoming
-   [ ] Voicemail management
-   [ ] Multiple phone support
-   [ ] Hosted service (multi-tenant, Stripe billing)

## Known Issues / Technical Debt
- Auth.js integration with Vite SPA may need evaluation — fallback to Lucia Auth or FastAPI authlib if awkward
- Nomorobo API access/pricing needs research before spam protection implementation

## Recent Changes
- 2026-03-04: Product planning — MISSION.md, TECH_STACK.md, ROADMAP.md created
- 2026-03-04: Competitive research completed (Tin Can, Pinwheel, ISP providers) — see `docs/market-analysis/`
- 2026-03-04: VoIP.ms API reference consolidated — see `docs/voipms/`
- 2026-03-04: Spam protection feature captured — see `specs/2026-03-04_feature_spam-protection/`
