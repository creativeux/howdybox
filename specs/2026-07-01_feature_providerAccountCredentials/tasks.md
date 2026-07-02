# Tasks — Provider Account Credentials

Branch: `feat/provider-account-credentials`. Behavior-preserving; full gate +
migration round-trip after.

## 1. Domain model
- [x] `models/provider.py`: `Provider(StrEnum)` (`VOIPMS = "voipms"`) +
  `ProviderAccount(SQLModel, table=True)` (`__tablename__ = "provider_account"`):
  id, account_id (index), provider (AutoString), provider_native_id (default ""),
  encrypted_credentials, created_at/updated_at.
- [x] `models/wizard.py`: `Phone.voipms_account_id` → `provider_account_id`
  (`foreign_key="provider_account.id"`, nullable, index). Remove `VoipMsAccount`.

## 2. Credential value object (per-provider)
- [x] `repositories/voipms/credentials.py`: `VoipMsCredentials(api_username,
  api_password)` frozen dataclass; `to_encrypted() -> str` (json→encrypt) and
  `from_provider_account(pa) -> VoipMsCredentials` (decrypt→json). Reuse
  `app.encryption.encrypt/decrypt`.

## 3. Generic repository
- [x] `repositories/provider_account.py`: `ProviderAccountRepository` —
  `get(account_id, provider)`, `get_by_id(id)`, `create(account_id, provider, *,
  provider_native_id="", encrypted_credentials)`, `update_credentials(account_id,
  provider, encrypted_credentials)` (ValueError if none), `list_by_account`.
  No unique (account_id, provider); `.first()` semantics.
- [x] Delete `repositories/voipms/account.py` (`VoipMsAccountRepository`).

## 4. Migration (reversible)
- [x] New Alembic revision after `j0k1l2m3n4o5_phone_voipms_account_fk`:
  create `provider_account`; backfill from `voipms_account` reusing ids
  (decrypt password → encrypt JSON blob; abort on decrypt failure); add
  `phone.provider_account_id` FK + backfill from `voipms_account_id`; drop old
  FK/column; drop `voipms_account`. Downgrade reverses exactly.
- [x] `alembic/env.py`: import `ProviderAccount` (drop `VoipMsAccount`).

## 5. Rewire consumers
- [x] `dependencies.get_voipms_client` / `get_voipms_client_for_phone` →
  ProviderAccountRepository + VoipMsCredentials; `get_by_id(phone.provider_account_id)`.
- [x] `services/wizard.py`: `_account_repo` → ProviderAccountRepository;
  connect_account stores via VoipMsCredentials.to_encrypted(); Phone FK from
  created ProviderAccount.id.
- [x] `services/auth.py`: `voipms_repo` → `provider_account_repo`; connected-check
  via `get(account_id, VOIPMS) is not None`.
- [x] `routers/account.py::migrate_account_resources`: move ProviderAccount rows.

## 6. Tests
- [x] `test_provider_account_repository.py`; `test_voipms_credentials.py`
  (round-trip); extend consumer tests (client builders, wizard connect/reconnect,
  auth connected-check, account merge); `test_migration_provider_account` (seed →
  upgrade → assert blob decrypts to original + phone FK → downgrade → upgrade).

## 7. Gate
- [x] `ruff check` + `ruff format --check` + full `pytest`; `alembic upgrade head`
  on empty DB; upgrade→downgrade→upgrade round-trip.
