# Tasks: Codebase Boilerplate

## Phase 1: Backend Scaffold

- [x] **1.1** Create `backend/` with `venv`, Python 3.12+, `requirements.txt` + `requirements-dev.txt`, configure Ruff
- [x] **1.2** FastAPI app (`main.py`, `config.py`, `routers/health.py`), CORS middleware
- [x] **1.3** Database layer (`db.py`, `models/`), SQLModel setup
- [x] **1.4** Alembic init, configure `env.py` for SQLModel metadata
- [x] **1.5** VoIP.ms client (`clients/voipms.py`) — async httpx, generic `_call()`, typed Pydantic response models
- [x] **1.6** Balance repository (`repositories/balance.py`) — translate VoIP.ms response → domain model
- [x] **1.7** Balance service (`services/balance.py`) — business logic layer
- [x] **1.8** Balance router (`routers/balance.py`) — `GET /api/balance` endpoint
- [x] **1.9** Backend tests — health endpoint, VoIP.ms client (mocked), balance repository (5 tests passing)
- [x] **1.10** Verify `ruff check` and `pytest` pass

## Phase 2: Frontend Scaffold

- [x] **2.1** Create frontend via `pnpm create vite`, add dependencies (TanStack Query, Tailwind, etc.)
- [x] **2.2** Configure ESLint, Prettier, Vitest, Tailwind
- [x] **2.3** Set up `src/api/client.ts` (base HTTP config) and directory structure
- [x] **2.4** Application shell — `main.tsx`, `App.tsx`, `QueryClientProvider` setup
- [x] **2.5** Custom hooks (`useHealth.ts`, `useBalance.ts`) — hand-written useQuery calls
- [x] **2.6** Dashboard page with Tailwind (functional — `/frontend-design` polish deferred)
- [x] **2.7** Frontend tests — hook test, component render test (2 tests passing)
- [x] **2.8** Verify `eslint` and `vitest` pass

## Phase 3: Type Generation Pipeline

- [x] **3.1** orval config (`orval.config.ts`), `generate-api` script
- [x] **3.2** Validate pipeline — orval generated types + request functions from live OpenAPI spec

## Phase 4: Docker Compose

- [x] **4.1** Backend Dockerfile (python:3.12-slim, pip)
- [x] **4.2** Frontend Dockerfile (multi-stage, nginx)
- [x] **4.3** `docker-compose.yml` — db + backend + frontend, `.env.example`
- [x] **4.4** Validate `docker-compose up --build` — all services healthy, health endpoint returns `{"status":"ok","database":"connected"}`, nginx proxies /api to backend, frontend served at :3000

## Phase 5: CI

- [x] **5.1** GitHub Actions workflow (`.github/workflows/ci.yml`) — lint + test for both
