# Tasks: Railway Deploy

## Implementation Tasks

- [x] 1. `backend/Dockerfile` — Make port dynamic via `${PORT:-8000}` in CMD
- [x] 2. `frontend/nginx.conf.template` — Create new template with envsubst variables
- [x] 3. `frontend/Dockerfile` — Use template instead of static conf, remove EXPOSE
- [x] 4. `frontend/nginx.conf` — Delete (replaced by template)
- [x] 5. `docker-compose.yml` — Add environment variables to frontend service
- [x] 6. `backend/railway.toml` — Create Railway config for backend
- [x] 7. `frontend/railway.toml` — Create Railway config for frontend
- [x] 8. `.github/workflows/deploy-production.yml` — Create production deploy workflow
- [x] 9. `DEPLOY.md` — Write deployment guide
- [x] 10. Quality gate — Verify lint/format/tests pass
