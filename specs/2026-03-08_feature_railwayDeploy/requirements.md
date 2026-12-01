# Requirements: Deploy to Railway

## Goal

Deploy the full HowdyBox stack (backend, frontend, PostgreSQL) to Railway with two environments:
- **Staging**: auto-deploys on every push to `main` (after CI passes)
- **Production**: deployed manually via a GitHub Actions workflow that targets a specific git tag from `main`

## Scope

| Component | Deployment Target |
|-----------|-------------------|
| FastAPI backend | Railway service (Dockerfile) |
| React/nginx frontend | Railway service (Dockerfile) |
| PostgreSQL | Railway-managed database (one per environment) |

All services live in a single Railway project. Railway's environment feature provides isolated staging and production instances.

## Success Criteria

1. **Backend**: responds to health checks at `/api/health`, connected to Postgres, Alembic migrations run on every deploy via `preDeployCommand`
2. **Frontend**: serves the React SPA, proxies API requests to the backend via Railway internal networking
3. **Database**: Railway-managed PostgreSQL per environment, no public port, accessed internally by the backend
4. **Staging CI/CD**: auto-deploy on push to `main`, with "wait for CI" enabled (GitHub Actions must pass first)
5. **Production CI/CD**: manual GitHub Actions workflow (`workflow_dispatch`) that deploys a specified git tag. No auto-deploy on push.
6. **Custom domains**: staging gets Railway-provided `*.up.railway.app` URLs; production gets custom domains (e.g. `api.example.com`, `app.example.com` — or whatever is configured; the project's own production frontend is `app.howdybox.diy`)
7. **Secrets**: all sensitive values managed via Railway environment variables (per-environment), never in code
8. **Health checks**: both backend and frontend have Railway health checks; failed deploys roll back automatically
9. **Watch paths**: monorepo-aware — backend only rebuilds on `backend/**` changes, frontend only on `frontend/**` changes

## Non-Goals

- Monitoring/alerting beyond Railway's built-in (Sentry integration is future work)
- CDN configuration
- SQLite self-hosted alternative (this spec covers a Railway deployment only)
- Blue/green or canary deployment strategies

## Constraints

- Must not break the existing `docker-compose.yml` local development flow
- Railway config files (`railway.toml`) live in the repo and are the source of truth for deploy config
- The backend must bind to `$PORT` (Railway-assigned), not hardcoded `8000`
- The frontend nginx must bind to `$PORT` as well
- Production deploys are always from a tagged commit on `main` — never from an arbitrary commit
