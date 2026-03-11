# Plan: Codebase Boilerplate

## Approach

Scaffold bottom-up: database → backend → type generation → frontend → Docker Compose → CI. Each layer is validated before building the next.

---

## Phase 1: Backend Scaffold

### 1.1 Project structure and dependencies
- Create `backend/` directory
- Initialize with `uv init`, set Python 3.12+
- Add dependencies: `fastapi`, `uvicorn`, `sqlmodel`, `alembic`, `psycopg2-binary`, `pydantic[v2]`
- Add dev dependencies: `pytest`, `httpx` (for TestClient), `ruff`
- Configure `ruff` in `pyproject.toml`

### 1.2 FastAPI application
- `backend/app/main.py` — FastAPI app instance, CORS middleware
- `backend/app/config.py` — settings via Pydantic `BaseSettings` (DATABASE_URL, etc.)
- `backend/app/routers/` — router directory with a `health.py` router

### 1.3 Database layer
- `backend/app/models/` — SQLModel models directory
- Create a simple model (e.g., `HealthCheck` or a `PhoneContact` stub) to prove the ORM → DB flow
- `backend/app/db.py` — engine creation, session dependency

### 1.4 Alembic setup
- `alembic init` inside `backend/`
- Configure `env.py` to read `DATABASE_URL` from app config and auto-detect SQLModel metadata
- Generate and apply initial migration

### 1.5 Backend layered architecture (service → repository → client)

Three-layer pattern for all external integrations:

```
Router → Service → Repository → Client
           ↓            ↓            ↓
    business logic   translate    raw API
                     to our       communication
                     models
```

- **Client** (`backend/app/clients/voipms.py`) — raw API communication only. Async HTTP calls to VoIP.ms, returns raw Pydantic models that mirror the VoIP.ms response shapes (e.g., `VoipMsBalanceResponse`). No business logic, no translation to domain models.
  - Base URL: `https://voip.ms/api/v1/rest.php`
  - Auth: `api_username` + `api_password` as query params on every request
  - Uses `httpx.AsyncClient`
  - Generic `_call(method, **params)` base method (all VoIP.ms endpoints follow the same pattern)
  - Error handling: check `status` field, raise typed exceptions on non-success
- **Repository** (`backend/app/repositories/balance.py`) — translates between external shapes and domain models. Takes raw VoIP.ms client responses and maps them into our own domain models (e.g., `AccountBalance`). Also where database reads/writes live when a feature touches both VoIP.ms and Postgres.
- **Service** (`backend/app/services/balance.py`) — business logic layer. Orchestrates repository calls, applies rules, composes responses. This is what routers call.

### 1.6 VoIP.ms balance — proving the pattern
- `backend/app/clients/voipms.py` — client with `get_balance()` calling VoIP.ms `getBalance`
- `backend/app/repositories/balance.py` — maps `VoipMsBalanceResponse` → domain `AccountBalance` model
- `backend/app/services/balance.py` — calls repository, returns domain model (business logic placeholder for now)
- `backend/app/routers/balance.py` — `GET /api/balance`, calls service, returns Pydantic response schema
- `backend/app/config.py` — add `VOIPMS_USERNAME` and `VOIPMS_PASSWORD` to settings (loaded from `.env`)

### 1.7 API endpoints
- `GET /api/health` — queries the database and returns a Pydantic response model
- `GET /api/balance` — full service → repository → client pipeline, returns typed response
- Dedicated response schemas (not raw ORM models, not raw VoIP.ms JSON)

### 1.8 Backend tests
- `backend/tests/test_health.py` — test the health endpoint using FastAPI `TestClient`
- `backend/tests/test_voipms_client.py` — test the client with mocked HTTP responses
- `backend/tests/test_balance_repository.py` — test translation from VoIP.ms response shapes to domain models
- Verify `ruff check` passes
- Verify `pytest` passes

---

## Phase 2: Frontend Scaffold

### 2.1 Project structure and dependencies
- Create frontend via `pnpm create vite frontend --template react-ts`
- Add dependencies: `@tanstack/react-query`, `tailwindcss`, `@tailwindcss/vite`
- Add dev dependencies: `eslint`, `prettier`, `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `orval`
- Configure ESLint, Prettier, Tailwind

### 2.2 State management architecture

Single strategy, three layers with clear boundaries:

```
Component → Custom Hook → TanStack Query (server state)
                        → React Context   (client state)
