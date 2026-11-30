# Requirements — Open-Core Managed Service Foundation

## Goal

Split HowdyBox into an **open-source core** (this repo, AGPL-3.0, complete
self-hostable product) and a **closed-source extension package**
(`howdybox-cloud`, private repo) that layers a paid, shared multi-tenant
managed service on top — the operator runs the provider accounts and customers never
touch VoIP.ms directly.

This spec covers **only the OSS-repo work**: the extension seams the private
package will plug into, the tenancy hardening required before strangers share
a deployment, and the licensing/positioning changes. The private repo's
internals (reseller client, Stripe billing, admin console) are out of scope
here; only their *contracts* with core are specified.

Decisions already made with the user (2026-07-11):

- **Split model**: open-core plugin — OSS repo gains extension points; the
  private repo is a Python package that imports core and registers extensions.
  No fork, no separate control-plane service.
- **License**: AGPL-3.0 for this repo. The project owner retains copyright (contributions
  gated by CLA/DCO) so the closed cloud package remains legal.
- **Topology**: one shared multi-tenant deployment for the managed service,
  building on the existing `Account` tenancy — not instance-per-customer.

## Current State (foundations already in place)

- `Account` / `AccountMembership` tenancy with JWT auth; `account_id` scoping
  on `provider_account` and `phone`.
- VoIP.ms credentials per-account, Fernet-encrypted in `provider_account`
  (opaque blob + `provider` discriminator); `VoipMsClient` built per-request
  in `dependencies.py::get_voipms_client(_for_phone)`.
- Provider-scoped repositories under `repositories/voipms/`; services are
  HowdyBox-centric (standard: backend-layered-architecture).
- Guided setup wizard: the `account_connection` step is the only one that
  asks the user for credentials. ~~Every later step works identically against
  whatever credentials `provider_account` holds.~~ **Corrected 2026-11-29**:
  that holds only when each HowdyBox account has its own provider account.
  When several accounts share one provider account, line creation, number
  ordering and every account-wide read must be scoped (gaps 6–7 below).

## Gaps this effort closes

1. **DID-scoping hole**: `parental_controls`, `allowed_contact`,
   `phone_schedule` are keyed on bare `did` with no `account_id`, and
   `get_voipms_client_for_phone` falls back to the account-level client
   instead of rejecting unowned DIDs (`dependencies.py:83`). Tolerable for one
   household; an isolation breach with co-tenants.
2. **No composition seam**: `app = FastAPI(...)` is built at import time in
   `main.py`; an external package cannot register routers/middleware/startup
   hooks or its own migrations.
3. **Provisioning is hard-wired to BYO creds**: the wizard's connect step is
   the only way `provider_account` rows get created.
4. **Frontend has no edition awareness**: it always renders the BYO
   credentials form and cannot mount cloud-only flows.
5. **No LICENSE file** (`README.md` says "TBD"); `MISSION.md` "no
   intermediary / privacy by architecture" positioning conflicts with a
   reseller model unless consciously reconciled.

6. **Shared provider account is not modelled** *(added 2026-11-29)*: a
   reseller deployment has one provider account and one API credential, with
   each household a *client* inside it. The core assumes an account's
   credentials are its own and that a provider listing returns only its data.
   A static audit found seven call patterns that would expose or over-read
   other households' data on a shared account (the diagnostic snapshot, call
   history with no line selected, the number and voicemail pick-lists, the
   balance, a sub-account fallback scan, time-condition reads), three writes
   that need client parameters, and one request parameter (`account` on the
   diagnostics endpoints) passed to the provider unchecked.
7. **Provider writes can succeed without saying so** *(added 2026-11-29)*:
   observed against the live API — timeouts, an empty body on a successful
   number order, edge 5xx on a write that did not apply. The wizard treats
   any exception from an order as "not purchased".
