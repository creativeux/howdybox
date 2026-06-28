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

## Status: SPEC DRAFTED — ready for implementation in a subsequent PR
