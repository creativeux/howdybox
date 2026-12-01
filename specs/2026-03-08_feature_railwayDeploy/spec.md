# Spec: Deploy to Railway

## Summary

Deploy HowdyBox to Railway with two environments:
- **Staging**: auto-deploys on every push to `main` after CI passes
- **Production**: manual deploy via GitHub Actions `workflow_dispatch` targeting a git tag

No application code changes. All changes are infrastructure config: Dockerfiles, nginx template, Railway config, GitHub Actions workflow, and documentation.

---

## 1. File Changes

### 1.1 `backend/Dockerfile`

**Change**: Make port dynamic.

```dockerfile
FROM python:3.12-slim AS base

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
```

Only the `CMD` line changes. `EXPOSE 8000` is kept as documentation (Railway ignores it).

---

### 1.2 `frontend/nginx.conf.template` (new)

Replaces the static `nginx.conf`. Uses nginx's built-in `/etc/nginx/templates/` envsubst mechanism.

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
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

**Note on envsubst safety**: The `nginx:alpine` image's entrypoint only substitutes environment variables that are explicitly set in the container environment. Nginx variables like `$uri`, `$host`, `$proxy_add_x_forwarded_for`, and `$scheme` are not set as environment variables, so they pass through untouched. This is the documented, intended behavior.

**Added headers**: `X-Forwarded-For` and `X-Forwarded-Proto` are added since Railway terminates TLS at its edge proxy. The backend needs these to know the real client IP and protocol.

---

### 1.3 `frontend/Dockerfile`

**Change**: Use template instead of static conf.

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

The `EXPOSE 3000` line is removed (Railway assigns the port). The old `COPY nginx.conf` line is replaced.

---

### 1.4 `frontend/nginx.conf`

**Action**: Delete. Replaced by `nginx.conf.template`.

---

### 1.5 `docker-compose.yml`

**Change**: Add environment variables to the frontend service.

```yaml
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: howdybox
      POSTGRES_PASSWORD: howdybox
      POSTGRES_DB: howdybox
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U howdybox"]
      interval: 5s
      timeout: 5s
      retries: 5

  backend:
    build: ./backend
    environment:
      DATABASE_URL: postgresql://howdybox:howdybox@db:5432/howdybox
    ports:
      - "8000:8000"
    depends_on:
      db:
        condition: service_healthy
    command: >
      sh -c "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"]
      interval: 10s
      timeout: 5s
      retries: 3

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

volumes:
  pgdata:
```

Only the `frontend` service changes (added `environment` block).

---

### 1.6 `backend/railway.toml` (new)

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

**Notes**:
- `startCommand` overrides the Dockerfile `CMD` on Railway only. Local dev uses the Dockerfile default.
- `preDeployCommand` runs in a separate container with the same image. It has access to all environment variables (including `DATABASE_URL`). If it exits non-zero, the deploy is aborted.
- `watchPatterns` ensures the backend only rebuilds when files in `backend/` change.

---

### 1.7 `frontend/railway.toml` (new)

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

---

### 1.8 `.github/workflows/deploy-production.yml` (new)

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
    environment: production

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

**Notes**:
- `environment: production` uses a GitHub Actions Environment, which can optionally require manual approval from reviewers.
- `fetch-depth: 0` is needed so `git branch -r --contains HEAD` can see all branches.
- `RAILWAY_TOKEN_PROD` is a Railway project token scoped to the production environment.
- Each service is deployed from its own `working-directory` so `railway up` uploads only that service's files.

---

### 1.9 `DEPLOY.md` (new)

Deployment guide covering:

1. **Architecture** — Railway project structure diagram (project → environments → services)
2. **Staging** — how auto-deploy works (push to `main` → CI passes → Railway deploys)
3. **Production** — how manual deploy works (tag → trigger workflow → `railway up`)
4. **First-time setup** — step-by-step Railway dashboard instructions:
   - Create project, connect GitHub
   - Add PostgreSQL, backend, frontend services
   - Create staging environment (or use default production and rename)
   - Configure environment variables per environment
   - Disconnect GitHub from production services
   - Create Railway project token for production
   - Add `RAILWAY_TOKEN_PROD` to GitHub repo secrets
   - (Optional) Create GitHub Actions "production" environment with approval gate
   - Configure custom domains on production
5. **Environment variables reference** — table of all variables per service per environment
6. **Creating a release** — `git tag v0.1.0 && git push origin v0.1.0`, then trigger workflow
7. **Rollback** — redeploy a previous tag via the same workflow
8. **Manual migration** — how to use Railway CLI for ad-hoc migration commands
9. **Logs** — `railway logs --service backend --environment production`

---

## 2. Data Models

None. No database schema changes.

---

## 3. API Interface

None. No new endpoints. The existing `/api/health` endpoint is used for Railway health checks (already exists).

---

## 4. Edge Cases & Error Handling

