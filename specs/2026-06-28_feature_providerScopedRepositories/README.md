# Trace Log: Provider-Scoped Repositories

## Session Start
- **Date**: 2026-06-28
- **Feature**: Restructure the Service → Repository → Client layering so repositories are *provider-scoped translators* and services are HowdyBox-centric and provider-agnostic.
- **Phase**: Spec Feature
- **Origin**: Architectural feedback raised while reviewing the CDR timezone fixes (PRs #23/#25/#26). The CDR vertical hard-codes VoIP.ms up into the service layer; there is no provider seam.
- **Related**: Revises the enforced standard `product-knowledge/standards/backend-layered-architecture.md` (severity `must`). Builds on the timezone work in `voipms-cdr-timezone` / PR #26 (relocates `cdr_datetime_to_utc` into the VoIP.ms repository).

## Active Personas
- **Architect** — Layer boundaries, dependency direction, provider seam, leak rule, testability.
- **QA** — Behavior-preserving refactor (no API change), client lifecycle, error translation, test strategy.

## Log
- `2026-06-28` — Session initialized from a design comment: services should be HowdyBox-centric; repositories should translate a provider/client's source content into HowdyBox structures, scoped per provider. Today it's all hard-coded to VoIP.ms.
- `2026-06-28` — Surveyed the current CDR vertical (`routers/cdr.py`, `services/cdr.py`, `repositories/cdr.py`, `clients/voipms.py`). Confirmed the service owns external I/O and references VoIP.ms types/methods directly (`get_cdr`, `timezone=0`, `VoipMsCDRResponse`, `resolve_did_to_sub_account`).
- `2026-06-28` — **Key finding**: the existing `backend-layered-architecture.md` standard *documents the current shape as intended* ("service owns I/O and calls the client directly; repository is a stateless translator with no outbound calls"). This feature is a deliberate revision of that `must` standard, not just a code change.
- `2026-06-28` — Drafted target architecture + CDR reference implementation + standard revision → `spec.md`. Scope: pattern + CDR reference + standard doc; other service/repo pairs migrate opportunistically.

## Implementation Log
- `2026-06-28` — Implemented the CDR reference vertical (branch `feat/provider-scoped-repositories`):
  - `app/duration.py` (new) — pure `format_duration`, shared by repo + service.
  - `app/repositories/protocols.py` (new) — `CdrRepository` protocol + `CallLookupError(kind)`.
  - `app/repositories/cdr.py` — replaced `CDRRepository` with `VoipMsCdrRepository` (owns client; `fetch_calls()` = resolution + `timezone=0` gather + incoming-by-destination filter + entry→`CallRecord` mapping; relocated `_cdr_datetime_to_utc`; wraps provider errors → `CallLookupError`).
  - `app/clients/voipms.py` — removed `cdr_datetime_to_utc` + its imports; raw `get_cdr` untouched (snapshot stays faithful).
  - `app/services/cdr.py` — `CDRService(repo: CdrRepository)`; HowdyBox-only (`compute_stats`, date default, sort, disposition filter). No provider types.
  - `app/routers/cdr.py` — wires `CDRService(VoipMsCdrRepository(client))`; maps `CallLookupError.kind` → identical 504/502 statuses + messages.
  - Tests: new `test_duration.py`; rewrote `test_cdr_repository.py` (mocked client + relocated conversion cases), `test_cdr_service.py` (`FakeCdrRepository` + `compute_stats`), `test_cdr_router.py` (domain-error mapping); removed `TestCdrDatetimeToUtc` from `test_voipms_client.py`.
  - Standard: rewrote `product-knowledge/standards/backend-layered-architecture.md` to the provider-scoped model.
- `2026-06-28` — **Verification**: full backend suite **659 passed**; `ruff check` + `ruff format --check` clean. Leak check: `services/cdr.py` has zero `VoipMs*`/`get_cdr`/`timezone`/`httpx` references. Live end-to-end via the new stack confirms correct UTC (12:02:59 PM MT call → `18:02:59Z`). No frontend/codegen change (response schema identical).
- `2026-06-28` — **Follow-up noted**: `resolve_did_to_sub_account`/`extract_sub_account_from_routing` live in `services/routing.py` but are VoIP.ms provider helpers used by cdr/diagnostics/snapshot. The CDR repository imports them from `services/` (minor layering smell, no cycle). Relocate to a provider-helper module when migrating diagnostics/snapshot.

- `2026-06-28` — **Interface enforcement (feedback)**: switched `CdrRepository` from `typing.Protocol` to an `abc.ABC` with `@abstractmethod`s so the contract is enforced at runtime (missing method ⇒ `TypeError` on instantiation, caught by pytest — the repo's gate runs no static type checker). `VoipMsCdrRepository` and the test `FakeCdrRepository` now explicitly subclass it; added `TestContractEnforcement` (subclass check + incomplete-impl rejection). Updated the standard + spec wording from "Protocol" to "ABC/interface". 661 passed.

## Status: IMPLEMENTED & VERIFIED — CDR reference vertical complete
