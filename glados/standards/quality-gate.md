---
scope: [all]
severity: must
keywords: [lint, format, test, prettier, eslint, ruff, pytest, vitest, ci, quality]
---

# Quality Gate: Lint, Format, and Tests Must Pass

## Statement

All lint, formatting, and test checks **must** pass before any spec or set of tasks is considered complete. This is non-negotiable.

## Required Checks

### Backend
| Check | Command |
|-------|---------|
| Lint | `cd backend && python -m ruff check .` |
| Tests | `cd backend && python -m pytest` |

### Frontend
| Check | Command |
|-------|---------|
| Lint | `cd frontend && npx eslint src/` |
| Format | `cd frontend && npx prettier --check "src/**/*.{ts,tsx}"` |
| Tests | `cd frontend && npx vitest run` |

## Enforcement

- Run all applicable checks as a **final step** of implementation, not as an afterthought.
- Fix all violations before marking tasks complete.
- Do not rely on pre-commit hooks as the only enforcement — verify manually during the implementation workflow.

## Rationale

Pre-commit hooks catch issues at commit time, but catching them earlier — before a task is declared done — prevents wasted cycles and keeps the feedback loop tight. A task is not done until the code is clean.
