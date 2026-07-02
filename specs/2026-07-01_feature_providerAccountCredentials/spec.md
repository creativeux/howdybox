# Specification — Provider Account Credentials (`provider_account`)

Foundation-only, behavior-preserving. Replaces the VoIP.ms-specific
`voipms_account` table + repository with a generic `provider_account` seam.
No second provider is added.

## Data model

### `Provider` enum
`app/models/provider.py` (new):
```python
class Provider(StrEnum):
    VOIPMS = "voipms"
```
(`StrEnum` per project convention / ruff UP042. Only `voipms` exists.)

### `ProviderAccount` model
`app/models/provider.py`, `__tablename__ = "provider_account"`:

| column | type | notes |
|---|---|---|
| `id` | uuid, pk | |
| `account_id` | uuid, index | HowdyBox household (FK-by-convention, as today — no hard FK to `account`, matching existing `voipms_account`) |
| `provider` | str enum (`AutoString`) | discriminator; `"voipms"` |
| `provider_native_id` | str, default `""` | the provider's own account id (today's `voipms_account_id`). **Not a secret** — stays a plaintext column (stable external identifier, and lets us look up without decrypting) |
| `encrypted_credentials` | str | Fernet-encrypted JSON; the provider-defined credential shape |
| `created_at` / `updated_at` | datetime | |

- **No unique constraint on `(account_id, provider)`.** The current model
  permits multiple VoIP.ms accounts per household (`migrate_account_resources`
  notes "accounts can have multiple"; `get_by_account` returns `.first()`).
  Preserve that — `get(account_id, provider)` returns the first match.

### `Phone` FK
`Phone.voipms_account_id` → **`Phone.provider_account_id: uuid | None`**,
`foreign_key="provider_account.id"`, indexed. One real FK, one target table.

### Opaque credentials — VoIP.ms shape
The `encrypted_credentials` blob is `encrypt(json.dumps({...}))`. VoIP.ms:
```json
{"api_username": "<email>", "api_password": "<api password>"}
```
A per-provider value object owns this mapping so the repository stays generic —
`app/repositories/voipms/credentials.py` (new):
```python
@dataclass(frozen=True)
class VoipMsCredentials:
    api_username: str
    api_password: str

    def to_encrypted(self) -> str:               # json → encrypt
        ...
    @classmethod
    def from_provider_account(cls, pa: ProviderAccount) -> "VoipMsCredentials":
        ...                                       # decrypt → json → fields
```
This is the one place VoIP.ms credential field names live. A second provider adds
its own value object; the table and repository don't change.

## Repository

`app/repositories/provider_account.py::ProviderAccountRepository` (DB layer —
provider-agnostic, top-level like other DB repos; **not** under `voipms/`):
- `get(account_id, provider) -> ProviderAccount | None` (first match)
- `get_by_id(provider_account_id) -> ProviderAccount | None`
- `create(account_id, provider, *, provider_native_id="", encrypted_credentials) -> ProviderAccount`
- `update_credentials(account_id, provider, encrypted_credentials) -> ProviderAccount`
  (raises `ValueError` if none — mirrors today)
- `list_by_account(account_id) -> list[ProviderAccount]` (for account-merge)

It deals only in the opaque `encrypted_credentials` string + `provider_native_id`
— never plaintext creds. Delete `repositories/voipms/account.py`
(`VoipMsAccountRepository`) and the `VoipMsAccount` model.

## Consumer rewiring (behavior-identical)

- `dependencies.get_voipms_client(session, account_id)`:
  `pa = ProviderAccountRepository(session).get(account_id, Provider.VOIPMS)`;
  `if pa is None: raise AccountNotConnectedError()`;
  `creds = VoipMsCredentials.from_provider_account(pa)`;
  `VoipMsClient(creds.api_username, creds.api_password)`.
- `dependencies.get_voipms_client_for_phone(...)`:
  `pa = repo.get_by_id(phone.provider_account_id)` → creds → client; same
  fallback to account-level lookup as today.
- `services/wizard.py`: `_account_repo` → `ProviderAccountRepository`.
  `connect_account` stores creds via
  `VoipMsCredentials(api_username, api_password).to_encrypted()` →
  `repo.create(...)` / `repo.update_credentials(...)`. `Phone.provider_account_id`
  set from the created `ProviderAccount.id` (was `voipms_acct.id`).
- `services/auth.py`: `voipms_repo.get_by_account(...) is not None` →
  `provider_repo.get(account_id, Provider.VOIPMS) is not None`. Field renamed
  `voipms_repo` → `provider_account_repo`.
- `routers/account.py::migrate_account_resources`: move `ProviderAccount` rows
  (`list_by_account` / reassign `account_id`) instead of `VoipMsAccount`.
- `alembic/env.py`: import `ProviderAccount` (drop `VoipMsAccount`).

`AccountNotConnectedError` and the encryption module are unchanged.

## Migration (Alembic) — reversible, data-preserving

New revision, after `j0k1l2m3n4o5_phone_voipms_account_fk`.

