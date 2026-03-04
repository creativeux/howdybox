# HowdyBox

An application that turns a vintage rotary phone (or any analog phone) into a parent-controlled home phone for kids — no screens, no apps, no smartphones.

Parents get a guided setup experience, parental controls that no other home phone solution offers, and full visibility into their child's phone activity. Kids get a real phone with real character that they can answer independently.

## Why This Exists

The home landline is dead, but the need for one isn't. Kids aged 5-14 need a way for friends and family to reach them directly, and parents need that to happen without handing over a screen. Setting up a VoIP-based home phone is the most affordable and capable option (~$3-4/month for the underlying service), but the process demands days of research, SIP configuration, and telecom knowledge.

This project wraps the [VoIP.ms](https://voip.ms) API to make that setup accessible to any parent who can plug in a router.

## What It Does

- **Guided setup wizard** — from hardware sourcing through first test call
- **Parental controls** — contact whitelisting, time-of-day restrictions, call filtering
- **Spam & robocall protection** — VoIP.ms filtering, Do Not Call guidance, Nomorobo integration
- **Call log dashboard** — incoming/outgoing history, caller identification, missed calls
- **Balance visibility** — account balance, usage summary, low-balance alerts

## How It Works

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

**Two deployment models:**

- **Self-hosted (open source)**: Bring your own VoIP.ms account. Single `docker-compose up` deployment.
- **Hosted service** (future): Bring your own device, we handle the VoIP. Managed accounts via VoIP.ms reseller API.

## Tech Stack

| Layer | Choice |
|-------|--------|
| Frontend | React + Vite + Tailwind CSS + TanStack Query |
| Backend | FastAPI (Python 3.12+) + Pydantic v2 |
| Database | PostgreSQL + SQLModel + Alembic |
| Type sharing | Pydantic → OpenAPI → orval → TypeScript |
| Auth | Auth.js (Google, Facebook, Apple OAuth) |

Full details in [TECH_STACK.md](TECH_STACK.md).

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js 22+
- pnpm 9+
- PostgreSQL 16 (or Docker for the database)
- A [VoIP.ms](https://voip.ms) account with API access enabled

### 1. Clone and configure

```bash
git clone <repo-url> && cd howdybox
cp .env.example .env
# Edit .env with your database URL and VoIP.ms credentials
```

### 2. Backend setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

### 3. Frontend setup

```bash
cd frontend
pnpm install
```

### 4. Start the database

Either run Postgres locally, or use Docker for just the database:

```bash
docker compose up db -d
```

### 5. Run database migrations

```bash
cd backend
source .venv/bin/activate
alembic upgrade head
```

### 6. Start the dev servers

**Backend** (from `backend/`):
```bash
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

**Frontend** (from `frontend/`):
```bash
pnpm dev
```

The frontend runs at `http://localhost:5173` and proxies `/api` requests to the backend at `:8000`.

### Alternative: Docker Compose (full stack)

```bash
docker compose up --build
```

This starts PostgreSQL, the backend, and the frontend (via nginx at `http://localhost:3000`).

### IDE Setup (IntelliJ)

Run configurations are included in `.idea/runConfigurations/`:
- **Backend (FastAPI)** — runs uvicorn with `--reload`, uses `backend/.venv` interpreter
- **Frontend (Vite)** — runs `pnpm dev`

Make sure IntelliJ recognizes `backend/.venv/bin/python` as the project interpreter for the backend.

## Development

### Project structure

```
howdybox/
├── backend/                 # FastAPI + Python
│   ├── app/
│   │   ├── main.py          # FastAPI app, CORS, router registration
│   │   ├── config.py        # Pydantic BaseSettings (.env)
│   │   ├── db.py            # SQLModel engine + session
│   │   ├── models/          # Pydantic models (response schemas, domain models)
│   │   ├── clients/         # External API clients (raw HTTP, response-shaped models)
│   │   ├── repositories/    # Translate external → domain models
│   │   ├── services/        # Business logic (only layer routers call)
│   │   └── routers/         # FastAPI route handlers
│   ├── tests/
│   ├── alembic/             # Database migrations
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/                # React + Vite + TypeScript
│   ├── src/
│   │   ├── api/
│   │   │   ├── client.ts    # Base HTTP config (hand-written)
│   │   │   └── generated/   # orval output — types + request functions (do not edit)
│   │   ├── hooks/           # Custom hooks (useQuery/useMutation wrappers)
│   │   ├── contexts/        # React Context (client state only)
│   │   ├── components/      # Reusable UI components
│   │   └── pages/           # Page-level components
│   ├── orval.config.ts
│   └── package.json
├── docker-compose.yml
├── .env.example
└── .github/workflows/ci.yml
```

### Backend architecture: Service → Repository → Client

All external integrations follow a three-layer pattern:

- **Client** (`app/clients/`) — raw API communication, returns response-shaped Pydantic models
- **Repository** (`app/repositories/`) — translates external responses into domain models
- **Service** (`app/services/`) — business logic, the only layer routers call

Routers never call repositories or clients directly.

### Frontend architecture: TanStack Query + Custom Hooks

- **TanStack Query** — all server/API state
- **React Context** — client state only (auth, theme)
- **Custom hooks** (`src/hooks/`) — the only abstraction components consume

Components never import `useQuery`, `useContext`, or from `src/api/` directly.

### Type generation

Python Pydantic models are the source of truth. TypeScript types are generated via orval:

```bash
cd frontend
pnpm run generate-api    # requires backend running at :8000
```

Never hand-write TypeScript API types.

### Useful commands

| Command | Location | Description |
|---------|----------|-------------|
| `ruff check app/ tests/` | `backend/` | Python lint |
| `ruff format app/ tests/` | `backend/` | Python format |
| `pytest tests/ -v` | `backend/` | Python tests |
| `pnpm run lint` | `frontend/` | ESLint |
| `pnpm run format` | `frontend/` | Prettier format |
| `pnpm run test` | `frontend/` | Vitest |
| `pnpm run generate-api` | `frontend/` | Regenerate TS types from OpenAPI |
| `alembic upgrade head` | `backend/` | Run migrations |
| `alembic revision --autogenerate -m "msg"` | `backend/` | Create migration |

### Pre-commit hooks

Husky + lint-staged runs on every commit:
- **`.ts`/`.tsx` files**: prettier + eslint
- **`.py` files**: ruff check + ruff format

### CI

GitHub Actions runs on push/PR to `main`:
- Backend: ruff check, ruff format, pytest
- Frontend: eslint, prettier, tsc, vitest

## Hardware

The minimum setup is:

| Component | Example | Approx. Cost |
|-----------|---------|-------------|
| ATA (analog telephone adapter) | Grandstream HT801 | ~$35 |
| Analog phone | Any corded phone, rotary or touchtone | $10-50 |
| Ethernet cable | Cat5e or better | ~$5 |

Total hardware cost: **~$50-90**. No proprietary devices, no vendor lock-in.

## Project Status

**Phase**: MVP scaffolding complete — backend, frontend, type pipeline, Docker, and CI are functional.

See [ROADMAP.md](ROADMAP.md) for the full release plan.

## Documentation

- [MISSION.md](MISSION.md) — Product mission and competitive positioning
- [TECH_STACK.md](TECH_STACK.md) — Architecture and technology choices
- [ROADMAP.md](ROADMAP.md) — Release milestones and feature backlog
- [docs/voipms/](docs/voipms/) — VoIP.ms API reference
- [docs/market-analysis/](docs/market-analysis/) — Competitive landscape research

## License

TBD
