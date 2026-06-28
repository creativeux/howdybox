# Group D — Consistency Refactor Plans (Index)

Source: `specs/2026-06-28_recombobulate/report.md` → "Consistency Issues" (#1–#8) and
"Standards Drift" (type-flow). These are **implementation plans only** — no source was
changed. A later `/glados:implement-fix` pass executes them.

## Plans

| # | Plan | Covers (report) | Effort | Safe now? |
|---|------|-----------------|--------|-----------|
| 01 | `01-router-error-handling.md` — adopt the `@asynccontextmanager` error wrapper in diagnostics/cdr/balance | Consistency #1, #2, #3 | **M** | Yes — but coordinate #3 (`exc_info=True`) with the compliance C2 branch |
| 02 | `02-typed-domain-exceptions.md` — replace bare `ValueError` in `services/parental_controls.py` with typed exceptions; unify router status mapping | Consistency #4 | **M** | Yes |
| 03 | `03-repository-domain-models.md` — fix the two repo raw-dict/`Any` leaks (`remediation.py`, `snapshot.py`) | Consistency #5 + separation-of-concerns + type-flow `Any` drift | `remediation` **S**, `snapshot` **L** | `remediation` yes; `snapshot` defer/assess |
| 04 | `04-frontend-query-conventions.md` — query-key factories, hook return shape, `queryFn` style | Consistency #6, #7, #8 | **M** | **Defer** — bundle with CD-007 orval work |

## Recommended sequencing

1. **Plan 02** first — smallest blast radius, pure backend, no cross-branch coupling. Establishes the typed-exception norm before touching routers.
2. **Plan 01** next — but rebase onto / coordinate with the **compliance C2 branch** (credential-in-logs). Both edit the same `except httpx.HTTPError` log lines in diagnostics/cdr/balance; landing C2 first avoids a re-touch. If C2 is not yet merged, land 01 with a note to revisit log scrubbing.
3. **Plan 03 (remediation half only)** — quick `SubAccountConfig` domain model; safe and isolated.
4. **Plan 03 (snapshot half)** — assess-then-decide; large, intertwined with the 17 anomaly checks and the API-facing `raw_data: Any`. Likely its own spec.
5. **Plan 04** — defer until CD-007 (orval pipeline completion) is scheduled; do them together since both rewrite the same hooks/types.

## Safe-now vs. deferred

- **Safe now:** 02, 01 (with C2 coordination), 03-remediation.
- **Better deferred / bundled:** 03-snapshot (with the type-flow `raw_data` fix), 04 (with CD-007).