8. **The provider boundary is incomplete** *(added 2026-11-30)*: the
   repository contracts exist, but routers and `dependencies.py` construct the
   VoIP.ms implementations directly, and the parental-controls and wizard
   contracts expose VoIP.ms mechanism (filters, time conditions, routing
   strings, raw parameters). The alternatives evaluated enforce call rules at
   call time and could not implement those contracts.

## Success Criteria

1. The three per-DID tables carry `account_id`; every repository/service
   query on them is account-scoped; requests for DIDs the account does not
   own **hard-fail** (no fallback). Reversible Alembic migration backfills
   existing rows.
2. `create_app(extensions=...)` app factory exists; `uvicorn app.main:app`
   still works; an extension can register routers, middleware, startup hooks,
   and exception handlers without core edits. Extensions are discoverable via
   Python entry points, gated by explicit configuration.
3. A `ProvisioningStrategy` seam exists: OSS ships `byo_credentials`
   (behavior-identical to today's connect flow); a second strategy can be
   registered by an extension and drive the wizard's account-connection step
   to completion through a documented core service API.
4. `GET /api/v1/meta/edition` returns a typed edition/feature payload; the
   frontend consumes it through a custom hook + context and renders the
   account-connection step per the active provisioning strategy.
5. LICENSE (AGPL-3.0) at repo root; README license section; MISSION.md
   privacy positioning reconciled; contribution policy (DCO or CLA) decided
   and documented; deferred items (per-tenant encryption keys) logged in
   `product-knowledge/compliance-debt.md`.
6. Self-hosted behavior is **unchanged** end-to-end: same wizard flow, same
   endpoints, same docker-compose story. Full quality gate green.
7. *(added 2026-11-29)* Two HowdyBox accounts sharing one provider account
   cannot see or affect each other through any endpoint: a shared-tenancy
   isolation suite proves every listing is scoped, no response carries the
   other household's data, no provider call carries the other household's
   identifiers, and the whole-account snapshot is refused. With the default
   (dedicated) configuration no scoping parameter is ever sent.
8. *(added 2026-11-29)* A number order whose response is lost is resolved by
   reading provider state: a bought number is always recorded, an order is
   never sent twice automatically, and nothing is recorded on a guess.
9. *(added 2026-11-30; split after review)*
   - **9a (WS8a, met before the release tag).** No module outside a provider
     package and the composition root imports provider code, proven by an
     architecture test; every router reaches the provider through one
     `get_provider` access point; self-host behavior and API responses are
     unchanged apart from two added fields.
   - **9b (WS8b, open at the release tag; needs its own spec).** Services
     state intent and the adapter owns mechanism for call policy and
     provisioning. A behaviour-level suite passes against both the VoIP.ms
     adapter and an in-memory fake that stores nothing at the provider and
     exposes a ring / busy / voicemail decision. Provider call sequences for
     parental controls and for provisioning match the recorded baseline
     except for a reviewed list of deliberate deviations. Known remainders
     for a provider that decides calls as they arrive: an inbound endpoint
     and UI wording.

## Non-Goals

- No reseller client, no Stripe/billing/plans/quotas, no admin console, no
  signup/onboarding flow — private-repo work.
- No per-tenant encryption keys (logged as compliance debt).
- No provider client lifecycle (creating, funding, closing a household's
  client), no purchase policy, no operator diagnostics for a shared provider
  account — private-repo work; only their contracts are specified.
- No caching or rate-limit handling for a shared provider credential.
- No relaxation of "one user → one account" and no account switcher.
- No second VoIP provider, no inbound call-webhook endpoint, and no
  provider-neutral UI wording.
- No marketing site, no pricing.

## Open Questions (resolved in `spec.md`)

- FK-to-`phone` vs. plain `account_id` column on the per-DID tables (legacy
  rows may lack a `phone` row).
- Entry-point auto-discovery vs. explicit extension list (or both).
- How the frontend composes cloud-only pages (library entry vs. build flag).
- DCO vs. CLA for contributions.
