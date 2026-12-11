# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

HowdyBox turns vintage rotary and analog phones into parent-controlled home phones for kids, using the VoIP.ms API. It is a working, deployed product (v1.0 MVP complete; see `product-knowledge/PROJECT_STATUS.md`), licensed AGPL-3.0 and self-hostable with a BYO VoIP.ms account.

The core also exposes default-inert **extension hooks** (an app factory, an entry-point extension protocol, provisioning strategies, provider tenancy, a registration policy). A single-family self-host never needs them; keep them generic and keep their defaults inert.

## Architecture

```
React SPA (Vite) → FastAPI (Python 3.12+) → PostgreSQL (SQLModel + Alembic)
                                           → provider adapters (VoIP.ms today)
```

- **Type flow is one-directional**: Pydantic models → FastAPI → OpenAPI → orval → TypeScript types and request functions in `frontend/src/api/generated/`. Python is the source of truth. A few older hand-written types remain in `frontend/src/types/` (CD-007); don't add more.
- **App factory**: `backend/app/main.py::create_app(extensions=...)`. Extensions load from the `howdybox.extensions` entry-point group only when named in `ENABLED_EXTENSIONS` (`backend/app/extensions.py`).
- **Frontend library entry**: `frontend/src/lib.ts` exports the family UI for reuse.

## Tech Stack

| Layer | Tool |
|-------|------|
| Backend | FastAPI, Pydantic v2, Python 3.12+, pip + `backend/.venv` |
| Frontend | React, Vite, Tailwind CSS, TanStack Query, pnpm |
| Database | PostgreSQL, SQLModel, Alembic (code-first migrations) |
| Auth | FastAPI authlib: JWT in httpOnly cookies; email/password, Google, Facebook |
| Lint/format | Ruff (88 cols); ESLint + Prettier |
| Tests | pytest; Vitest; Playwright (`e2e/`, against the VoIP.ms mock) |
| Codegen | orval (`cd frontend && pnpm run generate-api`) |
| CI | GitHub Actions (`.github/workflows/ci.yml`); production deploys on a GitHub release |

## Commands

Run from the repo root. These match the pre-commit hook (husky + lint-staged) and CI; all must pass before work is complete.

- `backend/.venv/bin/ruff check backend/`
- `backend/.venv/bin/ruff format --check backend/`
- `backend/.venv/bin/pytest backend/tests/ -q`
- `frontend/node_modules/.bin/prettier --check --config frontend/.prettierrc "frontend/src/**/*.{ts,tsx}"`
- `frontend/node_modules/.bin/eslint --config frontend/eslint.config.js frontend/src/`
- `cd frontend && pnpm run typecheck`
- `cd frontend && pnpm test`
- `e2e/node_modules/.bin/prettier --check --config e2e/.prettierrc "e2e/**/*.ts"` and `cd e2e && node_modules/.bin/tsc --noEmit` (the browser test itself, `cd e2e && pnpm test`, needs the mock stack: `e2e/README.md`)

Local setup is in `README.md`; `docker-compose up` runs the full stack. Deployment is in `DEPLOY.md`.

## Type Conventions

- **Money values**: strings or integer cents, never floats
- **No `Any`**: all Pydantic models use explicit types, no `Dict[str, Any]`
- **API responses**: always Pydantic response schemas, never raw ORM models
- **Enums**: `StrEnum` (maps to TS union types)
- **Dates**: ISO 8601 strings in JSON; store UTC

## Architectural Standards (Enforced)

These are mandatory (`must` severity). See `product-knowledge/standards/` (index: `index.yml`) for full details.

### Backend: Service → Repository → Client
- **Client** (`app/clients/`) — raw API communication, response-shaped models
- **Repository** (`app/repositories/`, provider code under `repositories/voipms/`) — provider-scoped translators that own their client and raise domain errors
- **Service** (`app/services/`) — provider-agnostic business logic, the only layer routers call

Routers never call repositories or clients directly. Provider shapes never leak past the repository.

### Frontend: TanStack Query + React Context + Custom Hooks
- **TanStack Query** — all server state; **React Context** — client state only, one context per concern
- **Custom hooks** (`src/hooks/`) — the only abstraction components consume; they call generated request functions via `apiFetch`
- No Redux, no Zustand. Components never import `useQuery`, `useContext`, or from `src/api/` directly.

Also enforced: `auth-strategy.md`, `timezone-strategy.md`, `extension-architecture.md`, `type-flow.md`, `quality-gate.md`.

## Compliance Awareness

This project processes sensitive data about children's communications. See `product-knowledge/philosophies/compliance-awareness.md`.

**Always**:
- Credentials via environment variables or encrypted at rest, never in code or logs
- Generic error responses, never PII in stack traces, logs or API errors
- Minimize data collection — don't store what you don't need

**Deferred compliance decisions** are tracked in `product-knowledge/compliance-debt.md`. When a decision defers compliance, add an entry there.

## What belongs in this repository

This repository is public. Keep it to the open-source product: code, generic hook designs, standards and specs. Business material for any hosted offering (pricing, billing, go-to-market, operator flows, competitor analysis) does not belong here, and nor do real phone numbers, account ids or personal email addresses.

## Repository Structure

- `backend/`, `frontend/` — the application
- `docs/voipms/` — VoIP.ms API reference; `docs/hardware/` — rotary phone and ATA notes
- `scripts/` — operational helpers (e.g. `voipms_api_stats.py`)
- `specs/` — feature specifications (dated directories; each has a trace `README.md`)
- `product-knowledge/` — mission, tech stack, roadmap, status, standards, philosophies, personas, compliance debt

## GLaDOS Integration

This project uses GLaDOS workflows (`/glados:spec-feature`, `/glados:implement-feature`, `/glados:verify-feature`, `/glados:recombobulate`, …). They are installed externally and not source-controlled here. GLaDOS maintains `product-knowledge/PROJECT_STATUS.md` as the living summary of current state.
