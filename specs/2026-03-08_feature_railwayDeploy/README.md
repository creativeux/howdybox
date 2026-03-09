# Trace Log: Railway Deploy

**Feature**: Deploy to Railway
**Created**: 2026-03-08
**Phase**: Verified (complete)

## Active Personas
- **Architect** — system integrity, infra consistency

## Session Log

- 2026-03-08: Plan Feature session started
- Persona selection: **Architect**
- Scope confirmed: full stack on Railway (backend + frontend + PostgreSQL), two environments
- Requirements revised: staging (auto-deploy on push to main) + production (manual workflow_dispatch with git tag)
- Requirements written: `requirements.md`
- Plan written: `plan.md` — 8 steps
- Architect review: no new deps, no data model changes, no API contract changes — purely infrastructure
- 2026-03-08: Spec Feature session
- Detailed spec written: `spec.md` — 9 file changes, edge cases, env var reference, deployment flow diagram
- Architect review: fits existing architecture, no new patterns introduced, config-only changes
- Standards gate: all standards pass or N/A. No new compliance debt.

## Decisions

- **Two environments**: staging auto-deploys from `main`; production deploys via manual GitHub Actions workflow targeting a git tag
- **Production deploy mechanism**: `railway up --ci` from a `workflow_dispatch` workflow. Production services are disconnected from GitHub in Railway (no auto-deploy).
- **Tag validation**: workflow verifies the tag is on `main` before deploying
- **nginx template approach**: Use `nginx:alpine` built-in `/etc/nginx/templates/` envsubst mechanism
- **Added proxy headers**: `X-Forwarded-For` and `X-Forwarded-Proto` added since Railway terminates TLS
- **`preDeployCommand` for migrations**: Alembic runs before app starts. If migration fails, deploy aborted.
- **Watch paths**: Monorepo-aware — each service only rebuilds when its own directory changes
- **docker-compose preserved**: All changes backward-compatible with local dev via environment variable defaults

## Files Modified

- `backend/Dockerfile` — CMD changed to use `${PORT:-8000}`
- `frontend/nginx.conf.template` — new file (envsubst template with dynamic port + backend proxy)
- `frontend/Dockerfile` — uses template, removed EXPOSE
- `frontend/nginx.conf` — deleted (replaced by template)
- `docker-compose.yml` — added `environment` block to frontend service
- `backend/railway.toml` — new file (Railway build/deploy config)
- `frontend/railway.toml` — new file (Railway build/deploy config)
- `.github/workflows/deploy-production.yml` — new file (manual production deploy workflow)
- `DEPLOY.md` — new file (deployment guide)
- `specs/2026-03-08_feature_railwayDeploy/tasks.md` — new file (implementation tasks)

## Verification Results

- 2026-03-08: Verify Feature session
- Quality gate: all 7 checks pass (ruff lint, ruff format, pytest 559, prettier, eslint, typecheck, vitest 95)
- Architect review: all 13 requirements verified against implementation
- Standards gate: all standards pass or N/A. No new compliance debt.
- Compliance review: secrets, encryption, least privilege, audit trail — all pass.

## Next Step

Feature complete. Ready for commit and PR.
