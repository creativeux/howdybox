# HowdyBox

An application that turns a vintage rotary phone (or any analog phone) into a parent-controlled home phone for kids — no screens, no apps, no smartphones.

Parents get a guided setup experience, parental controls that no other home phone solution offers, and full visibility into their child's phone activity. Kids get a real phone with real character that they can answer independently.

## Why This Exists

The home landline is dead, but the need for one isn't. Kids aged 5-14 need a way for friends and family to reach them directly, and parents need that to happen without handing over a screen. Setting up a VoIP-based home phone is the most affordable and capable option (~$3-4/month for the underlying service), but the process demands days of research, SIP configuration, and telecom knowledge.

This project wraps the [VoIP.ms](https://voip.ms) API to make that setup accessible to any parent who can plug in a router.

## What It Does

- **Guided setup wizard** — account, sub-account, phone numbers, ATA, and E911 setup from hardware sourcing through first test call
- **Parental controls** — contact whitelisting, per-line time-of-day and day-of-week schedules (timezone-aware), and per-contact emergency override that rings through at any hour
- **Call log** — incoming/outgoing call history with caller identification, grouped by day in the phone's timezone
- **More than one phone** — a household can run several lines and switch between them
- **Balance visibility** — account balance and usage
- **VoIP diagnostics** — health checks for a configured line, with guided fixes (Settings > Help and troubleshooting > Advanced, with your own VoIP.ms account)
- **Family sharing** — invite other parents and guardians to manage the phones with you
- **Account recovery** — a family member can make a one-time password reset link for another; with email set up, "Forgot password?" sends one, and addresses are confirmed by email
- **Spam & robocall protection** *(planned)* — VoIP.ms filtering, Do Not Call guidance, Nomorobo integration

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

The backend also sends email through any SMTP server you configure (optional,
off by default).

**Deploying it:**

- **Self-hosted**: bring your own VoIP.ms account and run `docker compose up`. This is the complete product.
- **Railway**: the maintainer's own deployment runs on [Railway](https://railway.app) (staging + production). See [DEPLOY.md](DEPLOY.md) to do the same.

The core also has optional extension hooks (see [Configuration](#configuration)). They do nothing unless enabled, and a single-family self-host never needs them.

## Tech Stack

| Layer | Choice |
|-------|--------|
| Frontend | React + Vite + Tailwind CSS + TanStack Query |
| Backend | FastAPI (Python 3.12+) + Pydantic v2 |
| Database | PostgreSQL + SQLModel + Alembic |
| Type sharing | Pydantic → OpenAPI → orval → TypeScript |
| Auth | JWT email/password + optional Google/Facebook OAuth (FastAPI + authlib) |
| Deployment | Docker Compose (self-host) · Railway (hosted) |

Full details in [product-knowledge/TECH_STACK.md](product-knowledge/TECH_STACK.md).

## Getting Started

The fastest way to run the full stack is Docker Compose. If you're working on the
code, see [Local development](#local-development-manual) below.

### Run with Docker Compose (recommended)

**Prerequisites:** Docker, and a [VoIP.ms](https://voip.ms) account with API access enabled.

**1. Clone and configure**

```bash
git clone <repo-url> && cd howdybox
cp .env.example .env
# Edit .env: generate ENCRYPTION_KEY, JWT_SECRET, and SESSION_SECRET
# (the file has generation commands inline). OAuth keys are optional.
# Leave DATABASE_URL as-is — Compose points the backend at its own database.
# Set FRONTEND_URL=http://localhost:3000 (the address you open the app at);
# reset links and Google/Facebook sign-in are built from it.
```

**2. Start everything**

```bash
docker compose up --build
```

This builds PostgreSQL, the backend, and the frontend (nginx), runs database
migrations automatically, and serves the app at **`http://localhost:3000`**
(backend at `:8000`).

VoIP.ms credentials are **not** stored in `.env` — each user enters their own in
the app, and they're encrypted at rest with `ENCRYPTION_KEY`.

### Configuration

Everything is set in `.env`; `.env.example` documents each setting. The ones most
people touch:

| Setting | Default | What it does |
|---------|---------|--------------|
| `PASSWORD_AUTH_ENABLED` | `true` | Email/password sign-in. Google and Facebook sign-in turn on when their OAuth keys are set. Google sign-in requires an email address Google has verified. |
| `FRONTEND_URL` | `http://localhost:5173` | The address people open HowdyBox at, such as `https://phone.example.com`. Sign-in redirects, email links and reset links are built from it, so set it in any real deployment. |
| `REGISTRATION_POLICY` | `open` | `invitation_only` lets only invited email addresses sign up. The first account can always be created, so create yours right after deploying. Invitations are not emailed. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TLS` | *(empty)*, `587`, *(empty)*, *(empty)*, *(empty)*, `starttls` | Outgoing email, off until `SMTP_HOST` and `SMTP_FROM` are set. Used for confirming email addresses, for "Forgot password?" reset links (sent only to confirmed addresses) and for notices such as "your password was changed". Without it, anyone in the family can make a reset link for another member in Settings > Family. `SMTP_TLS` is `starttls`, `ssl` or `none` (`none` refuses credentials). |
| `ENABLED_EXTENSIONS` | *(empty)* | Extensions to load from the `howdybox.extensions` entry-point group. Leave empty for a normal self-host. |

## Local development (manual)

For working on the code directly, run the backend and frontend natively with hot reload.

### Prerequisites

- Python 3.12+
- Node.js 22+
- pnpm 9+
- PostgreSQL 16, or Docker (needed for the mock)
- A [VoIP.ms](https://voip.ms) account with API access enabled (not needed
  with the mock: see [Hot reload against the mock](#hot-reload-against-the-mock))

### 1. Clone and configure

```bash
git clone <repo-url> && cd howdybox
cp .env.example .env
# Edit .env: set DATABASE_URL, and generate ENCRYPTION_KEY, JWT_SECRET, and
# SESSION_SECRET (the file has generation commands inline). OAuth keys are optional.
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
cd ../frontend
pnpm install
```

No VoIP.ms account? Skip to [Hot reload against the mock](#hot-reload-against-the-mock).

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

The frontend runs at `http://localhost:5173` and proxies `/api` and `/auth` requests to the backend at `:8000`.

### Developing without VoIP.ms

A local mock of the VoIP.ms API lets you run the whole app, setup wizard
included, without a VoIP.ms account and without creating anything at VoIP.ms.
Email goes to [Mailpit](https://mailpit.axllent.org/), a local inbox, instead
of being sent.

```bash
docker compose -f docker-compose.yml -f docker-compose.mock.yml up
```

- The app is at http://localhost:3000; connect any VoIP.ms credentials in the
  wizard. Read the app's email at http://127.0.0.1:8025.
- The mock starts in the `fresh-account` scenario. Switch with
  `curl -X POST http://localhost:8100/_mock/scenario/low-balance`; list them with
  `curl http://localhost:8100/_mock/scenarios`.
- Skip the wizard: from `backend/`, `.venv/bin/python -m
  app.devtools.provider_mocks seed voipms account-with-ready-phone` signs up a
  new user with one working phone and a week of calls (the address is
  printed; the password is in `backend/.provider-mocks/dev-user.json`).
- The mock stack has its own database volume, so nothing made against the mock
  sits beside data for a real account. Plain `docker compose up` is unchanged.
- A browser test of the whole first run (sign-up to a ready Home) runs against
  this stack: see [e2e/README.md](e2e/README.md).

### Hot reload against the mock

The usual loop for working on the code: Docker runs only the database, the
mock and Mailpit; the backend and frontend run on this machine with hot
reload. No VoIP.ms account is needed. Do steps 1–3 above first (in `.env`,
only the three secrets matter here).

```bash
docker compose -f docker-compose.yml -f docker-compose.mock.yml \
  up -d db voipms-mock mailpit
```

Ports 5432 and 8000 must be free: stop the plain stack's database
(`docker compose stop db`) and, if you ran the whole mock stack, its backend
and frontend (`docker compose -f docker-compose.yml -f docker-compose.mock.yml
stop backend frontend`).

From `backend/`, [`scripts/with-mock`](backend/scripts/with-mock) runs a
command with the mock's settings (its database, the mock, Mailpit), over
`.env`:

```bash
scripts/with-mock .venv/bin/alembic upgrade head
scripts/with-mock .venv/bin/uvicorn app.main:app --reload --port 8000
```

Then, from `frontend/`, run `pnpm dev` and open http://localhost:5173. Sign
up; the confirmation email is at http://127.0.0.1:8025. The scenario, `seed`
and the control API work as above.

- Stop: `docker compose -f docker-compose.yml -f docker-compose.mock.yml stop`
  (`down -v` instead empties the mock's database and state; start the
  services and run the migration again after it).
- Back to a real account: stop these, start the plain database
  (`docker compose up -d db`) and run uvicorn without `scripts/with-mock`.
- After changing the mock's own code: `up -d --build voipms-mock`.

Scenarios, the control API, simulated failures and running it without Docker:
[docs/voipms/mock-server.md](docs/voipms/mock-server.md).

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
│   │   ├── main.py          # create_app(): CORS, routers, extensions
│   │   ├── extensions.py    # Extension loading (howdybox.extensions entry points)
│   │   ├── config.py        # Pydantic BaseSettings (.env)
│   │   ├── email.py         # Outgoing email: SMTP sender + extension hook
│   │   ├── db.py            # SQLModel engine + session
│   │   ├── models/          # Pydantic models (response schemas, domain models)
│   │   ├── clients/         # External API clients (raw HTTP, response-shaped models)
│   │   ├── providers/       # Provider adapter registry (one access point per provider)
│   │   ├── repositories/    # Provider-scoped translators (voipms/) → domain models
│   │   ├── services/        # Business logic (only layer routers call)
│   │   └── routers/         # FastAPI route handlers (auth, account, balance,
│   │                        #   cdr, diagnostics, parental_controls, phones,
│   │                        #   wizard, meta, health)
│   ├── tests/
│   ├── alembic/             # Database migrations
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   ├── Dockerfile
│   └── railway.toml
├── frontend/                # React + Vite + TypeScript
│   ├── src/
│   │   ├── api/
│   │   │   ├── client.ts    # Base HTTP config (hand-written)
│   │   │   └── generated/   # orval output — types + request functions (do not edit)
│   │   ├── hooks/           # Custom hooks (useQuery/useMutation wrappers)
│   │   ├── contexts/        # React Context (client state only)
│   │   ├── components/      # Shared components; ui/ (design-system primitives), shell/ (header, tabs)
│   │   ├── styles/          # Design tokens and component CSS
│   │   ├── FamilyApp.tsx    # Signed-in routes, reused by extensions (lib.ts)
│   │   └── pages/           # Home, Calls, Controls, controls/, settings/, wizard/, sign-in pages
│   ├── orval.config.ts
│   ├── Dockerfile
│   ├── railway.toml
│   └── package.json
├── product-knowledge/       # Mission, tech stack, roadmap, standards, status
├── specs/                   # Dated feature/bugfix/analysis specifications
├── docs/                    # VoIP.ms API and hardware reference
├── scripts/                 # Operational helpers (e.g. voipms_api_stats.py)
├── docker-compose.yml
├── DEPLOY.md
├── .env.example
└── .github/workflows/       # ci.yml, deploy-production.yml
```

### Backend architecture: Service → Repository → Client

All external integrations follow a three-layer pattern:

- **Client** (`app/clients/`) — raw API communication, returns response-shaped Pydantic models
- **Repository** (`app/repositories/`) — provider-scoped: owns its client and translates provider responses into domain models and errors
- **Service** (`app/services/`) — provider-agnostic business logic, the only layer routers call

Routers never call repositories or clients directly, and provider shapes never leak past the repository.

### Frontend architecture: TanStack Query + Custom Hooks

- **TanStack Query** — all server/API state
- **React Context** — client state only (auth, edition, selected phone)
- **Custom hooks** (`src/hooks/`) — the only abstraction components consume

Components reach server and context state through hooks: they never import `useQuery` or `useContext`. From `src/api/` they import only types and `ApiError`; the OAuth callback page's token exchange is the one exception.

### Type generation

Python Pydantic models are the source of truth. TypeScript types are generated via orval:

```bash
cd frontend
pnpm run generate-api    # requires backend running at :8000
```

Never hand-write TypeScript API types. (A few older ones remain in `src/types/`; they're being migrated.)

### Useful commands

| Command | Location | Description |
|---------|----------|-------------|
| `ruff check app/ tests/` | `backend/` | Python lint |
| `ruff format app/ tests/` | `backend/` | Python format |
| `pytest tests/ -v` | `backend/` | Python tests |
| `pnpm run lint` | `frontend/` | ESLint |
| `pnpm run typecheck` | `frontend/` | TypeScript check |
| `pnpm run format` | `frontend/` | Prettier format |
| `pnpm run test` | `frontend/` | Vitest |
| `pnpm run generate-api` | `frontend/` | Regenerate TS types from OpenAPI |
| `alembic upgrade head` | `backend/` | Run migrations |
| `alembic revision --autogenerate -m "msg"` | `backend/` | Create migration |

### Pre-commit hooks

Husky runs on every commit:
- **lint-staged** — `.ts`/`.tsx`: prettier + eslint; `.py`: ruff format + ruff check
- **typecheck** — `tsc -b`
- **tests** — the full backend and frontend suites

### CI

GitHub Actions runs on push/PR to `main`:
- Backend: ruff check, ruff format, a wheel build that checks the migrations ship inside it, pytest
- Frontend: eslint, prettier, tsc, vitest

## Deployment

The app deploys to Railway with isolated staging and production environments:

- **Staging** — auto-deploys on every push to `main` after CI passes
- **Production** — manual deploy via the "Deploy to Production" GitHub Actions workflow, targeting a git tag

Alembic migrations run pre-deploy; Railway health-checks each rollout and rolls back on failure. Full setup, environment variables, release, and rollback instructions are in [DEPLOY.md](DEPLOY.md).

## Hardware

The minimum setup is:

| Component | Example | Approx. Cost |
|-----------|---------|-------------|
| ATA (analog telephone adapter) | Grandstream HT801 | ~$35 |
| Analog phone | Any corded phone, rotary or touchtone | $10-50 |
| Ethernet cable | Cat5e or better | ~$5 |

Total hardware cost: **~$50-90**. No proprietary devices, no vendor lock-in.

## Project Status

**Active development; latest release v1.6.0.** The guided setup wizard, parental controls (contacts, timezone-aware schedules, emergency override), call log, several phones per household, balance, VoIP diagnostics, family sharing, sign-in and account recovery (reset links, optional email) are all implemented and in daily use. Spam and robocall protection and voicemail management are next.

See [product-knowledge/ROADMAP.md](product-knowledge/ROADMAP.md) for the release plan and [product-knowledge/PROJECT_STATUS.md](product-knowledge/PROJECT_STATUS.md) for current state.

## Documentation

- [product-knowledge/MISSION.md](product-knowledge/MISSION.md) — Product mission and positioning
- [product-knowledge/TECH_STACK.md](product-knowledge/TECH_STACK.md) — Architecture and technology choices
- [product-knowledge/ROADMAP.md](product-knowledge/ROADMAP.md) — Release milestones and feature backlog
- [DEPLOY.md](DEPLOY.md) — Railway deployment guide
- [CONTRIBUTING.md](CONTRIBUTING.md) — how to contribute; [SECURITY.md](SECURITY.md) — reporting vulnerabilities
- [docs/voipms/](docs/voipms/) — VoIP.ms API reference and the [local mock](docs/voipms/mock-server.md)

## License

HowdyBox is licensed under the [GNU Affero General Public License v3.0](LICENSE)
(AGPL-3.0). If you run a modified version as a network service, the AGPL
requires you to offer its users the corresponding source.

The hosted HowdyBox service is built on this code and also includes
proprietary extensions that are not part of this repository.

Contributions are covered by [CONTRIBUTING.md](CONTRIBUTING.md) (draft: a
contributor license agreement will be required before non-trivial
contributions are accepted).
