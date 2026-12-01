# Plan: Deploy to Railway

## Overview

Deploy HowdyBox (backend + frontend + PostgreSQL) to Railway with two environments:
- **Staging**: auto-deploys on push to `main` (after CI passes)
- **Production**: manual deploy via GitHub Actions `workflow_dispatch`, targeting a specific git tag

Both environments live in a single Railway project. Railway's environment feature provides full isolation (separate DB, separate variables, separate domains).

**Architect review**: No new dependencies. No data model changes. No API contract changes. This is purely infrastructure — config files, Dockerfile tweaks, nginx template, and a GitHub Actions workflow. Existing `docker-compose.yml` local dev flow is preserved.

---

## Step 1: Make Backend Port Configurable

**Problem**: Backend Dockerfile hardcodes port `8000`. Railway assigns a dynamic `$PORT`.

**Change**: Update `backend/Dockerfile` CMD to use `$PORT` with a fallback to `8000` for local dev.

```dockerfile
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
```

No code changes needed — FastAPI doesn't care what port it listens on.

**Files**: `backend/Dockerfile`

---

## Step 2: Make Frontend Nginx Port Configurable

**Problem**: `nginx.conf` hardcodes `listen 3000` and `proxy_pass http://backend:8000`. On Railway, nginx must listen on `$PORT`, and the backend hostname is `backend.railway.internal`.

**Approach**: Use an `nginx.conf.template` with environment variable substitution via nginx's built-in `/etc/nginx/templates/` mechanism.

**New file**: `frontend/nginx.conf.template`
```nginx
server {
    listen ${PORT};

    location / {
        root /usr/share/nginx/html;
        index index.html;
        try_files $uri $uri/ /index.html;
    }

    location /api/ {
        proxy_pass http://${BACKEND_HOST}:${BACKEND_PORT};
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

**Update**: `frontend/Dockerfile` — copy template to `/etc/nginx/templates/` instead of static conf.

```dockerfile
FROM node:22-slim AS build
RUN corepack enable && corepack prepare pnpm@9 --activate
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
RUN pnpm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
```

> **Note**: The official `nginx:alpine` image automatically runs `envsubst` on files in `/etc/nginx/templates/` and outputs them to `/etc/nginx/conf.d/`. No custom entrypoint needed.

**Files**: `frontend/nginx.conf.template` (new), `frontend/Dockerfile`

---

## Step 3: Update `docker-compose.yml`

Add environment variables to the frontend service so the template approach works locally too:

```yaml
frontend:
  build: ./frontend
  ports:
    - "3000:3000"
  environment:
    PORT: "3000"
    BACKEND_HOST: backend
    BACKEND_PORT: "8000"
  depends_on:
    - backend
```

**Files**: `docker-compose.yml`

---

## Step 4: Create `backend/railway.toml`

```toml
[build]
builder = "dockerfile"
dockerfilePath = "Dockerfile"
watchPatterns = ["backend/**"]

[deploy]
preDeployCommand = "alembic upgrade head"
startCommand = "uvicorn app.main:app --host 0.0.0.0 --port $PORT"
healthcheckPath = "/api/health"
healthcheckTimeout = 300
restartPolicyType = "ON_FAILURE"
restartPolicyMaxRetries = 3
```

> The `startCommand` in `railway.toml` overrides the Dockerfile `CMD`, so Railway gets `$PORT` and local dev still uses the Dockerfile's default.

**Files**: `backend/railway.toml` (new)

---

## Step 5: Create `frontend/railway.toml`

```toml
[build]
builder = "dockerfile"
dockerfilePath = "Dockerfile"
watchPatterns = ["frontend/**"]

[deploy]
healthcheckPath = "/"
healthcheckTimeout = 60
restartPolicyType = "ON_FAILURE"
restartPolicyMaxRetries = 3
```

**Files**: `frontend/railway.toml` (new)

---

## Step 6: Create GitHub Actions Production Deploy Workflow

**New file**: `.github/workflows/deploy-production.yml`

This is a `workflow_dispatch` workflow that:
1. Takes a `tag` input (e.g., `v0.1.0`)
2. Validates the tag exists and is on `main`
3. Checks out the tag
4. Uses the Railway CLI to deploy backend and frontend to the production environment

```yaml
name: Deploy to Production

on:
  workflow_dispatch:
    inputs:
      tag:
        description: "Git tag to deploy (e.g., v0.1.0)"
        required: true
        type: string

jobs:
  deploy:
    name: Deploy ${{ inputs.tag }} to production
    runs-on: ubuntu-latest
    environment: production  # GitHub environment (optional approval gate)

    steps:
      - name: Checkout tag
        uses: actions/checkout@v4
        with:
          ref: refs/tags/${{ inputs.tag }}
          fetch-depth: 0

      - name: Verify tag is on main
        run: |
          if ! git branch -r --contains HEAD | grep -q 'origin/main'; then
            echo "::error::Tag ${{ inputs.tag }} is not on the main branch"
            exit 1
          fi

      - name: Install Railway CLI
        run: |
          curl -fsSL https://railway.app/install.sh | sh
          echo "$HOME/.railway/bin" >> $GITHUB_PATH

      - name: Deploy backend
        env:
          RAILWAY_TOKEN: ${{ secrets.RAILWAY_TOKEN_PROD }}
        working-directory: backend
        run: railway up --ci --service backend --environment production

      - name: Deploy frontend
        env:
          RAILWAY_TOKEN: ${{ secrets.RAILWAY_TOKEN_PROD }}
        working-directory: frontend
        run: railway up --ci --service frontend --environment production
