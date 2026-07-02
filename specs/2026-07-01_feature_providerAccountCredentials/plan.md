# High-Level Plan — Provider Account Credentials

Foundation-only, behavior-preserving. Approach: introduce the generic schema +
repository, migrate the VoIP.ms data into it, and rewire the handful of consumers
— all while the app still speaks only VoIP.ms.

## Design decision (settled)

**Single `provider_account` table, discriminator + opaque encrypted JSON
credentials.** Rejected alternatives (recorded so they aren't relitigated):
- *Table per provider* (`voipms_account`, `twilio_account`, …): breaks the
  `Phone → account` FK — you'd need N nullable FKs or a `(provider_type, id)`
  polymorphic pair with no DB-enforced integrity, worsening per provider.
- *Per-provider typed columns in one table*: sparse/nullable columns for creds
  that are never queried; JSON blob is cleaner because creds are opaque.

## Shape

`provider_account`:
- `id` (uuid, pk)
- `account_id` (uuid, index) — the HowdyBox household
- `provider` (enum: `voipms`) — discriminator
- `provider_native_id` (str, default "") — the provider's own account id
  (today's `voipms_account_id`); kept as a first-class column because it's a
  stable external identifier, not a secret
- `encrypted_credentials` (str) — Fernet-encrypted JSON; VoIP.ms shape is
  `{"api_username": ..., "api_password": ...}`
- `created_at`, `updated_at`

`Phone.provider_account_id` (uuid | None) → FK `provider_account.id`.

## Layering

- **Model**: `ProviderAccount` + a `Provider` StrEnum.
- **Repository**: `ProviderAccountRepository` (DB) — CRUD keyed by
  `(account_id, provider)`, returning `ProviderAccount`. Provider-agnostic; lives
  at the DB layer (top-level `repositories/`, since it's not a client translator).
- **Credential (de)serialization**: a tiny per-provider mapper (VoIP.ms:
  `VoipMsCredentials` value object ↔ JSON) so the repository stays generic and the
  provider-specific field names live in one place. Candidate home:
  `repositories/voipms/` or alongside the VoIP.ms client. Finalize in spec.
- **Consumers rewired** to fetch a `ProviderAccount` for `(account_id, "voipms")`,
  decrypt+deserialize the blob, and build the client exactly as today.

## Sequencing

1. Add `Provider` enum + `ProviderAccount` model + `ProviderAccountRepository`
   (no removal yet — additive).
2. Alembic migration: create `provider_account`; backfill from `voipms_account`
   (move ciphertext as-is into a JSON blob — no re-encryption); add
   `phone.provider_account_id` FK and backfill from `phone.voipms_account_id`;
   drop the old FK + `voipms_account` table. Reversible.
3. Rewire consumers (`dependencies`, `wizard`, `auth`, account-merge migration)
   to the new repo + credential mapper; delete `VoipMsAccount` /
   `VoipMsAccountRepository`.
4. Tests + docs; quality gate incl. migration round-trip.

## Risks

- **Data migration correctness** — the backfill must preserve every credential
  and every `phone → account` link. Mitigate: move ciphertext verbatim (no
  re-encrypt), backfill FK by direct id copy, and cover with a migration test on
  seeded rows. Reversible down-migration.
- **Behavior drift** — mitigate by keeping the client-construction path identical
  after deserialization; existing wizard/auth/dependency tests are the oracle.
- **Scope creep into "add a provider"** — explicitly out; only `voipms` exists.

## Handoff

`/glados:spec-feature` produces `spec.md` (this session); then
`/glados:implement-feature`.
