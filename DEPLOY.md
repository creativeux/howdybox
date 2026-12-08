# Deployment Guide

HowdyBox deploys to [Railway](https://railway.app) with two environments:

- **Staging** — auto-deploys on every push to `main` after CI passes
- **Production** — manual deploy via GitHub Actions targeting a git tag

## Architecture

```
Railway Project
├── Staging Environment
│   ├── PostgreSQL (plugin)
│   ├── Backend (Dockerfile)
│   └── Frontend (Dockerfile + nginx)
└── Production Environment
    ├── PostgreSQL (plugin)
    ├── Backend (Dockerfile)
    └── Frontend (Dockerfile + nginx)
```

Each environment is fully isolated with its own database, services, and domain.

## Staging

Staging auto-deploys when you push to `main`:

1. Push to `main`
2. GitHub Actions CI runs (lint, test, typecheck)
3. CI passes → Railway auto-deploys both services
4. Alembic migrations run via `preDeployCommand` before the backend starts
5. Health checks verify the deploy; Railway rolls back on failure

Staging is available at Railway's default `*.up.railway.app` domains.

## Production

Production deploys are manual, triggered by a git tag:

```bash
# Create and push a tag
git tag v0.1.0
git push origin v0.1.0

# Then go to GitHub Actions → "Deploy to Production" → Run workflow → enter "v0.1.0"
```

The workflow:
1. Checks out the tag
2. Verifies the tag is on `main`
3. Deploys backend via `railway up --ci`
4. Deploys frontend via `railway up --ci`

## First-Time Setup

### 1. Create Railway Project

1. Go to [railway.app](https://railway.app) and create a new project
2. Connect your GitHub repository

### 2. Add Services

In the Railway dashboard:

1. **Add PostgreSQL** — click "New" → "Database" → "PostgreSQL"
2. **Add Backend** — click "New" → "GitHub Repo" → select the repo → set root directory to `backend/`
3. **Add Frontend** — click "New" → "GitHub Repo" → select the repo → set root directory to `frontend/`

### 3. Create Environments

Railway creates a `production` environment by default. Create a `staging` environment:

1. Click the environment dropdown → "New Environment"
2. Name it `staging`
3. This duplicates all services into the new environment

### 4. Configure Environment Variables

#### Backend (both environments)

| Variable | Value |
|----------|-------|
| `DATABASE_URL` | `${{ Postgres.DATABASE_URL }}` (Railway reference) |
| `ENCRYPTION_KEY` | Fernet key (generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`) |
| `ENVIRONMENT` | `staging` or `production` |
| `FORWARDED_ALLOW_IPS` | `10.0.0.0/8,fd12::/16` (Railway's private network, which the frontend's nginx connects from) |

#### Frontend (both environments)

| Variable | Value |
|----------|-------|
| `BACKEND_HOST` | `${{ backend.RAILWAY_PRIVATE_DOMAIN }}` (Railway reference) |
| `BACKEND_PORT` | `${{ backend.PORT }}` (Railway reference). If Railway's `PORT` is unreliable across deploys, consider using the private domain without an explicit port. |
| `TRUSTED_EDGE_CIDRS` | `100.64.0.0/10` (the addresses Railway's edge connects from) |

These two pass the visitor's own address through to the backend, which limits
sign-in and password attempts per address. Without them every visitor shares
nginx's address, so a handful of failed attempts from anyone blocks everyone.
Railway's edge sends the visitor's address in `X-Real-IP`; nginx trusts that
header only from `TRUSTED_EDGE_CIDRS`, then overwrites `X-Forwarded-For` with
it, and uvicorn trusts `X-Forwarded-For` only from `FORWARDED_ALLOW_IPS`.
Never set `FORWARDED_ALLOW_IPS` to `*` while the backend has a public domain:
anyone could then choose the address they are counted as.

### 5. Configure Production for Manual Deploy

1. In the **production** environment, disconnect GitHub from both backend and frontend services (Settings → Source → Disconnect)
2. This prevents auto-deploy on push — production only deploys via the GitHub Actions workflow

### 6. Create Railway Project Token

1. Go to project Settings → Tokens
2. Create a token scoped to the **production** environment
3. Add it as `RAILWAY_TOKEN_PROD` in your GitHub repo secrets (Settings → Secrets and variables → Actions)

### 7. (Optional) Add Approval Gate

1. In GitHub, go to Settings → Environments → Create "production"
2. Enable "Required reviewers" and add approvers
3. The deploy workflow uses `environment: production`, so it will wait for approval

### 8. Custom Domains (Production)

1. In Railway production environment, go to each service → Settings → Domains
2. Add your custom domain (e.g., `api.example.com` for backend, `app.example.com` for frontend)
3. Railway auto-provisions TLS via Let's Encrypt

## Environment Variables Reference

### Backend

| Variable | Staging | Production | Description |
|----------|---------|------------|-------------|
| `DATABASE_URL` | Railway PostgreSQL ref | Railway PostgreSQL ref | Database connection string |
| `ENCRYPTION_KEY` | Fernet key | Different Fernet key | Encryption for sensitive data |
| `ENVIRONMENT` | `staging` | `production` | Environment identifier |
| `FORWARDED_ALLOW_IPS` | Private network CIDRs | Private network CIDRs | Proxies whose `X-Forwarded-For` uvicorn trusts (default `127.0.0.1`) |
| `FRONTEND_URL` | Staging app URL | Production app URL | Address people open the app at (e.g. `https://app.example.com`). Sign-in redirects, email links and reset links are built from it; the default `http://localhost:5173` would send people to localhost |
| `PORT` | Auto-assigned by Railway | Auto-assigned by Railway | Server port |
| `SMTP_HOST` | Optional | Optional | SMTP server for confirmation, password-reset and account-notice emails (a reset link was made, your password was changed). Email is off until this and `SMTP_FROM` are set |
| `SMTP_PORT` | `587` | `587` | SMTP port (`465` with `SMTP_TLS=ssl`) |
| `SMTP_USERNAME` | Optional | Optional | SMTP login |
| `SMTP_PASSWORD` | Optional | Optional | SMTP password (never logged) |
| `SMTP_FROM` | e.g. `HowdyBox <howdybox@example.com>` | Same | Sender address of every email |
| `SMTP_TLS` | `starttls` | `starttls` | `starttls`, `ssl` (implicit TLS) or `none` (start-up fails if combined with a username/password) |

Without SMTP, "Forgot password?" tells people to ask a family member, who can make a one-time reset link in Settings > Family.

### Frontend

| Variable | Staging | Production | Description |
|----------|---------|------------|-------------|
| `BACKEND_HOST` | Railway private domain ref | Railway private domain ref | Backend internal hostname |
| `BACKEND_PORT` | Railway port ref | Railway port ref | Backend internal port |
| `PORT` | Auto-assigned by Railway | Auto-assigned by Railway | nginx listen port |
| `TRUSTED_EDGE_CIDRS` | `100.64.0.0/10` | `100.64.0.0/10` | Proxies in front of nginx whose `X-Real-IP` it trusts (default: none, nginx is the edge) |

### GitHub Secrets

| Secret | Description |
|--------|-------------|
| `RAILWAY_TOKEN_PROD` | Railway project token scoped to production environment |

## Creating a Release

```bash
git tag v0.1.0
git push origin v0.1.0
```

Then trigger the deploy:
1. Go to GitHub → Actions → "Deploy to Production"
2. Click "Run workflow"
3. Enter the tag name (e.g., `v0.1.0`)

## Rollback

To roll back, re-run the deploy workflow with a previous tag:

1. Go to GitHub → Actions → "Deploy to Production"
2. Click "Run workflow"
3. Enter the previous tag (e.g., `v0.0.9`)

## Manual Migration

For ad-hoc migration commands:

```bash
# Install Railway CLI
curl -fsSL https://railway.app/install.sh | sh

# Link to your project
railway link

# Run a one-off command in the backend service
railway run --service backend --environment staging -- alembic upgrade head
```

## Logs

```bash
railway logs --service backend --environment production
railway logs --service frontend --environment staging
```
