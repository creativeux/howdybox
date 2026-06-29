# Requirements — Complete the Provider-Scoped Repository Rollout

## Goal

Bring every backend service/repository pair into conformance with the
provider-scoped layering standard (`backend-layered-architecture.md`), so the
codebase consistently matches the standard it already documents. CDR is the
reference; this effort propagates the same shape to the rest.

After this effort:
- No service imports a provider client or references `VoipMs*` types,
  `timezone=` arguments, or provider method names (snapshot excepted).
- Each converted concern has a HowdyBox-owned ABC in
  `repositories/protocols.py`, a provider-scoped repository that **owns** its
  client, and a HowdyBox-centric service that depends only on the ABC.
- Provider exceptions are translated to domain errors at the repository
  boundary.

## Current State (interim) — inventory

| Pair | Service today | Verdict |
|------|---------------|---------|
| **cdr** | `CDRService(repo: CdrRepository)` | ✅ Reference — conforms |
| **balance** | `BalanceService(client)` → `get_balance()` | ⛔ Convert (trivial) |
| **voipms_account** | `VoipmsAccountService(client)` → `get_dids_info`, `get_voicemails` | ⛔ Convert + **rename** (service named after provider) |
| **diagnostics** | `DiagnosticsService(client, session)` → ~5 read calls + TC follow | ⛔ Convert (read-only, medium) |
| **remediation** | `RemediationService(client, session)`; repo methods take `client` as a param | ⛔ Convert — invert client ownership into the repo (read + one write) |
| **parental_controls** | `ParentalControlsService(session, client)` ~950 lines, write-heavy | ⛔ Convert (largest; command pattern) |
| **wizard** | `WizardService` builds its own `VoipMsClient`; provisioning-heavy | ⛔ Convert (large; provisioning/command pattern) |
| **snapshot** | `SnapshotService(session, client)` raw multi-endpoint capture | ☑️ **Exempt** — deliberate verbatim raw-capture; documented |
| account_service, auth, user, phone | DB-repo only, no provider | ✅ Already clean |

DI helpers `get_voipms_client` / `get_voipms_client_for_phone` live in
`dependencies.py`; routers currently construct services directly.

## Gap the reference didn't cover

CDR is **read-only**. `parental_controls`, `wizard`, and `remediation` perform
**writes/commands** (`set_did_routing`, `set_time_condition`,
`set_caller_id_filtering`, `order_did`, `create_sub_account`, `e911_provision`,
…). The standard and reference never defined how a provider-scoped repository
exposes write operations. **This effort must establish that pattern** (see
`plan.md` → "Write/command pattern") before the write-heavy waves.

## Success Criteria

1. Every pair in the table is either conformant or the documented exemption.
2. `rg "VoipMs|timezone=|client\." backend/app/services/` returns hits **only**
   in `snapshot.py` (the documented exception).
3. Each converted concern: ABC in `protocols.py`, provider repo owns its client
   and raises domain errors, service depends on the ABC only.
4. Service tests are provider-free (fake repository); repository tests mock the
   client. Behavior is preserved — all existing router/API tests pass unchanged.
5. `backend-layered-architecture.md` gains a **write/command** subsection; its
   migration-note list shrinks to just the snapshot exemption.
6. Quality gate green per wave: `ruff check`, `ruff format --check`, full
   `pytest` suite. No API/response-schema or frontend changes.

## Non-Goals

- No new providers, no API/endpoint/response or DB-schema changes.
- No behavior changes — pure structural refactor, verified by unchanged tests.
- `snapshot.py` is **not** routed through a translating repository.
- No change to the DI mechanism beyond adding thin `get_<concern>_service`
  helpers where they reduce router duplication.
