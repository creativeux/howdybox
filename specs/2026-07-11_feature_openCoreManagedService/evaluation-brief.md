# Evaluation brief — Open-Core Managed Service Foundation (release-tag point)

Assembled 2026-11-30 for a fresh evaluator (GLaDOS verify-feature). You have no
implementation context by design. Read files directly; trust nothing in the
README's implementation notes without checking.

## A. What was requested

`specs/2026-07-11_feature_openCoreManagedService/requirements.md` — read it in
full. Gaps 1–8 and success criteria 1–9.

## B. What was agreed to

`spec.md` in the same folder, workstreams WS1–WS7 and **WS8a**. WS8b is a
direction only and is **out of scope** for this evaluation (success criterion
9b is expected to be open). The spec's "Rollout / sequencing" says the release
tag is cut after WS6/WS4; this evaluation is that point. No tag has been cut.

Owner decisions that shape the agreement (README "Implementation kickoff —
2026-11-30"): no live provider calls (mocked tests only); WS5 legal and
positioning text is drafted and marked for owner/legal review with no CLA
text adopted; work is on the local branch `feat/open-core-managed-service`,
nothing pushed.

Known open items that are **expected**, not failures: live checks before
production use of shared tenancy (`getResellerCDR` timezone,
`getResellerBalance` shape, `createVoicemail` taken status, one scoped wizard
run); the `provider_ref` rename's switch and contract releases; removal of the
deprecated API fields in a later release; GitHub private vulnerability
reporting not yet enabled.

## C. What changed

Branch point `ce8cf90` (main). `git diff --stat ce8cf90..HEAD`: 185 files,
~18k insertions. Commits:

```
015a346 docs: AGPL-3.0 license and draft contribution, security and positioning text (WS5)
8a42fda feat(edition): edition endpoint, feature registry and frontend seam (WS4)
5c4ad4c feat(provider): scope VoIP.ms access per household under shared tenancy (WS6)
fa3c2ee feat(provisioning): pluggable provisioning strategy and completion API (WS3)
74d77d2 feat(provider): adapter registry, get_provider and architecture test (WS8a)
f23da8c feat(extensions): app factory, extension protocol, installable core (WS2)
7a775bd feat(provider): confirm indeterminate VoIP.ms writes by read-back (WS7)
2a1ba80 feat(tenancy): account-scope per-DID tables, hard-fail unowned identifiers (WS1)
8a119c3 / e049b5c  spec docs
5c12933 fix(deps): pin sqlmodel below 0.0.45
```

Use `git diff ce8cf90..HEAD -- <path>` and `git show <commit>` to inspect.

## D. How to verify

From the repository root:

- Backend: `backend/.venv/bin/ruff check backend/`,
  `backend/.venv/bin/ruff format --check backend/`,
  `backend/.venv/bin/pytest backend/tests/ -q`
- Frontend: `frontend/node_modules/.bin/prettier --check --config frontend/.prettierrc "frontend/src/**/*.{ts,tsx}"`,
  `frontend/node_modules/.bin/eslint --config frontend/eslint.config.js frontend/src/`,
  `cd frontend && pnpm run typecheck`, `cd frontend && pnpm test`,
  `cd frontend && pnpm run build`
- Migrations on PostgreSQL: Docker is available. Start a throwaway
  `postgres:16` container on a free port, run `alembic upgrade head`,
  `alembic downgrade` back to `n4o5p6q7r8s9` (the pre-branch head), and
  upgrade again (from `backend/`, with `DATABASE_URL` pointed at it). Stop and
  remove the container afterwards.
- Run the app (self-host defaults) against that database: see `DEPLOY.md`,
  `docker-compose.yml`, `backend/Dockerfile`. Prefer running uvicorn from
  `backend/.venv` and the Vite dev server or a built frontend locally rather
  than building images. Exercise: `/api/health`, `/api/v1/meta/edition`,
  register/login with email+password if enabled (use throwaway test values
  you generate; this is a local dev host), the wizard's first step, the
  dashboard. **Do not enter any VoIP.ms credentials and do not let the app
  call VoIP.ms** — the provider account is a live household line. Expect
  provider-dependent pages to show their "not connected" state.
- Browser: Playwright MCP tools may be available; use them against localhost
  only.
- Packaging: `pip install ./backend` into a throwaway venv works and the
  installed package can run `alembic upgrade head` (see
  `backend/app/migrations.py`).

## E. Standards to enforce

`product-knowledge/standards/index.yml` and every file it lists:
`backend-layered-architecture.md`, `frontend-state-management.md`,
`type-flow.md`, `quality-gate.md`, `auth-strategy.md`,
`timezone-strategy.md`, `extension-architecture.md` (new on this branch).
Core philosophies: `product-knowledge/philosophies/compliance-awareness.md`,
`separation-of-concerns.md`.

## F. Personas to consult

`product-knowledge/personas/architect.md`, `product-manager.md`, `qa.md`.

Write your evaluation to
`specs/2026-07-11_feature_openCoreManagedService/evaluation.md` in the format
your instructions give.
