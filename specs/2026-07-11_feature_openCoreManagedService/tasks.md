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

## WS2 — App factory + extension protocol

## WS8a — Provider adapter composition

## WS3 — Provisioning strategy

## WS6 — Provider scope

- [ ] Keep `GET /api/v1/account/dids` listing the household's **own** DIDs
      under shared tenancy (scoped `getDIDsInfo client=`): WS1's line adoption
      creates `phone` rows for every unclaimed DID the listing returns

## WS4 — Edition config + frontend seam

## WS5 — License, contributions, positioning
