# Evaluation — Provider Account Credentials

QA evaluation of the `feat/provider-scoped-wave1` work replacing the VoIP.ms-
specific `voipms_account` table with a generic `provider_account` seam.

## Checks Run (actual output)

| Check | Result |
|-------|--------|
| `backend/.venv/bin/ruff check backend/` | `All checks passed!` |
| `backend/.venv/bin/ruff format --check backend/` | `141 files already formatted` |
| `backend/.venv/bin/pytest backend/tests/ -q` | `754 passed in 11.32s` |
| `backend/.venv/bin/pytest backend/tests/test_migration_provider_account.py -q` | `2 passed in 0.27s` |

## Acceptance Criteria

| Criterion | Verdict | Evidence |
|-----------|---------|----------|
| 1. `provider_account` table (provider enum + encrypted opaque `credentials`); `voipms_account` gone, rows migrated | PASS | `backend/app/models/provider.py` defines `Provider(StrEnum)` + `ProviderAccount` (`account_id`, `provider`, `provider_native_id`, `encrypted_credentials`). Migration `n4o5p6q7r8s9` creates the table, backfills from `voipms_account`, and `op.drop_table("voipms_account")`. Migration test asserts blob decrypts to original creds and `voipms_account` no longer exists. |
| 2. `Phone.provider_account_id` a single real FK to `provider_account.id` (no polymorphic) | PASS | `models/wizard.py:55` — `provider_account_id: uuid.UUID \| None = Field(default=None, foreign_key="provider_account.id", index=True)`. Exactly one FK column, one target table. Migration adds `fk_phone_provider_account_id` and drops the old `fk_phone_voipms_account_id`. |
| 3. Generic `ProviderAccountRepository` keyed by `(account_id, provider)` + `VoipMsCredentials` value object | PASS | `repositories/provider_account.py` — `get`/`get_by_id`/`create`/`update_credentials`/`list_by_account`, deals only in the opaque blob. `repositories/voipms/credentials.py::VoipMsCredentials` maps blob ↔ `(api_username, api_password)`; the only place VoIP.ms field names live. |
| 4. All current flows behave identically | PASS | `get_voipms_client` and `_for_phone` (`dependencies.py`) build `VoipMsClient(creds.api_username, creds.api_password)` — same as `main`'s `VoipMsClient(account.api_username, password)`; the `_for_phone` account-level fallback is preserved. Wizard `connect_account` stores/updates the blob; auth connected-check is `provider_repo.get(account_id, Provider.VOIPMS) is not None` (equivalent to old `get_by_account(...) is not None`); `migrate_account_resources` moves `ProviderAccount` rows. |
| 5. Alembic migration reversible + lossless backfill | PASS | `upgrade`/`downgrade` are symmetric; ids reused so the Phone FK backfill is an id copy; round-trip test seeds a row, upgrades, downgrades, and asserts original creds/username/native_id/FK restored. Decrypt failure would raise (no try/except → aborts loudly). |
| 6. Credentials encrypted at rest; never logged; no plaintext cred columns | PASS | `encrypted_credentials` is Fernet ciphertext; `provider_native_id` is the non-secret external id. `git grep` finds no surviving live plaintext credential column (only historical migrations, the VoIP.ms client query string, and the value object reference the field names). No logging of the blob or password. `_build_status` exposes only `account_username` (username was always surfaced — behavior preserved), never the password. |
| 7. Quality gate green; empty-DB upgrade + up/down/up round-trip succeed | PASS | Full gate green (above). `test_upgrade_head_on_empty_db` passes; round-trip test passes. |

## Standards Compliance

