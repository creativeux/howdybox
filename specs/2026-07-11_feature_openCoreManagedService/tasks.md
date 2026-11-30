# Tasks — Open-Core Managed Service Foundation

Implementation order (README "Implementation kickoff"): WS1 → WS7 → WS2 → WS8a
→ WS3 → WS6 → WS4, with WS5 alongside. WS8b is respecified afterwards.
Each workstream is one or more commits on `feat/open-core-managed-service`,
reviewed by Architect, PM and QA personas before the next starts.

Pre-work (done): `5c12933` sqlmodel pinned `<0.0.45`; `e049b5c` spec committed.

## WS1 — Tenancy hardening

- [x] Models: `account_id` (indexed, no FK) on `ParentalControls`,
      `AllowedContact`, `PhoneSchedule`; `PhoneNotOwnedError` in
      `models/wizard.py`; `Phone.billing_type` nullable (legacy backfill marker)
- [x] Migration `o5p6q7r8s9t0`: validate + backfill `account_id` (phone join →
      sole account → abort naming orphan DIDs), backfill `phone` rows for
      orphan `parental_controls` DIDs, NOT NULL + indexes; reversible
- [x] `ParentalControlsRepository` scoped to an `account_id` (every query,
      including by-id lookups, carries the predicate; writes stamp it)
- [x] Thread `account_id` through `ParentalControlsService`,
      `ContactDirectoryService`, `DiagnosticsService`, `SnapshotService`
      PC context and their router/call sites
- [x] `get_voipms_client_for_phone` hard-fails with `PhoneNotOwnedError`
      (no fallback); app handler → 404 `{"detail": "Phone not found"}`
- [x] Request-supplied sub-account own-check (`account` query param on
      diagnostics, snapshot and registration-interval remediation) before any
      provider client is built
- [x] Tests: migration round-trip (realistic legacy seed incl. orphan DID),
      multi-account + orphan abort, ambiguous-DID abort, empty DB no-op
- [x] Tests: cross-tenant isolation (404 both ways, no provider client built,
      DB rows untouched), repo-level scoping, request-supplied sub-account 404
- [x] `product-knowledge/standards/extension-architecture.md` (ownership rule)
      + `index.yml`
- [x] Quality gate green; README trace `## Implementation — WS1`
- [x] Review fix: invitation migration moves the per-DID rows
- [x] Review fix: adopt unclaimed provider DIDs on listing (skip and hide
      DIDs owned by another account)

## WS7 — Provider write reliability

- [x] Transport: `VoipMsIndeterminateError` (reason: timeout, connection lost,
      empty body, non-JSON body, HTTP 5xx) raised by `VoipMsClient._call`;
      4xx and non-success JSON stay `VoipMsError`; pre-send connect/pool
      failures unchanged
- [x] Timeout classification keeps working for an indeterminate timeout
      (`classify_provider_error`, CDR classifier, snapshot retry + friendly
      error, snapshot SSE router)
- [x] `ProviderWriteUnconfirmedError` (provider-agnostic, `protocols.py`) →
      app-level 503 with a generic detail
- [x] Shared VoIP.ms write helpers: confirm-by-read-back create (one retry
      after an absent read-back) and retry-once for idempotent writes
- [x] `orderDID`: never retried; indeterminate → `getDIDsInfo did=` read-back
      → confirmed / `ProviderWriteUnconfirmedError`; read-back failure →
      unconfirmed
- [x] `createSubAccount`, `setCallerIDFiltering` (create),
      `setTimeCondition` (create): read-back adoption, one retry, then error
- [x] Idempotent writes retried once (`setDIDRouting`, `setSubAccount`,
      deletes) in the wizard, parental-controls and remediation repositories
- [x] Wizard: unconfirmed order records a pending marker (step stays put);
      re-submission reads back before ordering; a read-back-confirmed number
      is adopted only when no other HowdyBox account holds the DID
      (otherwise `DIDNotAvailableError`), then persisted immediately
- [x] Tests: transport classification; orderDID present/absent/resubmit;
      create adoption for sub-account, filter, TC; cross-household DID
- [x] Quality gate green; README trace `## Implementation — WS7`
- [x] Review fixes: pre-create id snapshot (sub-account, time condition);
      connection-lost keeps read-side "unreachable"; purchase-specific 503 and
      `adopted_earlier_order`; tests; README "Review fixes"

## WS2 — App factory + extension protocol

## WS8a — Provider adapter composition

## WS3 — Provisioning strategy

## WS6 — Provider scope

- [ ] Keep `GET /api/v1/account/dids` listing the household's **own** DIDs
      under shared tenancy (scoped `getDIDsInfo client=`): WS1's line adoption
      creates `phone` rows for every unclaimed DID the listing returns
- [ ] WS7 read-back scope check: in `WizardService._assert_did_adoptable`
      (the single hook), when scoped also require the read-back DID's
      provider assignment (`ProvisionedDID.routed_sub_account`) to be the
      sub-account this wizard session created; otherwise
      `DIDNotAvailableError`. Scope the WS7 create read-backs too
      (`getSubAccounts`/`getCallerIDFiltering`/`getTimeConditions` with the
      client parameter) so a same-named object of another household is never
      adopted

## WS4 — Edition config + frontend seam

## WS5 — License, contributions, positioning
