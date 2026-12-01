# Product Plan Spec Trace

**Date**: 2026-03-04
**Status**: Complete

## Session Log
- Started product planning session
- **Roadmap definition**: Discussed MVP features — setup wizard, contact whitelist, spam protection, call log dashboard, time-of-day restrictions, balance visibility. Defined future horizons (v1.1, v1.5, v2.0). Created `ROADMAP.md`.
- **Architecture decision**: Two deployment models identified — open source (BYOD + BYO VoIP account, single Docker Compose) and hosted service (BYOD + managed VoIP, provisioned by a private extension).
- **Tech stack definition**: FastAPI + React/Vite + PostgreSQL + SQLModel. Type sharing via Pydantic → OpenAPI → orval → TypeScript. Auth.js for OAuth. Created `TECH_STACK.md`.
- **Key decisions**:
  - Python backend over Node.js (future AI/ML integration)
  - Vite SPA over Next.js (no SSR needed for dashboard app behind login)
  - Code-first ORM (SQLModel defines schema, not the other way around)
  - Pydantic response models as the type generation boundary (never raw ORM models)
  - Money values as strings/integer cents (never float)

## Artifacts
- `/product-knowledge/ROADMAP.md` — Product roadmap with MVP and future horizons
- `/product-knowledge/TECH_STACK.md` — Full tech stack definition
- `/product-knowledge/PROJECT_STATUS.md` — Updated with architecture and current focus
