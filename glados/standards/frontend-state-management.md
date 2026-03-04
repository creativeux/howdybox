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
- orval generates **types + request functions only** (no hooks)
- Output lives in `src/api/generated/` (do not edit)
- `src/api/client.ts` provides the base HTTP client config (base URL, interceptors, auth headers)
- Components never import from `src/api/` directly — only through `src/hooks/`

## Rules

- No Redux, no Zustand, no other state management libraries
- No prop drilling past 2 levels — extract a context or restructure
- All data-fetching behavior defined in `src/hooks/` — one single place
- Server state and client state never mixed in the same hook
