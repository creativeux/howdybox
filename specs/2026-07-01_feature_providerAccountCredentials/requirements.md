# Requirements — Provider Account Credentials

## Goal

Generalize provider-credential storage so the data layer stops being VoIP.ms-
specific: one `provider_account` table holds credentials for any VoIP provider,
discriminated by a `provider` enum, with each provider's credential shape stored
as an encrypted opaque blob. Adding a provider later becomes: a new enum value +
a client + a repository — **no DB migration**.

After this effort:
- `provider_account` replaces `voipms_account`; `Phone` references it via a
  single real FK (`provider_account_id`).
- Reading/writing VoIP.ms credentials goes through a generic credentials
  repository keyed by `(account_id, provider)`; VoIP.ms is just `provider="voipms"`.
- Behavior is **unchanged** for the current VoIP.ms-only reality — same wizard
  connect/reconnect flow, same client construction, same account-merge migration.

## Current State

- `models/wizard.py::VoipMsAccount` (`__tablename__ = "voipms_account"`):
  `id`, `account_id` (household), `api_username`, `encrypted_api_password`,
  `voipms_account_id` (VoIP.ms-native id), timestamps.
- `Phone.voipms_account_id: UUID | None` → FK `voipms_account.id` (migration
  `j0k1l2m3n4o5_phone_voipms_account_fk`).
- `repositories/voipms/account.py::VoipMsAccountRepository` — DB repo
  (`get_by_account`, `create`, `update_credentials`). It is the DB persistence
  repo, not a client-owning translator.
- Consumers:
  - `dependencies.py::get_voipms_client` — `VoipMsAccountRepository.get_by_account`
    + `decrypt(encrypted_api_password)` → `VoipMsClient(api_username, password)`.
  - `dependencies.py::get_voipms_client_for_phone` —
    `session.get(VoipMsAccount, phone.voipms_account_id)` + decrypt.
  - `services/wizard.py` — `get_by_account`, `create`, `update_credentials`; uses
    `voipms_acct.id` for `Phone.voipms_account_id`.
  - `services/auth.py` — `voipms_repo.get_by_account(...) is not None`
    ("is this household connected?").
  - `routers/account.py::migrate_account_resources` — moves `VoipMsAccount` rows
    between households on account merge.
- `encryption.py` — Fernet `encrypt(str) -> str` / `decrypt(str) -> str`.

## Success Criteria

1. A `provider_account` table exists with a `provider` enum discriminator and an
   encrypted opaque `credentials` column; `voipms_account` is gone (or renamed)
   with its rows migrated.
2. `Phone.provider_account_id` is a single real FK to `provider_account.id`
   (referential integrity preserved; no polymorphic/nullable-per-provider FK).
3. Reading/writing creds goes through a generic `ProviderAccountRepository` keyed
   by `(account_id, provider)`; a small VoIP.ms credential (de)serializer maps the
   opaque blob ↔ `(api_username, api_password)`.
4. All current flows behave identically: wizard connect/reconnect, both client
   builders, the auth "connected?" check, and the account-merge migration.
5. Alembic migration is reversible and backfills existing rows losslessly (no
   re-encryption; move the ciphertext as-is).
6. Credentials remain encrypted at rest; never logged; no plaintext columns.
7. Full quality gate green (ruff + pytest); a fresh `alembic upgrade head` on an
   empty DB and an `upgrade`→`downgrade`→`upgrade` round-trip both succeed.

## Non-Goals

- **No second provider.** No new provider enum value beyond `voipms`, no new
  client/repo. This is the generic foundation only.
- No API/endpoint or response-schema changes; no frontend changes.
- No change to how the VoIP.ms client authenticates or to the encryption scheme.
- No change to `Phone`'s other columns or the sub-account password handling.

## Open Questions (resolved defaults in `spec.md`)

- Rename `voipms_account` → `provider_account` (data move) vs. new table + copy?
- Credentials blob format (JSON string in one encrypted column) and how the
  VoIP.ms-native `voipms_account_id` is represented (dedicated column vs. inside
  the blob).
- Where the per-provider credential (de)serialization lives.