```

**Secrets required** (in GitHub repo settings):
- `RAILWAY_TOKEN_PROD` — Railway project token scoped to the production environment

**Files**: `.github/workflows/deploy-production.yml` (new)

---

## Step 7: Railway Project Setup (Manual — Documented)

Performed in the Railway dashboard. Documented in `DEPLOY.md`.

### 7a. Create Project
- Create Railway project `howdybox`, connect GitHub repo

### 7b. Create Environments
- Railway creates `production` by default
- Create a `staging` environment (Railway duplicates all services)

### 7c. Add Services (in staging — they'll be duplicated to production)
1. **PostgreSQL**: Add → Database → PostgreSQL. No public port.
2. **backend**: Add → GitHub Repo → root directory `backend/`, branch `main`.
3. **frontend**: Add → GitHub Repo → root directory `frontend/`, branch `main`.

### 7d. Configure Staging Environment
- Auto-deploy enabled (default when GitHub is connected)
- "Wait for CI" / Check Suites enabled
- Backend variables:
  | Variable | Value |
  |----------|-------|
  | `DATABASE_URL` | `${{ Postgres.DATABASE_URL }}` |
  | `ENCRYPTION_KEY` | (generate Fernet key, sealed) |
  | `ENVIRONMENT` | `staging` |
- Frontend variables:
  | Variable | Value |
  |----------|-------|
  | `BACKEND_HOST` | `${{ backend.RAILWAY_PRIVATE_DOMAIN }}` |
  | `BACKEND_PORT` | `${{ backend.PORT }}` |
- Domains: use Railway-provided `*.up.railway.app` URLs

### 7e. Configure Production Environment
- **Disconnect GitHub** from both backend and frontend services (disables auto-deploy)
- Production is deployed only via the GitHub Actions `workflow_dispatch` workflow
- Backend variables: same structure as staging, but with production `ENCRYPTION_KEY` and `ENVIRONMENT=production`
- Frontend variables: same structure, referencing production backend
- Custom domains:
  - Backend: `api.example.com` → CNAME
  - Frontend: `app.example.com` → CNAME
  - (Placeholders; the project's own production frontend is `app.howdybox.diy`.)

### 7f. Create Railway Project Token
- In Railway dashboard → Project Settings → Tokens
- Create a token scoped to the **production** environment
- Add as `RAILWAY_TOKEN_PROD` in GitHub repo secrets

---

## Step 8: Create `DEPLOY.md`

Deployment guide documenting:
- Railway project structure (two environments, three services each)
- How staging works (auto-deploy on push to `main`)
- How production works (tag a release, run workflow)
- How to create a release tag (`git tag v0.1.0 && git push origin v0.1.0`)
- Required secrets and environment variables
- How to set up from scratch (steps 7a–7f)
- How to check logs, rollback, and run migrations manually

**Files**: `DEPLOY.md` (new)

---

## Summary of File Changes

| File | Action | Description |
|------|--------|-------------|
| `backend/Dockerfile` | Modify | Use `${PORT:-8000}` instead of hardcoded `8000` |
| `backend/railway.toml` | Create | Build config, preDeployCommand (migrations), health check |
| `frontend/nginx.conf.template` | Create | Templatized nginx config with `$PORT`, `$BACKEND_HOST` |
| `frontend/Dockerfile` | Modify | Use nginx template mechanism instead of static conf |
| `frontend/nginx.conf` | Remove | Replaced by `nginx.conf.template` |
| `frontend/railway.toml` | Create | Build config, health check |
| `docker-compose.yml` | Modify | Add env vars to frontend service for template compat |
| `.github/workflows/deploy-production.yml` | Create | Manual production deploy workflow (tag-based) |
| `DEPLOY.md` | Create | Deployment guide |

---

## Deployment Flow

```
Developer pushes to main
        │
        ▼
GitHub Actions CI (lint, test, typecheck)
        │
        ├── CI passes ──▶ Railway auto-deploys to STAGING
        │
        └── (later) Developer creates a tag: git tag v0.1.0
                │
                ▼
        Developer triggers "Deploy to Production" workflow
        with tag input "v0.1.0"
                │
                ▼
        Workflow checks out tag, verifies it's on main
                │
                ▼
        railway up --ci → deploys to PRODUCTION
```

---

## Risk Assessment

| Risk | Mitigation |
|------|------------|
| `envsubst` clobbers nginx `$uri` variables | nginx's built-in template mechanism only substitutes explicitly listed env vars; `$uri`, `$host`, etc. are preserved |
| `preDeployCommand` fails on first deploy (no DB tables) | `alembic upgrade head` is idempotent — creates migration table if missing |
| Local dev breaks | `docker-compose.yml` provides all needed env vars; template renders identically to old static config |
| Railway `$PORT` not set locally | Dockerfile CMD uses `${PORT:-8000}` fallback |
| Wrong tag deployed to production | Workflow validates tag is on `main`; optional GitHub environment approval gate |
| `railway up` loses git context in Railway UI | Acceptable tradeoff — git tag provenance is tracked in the workflow run, not in Railway's dashboard |

---

## Estimated Effort

All changes are config-level (Dockerfiles, nginx template, TOML files, docker-compose, GitHub Actions workflow). No application code changes. Implementation is straightforward.
