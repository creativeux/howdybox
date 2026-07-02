# Trace Log — Provider Account Credentials (generic `provider_account`)

**Feature**: `providerAccountCredentials`
**Type**: feature (schema + foundation)
**Created**: 2026-07-01
**Status**: Spec

## Summary

Replace the VoIP.ms-specific `voipms_account` credentials table with a single
generic `provider_account` table (a `provider` discriminator + an encrypted
opaque credentials blob), so adding a future VoIP provider needs **no schema
migration** — only a new enum value + client + repository. This is the last
provider-specific seam left after the provider-scoped repository rollout
(specs `2026-06-28_feature_providerScopedRepositories`,
`2026-06-29_feature_providerScopedRollout`).

**Explicitly foundation-only.** No second provider exists yet; YAGNI is
acknowledged. The user wants the schema + seam in place now, while the design is
fresh and there are zero external consumers to disrupt, to build from later.

## Active Personas

- **Architect** — schema shape, the Phone→account FK, migration/data safety,
  fit with the provider-scoped standard.
- **QA** — behavior preservation for the current VoIP.ms-only reality, migration
  reversibility, data-integrity of the backfill.

## Prior analysis (from conversation, 2026-07-01)

The design was reasoned out before speccing:
- **Single table + opaque JSON credentials**, not table-per-provider and not
  per-provider typed columns.
- **Table-per-provider was considered and rejected**: `Phone → account` becomes a
  polymorphic FK (N nullable FK columns, or a `(provider_type, account_id)` pair
  with no DB-enforced referential integrity) that degrades as providers grow.
  A single table keeps one real FK target forever.
- **Single-table-with-JSON is clean here** specifically because credentials are
  opaque — never queried into or joined on — so there are no typed columns to
  spread across sparse/nullable fields.
- **Trigger for actually adding a provider** is out of scope: this effort only
  lays the generic foundation; the second provider's enum value + credential
  schema + client + repo come when it's real.

## Session Log

- 2026-07-01 — Spec session opened (no prior plan-feature run; the planning
  analysis was done in conversation and is captured in `requirements.md` /
  `plan.md`). Personas: Architect, QA. Drafted `spec.md`; ran persona review +
  standards gate (below).

## Persona Review — Spec

**Architect**: The single-table + `provider` discriminator + opaque encrypted-JSON
design is sound and directly serves the load-bearing goal — `Phone` keeps one real
FK to one table, avoiding the polymorphic-FK degradation of table-per-provider.
Endorses: `provider_native_id` as a plaintext column (external id, lookup without
decrypt); `ProviderAccountRepository` as a provider-agnostic DB repo at the top
level, with the VoIP.ms credential value object under `voipms/`; reusing row ids
across the migration so the FK backfill is an id copy. NOTEs (non-blocking):
(1) the data migration must decrypt+re-encrypt and therefore depends on
`ENCRYPTION_KEY` + imports `app.encryption` — acceptable and already true in
deploy, but call it out in the migration and deploy notes; (2) preserving
"multiple provider accounts per household" (no unique `(account_id, provider)`)
is correct for behavior-preservation, but a future provider may want uniqueness —
leave a comment. **Approves.**

**QA**: Behavior-preservation strategy sound (existing wizard/auth/dependency
tests as oracle). The acceptance-critical piece is the **migration round-trip
test**: seed `voipms_account` + `phone`, `upgrade`, assert `provider_account` rows
exist with the same ids AND the blob **decrypts back to the original creds**, and
`phone.provider_account_id` matches; then `downgrade` restores the originals;
`upgrade` again. Also require the decrypt-failure-aborts path and the
multiple-per-household merge path. **Approves** with those in the plan (they are).

## Standards Gate Report (pre-implementation)

| Standard | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES — provider-agnostic DB repo + per-provider credential value object under `voipms/`; fits the layering + folder rules |
| compliance-awareness | backend | core philosophy | ✅ PASSES — creds stay Fernet-encrypted at rest, never logged; `api_username` moves from a plaintext column into the encrypted blob (minor improvement). Not a compliance *deferral*, so no compliance-debt entry |
| quality-gate | all | must | ✅ PASSES — full ruff+pytest + migration up/down round-trip required |
| type-flow | api/backend/frontend | must | ✅ PASSES — internal DB models only; no API/response/TS change |
| auth-strategy | backend/frontend/api | must | ➖ N/A — auth.py touched only for the repo-field rename; no auth behavior change |
| timezone-strategy | backend | must | ➖ N/A |