| Standard | Verdict | Notes |
|----------|---------|-------|
| `backend-layered-architecture.md` (must) | PASS | New "Provider credentials" + "Adding a provider" sections added to the standard and match the code: generic `provider_account` table + top-level `ProviderAccountRepository`, per-provider credential value object under `repositories/voipms/`, single real FK, table-per-provider explicitly rejected. Layering respected: services stay HowdyBox-centric; the DB repo is provider-agnostic. |
| `quality-gate.md` (must) | PASS | ruff check + format + full pytest + dedicated migration round-trip test all green. |
| `compliance-awareness.md` (core) | PASS | Creds Fernet-encrypted at rest; username moved out of a plaintext column into the encrypted blob (a net improvement); no cred logging; generic error messages preserved (`AccountNotConnectedError`, `ValueError` without secret values). |
| `type-flow.md` (must) | PASS | No API/response schema or TS change. `ConnectAccountRequest`, `WizardStatusResponse`, `UserResponse` unchanged; changes are internal DB models/repos only. |

## Persona Reviews

**Architect.** The change fits the established provider-scoped architecture cleanly
and is the credential-storage counterpart to the repository rollout. One FK, one
target table — no polymorphic/nullable-per-provider columns, so referential
integrity is DB-enforced. No new runtime dependency (the migration imports the
existing `app.encryption`). The schema change is well-contained: a fresh table +
data migration with id reuse, and the standard doc was updated to describe "adding
a provider = enum value + value object + client + repo, no schema migration,"
which the code substantiates. Downgrade recreates `voipms_account` at the exact
prior revision state (non-unique `ix_voipms_account_account_id`, matching
`j0k1l2m3n4o5`). No API contract breakage. Consistent with the rest of the
codebase.

**QA.** Edge cases are handled: empty DB (backfill loop runs zero rows, verified),
multiple provider accounts per household (no unique key; `.first()` semantics
preserved and tested), null `provider_account_id` on a phone (nullable FK, fallback
to account-level lookup preserved), missing `provider_native_id` (`or ""`). The
migration aborts rather than silently dropping a credential on decrypt failure
(no swallowing try/except). Repository, value-object, wizard connect/reconnect, and
migration round-trip are all covered by new/updated tests. Coverage gap: no test
directly exercises `migrate_account_resources` moving `ProviderAccount` rows (the
account-merge path) — it's a mechanical rename but is asserted only by the type
signature, not by a test. Non-blocking.

## Issues Found

1. **No test covers the account-merge path moving `ProviderAccount` rows.**
   `AccountRepository.migrate_account_resources` (`repositories/account.py:162`)
   was updated to move `ProviderAccount` instead of `VoipMsAccount`, but no test in
   `test_account_repository.py` / `test_account_service.py` asserts the rows are
   reassigned. The other two resource types (phones, snapshots) are equally
   untested here, so this is pre-existing, but the credential move is the most
   security-relevant of the three. Severity: **note**.

2. **Migration re-inserts UUIDs via raw `sa.text()` binds; only exercised on
   SQLite.** `n4o5p6q7r8s9` reads `m["id"]` / `m["account_id"]` from an untyped
   `sa.text` SELECT and re-binds them into `INSERT`/`UPDATE` statements. This is the
   standard Alembic data-migration pattern and psycopg adapts `uuid.UUID` fine, but
   the round-trip test runs against SQLite only, so the Postgres path (native
   `uuid` columns) is unverified in CI. Low risk. Severity: **note**.

3. **Migration hard-depends on `ENCRYPTION_KEY` at run time.** The backfill imports
   `app.encryption.decrypt/encrypt`, so `alembic upgrade`/`downgrade` will fail if
   the key is unset. This is documented in the migration docstring ("Requires
   ENCRYPTION_KEY at run time") and in `spec.md`, and the key is already set in
   deploy per project memory. Called out for operator awareness only. Severity:
   **note**.

## Overall Verdict

**PASS** — all seven acceptance criteria met, all four standards satisfied, full
quality gate green (754 passed) and the migration round-trip (2 passed). No
blocking issues. The three items above are notes/coverage observations, not
defects: behavior is preserved, the FK is a single real FK (not polymorphic),
credentials stay encrypted and unlogged, and the migration reshapes and reverses
the credential blob correctly with id reuse and loud abort on decrypt failure.
