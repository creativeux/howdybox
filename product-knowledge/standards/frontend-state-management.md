---
scope: [frontend]
severity: must
keywords: [state, tanstack, query, context, hooks, redux, zustand]
---
# Frontend State Management

## Standard

All frontend state management uses exactly three mechanisms:

```
Component → Custom Hook → TanStack Query (server state)
                        → React Context   (client state)
```

### TanStack Query
- Owns all server/API state: caching, refetching, loading/error states
- Components never call `fetch` or any HTTP client directly

### React Context
- App-level client state only (e.g., auth session, theme, sidebar state)
- Never used for server data
- One context per concern — no global stores
- Keep contexts small and focused

### Custom Hooks (`src/hooks/`)
- The only abstraction components consume
- Write their own `useQuery`/`useMutation` calls using orval-generated request functions and types
- Components never import `useQuery` or `useContext` directly

### orval Output Strategy

> **⚠️ Target state, not yet fully implemented (CD-007).** The orval codegen pipeline is incomplete: API types are currently hand-written in `frontend/src/types/`, and hooks call a hand-written `apiFetch` directly rather than orval-generated request functions. The strategy below is the intended end state, tracked as CD-007 in `compliance-debt.md`.

- orval generates **types + request functions only** (no hooks)
- Output lives in `src/api/generated/` (do not edit)
- `src/api/client.ts` provides the base HTTP client config (base URL, interceptors, auth headers)
- Components never import from `src/api/` directly — only through `src/hooks/`

## Rules

- No Redux, no Zustand, no other state management libraries
- No prop drilling past 2 levels — extract a context or restructure
- All data-fetching behavior defined in `src/hooks/` — one single place
- Auth configuration (`password_auth_enabled`, `oauth_providers`, `registration_open`) is read only through `useAuthConfig()`; while it loads or if it fails, pages render as the open default
- Server state and client state never mixed in the same hook

### Documented Exceptions

The "components never import from `src/api/` directly" rule has these sanctioned exceptions:

- **Type-only imports from `src/api/generated/`** are permitted in any module (they erase at compile time and carry no runtime/state coupling).
- **The shared `ApiError` class** may be imported directly where error handling needs to discriminate on it.
- **`AuthContext` fetching `/auth/me`** is a sanctioned session-state exception: the auth context performs this one server fetch inside the provider to bootstrap the session. This is client/session state by nature and is allowed to live in the context rather than a `src/hooks/` query.
- **`EditionContext` sharing the deployment edition** (2026-11-30, open-core spec WS4). The fetch itself is a normal TanStack Query in `src/hooks/useEdition.ts` (`staleTime`/`gcTime: Infinity`, no retry, 3 s timeout). `EditionProvider` (`src/contexts/EditionContext.tsx`) only exposes that query's result, plus a self-host fallback and derived flags, to the whole tree. Components read it through `useEditionContext()`. The value is fixed per deployment, so it behaves like configuration rather than changing server data.