ℹ️ NOTE (operational, not a violation): the Alembic data migration requires
`ENCRYPTION_KEY` at run time and imports `app.encryption` — flagged in `spec.md`.

No `❌ VIOLATION`. Gate **passes** → cleared for implementation.

## Implementation Log (2026-07-01)

Implemented on `feat/provider-account-credentials`. Full suite **754 passed**
(was 744; +10 new), `ruff check` + `ruff format --check` clean, migration
round-trip + empty-DB upgrade-head both green.

Files:
- **New** `models/provider.py` — `Provider` StrEnum + `ProviderAccount`
  (`provider_account` table).
- `models/wizard.py` — removed `VoipMsAccount`; `Phone.voipms_account_id` →
  `provider_account_id` (FK → `provider_account.id`).
- **New** `repositories/provider_account.py` — provider-agnostic
  `ProviderAccountRepository` (opaque blob, keyed by `(account_id, provider)`).
- **New** `repositories/voipms/credentials.py` — `VoipMsCredentials` value object
  (blob ↔ `{api_username, api_password}`, Fernet). Deleted
  `repositories/voipms/account.py`.
- **New migration** `n4o5p6q7r8s9_provider_account.py` — reversible; backfills by
  decrypting the password and re-encrypting a JSON blob, **reusing row ids** so the
  Phone FK is an id copy; drops `voipms_account`. Downgrade reverses.
- Rewired consumers: `dependencies` (both client builders), `services/wizard.py`
  (`_provider_account_repo`, connect via `VoipMsCredentials`, Phone FK),
  `services/auth.py` (`provider_account_repo`, connected-check),
  `repositories/account.py` (merge moves `ProviderAccount`), `alembic/env.py`.
- Tests: `test_provider_account_repository.py`, `test_voipms_credentials.py`
  (round-trip + blob-is-ciphertext), `test_migration_provider_account.py`
  (round-trip asserting the blob decrypts to the original creds + Phone FK; +
  empty-DB upgrade head). Existing wizard/auth/dependency tests pass unchanged
  (the connect-account test now asserts creds round-trip through the blob).

Honest note confirmed in implementation: the migration decrypts+re-encrypts (the
shape genuinely changes) and so imports `app.encryption` + needs `ENCRYPTION_KEY`
at run time — documented in the migration's module docstring. `api_username`
moving from a plaintext column into the encrypted blob is a minor compliance
improvement. Standard doc gained a "Provider credentials" section + updated
"Adding a provider" (new provider = enum value + credential value object, no
schema migration).

## Verification (2026-07-01)

Ran `/glados:verify-feature` — a **fresh, context-isolated evaluator** (no
implementation knowledge) read the brief, ran the gate + migration round-trip,
and independently scrutinized migration correctness, behavior preservation, the
single-FK design, and compliance. Result in `evaluation.md`.

**Verdict: PASS** — all 7 acceptance criteria met, 4 standards satisfied, gate
green (ruff clean; 754 tests; migration round-trip 2/2). Independently confirmed:
id-reuse so the Phone FK backfill is an id copy; symmetric downgrade (recreates
`voipms_account` with the same non-unique index); backfill aborts loudly on a
decrypt failure; single `provider_account_id` FK (not polymorphic); consumers
build the identical client; no surviving plaintext credential column; no cred
logging.

Non-blocking notes acted on:
1. **`migrate_account_resources` was untested** (pre-existing gap; now touches
   `ProviderAccount`) → added `test_account_repository.py::TestMigrateAccountResources`
   asserting the account-merge moves ProviderAccount + Phone rows and preserves
   the FK link. (755 tests now.)
2. Postgres native-uuid path exercised only on SQLite in CI — accepted (standard
   pattern; low risk).
3. Migration depends on `ENCRYPTION_KEY` at run time — documented in the
   migration docstring + spec.

### Retrospection / Test sync
- **Spec alignment**: implementation matches `spec.md`; the "no re-encryption"
  optimism was already corrected in-spec during implementation (the reshape
  requires decrypt→re-encrypt). No further divergence.
- **Standards audit**: no `voipms_account`/`VoipMsAccount` references remain in
  `product-knowledge/standards/`; the "Provider credentials" + "Adding a provider"
  sections are current.
- **Test sync**: no stale refs; all new `ProviderAccountRepository` methods
  covered; account-merge sibling gap closed. Full suite + ruff green.

## Handoff

Verified PASS. Ready to commit + push + PR. Foundation-only — no second provider.