```

- **TanStack Query** — all server/API state. Caching, refetching, loading/error states. Components never call `fetch` directly.
- **React Context** — app-level client state only (e.g., auth session, theme, sidebar open/closed). Not for server data. Keep contexts small and focused — one context per concern, not a global store.
- **Custom hooks** (`frontend/src/hooks/`) — the only abstraction components consume. Each hook writes its own `useQuery`/`useMutation` calls using orval-generated request functions and types. Components never import `useQuery` or `useContext` directly.

### 2.2.1 orval output strategy

orval is configured to generate **types + request functions only** (no hooks):
- `src/api/generated/` — TypeScript types and request functions from OpenAPI spec (do not edit)
- `src/api/client.ts` — hand-written base HTTP client config (base URL, interceptors, auth headers)
- `src/hooks/` — hand-written hooks that call `useQuery(generatedRequestFn)` with app-specific defaults

This ensures one single place where all data-fetching behavior is defined. No generated hooks, no wrapping layers, no redundancy.

Rules:
- No Redux, no Zustand, no other state libraries
- No prop drilling past 2 levels — extract a context or restructure
- Components never import from `src/api/` directly — only through `src/hooks/`
- Server state and client state never mixed in the same hook

### 2.3 Frontend directory structure
```
frontend/src/
├── api/
│   ├── client.ts           ← hand-written base HTTP config
│   └── generated/          ← orval output: types + request functions (do not edit)
├── hooks/
│   ├── useHealth.ts        ← useQuery + generated request fn
│   └── useBalance.ts       ← useQuery + generated request fn
├── contexts/
│   └── ...                 ← app-level client state (future: auth, theme)
├── components/
│   └── ...                 ← reusable UI components
├── pages/
│   └── Dashboard.tsx       ← page-level components
├── App.tsx
└── main.tsx
```

### 2.4 Application shell
- **Use `/frontend-design` skill** to design and build all UI components
- `frontend/src/main.tsx` — QueryClientProvider wrapping the app
- `frontend/src/pages/Dashboard.tsx` — displays health status and VoIP.ms balance using custom hooks
- `frontend/src/hooks/useHealth.ts` and `useBalance.ts` — wrap orval-generated hooks
- API base URL configurable via env var (`VITE_API_URL`)

### 2.5 Frontend tests
- `frontend/src/hooks/useBalance.test.ts` — test custom hook with mocked query client
- `frontend/src/pages/Dashboard.test.tsx` — basic render test
- Verify `eslint` passes
- Verify `vitest` passes

---

## Phase 3: Type Generation Pipeline

### 3.1 orval configuration
- `frontend/orval.config.ts` — configured to:
  - Fetch OpenAPI spec from `http://localhost:8000/openapi.json`
  - Output **types + request functions only** (no generated hooks) to `frontend/src/api/generated/`
  - Use the axios instance from `src/api/client.ts`
- Add `"generate-api"` script to `frontend/package.json`

### 3.2 Validate pipeline
- Start backend, run `pnpm run generate-api`, verify generated types and request functions match the Pydantic models
- Verify custom hooks in `src/hooks/` use the generated request functions with `useQuery`

---

## Phase 4: Docker Compose

### 4.1 Backend Dockerfile
- `backend/Dockerfile` — multi-stage build, `uv` for dependency install, runs uvicorn

### 4.2 Frontend Dockerfile
- `frontend/Dockerfile` — multi-stage build (node build → nginx serve)

### 4.3 Docker Compose
- `docker-compose.yml` at repo root with three services:
  - `db` — PostgreSQL 16, persistent volume, health check
  - `backend` — FastAPI, depends on `db`, runs Alembic migrations on startup, health check
  - `frontend` — nginx serving the built React app, proxies `/api` to backend
- `.env.example` with required environment variables (not `.env` itself)

### 4.4 Validate
- `docker-compose up --build` starts all three services
- Browser at `http://localhost:3000` renders data fetched from the backend which queried PostgreSQL

---

## Phase 5: CI

### 5.1 GitHub Actions workflow
- `.github/workflows/ci.yml`
- **Backend job**: install uv, install deps, `ruff check`, `pytest`
- **Frontend job**: install pnpm, install deps, `eslint`, `vitest`
- Both jobs run on push/PR to `main`