**Upgrade:**
1. `create_table("provider_account", ...)` with the columns above.
2. **Data backfill (Python, needs `ENCRYPTION_KEY`):** for each `voipms_account`
   row — `password = decrypt(encrypted_api_password)`;
   `blob = encrypt(json.dumps({"api_username": api_username, "api_password":
   password}))`; insert `provider_account(id=<same id>, account_id, provider=
   "voipms", provider_native_id=voipms_account_id, encrypted_credentials=blob,
   created_at, updated_at)`. **Reuse the same `id`** so the `Phone` FK backfill is
   a trivial id copy. On any decrypt failure, **abort loudly** (do not drop a
   credential).
3. `add_column("phone", "provider_account_id", FK→provider_account.id, index)`;
   `UPDATE phone SET provider_account_id = voipms_account_id`; drop the old FK +
   `phone.voipms_account_id`.
4. `drop_table("voipms_account")`.

**Downgrade** reverses exactly: recreate `voipms_account`; for each
`provider_account` where `provider="voipms"`, decrypt the blob → insert
`voipms_account(api_username, encrypted_api_password=encrypt(api_password),
voipms_account_id=provider_native_id)` with the same id; re-add
`phone.voipms_account_id`, backfill from `provider_account_id`, drop the new FK;
drop `provider_account`.

> **Honest correction to the plan's "no re-encryption" note:** the shape genuinely
> changes (plaintext `api_username` + ciphertext password → one ciphertext JSON
> blob), so the backfill must decrypt then re-encrypt. That's fine (same Fernet
> key/scheme) and is a minor compliance *improvement* — the username moves out of
> a plaintext column into the encrypted blob. The migration therefore imports the
> app's `encrypt`/`decrypt`; `ENCRYPTION_KEY` must be set when it runs (already
> true in deploy).

## Edge cases & considerations

- **Multiple provider accounts per household** — preserved (no unique key;
  `.first()` semantics). `list_by_account` returns all for the merge path.
- **Missing/empty `provider_native_id`** — preserved as `""`.
- **Decrypt failure mid-migration** — abort the migration; never silently skip or
  null a credential.
- **`Phone` with no provider account** (`provider_account_id IS NULL`) — allowed,
  unchanged; the FK is nullable.
- **Compliance** — credentials stay Fernet-encrypted at rest; the blob is never
  logged; error paths keep the existing generic messages (no cred detail).
- **`get_by_id` vs `get`** — `_for_phone` uses `get_by_id(phone.provider_account_id)`;
  the account-level builder uses `get(account_id, provider)`. Both exist.

## Test plan (QA)

- **Model/repo** (`test_provider_account_repository.py`, in-memory SQLite):
  `create` / `get(account_id, provider)` / `get_by_id` / `update_credentials`
  (+ ValueError when absent) / `list_by_account`; multiple-per-household returns
  first; opaque blob stored verbatim.
- **Credential mapper** (`test_voipms_credentials.py`): `to_encrypted` →
  `from_provider_account` round-trips to the same `(api_username, api_password)`;
  decrypt is required to read (blob is ciphertext).
- **Consumers** (extend existing): `get_voipms_client` / `_for_phone` build a
  `VoipMsClient` with the same username/password as before (patch the client or
  assert constructor args); wizard `connect_account` creates a `ProviderAccount`
  and links `Phone.provider_account_id`; reconnect updates the blob; auth
  connected-check; `migrate_account_resources` moves `ProviderAccount` rows.
- **Migration** (`test_migration_provider_account.py` or a scripted check): seed
  `voipms_account` + `phone`, run `upgrade`, assert `provider_account` rows exist
  with same ids, `phone.provider_account_id` matches, and the blob decrypts to the
  original creds; then `downgrade` → assert `voipms_account`/`phone` restored;
  `upgrade` again. Also `alembic upgrade head` on an empty DB.
- **Leak/behavior gate**: no plaintext credential columns remain; existing
  wizard/auth/dependency tests pass unchanged (except construction/wiring).
- **Quality gate**: `ruff check` + `ruff format --check` + full `pytest`.

## Standard / docs

- `backend-layered-architecture.md`: note that provider **credentials** live in a
  generic `provider_account` table + `ProviderAccountRepository` (DB layer),
  discriminated by `provider`, with per-provider credential value objects; this is
  the credential-storage counterpart to the provider-scoped repositories. Adding a
  provider = new `Provider` value + credential value object + client + repo, **no
  schema migration**.
- Record the rejected "table per provider" option (polymorphic-FK problem) as a
  design decision in the trace (done in `plan.md`).

## Open decisions (defaults chosen)

- **New table + backfill + drop old** (not in-place rename) — the column shape
  changes, so a fresh table with a data migration is clearest.
- **Reuse row `id`s** across `voipms_account` → `provider_account` so the `Phone`
  FK backfill is an id copy (and downgrade is symmetric).
- **`provider_native_id` as a plaintext column**, credentials-only in the blob.
- **`ProviderAccountRepository` at the top level** of `repositories/` (it's a
  provider-agnostic DB repo); the VoIP.ms **credential value object** lives under
  `repositories/voipms/`.

## Acceptance

- `provider_account` + `ProviderAccountRepository` exist; `voipms_account` /
  `VoipMsAccount` / `VoipMsAccountRepository` removed; `Phone.provider_account_id`
  is the single FK.
- All current VoIP.ms flows behave identically; migration up/down round-trips with
  data preserved; credentials encrypted at rest and never logged.
- Full quality gate green, including a migration round-trip.

## Handoff

`/glados:implement-feature` against this spec, on a new branch, one PR.
