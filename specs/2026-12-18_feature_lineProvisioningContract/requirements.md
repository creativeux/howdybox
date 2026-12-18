# Requirements — Line Provisioning Contract (WS8b-2)

**Parent**: `specs/2026-07-11_feature_openCoreManagedService/` — spec section
"WS8b — Intent-level contracts", requirements success criterion **9b**, and
constraint 9 ("provisioning gets the same treatment as call policy").

**Sibling**: `specs/2026-11-30_feature_providerIntentContracts/` (WS8b-1, the
call-policy half, released in v1.9.0). This spec is the provisioning half
that WS8b-1 deferred (its spec §7, owner decision 1 of 2026-12-17).

**Created**: 2026-12-18, against `main` at `47215f8` (v1.9.0).

## Goal

Finish the provider adapter boundary for **setting up a line**. The setup
services say what the household wants: a line for this phone, this number,
this 911 address, this caller ID. The provider adapter decides how its
provider does it. Afterwards `services/wizard.py`, `services/e911.py` and
`services/phones.py` hold no provider mechanism:

- no provider parameter sets (`_LINE_SETTINGS`, `max_expiry`, the protocol
  code, dial time, CNAM, billing codes);
- no routing strings (`account:…`);
- no provider password or username rules;
- no provider host names (`stun.voip.ms`);
- no provider address quirks (the unit-field blanking in
  `ConfigureE911Request.provider_params`).

A second provider, including one that decides calls as they arrive, could
then be added by implementing two contracts (`CallPolicyRepository` and
`LineProvisioningRepository`) without editing core services. VoIP.ms stays
the only real adapter, and families and self-hosters see no change.

## Why now

- **Success criterion 9b is half met.** WS8b-1 moved call policy behind an
  intent contract. Setup still goes through `WizardProviderRepository`, whose
  methods take VoIP.ms's own parameter bags (`create_sub_account(**params)`,
  `configure_sub_account(**params)`, `order_did(routing, pop, dialtime, cnam,
  billing_type)`). `services/wizard.py` builds those bags.
- **Architecture check 7 stays widened** while `BoundProvider.provisioning()`
  forces every adapter to implement the VoIP.ms-shaped ABC. The memory
  provider has to stub it.
- **The v1.8.1–v1.8.5 reliability work grew the leak.** The SIP protocol code,
  the full `setSubAccount` field set and the caller-ID read-back now live in
  the service.
- **The cloud reaches past the service layer.** It calls
  `provider.provisioning().get_registration_status(...)` directly. Changing
  the contract is the moment to give it a service method instead.

## Requirements

| # | Requirement |
|---|---|
| R1 | A `LineProvisioningRepository` ABC replaces `WizardProviderRepository`. Every write takes a typed request. No method takes `**params` or a provider routing string |
| R2 | Values the code hard-codes today become adapter internals: line settings (protocol, codecs, DTMF, NAT, registration expiry), dial time, CNAM, billing codes, routing strings, password and username rules, the address-field quirks, the STUN host |
| R3 | The household's choices stay inputs: the number, the billing plan, the registration server, the line's name and the 911 address |
| R4 | ~~Choices a provider may not offer are capabilities~~ **Deferred (owner, 2026-12-18, Q2):** setup capabilities are designed with a second provider, not in WS8b-2 |
| R5 | Every WS7 and v1.8.x safety rule is kept, with its state where it is today: an order is never re-sent; the pending order, pending line and pending caller-ID markers; the 10-minute order settle window; line-create adoption by read-back; settings read-back; the E911 row lock and settle window; repeatable finish; the adoption gate for numbers held by another household |
| R6 | **Exact parity.** Provider call sequences for setup and for the 911 address match a frozen baseline recorded on today's code, in both tenancies, with one failure path per write. The deviation list starts empty, and any entry needs owner review |
| R7 | The memory provider implements the new contract and passes the setup behaviour scenarios, observed through its own state |
| R8 | No database migration. Phone columns and `step_data` keys keep their names, so sessions in flight finish |
| R9 | No HTTP API breakage. Endpoint paths, request and response fields stay; any change is additive |
| R10 | The cloud keeps working: every `WizardService` and `E911Service` method it calls keeps its signature, and it gets a service method for registration status before the repository changes |
| R11 | Guards: the architecture test that WS8b-1 added for the call-policy services extends to `services/wizard.py`, `services/e911.py` and `services/phones.py`. `WizardProviderRepository` is absent from `app/` at the end |
| R12 | One PR per rollout step, the full gate green at each. Never edit `tests/test_shared_tenancy_isolation.py` |
| R13 | Public repository rules: no pricing, no named alternative providers, no real numbers or account ids |

## Success criteria

1. `WizardProviderRepository` is absent from `app/`; `BoundProvider.provisioning()`
   returns `LineProvisioningRepository`.
2. The provider-shape guard passes for the five services (parental controls,
   call policy, wizard, E911, phones). A planted routing literal in any of
   them fails it.
3. Setup parity: every scenario matches v0, or cites a reviewed deviation.
4. The setup behaviour suite passes on the VoIP.ms mock (both tenancies) and
   on the memory provider.
5. `MEMORY_ALLOWED` no longer contains `WizardProviderRepository`, and the
   memory provider implements `provisioning()` instead of raising.
6. The thin-command exception is deleted from
   `backend-layered-architecture.md`.
7. The cloud, pinned to the release, passes its own suite and core's suite.

## Non-goals

- **No provider-neutral UI.** The BYO account step, the 911 price copy, the
  HT801 setting labels and the test-call tips still name VoIP.ms or its
  concepts. They are BYO-VoIP.ms surfaces today; neutral UI is its own
  workstream if a second adapter is added.
- **No renames** of `Phone.sub_account_*`, `pop_server`, `WizardStep.SUB_ACCOUNT`
  or the `/create-sub-account`, `/rate-centers`, `/servers` endpoints. They
  are documented as neutral meanings instead (expand/contract is later work).
- **No unified balance read**, no real fees in `PurchaseRequest`, no change to
  `ProvisioningStrategy`.
- **No inbound call endpoint** and no second real adapter.
- **No new provider behaviour.** Nothing VoIP.ms receives changes.