---

## Directory Structure (Target)

```
howdybox/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── db.py
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   └── ...
│   │   ├── clients/
│   │   │   ├── __init__.py
│   │   │   └── voipms.py        ← raw API communication
│   │   ├── repositories/
│   │   │   ├── __init__.py
│   │   │   └── balance.py       ← translates to domain models
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   └── balance.py       ← business logic
│   │   └── routers/
│   │       ├── __init__.py
│   │       ├── health.py
│   │       └── balance.py
│   ├── tests/
│   │   └── test_health.py
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   ├── alembic.ini
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   │   ├── client.ts        ← base HTTP config
│   │   │   └── generated/       ← orval types + request fns
│   │   ├── hooks/
│   │   │   ├── useHealth.ts
│   │   │   └── useBalance.ts
│   │   ├── contexts/         ← app-level client state (future)
│   │   ├── components/       ← reusable UI components
│   │   ├── pages/
│   │   │   └── Dashboard.tsx
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── orval.config.ts
│   ├── package.json
│   ├── vite.config.ts
│   └── Dockerfile
├── docker-compose.yml
├── .env.example
└── .github/
    └── workflows/
        └── ci.yml
```

## Compliance Considerations

This project will process sensitive information about children's communications. Future compliance with SOC 2, NIST, FERPA, and COPPA is anticipated. The boilerplate phase prioritizes speed but must not introduce patterns that are hard to remediate.

### Do now (low cost, high regret if skipped)
- **No secrets in code or logs**: All credentials via environment variables, `.env` in `.gitignore`
- **`.env.example` with placeholders only**: Never real values
- **HTTPS-ready Docker config**: Backend communicates with Postgres over encrypted connections where possible
- **No PII in error responses**: FastAPI exception handlers return generic messages, not stack traces with data
- **Database connection via `DATABASE_URL`**: Easy to swap to an encrypted managed Postgres later
- **Separation of config from code**: Pydantic `BaseSettings` for all configuration

### Deferred (documented in `product-knowledge/compliance-debt.md`)
- CD-001: Authentication/RBAC (P1)
- CD-002: Secrets manager integration (P2)
- CD-003: Structured logging and audit trail (P1)
- CD-004: Data encryption at rest (P2)
- CD-005: Data retention/deletion policies (P2)

## Decisions & Notes

- **Why `uv` over `poetry`**: TECH_STACK.md lists uv first, it's faster, and simpler for Docker builds.
- **Proxy strategy**: In Docker, nginx in the frontend container proxies `/api` to the backend. In local dev, Vite's dev server proxy handles the same.
- **No auth yet**: Auth is out of scope for boilerplate. Endpoints are unauthenticated.
- **No `.env` committed**: Only `.env.example` with placeholder values. The existing `.env` in `.gitignore` stays ignored.
- **Service → Repository → Client pattern**: All external integrations follow this three-layer architecture. Clients handle raw API communication and return response-shaped Pydantic models. Repositories translate between external shapes and our domain models. Services contain business logic and are the only layer routers call. This keeps each layer independently testable and prevents VoIP.ms response shapes from leaking into the rest of the codebase.
- **VoIP.ms client design**: Thin async wrapper using `httpx`. All VoIP.ms API methods follow the same pattern (GET with query params, JSON response with `status` field), so the client has a generic `_call(method, **params)` base method. Individual methods (e.g., `get_balance`) are thin typed wrappers over it. This makes adding new VoIP.ms methods trivial as features are built.
- **`.env.example` includes**: `DATABASE_URL`, `VOIPMS_USERNAME`, `VOIPMS_PASSWORD`.
- **Frontend UI**: All UI work must use the `/frontend-design` skill to ensure production-grade, distinctive design quality rather than generic boilerplate styling.
- **State management**: TanStack Query + React Context + custom hooks. No Redux, no Zustand. Components consume only custom hooks — never `useQuery` or `useContext` directly.
- **orval output**: Types + request functions only (no generated hooks). Custom hooks in `src/hooks/` write their own `useQuery`/`useMutation` calls using generated request functions. One place for all data-fetching behavior.
- **`src/api/` structure**: `client.ts` (hand-written base HTTP config) + `generated/` (orval output). Components never import from `src/api/` directly.
