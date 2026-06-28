# Plan 04 — Standardize frontend query conventions

Covers report **Consistency Issues #6, #7, #8**. **Lower priority / deferrable — bundle with
CD-007** (orval pipeline completion), since both rewrite the same hooks + `src/types/*`.

## Problems

### #6 — Query keys: 3 forms

- **Factory functions** (canonical) — `frontend/src/hooks/queryKeys.ts`:
  `controlsKey(did)`, `contactsKey(did)`. Used by only `useAllowedContacts.ts`,
  `useParentalControls.ts`, `usePhoneSchedule.ts`.
- **Inline simple** — `useBalance.ts:7` `["balance"]`, `useHealth.ts:7` `["health"]`,
  `useAuthConfig.ts:6` `["authConfig"]`, `useRemediation.ts:10` `["registrationIntervalStatus"]`.
- **Inline compound** — `useDiagnostics.ts:8` `["diagnostics", did]`, `useDIDs.ts:7`
  `["account","dids"]`, `useCallLog.ts:32` `[...]`, the wizard hooks `["wizard","..."]`
  (`useWizardATA.ts:7`, `useWizardAccount.ts:10`, etc.), `useAccount.ts` module-level
  `membersKey`/`invitationsKey`/`incomingInvitationsKey` consts, `useWizard.ts:9`
  `WIZARD_STATUS_KEY` const.

### #7 — `queryFn` style

~20 hooks inline `queryFn: () => apiFetch<T>("/path")` (e.g. `useDiagnostics.ts:9`,
`useWizard.ts:16`). The outlier is `useAuthConfig.ts:2` which indirects through
`fetchAuthConfig` imported from `../api/auth`.

### #8 — Query-hook return shape

- **Raw `useQuery` result** (canonical, majority): `useDiagnostics.ts`, `useWizard.ts`
  (`statusQuery`), `useBalance.ts`, `useAccount.ts`, etc. return the query object directly.
- **Hand-wrapped `{config, isLoading, error}`**: the wizard config hooks —
  `useWizardATA.ts:11-15`, and similarly `useWizardAccount.ts`, `useWizardE911.ts`,
  `useWizardNumbers.ts`, `useWizardRegistration.ts`, `useWizardSubAccount.ts`.

Mutation hooks are already uniform; only **query** hooks diverge.

## Canonical target forms

- **(a) Query keys → factories.** Move all keys into `hooks/queryKeys.ts` as factory functions
  (parameterized where a `did`/id is involved, constant arrays otherwise). One source of truth so
  invalidation calls reference the same builder. Convert:
  - simple: add `balanceKey`, `healthKey`, `authConfigKey`, `registrationIntervalStatusKey`, …
  - compound: `diagnosticsKey(did)`, `didsKey()`, `callLogKey(params)`, `wizardKey.status()` /
    `wizardKey.ataConfig()` (a small namespaced object is fine), `accountKeys.members()` etc.
  - Replace the inline literals at the cited lines and every matching
    `queryClient.invalidateQueries({ queryKey: ... })` (e.g. `useAccount.ts:74-75,96,145,165`,
    `useParentalControls.ts:42,79,102,...`, `useWizard.ts:67,85`).
- **(b) Return shape → raw `useQuery`.** Drop the `{config,isLoading,error}` wrappers in the six
  wizard config hooks; return the `useQuery` result directly (rename consumers' `.config` →
  `.data`). Check each hook's consumers in `frontend/src/pages/`/`components/` before renaming.
- **(c) `queryFn` → inline `apiFetch`.** Inline `useAuthConfig.ts` back to
  `queryFn: () => apiFetch<AuthConfig>("/path")` to match the ~20-hook norm, removing the
  `fetchAuthConfig` indirection in `../api/auth` (delete that wrapper if unused elsewhere — grep
  first).

## Why bundle with CD-007

CD-007 (compliance-debt.md:59) = the orval pipeline is incomplete; 5 hand-written type files in
`frontend/src/types/` still mirror backend types (e.g. wizard hooks import from `../types/wizard`,
others from `../api/generated/models`). Completing CD-007 rewrites the import lines in exactly
these hooks. Doing the query-convention normalization in the same pass avoids touching every hook
twice and lets the return-shape/`.data` rename ride along with the type-source swap.

## Order of changes (when scheduled)

1. (a) Centralize keys in `queryKeys.ts`; mechanical find/replace per hook + its invalidations.
2. (c) Inline `useAuthConfig` `queryFn`.
3. (b) Flatten the wizard hook return shapes; update consumers `.config → .data`.
4. Typecheck + tests after each.

## Risks & test impact

- **(b) is a consumer-facing rename** (`.config` → `.data`) — highest risk; sweep `pages/` and
  `components/` (`SetupWizard.tsx` and wizard step components) for `.config`/`.isLoading` usage.
- Changing a query key **string/array shape silently breaks cache reuse** if any code references
  the old literal that wasn't migrated. Migrate key + all its `invalidateQueries` in the same
  commit; grep the whole `frontend/src` for each literal.
- Gate (MEMORY-pinned):
  - `frontend/node_modules/.bin/prettier --check ...`,
    `frontend/node_modules/.bin/eslint --config frontend/eslint.config.js frontend/src/`
  - `cd frontend && pnpm run typecheck`
  - `cd frontend && pnpm test` (each hook has a colocated `*.test.ts`; expect updates to
    asserted query keys and wizard return shapes).
- **Mark deferrable:** none of this is a correctness bug; defer until CD-007 is scheduled.
