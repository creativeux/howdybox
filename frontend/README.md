# HowdyBox frontend

The family app: React, Vite, Tailwind CSS v4, TanStack Query and React Router.
Setup, the backend and Docker Compose are in the [root README](../README.md).

## Commands

Run from `frontend/`:

| Command | What it does |
|---|---|
| `pnpm dev` | Dev server at `http://localhost:5173`; proxies `/api` and `/auth` to the backend at `:8000` |
| `pnpm run lint` | ESLint |
| `pnpm run typecheck` | TypeScript check (`tsc -b`) |
| `pnpm test` | Vitest |
| `pnpm run format` | Prettier |
| `pnpm build` | Type check and production build to `dist/` |
| `pnpm run generate-api` | Regenerate the API client from the backend's OpenAPI (backend running at `:8000`) |

## Layout

- `src/App.tsx`: providers and the signed-out routes (`/login`, `/register`,
  `/auth/callback`, `/forgot-password`, `/reset-password`, `/confirm-email`),
  then `FamilyApp` behind `ProtectedRoute`.
- `src/FamilyApp.tsx`: every signed-in route: Home, Calls, Controls, Settings
  and the setup wizard.
- `src/pages/`: one file per screen; `settings/`, `controls/` and `wizard/`
  hold their sections and steps.
- `src/components/ui/`: design-system primitives (Button, Field, Switch,
  Notice, ScheduleBar, ConfirmDialog, …), each with tests where it has
  behaviour. `src/components/shell/`: header, tab bar, phone switcher.
- `src/styles/`: `tokens.css` (colours, type, spacing as CSS variables),
  `ds.css` (component styles) and `app.css` (app layout). Fonts are
  self-hosted from `@fontsource` packages, so the app makes no third-party
  requests.
- `src/hooks/`: how components reach server state (TanStack Query over
  `apiFetch`). From `src/api/` components import only types and `ApiError`
  (the OAuth callback's token exchange is the one exception).
  `src/api/generated/` is orval output: never edit it.

## Reusing the family app (`src/lib.ts`)

An extension's own frontend can consume this package as source: see the
comment at the top of `src/lib.ts`. It renders `FamilyApp` with its own
`slots` (`accountStep`, `servicePanel`, `supportPanel`).

The signed-out pages are not part of `FamilyApp`. A consuming app must route
`/login`, `/auth/callback`, `/forgot-password`, `/reset-password` and
`/confirm-email` itself, as `App.tsx` does. Any path left to `ProtectedRoute`
sends a signed-out visitor to `/login`, which drops a one-time link's token.
