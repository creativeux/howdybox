---
scope: [backend, api]
severity: must
keywords: [tenancy, ownership, account_id, provider identifier, did, sub-account, filter, time condition, mailbox, 404, extension, multi-tenant]
---
# Extension Architecture

## Standard

HowdyBox is the isolation boundary between households. Under a shared
provider account (a reseller deployment) the provider will act on any
household's objects, so the core — and every extension built on it — must
never let a request reach a provider object the calling account does not own.

> **Status**: this document is introduced by WS1 of
> `specs/2026-07-11_feature_openCoreManagedService/` and currently holds only
> the rules that exist as of WS1. Later workstreams extend it (WS2: extension
> DB and service-only rules, explicit extension gating; WS3: one provisioning
> strategy per deployment; WS6: provider listings filtered to the account's
> stored identifiers).

## Rules

### Provider identifier ownership (WS1)

A **provider identifier** is any value the provider uses to address an
object: a DID, a sub-account (name or id), a caller-ID filter id, a
time-condition id, a mailbox, or any future equivalent.

- A provider identifier may be used in a provider call **only** if it was
  read from a database row filtered by the caller's `account_id`, or has just
  been own-checked against such a row.
- Identifiers that arrive from a request (path, query or body) are
  **untrusted** until own-checked. Check ownership *before* building a
  provider client, so a failed check cannot make a provider call.
- An ownership failure raises `PhoneNotOwnedError`, which the app maps to
  **404** `{"detail": "Phone not found"}` — never 403 (a 403 confirms the
  identifier exists in another tenant). Never echo the identifier in the
  response; log it at DEBUG at most.
- There is no fallback for unowned identifiers. Account-level credentials
  serve only phones the account owns.

- **Adoption** is the only way a DID becomes owned outside the wizard: a DID
  listed by the account's *own* provider credentials with no `phone` row in
  any account gets one for that account; a DID owned by another account is
  never adopted or listed (`LineDirectoryService`). Adoption is valid only
  while the listing is scoped to the household (WS6 keeps it so under shared
  tenancy).

### Account-scoped per-DID data (WS1)

- Every table keyed by a provider identifier carries an indexed `account_id`
  (a plain column, not an FK — matching `phone` and `provider_account`).
- Every read and write of such a table filters on `account_id`, including
  lookups by primary key; inserts stamp it. `ParentalControlsRepository` is
  constructed with the caller's `account_id` so no unscoped query exists.

## Examples

```python
# Correct: DID own-checked (raises PhoneNotOwnedError → 404) before any call
client = get_voipms_client_for_phone(session, did, account_id)

# Correct: request-supplied sub-account own-checked first
if account is not None:
    require_owned_sub_account(session, account, account_id)
client = get_voipms_client(session, account_id)

# Wrong: request value passed straight to the provider
client = get_voipms_client(session, account_id)
await client.get_sub_accounts(account=request_account)
```

## Reference implementation

- `backend/app/dependencies.py` — `get_voipms_client_for_phone`,
  `require_owned_sub_account`
- `backend/app/repositories/parental_controls.py` — account-scoped repository
- `backend/tests/test_tenancy_isolation.py` — cross-tenant 404 with no
  provider client built