| Scenario | Behavior |
|----------|----------|
| First deploy (empty DB) | `alembic upgrade head` creates the migration table and applies all migrations. Idempotent. |
| Migration fails | `preDeployCommand` exits non-zero → deploy aborted → previous version stays live |
| Health check fails after deploy | Railway rolls back to previous deployment automatically |
| Tag not on `main` | Workflow errors with a clear message, no deploy happens |
| Tag doesn't exist | `actions/checkout` fails, workflow stops |
| `RAILWAY_TOKEN_PROD` missing/invalid | `railway up` fails with auth error, workflow stops |
| `$PORT` not set (local dev) | Dockerfile defaults to `8000` (backend) / template requires `PORT` env var (frontend gets it from docker-compose) |
| `$BACKEND_HOST` not set (local dev) | docker-compose provides it as `backend` |
| Railway internal DNS not resolving | Railway's private network is automatic within a project+environment. If DNS fails, it's a Railway platform issue — health check will fail and deploy will roll back. |
| Staging and production DB diverge | Each environment has its own PostgreSQL instance. Alembic runs on every deploy to each environment. Schema will be consistent as long as the same code is deployed. |

---

## 5. Railway Environment Variables

### Backend (both environments)

| Variable | Staging Value | Production Value |
|----------|---------------|------------------|
| `DATABASE_URL` | `${{ Postgres.DATABASE_URL }}` | `${{ Postgres.DATABASE_URL }}` |
| `ENCRYPTION_KEY` | (Fernet key, sealed) | (different Fernet key, sealed) |
| `ENVIRONMENT` | `staging` | `production` |

### Frontend (both environments)

| Variable | Staging Value | Production Value |
|----------|---------------|------------------|
| `BACKEND_HOST` | `${{ backend.RAILWAY_PRIVATE_DOMAIN }}` | `${{ backend.RAILWAY_PRIVATE_DOMAIN }}` |
| `BACKEND_PORT` | `${{ backend.PORT }}` | `${{ backend.PORT }}` |

### GitHub Secrets

| Secret | Description |
|--------|-------------|
| `RAILWAY_TOKEN_PROD` | Railway project token scoped to production environment |

---

## 6. Standards Gate (Pre-Implementation)

### Applicable Standards

| Standard | Scope | Applies? | Assessment |
|----------|-------|----------|------------|
| Backend layered architecture | backend | No | No application code changes |
| Frontend state management | frontend | No | No application code changes |
| Type flow (Python → TS) | api, backend, frontend | No | No type changes |
| Quality gate | all | **Yes** | CI workflow already enforces lint/format/test. New `deploy-production.yml` workflow does not bypass CI — staging auto-deploy waits for CI, and production deploys a tag that was already on `main` (thus already passed CI). |
| Auth strategy | backend, frontend, api | No | No auth changes |
| Timezone strategy | backend | No | No backend code changes |

### Compliance Review

| Principle | Assessment |
|-----------|------------|
| Secrets never touch code | **Pass** — all secrets via Railway env vars (sealed) and GitHub secrets. No secrets in Dockerfiles, `railway.toml`, or `docker-compose.yml`. Local docker-compose uses dev-only defaults (`howdybox`/`howdybox`). |
| Encrypt in transit | **Pass** — Railway auto-provisions TLS (Let's Encrypt) for custom domains. Internal service-to-service traffic uses Railway's WireGuard mesh. |
| Least privilege | **Pass** — `RAILWAY_TOKEN_PROD` is scoped to one project+environment. GitHub Actions environment can require approval. |
| No PII in logs | **N/A** — no logging changes |
| Audit trail | **Pass** — every production deploy is a tracked GitHub Actions workflow run with tag reference |

### New Compliance Debt

None. This feature does not defer any compliance decisions.

---

## 7. Deployment Flow Diagram

```
                    Developer
                       │
                       ▼
              git push to main
                       │
                       ▼
            ┌─────────────────────┐
            │   GitHub Actions CI  │
            │  (lint, test, type)  │
            └─────────┬───────────┘
                      │ pass
                      ▼
            ┌─────────────────────┐
            │  Railway auto-deploy │──▶ STAGING
            │  (wait for CI)       │    *.up.railway.app
            └─────────────────────┘

                      ...

              git tag v0.1.0
              git push origin v0.1.0
                       │
                       ▼
            ┌─────────────────────┐
            │  workflow_dispatch    │
            │  tag: v0.1.0         │
            └─────────┬───────────┘
                      │ verify tag on main
                      ▼
            ┌─────────────────────┐
            │  railway up --ci     │──▶ PRODUCTION
            │  backend + frontend  │    api.example.com
            └─────────────────────┘    app.example.com
```

The domains above are placeholders; the project's own production frontend is `app.howdybox.diy`.

---

## 8. Implementation Order

1. `backend/Dockerfile` — dynamic port
2. `frontend/nginx.conf.template` — new template file
3. `frontend/Dockerfile` — use template
4. `frontend/nginx.conf` — delete
5. `docker-compose.yml` — add frontend env vars
6. `backend/railway.toml` — new
7. `frontend/railway.toml` — new
8. `.github/workflows/deploy-production.yml` — new
9. `DEPLOY.md` — new
10. Quality gate — run lint/format/test (no app code changed, but verify docker-compose still works)
