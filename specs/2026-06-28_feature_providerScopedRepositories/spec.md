# Specification: Provider-Scoped Repositories

## Overview

**Problem.** External integrations are hard-coded to VoIP.ms all the way up into
the service layer. `CDRService` calls `client.get_cdr(timezone=0, …)`, handles
`VoipMsCDRResponse`, and performs VoIP.ms-specific orchestration (sub-account
resolution, the "incoming calls aren't tied to a sub-account" filtering quirk).
Service and repository are generically named (`CDRService`, `CDRRepository`) but
bound to a single provider. There is no seam at which a second CDR provider
could be added without rewriting the service.

**Goal.** Make **services HowdyBox-centric** (no provider knowledge) and make
**repositories provider-scoped translators** that own talking to one provider's
client and converting that provider's shapes into HowdyBox domain models —
including timezone normalization. A second CDR provider then becomes: a new
client + a new repository implementing the same protocol, with **zero service
changes**.

**Reference vertical.** CDR (`CDRService` / `CDRRepository` / `VoipMsClient`).
This spec restructures CDR as the reference implementation and revises the
enforced standard. It is a **behavior-preserving refactor** — the `/api/calls`
contract, responses, and timezone output are unchanged.

### Non-goals
- No API/endpoint/response changes; no DB schema changes.
- No change to the timezone *result* (UTC ISO-8601 `…Z`); only where the
  conversion lives (client → VoIP.ms repository).
- Other service/repository pairs (parental controls, diagnostics, snapshot,
  balance, routing, wizard) are **not** migrated here — they adopt the pattern
  opportunistically. This spec documents the standard so they can.

---

## Current State

```
Router → Service (owns I/O, knows VoIP.ms) → Repository (stateless translate) 
                     │
                     └────────────────────► VoipMsClient (raw I/O)
```

- `routers/cdr.py` builds a `VoipMsClient`, wraps it in `CDRService`, calls
  `service.get_call_log(...)`.
- `services/cdr.py::CDRService(client: VoipMsClient)` — owns external I/O:
  default date range, `resolve_did_to_sub_account`, two `client.get_cdr(
  timezone=0, …)` calls, incoming-by-destination filtering, calls
  `repo.to_domain(...)`, merges/sorts, `repo.compute_stats`, disposition filter,
  builds `CallLogResponse`.
- `repositories/cdr.py::CDRRepository` — stateless: `to_domain(raw:
  VoipMsCDRResponse, …)`, `compute_stats`, `format_duration`,
  `_map_disposition`, `_safe_seconds`.
