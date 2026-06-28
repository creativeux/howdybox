# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

HowdyBox is a management application that turns vintage rotary/analog phones into parent-controlled home phones for kids via the VoIP.ms API. Currently in **planning phase** — architecture and roadmap are defined, implementation has not started.

## Architecture

Split architecture: Python backend + React frontend.

```
React SPA (Vite) → FastAPI (Python 3.12+) → PostgreSQL (SQLModel + Alembic)
                                           → VoIP.ms API Client
```

**Type flow is one-directional**: Pydantic models → FastAPI → OpenAPI spec → orval codegen → TypeScript types + React Query hooks. Python is the source of truth for all API types. No hand-written TypeScript API types.

**Two deployment models**:
- Self-hosted: `docker-compose up` with BYO VoIP.ms account
- Hosted service (future): managed VoIP via reseller API

## Planned Tech Stack

| Layer | Tool |
|-------|------|
| Backend | FastAPI, Pydantic v2, Python 3.12+ |
| Frontend | React, Vite, Tailwind CSS, TanStack Query |
| Database | PostgreSQL, SQLModel, Alembic |
| Auth | Auth.js (OAuth) — may switch to Lucia Auth or FastAPI authlib |
| Python deps | uv or poetry |
| Frontend deps | pnpm |
| Python lint/format | Ruff |
| TS lint/format | ESLint + Prettier |
| Python tests | pytest |
| Frontend tests | Vitest |
| TS codegen | orval (from OpenAPI spec) |
| CI | GitHub Actions |

## Build & Development Commands

> **Note**: No code has been written yet. These are the planned commands based on TECH_STACK.md:

- `npm run generate-api` — regenerate TypeScript types/hooks from OpenAPI spec
- `docker-compose up` — run the full stack locally

## Type Conventions

- **Money values**: strings or integer cents, never floats
- **No `Any`**: all Pydantic models use explicit types, no `Dict[str, Any]`
- **API responses**: always Pydantic response schemas, never raw ORM models
- **Enums**: Python `Enum` with string values (maps to TS union types)
- **Dates**: ISO 8601 strings in JSON

## Architectural Standards (Enforced)

These are mandatory (`must` severity). See `product-knowledge/standards/` for full details.

### Backend: Service → Repository → Client
All external integrations follow this three-layer pattern:
- **Client** (`app/clients/`) — raw API communication, returns response-shaped Pydantic models
- **Repository** (`app/repositories/`) — translates external responses into domain models
- **Service** (`app/services/`) — business logic, the only layer routers call

Routers never call repositories or clients directly. External API shapes never leak past the repository.

### Frontend: TanStack Query + React Context + Custom Hooks
- **TanStack Query** — all server/API state
- **React Context** — client state only (auth, theme), one context per concern
- **Custom hooks** (`src/hooks/`) — the only abstraction components consume
- **orval generates types + request functions only** (no hooks) into `src/api/generated/`
- **`src/api/client.ts`** — hand-written base HTTP config (base URL, interceptors)
- Custom hooks write their own `useQuery`/`useMutation` using generated request functions

No Redux, no Zustand. Components never import `useQuery`, `useContext`, or from `src/api/` directly.

### Type Flow: Python → TypeScript
Python is the single source of truth. No hand-written TypeScript API types. Regenerate with `pnpm run generate-api`.

## Compliance Awareness

This project processes sensitive data about children's communications. Future compliance with SOC 2, NIST, FERPA, and COPPA is anticipated. See `product-knowledge/philosophies/compliance-awareness.md`.

**Always**:
- Credentials via environment variables, never in code or logs
- Generic error responses, never PII in stack traces or API errors
- Minimize data collection — don't store what you don't need

**Deferred compliance decisions** are tracked in `product-knowledge/compliance-debt.md` with priorities and remediation plans. When making a decision that defers compliance, add an entry there.

## Key Design Decisions

- ORM defines the schema (code-first). Migrations generated from model changes via Alembic.
- No SSR — this is a dashboard behind a login. Marketing site would be separate.
- FastAPI chosen over Node.js backend to enable future AI/ML integration without bridging languages.
- SQLite may be offered as a lightweight alternative for self-hosted single-user deployments.

## Repository Structure

- `docs/voipms/` — VoIP.ms API reference
- `docs/market-analysis/` — competitive landscape research
- `docs/hardware/` — rotary phone VoIP research notes
- `specs/` — feature specifications (dated directories)
- `product-knowledge/` — project standards, philosophies, compliance debt, and status
- `product-knowledge/MISSION.md` — product mission and competitive positioning
- `product-knowledge/TECH_STACK.md` — full architecture and technology rationale
- `product-knowledge/ROADMAP.md` — release milestones (MVP → v2.0)

## GLaDOS Integration

This project uses GLaDOS custom commands. They live in `.claude/commands/glados/` but are **externally managed** (installed and updated by GLaDOS) and are intentionally **not source-controlled in this repo** (`.gitignore`d). They are used by the repo but maintained outside its version history. Key commands:
- `/glados:plan-product`, `/glados:spec-feature`, `/glados:plan-feature` — planning workflows
- `/glados:implement-feature`, `/glados:implement-fix` — implementation workflows
- `/glados:review-codebase`, `/glados:retrospect` — review workflows
- `/glados:recombobulate` — consolidate observations into standards

GLaDOS maintains `product-knowledge/PROJECT_STATUS.md` as a living document of current project state.