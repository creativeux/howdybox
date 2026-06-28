# Plan 01 — Adopt the canonical router error wrapper

Covers report **Consistency Issues #1, #2, #3**.

## Problem

Two forms of VoIP.ms/httpx error handling exist in the routers:

- **Canonical** — a module-level `@asynccontextmanager` that yields the service and
  centralizes the `VoipMsError` / `httpx.TimeoutException` / `httpx.HTTPError` → `HTTPException`
  mapping plus `finally: await service.close()`.
  Exemplars: `backend/app/routers/parental_controls.py:51-113` (`parental_controls_service`,
  `voipms_account_service`) and `backend/app/routers/wizard.py:51-104` (`wizard_service`).
- **Inline copy-paste** — each endpoint repeats the same try/except/finally block:
  - `backend/app/routers/diagnostics.py:52-67` (`get_diagnostics`), `:138-155`
    (`check_registration_interval`), `:172-190` (`fix_registration_interval`), `:207-220`
    (`sync_parental_controls`). The SSE handler `:91-119` (`capture_snapshot`) is a separate
    generator-based variant — see "Out of scope" below.
  - `backend/app/routers/cdr.py:63-89` (`get_calls`).
  - `backend/app/routers/balance.py:26-46` (`get_balance`).

Three sub-inconsistencies ride along:

- **#1** the wrapper itself (above).
- **#2** catch-all `except Exception → 500` exists in `cdr.py:83-87` and `balance.py:40-44` but
  is absent in `parental_controls.py`, `account.py`, and most diagnostics endpoints.
- **#3** `exc_info=True` on the `httpx.HTTPError` log is present in `diagnostics.py:61,147,182,214`
  but omitted in `cdr.py:78`, `balance.py:35`, and `parental_controls.py:77,107`.

## Canonical target form

A per-router (or shared) `@asynccontextmanager` that builds the client + service and owns the
except/finally ladder, exactly like `parental_controls.py:51-83`:

```python
@asynccontextmanager
async def <name>_service(session, account_id, ...) -> AsyncGenerator[<Service>, None]:
    client = get_voipms_client(...)  # or _for_phone
    service = <Service>(client, ...)
    try:
        yield service
    except VoipMsError as exc:
        logger.error("VoIP.ms API error: %s", exc.status, exc_info=True)
        raise HTTPException(502, detail="<domain message>") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(504, detail="... timed out. Please try again.") from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc, exc_info=True)
        raise HTTPException(502, detail="Unable to reach phone service...") from exc
    finally:
        await service.close()
```

Endpoint bodies shrink to:

```python
async with <name>_service(session, account_id, ...) as service:
    try:
        return await service.<call>(...)
    except <DomainError> as exc:           # only domain-specific 4xx mappings remain inline
        raise HTTPException(4xx, detail=str(exc)) from exc
```

### Decisions to lock in (resolve #2 and #3 all-or-none)

- **#3 — `exc_info=True`:** standardize **on** for the `VoipMsError` and `httpx.HTTPError`
  branches (matches the exemplars). Apply uniformly. **Cross-branch caveat below.**
- **#2 — catch-all `except Exception → 500`:** the canonical wrappers (`parental_controls`,
  `wizard`) do **not** have one — unhandled errors become a framework 500 already. **Drop** the
  `except Exception → 500` blocks from `cdr.py:83-87` and `balance.py:40-44` so all routers match.
  (If the team prefers explicit 500s, add the block to *every* wrapper instead — but pick one.
  Recommendation: drop, to match the two existing exemplars.)

## Files / lines to change

1. `backend/app/routers/balance.py`
   - Add `from collections.abc import AsyncGenerator` and `from contextlib import asynccontextmanager`.
   - Introduce `balance_service(session, account_id)` wrapper (mirror `voipms_account_service`).
   - Rewrite `get_balance` `:24-46` to `async with`; drop the `except Exception` `:40-44`.

2. `backend/app/routers/cdr.py`
   - Same imports.
   - Introduce `cdr_service(session, account_id, did)` wrapper (uses the `_for_phone`/plain
     client selection currently at `:57-61`).
   - Rewrite `get_calls` `:62-89`; drop `except Exception` `:83-87`; keep the date/timezone
     validation (`:46-55`) before the `async with`.

3. `backend/app/routers/diagnostics.py`
   - Add `diagnostics_service` / `remediation_service` wrappers (two services are used:
     `DiagnosticsService`, `RemediationService`).
   - Rewrite `get_diagnostics` `:46-67`, `check_registration_interval` `:136-155`,
     `fix_registration_interval` `:170-190`, `sync_parental_controls` `:205-220`.
   - Keep the inline `except ValueError → 404` (`:152-153`, `:187-188`) **for now** — that is
     Plan 02's job; leaving it inline here is compatible.
   - Add `exc_info=True` to the `VoipMsError` branches that currently omit it (`:54-55`,
     `:209-210`) to match #3.

## Order of changes

1. Land Plan 02 first if possible (removes the `ValueError` ambiguity in diagnostics).
2. balance.py (smallest, proves the pattern) → cdr.py → diagnostics.py.
3. Run the quality gate (see Test impact).

## Out of scope

- `diagnostics.py` SSE handler `capture_snapshot` `:91-119`: it must yield `event: error` SSE
  frames, not raise `HTTPException`, so the context-manager pattern does **not** apply. Leave as
  is (it is already internally consistent and the only place a catch-all `except Exception` is
  justified — `:114-117`).
- `routers/account.py` — already clean (no VoIP.ms client; pure domain exceptions).

## Cross-branch interaction (#3 ↔ compliance C2)

Report C2 (`report.md:38`) flags that on `raise_for_status()` the httpx error message embeds the
full VoIP.ms URL **including `api_password`**, and these routers log the exception
(`diagnostics.py:61,147,182,214`, `cdr.py:78`, `balance.py:35`, `parental_controls.py:77,107`).
Turning `exc_info=True` **on everywhere** (this plan, #3) **widens that leak surface** — the
traceback can carry the credential-bearing URL into logs.

**Action:** coordinate with the compliance C2 branch (separate, higher-priority). Preferred
order: land C2 (POST creds or scrub the URL before logging) **first**, then this plan freely
standardizes `exc_info=True`. If this plan lands first, add a `# TODO(C2)` next to each
`logger.error(... exc_info=True)` and keep `exc_info=True` **off** the `httpx.HTTPError` branch
until C2 ships. Call this out in the PR description.

## Risks & test impact

- **Behavior change:** dropping `except Exception → 500` means a truly unexpected error in
  cdr/balance now surfaces as FastAPI's default 500 (still 500, but generic body). Confirm no
  test asserts the exact `"An unexpected error occurred. Please try again."` detail for those two
  routes; update if so.
- **Status codes unchanged** for the VoipMsError/timeout/HTTP paths — same codes, same details.
- Run the full gate (MEMORY-pinned commands):
  - `backend/.venv/bin/ruff check backend/` and `ruff format --check backend/`
  - `backend/.venv/bin/pytest backend/tests/ -q` — focus on
    `tests/` for diagnostics, cdr, balance routers.
- Watch for unused-import lint errors after removing inline blocks (`httpx` still needed in the
  wrapper module scope).