- `clients/voipms.py::cdr_datetime_to_utc` — timezone normalization (added in
  PR #26), imported by the repository.

**This contradicts the desired layering** and, notably, the **current**
`backend-layered-architecture.md`, which documents "service owns I/O / repository
makes no outbound calls" as intended. That standard is revised here.

---

## Target Architecture

```
Router → Service (HowdyBox-centric)
              │  depends on
              ▼
        CdrRepository (Protocol)  ◄── HowdyBox-owned contract, returns CallRecord
              ▲ implements
        VoipMsCdrRepository (provider-scoped)
              │  owns
              ▼
        VoipMsClient (raw I/O only)
```

### Layer responsibilities (revised)

**Client (`app/clients/`)** — *unchanged role.* Raw provider I/O only; returns
Pydantic models mirroring the external API shape; no translation; one client per
external service. The diagnostics snapshot keeps consuming the raw client
faithfully.

**Repository (`app/repositories/`)** — *now the provider-scoped data gateway.*
- One repository **per provider per domain concern**, named for both (e.g.
  `VoipMsCdrRepository`).
- **Owns** its client and is the only layer that calls it for that concern.
- Converts provider request inputs (HowdyBox terms: a DID, a date range) into
  provider calls, and provider responses into **HowdyBox domain models**
  (`CallRecord`) — including timezone normalization and provider quirks.
- Implements a **provider-agnostic Protocol** owned by HowdyBox.
- Raises **domain-level errors**, not provider exceptions (see Error Handling).
- DB persistence remains a repository responsibility where a feature persists
  state (unchanged).

**Service (`app/services/`)** — *HowdyBox-centric.*
- Depends only on the repository **Protocol** (injected), never on a client or a
  provider type.
- Contains HowdyBox business logic: default policies (e.g. 7-day window),
  filtering, stats, response assembly, and cross-provider orchestration.
- Contains **no** provider method names, `timezone=` arguments, or `VoipMs*`
  types.
- The only layer routers call.

### Dependency & leak rules
- `VoipMs*` request/response types appear **only** in `app/clients/voipms.py`
  and the VoIP.ms repositories. They must not appear in any service or router.
- Services import the Protocol, not concrete repositories or clients.
- Repository → client dependency is allowed (precedent:
  `repositories/remediation.py` already imports `VoipMsClient`). Service → client
  is **not**.

---

## Reference Implementation: CDR Vertical

### 1. Domain contract — `CdrRepository` interface (ABC)

New module `app/repositories/protocols.py` (home for HowdyBox-owned repository
contracts). An `abc.ABC` is used (not `typing.Protocol`) so conformance is
runtime-enforced — see Open Decisions:

```python
from abc import ABC, abstractmethod
from app.models.cdr import CallRecord

class CdrRepository(ABC):
    """Fetches call records for a line, already translated to HowdyBox UTC
    domain models. Implementations are provider-scoped."""

    @abstractmethod
    async def fetch_calls(
        self, *, date_from: str, date_to: str, did: str | None
    ) -> list[CallRecord]: ...

    @abstractmethod
    async def close(self) -> None: ...
```

- Returns **domain `CallRecord`s** (TZ-normalized to UTC, merged
  incoming+outgoing, already scoped to `did`). Unsorted/unfiltered by
  disposition — those are HowdyBox concerns left to the service.
- `close()` lets the repository own the client lifecycle.

A `CallLookupError` domain exception (same module) is raised on provider failure
(see Error Handling).

### 2. `VoipMsCdrRepository` (provider-scoped translator)

`app/repositories/cdr.py` (replaces the stateless `CDRRepository`):

```python
class VoipMsCdrRepository:  # satisfies CdrRepository (structural)
    def __init__(self, client: VoipMsClient) -> None:
        self._client = client

    async def fetch_calls(self, *, date_from, date_to, did) -> list[CallRecord]:
        account = await resolve_did_to_sub_account(self._client, did) if did else None
        results = await asyncio.gather(
            self._client.get_cdr(date_from=date_from, date_to=date_to,
                                 timezone=0, calltype="incoming"),
            self._client.get_cdr(date_from=date_from, date_to=date_to,
                                 timezone=0, calltype="outgoing", account=account),
            return_exceptions=True,
        )
        # ... existing error handling, raising CallLookupError on failure ...
        incoming = [e for e in incoming_raw.cdr if not did or e.destination == did]
        return (
            [self._to_record(e, CallDirection.INCOMING) for e in incoming]
            + [self._to_record(e, CallDirection.OUTGOING) for e in outgoing_raw.cdr]
        )

    async def close(self) -> None:
        await self._client.close()
```

Moves **into** this module/class (from their current homes):
- `resolve_did_to_sub_account` orchestration call, the `timezone=0` choice, the
  incoming-by-destination quirk, and the two `get_cdr` calls (from the service).
- `_to_record` (was `_entry_to_call_record`), `_map_disposition`,
  `_safe_seconds`, `format_duration` (translation helpers, already here).
- **`cdr_datetime_to_utc`** — relocated from `app/clients/voipms.py` into this
  repository as a private `_cdr_datetime_to_utc` (timezone normalization is
  provider→HowdyBox translation). Its tests move with it (see Test Plan). The
  client's raw `get_cdr` is unchanged, so the snapshot stays faithful.

### 3. `CDRService` (HowdyBox-centric)

`app/services/cdr.py`:

```python
class CDRService:
    def __init__(self, repo: CdrRepository) -> None:
        self._repo = repo

    async def close(self) -> None:
        await self._repo.close()

    async def get_call_log(
        self, *, date_from=None, date_to=None,
        disposition_filter=None, did=None,
    ) -> CallLogResponse:
        date_from, date_to = self._default_range(date_from, date_to)   # HB policy
        calls = await self._repo.fetch_calls(
            date_from=date_from, date_to=date_to, did=did)
        calls.sort(key=lambda c: c.date, reverse=True)                 # HB sort
        stats = compute_stats(calls)                                   # HB stats
        filtered = ([c for c in calls if c.disposition == disposition_filter]
                    if disposition_filter else calls)
        return CallLogResponse(calls=filtered, total=len(filtered), stats=stats)
```

- `compute_stats` and the 7-day default move to the service (HowdyBox logic).
  `compute_stats` may live as a pure function in a small `app/domain/` helper if
  preferred; either way it is **not** in the provider repository.
- `format_duration` is a pure formatter used by both translation
  (`duration_display`) and stats (`total_talk_display`). Extract to a shared
  pure util (e.g. `app/domain/duration.py`) imported by both the repository and
  the stats helper, so neither layer reaches across.

### 4. Router / dependency wiring

`app/routers/cdr.py` constructs the chain client → repository → service:

```python
client = (get_voipms_client_for_phone(session, did, account_id)
          if did else get_voipms_client(session, account_id))
service = CDRService(VoipMsCdrRepository(client))
```

Prefer a small DI helper `get_cdr_service(...)` (in `dependencies.py`) returning
a `CDRService` typed by behavior, to keep the router thin and the provider choice
in one place.

### 5. Error handling (decouple provider exceptions)

Today the router catches `VoipMsError`. To keep provider types out of the
router, the **repository** catches `VoipMsError`/`httpx` errors and raises a
domain `CallLookupError` (with a coarse, PII-free reason). The router maps
`CallLookupError` → the existing 502/504 responses. `VoipMsError` no longer
appears in `routers/` or `services/`.

---

## Standard Revision

`product-knowledge/standards/backend-layered-architecture.md` (severity `must`)
is rewritten to describe the provider-scoped model:

- **Client** — raw provider I/O only (unchanged).
- **Repository** — provider-scoped; owns its client and the provider→domain
  translation (incl. timezone/units), behind a HowdyBox-owned Protocol; raises
  domain errors; persists DB state where applicable. *Removes* the old "no
  outbound calls of its own" clause.
- **Service** — HowdyBox-centric; depends on the repository Protocol; owns
  business logic and cross-provider orchestration; *no* provider knowledge.
  *Removes* the old "service owns I/O / calls VoipMsClient directly" clause.
- **Leak rule** strengthened: `VoipMs*` (and any provider) types confined to that
  provider's client + repositories.
- Add a worked CDR example and a "how to add a provider" note.

`index.yml` unchanged (same file, same `must` severity). The revision is part of
the implementation PR, not this spec.

---

## Edge Cases & Considerations

- **Client lifecycle**: ownership moves to the repository; `service.close()` →
  `repo.close()` → `client.close()`. Verify the router's `finally: await
  service.close()` still closes the underlying client exactly once.
- **`return_exceptions=True` gather**: keep the existing both-failed/one-failed
  logic in the repository; translate to `CallLookupError`.
- **Lexicographic date sort**: still valid — `CallRecord.date` is fixed-width
  `…Z` UTC; sorting moves to the service but the key is unchanged.
- **Snapshot path untouched**: `services/snapshot.py` still calls
  `client.get_cdr(...)` raw and stores `VoipMsCDREntry`. It is explicitly *not*
  routed through `VoipMsCdrRepository` (it wants raw API capture). Documented as
  intentional.
- **`resolve_did_to_sub_account`** currently in `services/routing.py` and used
  elsewhere — keep it there as a shared VoIP.ms helper; the repository calls it.
- **No second provider is built here** — the Protocol is validated by the single
  implementation plus a conformance test.

---

## Test Plan

- **Service tests become provider-free**: inject a `FakeCdrRepository` returning
  canned `CallRecord`s; assert date-range default, descending sort, disposition
  filtering, and stats. No VoIP.ms mocking. (Simpler than today.)
- **Repository tests**: mock `VoipMsClient.get_cdr`; assert sub-account
  resolution, `timezone=0` requested, incoming-by-destination filtering, entry→
  `CallRecord` mapping, and `CallLookupError` on provider failure.
- **`_cdr_datetime_to_utc` tests** move from `test_voipms_client.py` to the
  repository test module unchanged (summer/EDT −1h, winter/EST identity,
  fall-back boundary, unparseable passthrough).
- **Protocol conformance**: a test asserting `VoipMsCdrRepository` satisfies
  `CdrRepository` (e.g. `isinstance` via `runtime_checkable`, or a typing-only
  assignment check).
- **Router tests** (`test_cdr_router.py`): unchanged behavior — patch the
  service; 200/400/validation/error mappings identical.
- **Quality gate**: full backend suite green; `ruff check` + `ruff format`
  clean. No frontend or codegen changes (response schema identical).

---

## Rollout

1. Implement the CDR reference vertical + protocol + error type.
2. Rewrite `backend-layered-architecture.md`; keep `index.yml` `must`.
3. Other pairs migrate opportunistically when next touched (track as low-priority
   debt; not in this effort). Candidates: `parental_controls`, `diagnostics`,
   `snapshot` (note its deliberate raw-capture exception), `balance`, `routing`,
   `wizard`.

---

## Open Decisions (defaults chosen)

- **Protocol vs ABC** → `abc.ABC` with `@abstractmethod`. Chosen over
  `typing.Protocol` for **runtime-enforced** conformance: a provider repository
  must explicitly subclass and implement every method or Python refuses to
  instantiate it (`TypeError`), which the pytest gate catches. (A bare `Protocol`
  is only verified by a static type checker, which this repo's CI does not run.)
  Concrete repos and the test fake subclass `CdrRepository`.
- **Repository owns the fetch** (not just translation) → yes; the repository is
  the data gateway. This is the core inversion vs. the old standard.
- **`compute_stats`/`format_duration` placement** → HowdyBox domain (service /
  shared `app/domain/` util), not the provider repository.
- **Error decoupling** → repository raises `CallLookupError`; provider exceptions
  do not cross into service/router.
- **File layout** → keep `repositories/cdr.py` for `VoipMsCdrRepository`; add
  `repositories/protocols.py` for contracts. (Alternative: `repositories/cdr/`
  package split by provider — defer unless a second provider lands.)

---

## Handoff

Implement via `/glados:implement-feature` against this spec, on a new branch, in a
subsequent PR. Acceptance: `/api/calls` behavior byte-identical (same responses,
same UTC times), services contain no `VoipMs*` references, full quality gate
green, and `backend-layered-architecture.md` updated.
