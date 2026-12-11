---
scope: [all]
severity: must
keywords: [lint, format, test, prettier, eslint, ruff, pytest, vitest, ci, quality]
---

# Quality Gate: Lint, Format, and Tests Must Pass

## Statement

All lint, formatting, and test checks **must** pass before any spec or set of tasks is considered complete. This is non-negotiable.

## Required Checks

All commands run from the repo root. These match the precommit hooks (husky + lint-staged in root `package.json`).

### Backend
| Check | Command |
|-------|---------|
| Lint | `backend/.venv/bin/ruff check backend/` |
| Format | `backend/.venv/bin/ruff format --check backend/` |
| Tests | `backend/.venv/bin/pytest backend/tests/ -q` |

### Frontend
| Check | Command |
|-------|---------|
| Lint | `frontend/node_modules/.bin/eslint --config frontend/eslint.config.js frontend/src/` |
| Format | `frontend/node_modules/.bin/prettier --check --config frontend/.prettierrc "frontend/src/**/*.{ts,tsx}"` |
| Tests | `cd frontend && pnpm test` |

### Browser tests (`e2e/`)
| Check | Command |
|-------|---------|
| Format | `e2e/node_modules/.bin/prettier --check --config e2e/.prettierrc "e2e/**/*.ts"` |
| Types | `cd e2e && node_modules/.bin/tsc --noEmit` |
| Tests | `cd e2e && pnpm test`, against a fresh mock stack (see `e2e/README.md`); CI's `e2e` job runs it on every pull request to `main` |

## Enforcement

- Run all applicable checks as a **final step** of implementation, not as an afterthought.
- Fix all violations before marking tasks complete.
- Do not rely on pre-commit hooks as the only enforcement — verify manually during the implementation workflow.

## Rationale

Pre-commit hooks catch issues at commit time, but catching them earlier — before a task is declared done — prevents wasted cycles and keeps the feedback loop tight. A task is not done until the code is clean.
