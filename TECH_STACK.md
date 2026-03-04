<!--
GLaDOS-MANAGED DOCUMENT
Last Updated: 2026-03-04
To modify: Edit directly.
-->

# Tech Stack

## Architecture Overview

Split architecture with a Python backend and React frontend, designed to support two deployment models:

- **Open Source (Self-Hosted)**: BYOD + BYO VoIP account. Single `docker-compose` deployment.
- **Hosted Service**: BYOD + managed VoIP. We act as the VoIP.ms reseller, parents never touch VoIP.ms directly.

```
┌─────────────────┐       ┌─────────────────┐       ┌─────────────┐
│   React SPA     │──────▶│   FastAPI        │──────▶│  PostgreSQL │
│   (Vite)        │  API  │   (Python)       │  ORM  │             │
│                 │◀──────│                  │◀──────│             │
└─────────────────┘       │   ┌───────────┐  │       └─────────────┘
                          │   │ VoIP.ms   │  │
                          │   │ API Client │  │
                          │   └───────────┘  │
                          └─────────────────┘
```

## Frontend

| Choice | Rationale |
|--------|-----------|
| **React** | Largest OSS contributor pool, well-understood component model |
| **Vite** | Fast build tooling, simple config, no unnecessary server complexity |
| **Tailwind CSS** | Rapid, consistent styling without custom CSS sprawl |
| **TanStack Query** | Server state management, caching, loading/error states |
| **React Router** (or TanStack Router) | Client-side routing for SPA |

This is a dashboard behind a login — no SSR needed. If a marketing site is needed later, it can be a separate static site.

## Backend

| Choice | Rationale |
|--------|-----------|
| **FastAPI** | Modern async Python, auto-generated OpenAPI docs, Pydantic validation |
| **Pydantic v2** | Data validation, serialization, and the single source of truth for API types |
| **Python 3.12+** | Latest stable, performance improvements, better typing |

FastAPI was chosen over a Node.js backend to enable future AI/ML functionality (LangChain, OpenAI SDK, etc.) without bridging languages.

## Database

| Choice | Rationale |
|--------|-----------|
| **PostgreSQL** | Standard for multi-tenant SaaS, robust, well-supported |
| **SQLModel** | Bridges SQLAlchemy and Pydantic — ORM models and API schemas share a foundation |
| **Alembic** | Database migrations |

For self-hosted single-user deployments, **SQLite** may be offered as a lightweight alternative.

**Key principle**: The ORM defines the schema (code-first), not the other way around. Database migrations are generated from model changes.

## Type Sharing (Python ↔ TypeScript)

Types flow in one direction: Python is the source of truth.

```
Pydantic Model → FastAPI → OpenAPI spec → orval codegen → TypeScript types + React Query hooks
```

| Layer | Tool |
|-------|------|
| API contract definition | Pydantic response models (never raw ORM models) |
| OpenAPI spec generation | FastAPI (automatic at `/openapi.json`) |
| TypeScript codegen | **orval** — generates types + React Query hooks from OpenAPI |

**Regeneration**: `npm run generate-api` pulls the latest OpenAPI spec and regenerates all TypeScript types and API client code. No hand-written API types in TypeScript.

### Type Fidelity Conventions

- **Money values**: Stored and transmitted as strings or integer cents — never floating point
- **Avoid `Any`**: All Pydantic models use explicit types — no `Dict[str, Any]`
- **Explicit response models**: API endpoints return Pydantic response schemas, not raw ORM models
- **Enums**: Use Python `Enum` with string values — maps cleanly to TypeScript union types
- **Dates**: Serialized as ISO 8601 strings in JSON, parsed on each side

## Authentication

| Choice | Rationale |
|--------|-----------|
| **Auth.js (NextAuth.js)** | OAuth providers (Google, Facebook, Apple) out of the box |

Note: Auth.js is designed for Next.js but can be used with any framework via its core library. If integration with a Vite SPA proves awkward, alternatives:
- **Lucia Auth** — lightweight, framework-agnostic
- **FastAPI auth** — handle OAuth server-side with `authlib` or `python-social-auth`, issue JWTs to the SPA

The hosted service uses OAuth (Google, etc.) for frictionless signup. Self-hosted mode may use simpler local auth.

## Infrastructure

### Hosted Service

| Component | Choice |
|-----------|--------|
| Frontend hosting | Vercel, Cloudflare Pages, or Netlify |
| Backend hosting | Railway, Fly.io, or Render |
| Database | Neon, Supabase, or Railway Postgres |
| Billing | Stripe |
| Monitoring | Sentry (errors), basic health checks |

### Self-Hosted (OSS)

| Component | Choice |
|-----------|--------|
| Deployment | Single `docker-compose.yml` (FastAPI + React + Postgres) |
| Alternative DB | SQLite for single-user simplicity |
| Reverse proxy | Caddy or nginx (optional, for HTTPS) |

Goal: `git clone` → `docker-compose up` → working app.

## Development Tooling

| Tool | Purpose |
|------|---------|
| **uv** or **poetry** | Python dependency management |
| **pnpm** | Node/frontend dependency management |
| **Ruff** | Python linting + formatting |
| **ESLint + Prettier** | TypeScript linting + formatting |
| **pytest** | Python testing |
| **Vitest** | Frontend testing |
| **GitHub Actions** | CI/CD |

## Future Considerations

- **AI/ML**: Python backend enables direct integration with LangChain, OpenAI SDK, Anthropic SDK for features like call log summaries, natural language parental rules, voicemail transcription
- **Mobile app**: If needed, React Native could share components with the React SPA
- **Hardware kit e-commerce**: Stripe already in place for billing, could extend to one-time purchases
