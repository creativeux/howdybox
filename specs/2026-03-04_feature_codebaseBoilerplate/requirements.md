# Requirements: Codebase Boilerplate

## Goal

Scaffold the initial HowdyBox project structure so that development can begin on actual features. The frontend and backend must be cleanly separated directories with independent dependency management, connected only by generated TypeScript types from Python Pydantic models. The full stack — frontend, backend, and PostgreSQL — must run in Docker Compose with a working end-to-end request from browser to database and back.

## Success Criteria

1. **Separate frontend and backend**: Independent directories, each with their own dependency files, configs, and tooling. No cross-imports.
2. **Backend serves an API**: FastAPI app with at least one endpoint that reads from PostgreSQL and returns a Pydantic response model.
3. **VoIP.ms API client**: A typed client module in the backend that wraps the VoIP.ms REST API. Credentials (`VOIPMS_USERNAME`, `VOIPMS_PASSWORD`) loaded from `.env`. At least one working call (e.g., `getBalance`) exposed through a backend endpoint to prove the pipeline end-to-end.
4. **Frontend renders data from the API**: React app with at least one page that fetches from the backend via custom hooks and displays the result (including data originating from VoIP.ms).
5. **State management pattern established**: TanStack Query for server state, React Context for client state, custom hooks as the only abstraction components consume. No direct `useQuery`/`useContext` in components. orval-generated hooks wrapped by `src/hooks/`.
6. **Type generation pipeline works**: Running `pnpm run generate-api` in the frontend produces TypeScript types and React Query hooks from the backend's OpenAPI spec.
7. **Full Docker Compose stack**: `docker-compose up` starts frontend, backend, and PostgreSQL. The app is usable in the browser.
8. **Database migrations work**: Alembic is configured, initial migration runs on container startup.
9. **Linting and testing pass**: `ruff check` and `pytest` pass in the backend. `eslint` and `vitest` pass in the frontend. Even if only with trivial/hello-world tests.
10. **CI-ready structure**: GitHub Actions workflow that runs lint + test for both frontend and backend.

## Constraints

- Python 3.12+, FastAPI, Pydantic v2, SQLModel, Alembic
- React, Vite, Tailwind CSS, TanStack Query
- pnpm for frontend, uv for backend (preferred over poetry per TECH_STACK.md)
- Ruff for Python, ESLint + Prettier for TypeScript
- orval for TypeScript codegen from OpenAPI
- PostgreSQL as the database (running in Docker)
- httpx (async HTTP client) for VoIP.ms API calls
- VoIP.ms credentials via environment variables (`VOIPMS_USERNAME`, `VOIPMS_PASSWORD`), never hardcoded

## Architect Considerations

- Directory structure must support future growth without reorganization
- Database models use SQLModel (bridges SQLAlchemy + Pydantic) — code-first schema
- API responses use dedicated Pydantic response schemas, not raw ORM models
- Money values as integer cents or strings, never floats
- Enums with string values

## QA Considerations

- At least one backend test (pytest) that exercises the API endpoint
- At least one frontend test (vitest) that renders a component
- Docker health checks on backend and database containers
- Alembic migration must be idempotent on restart
