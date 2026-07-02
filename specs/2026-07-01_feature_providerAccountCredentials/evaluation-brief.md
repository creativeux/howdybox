# Evaluation Brief — Provider Account Credentials

Self-contained brief for a fresh QA evaluator. You have no implementation
context. Read the changed files directly; run the checks; be skeptical.

## Section A — What Was Requested

See `requirements.md` in this directory (read it in full). Summary: replace the
VoIP.ms-specific `voipms_account` table with a generic `provider_account` table
(provider discriminator + opaque encrypted-JSON credentials) so a future VoIP
provider needs **no schema migration**. Foundation-only, **behavior-preserving**
for the current VoIP.ms-only reality; no second provider is added. Credentials
stay encrypted at rest and are never logged.

## Section B — What Was Agreed To (acceptance criteria)

From `spec.md` (read it in full). The acceptance criteria:

1. `provider_account` table exists (provider enum discriminator + encrypted
   opaque `credentials`); `voipms_account` is gone with its rows migrated.
2. `Phone.provider_account_id` is a single real FK to `provider_account.id`
   (no polymorphic/nullable-per-provider FK).
3. Reading/writing creds goes through a generic `ProviderAccountRepository` keyed
   by `(account_id, provider)`; a `VoipMsCredentials` value object maps the blob
   ↔ `(api_username, api_password)`.
4. All current flows behave identically: wizard connect/reconnect, both
   `get_voipms_client*` builders, the auth "connected?" check, the account-merge
   migration.
5. Alembic migration is reversible and backfills existing rows losslessly.
6. Credentials remain encrypted at rest; never logged; no plaintext cred columns.
7. Full quality gate green; `alembic upgrade head` on an empty DB and an
   `upgrade→downgrade→upgrade` round-trip both succeed.

Non-goals: no second provider/enum value beyond `voipms`; no API/response/TS
change; no change to encryption scheme or the VoIP.ms client auth.

## Section C — What Changed

17 files (see `git diff --stat main..HEAD`). Key files to read:
- `backend/app/models/provider.py` (new — `Provider` enum + `ProviderAccount`)
- `backend/app/models/wizard.py` (removed `VoipMsAccount`; `Phone` FK renamed)
- `backend/app/repositories/provider_account.py` (new generic repo)
- `backend/app/repositories/voipms/credentials.py` (new value object)
- `backend/app/repositories/voipms/account.py` (DELETED)
- `backend/alembic/versions/n4o5p6q7r8s9_provider_account.py` (new migration)
- `backend/app/dependencies.py`, `backend/app/services/wizard.py`,
  `backend/app/services/auth.py`, `backend/app/repositories/account.py`,
  `backend/app/repositories/phone.py`, `backend/alembic/env.py` (rewired)
- Tests: `test_provider_account_repository.py`, `test_voipms_credentials.py`,
  `test_migration_provider_account.py`, plus updates to `test_wizard_service.py`
  and `test_auth_service.py`.

## Section D — How to Verify

Run from the repo root (`/Users/aaronstone/Development/howdybox`):
- Lint: `backend/.venv/bin/ruff check backend/`
- Format: `backend/.venv/bin/ruff format --check backend/`
- Tests: `backend/.venv/bin/pytest backend/tests/ -q`
- Migration round-trip is covered by
  `backend/.venv/bin/pytest backend/tests/test_migration_provider_account.py -q`
  (asserts the credential blob decrypts back to the original creds, the Phone FK
  is copied, and downgrade restores the originals; plus a fresh empty-DB
  `upgrade head`).

Scrutinize independently (don't just trust the tests):
- Does the migration reshape (plaintext username + ciphertext password → one
  ciphertext JSON blob) and reverse it correctly? Are row ids reused so the
  `Phone` FK backfill is an id copy? Does it abort (not silently drop) on a
  decrypt failure?
- Is `provider_account` truly the single FK target (no polymorphic/nullable
  per-provider columns)?
- Are credentials ever logged or left in a plaintext column? (`git grep` for the
  old `api_username`/`encrypted_api_password` columns; check `_build_status`.)
- Behavior preservation: `get_voipms_client`/`_for_phone` build the same client;
  wizard connect stores and reconnect updates the blob; the auth connected-check
  still works; the account-merge moves `ProviderAccount` rows.

No frontend/UI change; no browser interaction needed.

## Section E — Standards to Enforce

- `product-knowledge/standards/backend-layered-architecture.md` (must) — the
  generic DB repo + per-provider credential value object; the new "Provider
  credentials" + "Adding a provider" sections.
- `product-knowledge/standards/quality-gate.md` (must) — ruff + pytest + the
  migration round-trip.
- `product-knowledge/philosophies/compliance-awareness.md` (core) — creds
  encrypted at rest, never logged, no plaintext PII columns.
- `product-knowledge/standards/type-flow.md` (must) — no API/response/TS change
  (internal DB models only).

## Section F — Personas to Consult

- `{{PERSONAS}}/architect.md`
- `{{PERSONAS}}/qa.md`

(where `{{PERSONAS}}` = `/Users/aaronstone/.claude/plugins/cache/crux-marketplace/glados/1.3.0/src/personas/`)
