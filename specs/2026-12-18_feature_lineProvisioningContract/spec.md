# Spec — Line Provisioning Contract (WS8b-2)

**Status**: Approved 2026-12-18 with the owner's answers (§14). Build
P1–P2 now; P3–P5 wait until a second adapter is going to be added (Q1).
Capabilities (§3.2) are deferred to that adapter (Q2). Draft history: draft
1 was reviewed by the three personas and the standards gate; drafts 2 and 3
were each reviewed against the code by a fresh reviewer (trace
`README.md`). Owner questions are in §14; nothing is built until they are
answered.

**Base**: `main` at `47215f8` (v1.9.0). The parity baseline stamps the SHA it
was recorded at.

**Requirements**: [`requirements.md`](requirements.md). **Sibling**: WS8b-1,
`specs/2026-11-30_feature_providerIntentContracts/` (the call-policy half).
This spec reuses its method: a frozen parity baseline, a behaviour suite with
the memory provider, capability flags, architecture guards, and one PR per
step.

> **The rule** (parent WS8): contracts state intent in HowdyBox terms, and
> adapters own mechanism. Nothing outside a provider's package names that
> provider's objects, parameters, identifier formats, limits or quirks.

---

## 1. Shape of the change

| | Today | After |
|---|---|---|
| Contract | `WizardProviderRepository`: sub-accounts, POPs, rate centers, `order_did(routing, pop, dialtime, cnam, billing_type)`, `create_sub_account(**params)`, `configure_sub_account(**params)`, `sub_account_has(**params)`, E911 `**addr` | `LineProvisioningRepository`: lines, numbers, registration servers, emergency addresses, caller ID. Typed requests only |
| `services/wizard.py` (1,232 lines) | Builds `_LINE_SETTINGS`, `max_expiry`, the SIP protocol code, password and username rules, `account:<name>` routing, `dialtime=60`, `cnam=0`, billing codes 1/2 | Keeps the setup flow and every safety marker; passes typed requests |
| `services/e911.py` | Passes `ConfigureE911Request.provider_params(replacing=…)`, a VoIP.ms address quirk built in the model layer | Passes an `EmergencyAddress`; the adapter owns the quirk |
| `services/phones.py` | Hard-codes `stun.voip.ms` and the NAT value | Takes the provider's `LineProfile` as an argument |
| `BoundProvider.provisioning()` | Returns the VoIP.ms-shaped ABC; the memory provider raises `NotImplementedError` | Returns `LineProvisioningRepository`; the memory provider implements it |
| VoIP.ms implementation | `VoipMsWizardProviderRepository` | `VoipMsLineProvisioning`: the same calls and WS7 helpers, plus the values that moved out of the service |

Unchanged: the HTTP API (paths and fields), the database, `step_data` keys,
`ProvisioningStrategy`, every `WizardService` and `E911Service` method the
cloud calls, and every call VoIP.ms receives.

---

## 2. Domain model (`app/models/line_provisioning.py`, new)

Frozen dataclasses. Secrets never appear in `repr` or logs
(`field(repr=False)`), per compliance-awareness. (`app/models/provisioning.py`
already exists for the strategy seam and is left alone.)

```python
@dataclass(frozen=True)
class LineCredentials:
    """What the service asks the adapter to create a line with. Proposed by
    the adapter (its username and password rules), stored encrypted by the
    service before the line is created, so a later attempt can find the same
    line. username is the name requested, which may differ from the name the
    line registers with (VoIP.ms: the bare name; the line registers as
    LineHandle.username, "<main account>_<name>")."""
    username: str
    password: str = field(repr=False)

@dataclass(frozen=True)
class LineHandle:
    """A line at the provider. Opaque to core.
    record_ref: the provider's id for the line record (VoIP.ms: sub-account id).
    username:   the name it registers with (VoIP.ms: the full sub-account name)."""
    record_ref: str
    username: str

@dataclass(frozen=True)
class LineAccess:
    """A line plus its password, for writes that must restate it."""
    line: LineHandle
    password: str = field(repr=False)

@dataclass(frozen=True)
class Registrar:
    """A registration server the household may choose. ref is opaque
    (VoIP.ms: the POP id)."""
    ref: str
    hostname: str
    name: str
    country: str
    recommended: bool

@dataclass(frozen=True)
class LineRequest:
    credentials: LineCredentials
    registrar_host: str               # as chosen

@dataclass(frozen=True)
class ProvisionedLine:
    line: LineHandle
    registrar_host: str               # where the adapter registers

@dataclass(frozen=True)
class NumberSearch:
    country: str                      # "US" | "CA" today
    region: str                       # state or province code
    area: str                         # the area picked (VoIP.ms: rate center)

@dataclass(frozen=True)
class NumberOrder:
    number: str                       # bare digits
    line: LineHandle                  # the line the number rings
    registrar_ref: str                # "" when none or unmatched, as today
    plan: BillingType

@dataclass(frozen=True)
class OwnedNumber:                    # replaces ProvisionedDID
    number: str
    line_username: str | None         # the line it rings, if the provider says

@dataclass(frozen=True)
class NumberOrderResult:              # replaces DIDOrderResult
    read_back: OwnedNumber | None     # set when the answer was lost and a read found it

@dataclass(frozen=True)
class EmergencyAddress:
    """One shape for reads and writes. Values are passed through unchanged
    (never stripped): the adapter decides what its provider needs."""
    full_name: str
    street_number: str
    street_name: str
    unit_number: str                  # today's address_number; "" when none
    unit_type: str                    # a code from emergency_unit_types(); "" when none
    city: str
    state: str
    zip_code: str
    country: str
    email: str
    language: str                     # today's ConfigureE911Request.language ("EN");
                                      # on reads, "" (the read API has no language;
                                      # E911Address has no such field either)

@dataclass(frozen=True)
class LineProfile:
    """The provider's settings for the household's adapter. Per provider,
    not per line (Q7)."""
    stun_server: str | None
    nat_traversal: str
    random_ports: bool
```

**API models stay** in `models/wizard.py`: `LocationOption` (a region),
`RateCenterOption` (an area), `AvailableNumber`, `E911AddressType`,
`E911Address`, `ConfigureE911Request`, `RegistrationStatusResponse`,
`BillingType`, `ServerOption`. The service maps `Registrar` → `ServerOption`
(`pop = ref`), `ConfigureE911Request` → `EmergencyAddress`, and
`EmergencyAddress` → `E911Address`. `AvailableNumber` keeps its two price
columns (limit, §13).

**Errors.** `SubAccountUsernameTakenError` becomes `LineNameTakenError` (no
user outside core; it lives in `app/models/wizard.py`). Every other error
keeps its name and meaning. No new error: `PlanNotOfferedError` belonged to
the deferred capabilities (§3.2).

---

## 3. The contract (`app/repositories/protocols.py`)

```python
class LineProvisioningRepository(ABC):
    # catalog
    async def purchase_balance(self) -> str: ...                  # was get_balance
    async def list_regions(self, country: str) -> list[LocationOption]: ...
    async def list_areas(self, country: str, region: str) -> list[RateCenterOption]: ...
    async def search_numbers(self, search: NumberSearch) -> list[AvailableNumber]: ...
    async def list_registrars(self) -> list[Registrar]: ...

    # lines
    def propose_line(self, name_hint: str | None) -> LineCredentials: ...
    def rename_line(self, credentials: LineCredentials) -> LineCredentials: ...
    async def resume_line(self, request: LineRequest) -> ProvisionedLine | None: ...
    async def create_line(self, request: LineRequest) -> ProvisionedLine: ...
    async def ensure_caller_id(self, access: LineAccess, number: str,
                               *, check_first: bool) -> None: ...
    async def registration_status(self, line: LineHandle) -> RegistrationStatusResponse: ...
    async def delete_line(self, line: LineHandle) -> None: ...

    # numbers
    async def order_number(self, order: NumberOrder) -> NumberOrderResult: ...
    async def find_number(self, number: str) -> OwnedNumber | None: ...

    # emergency address
    async def emergency_unit_types(self) -> list[E911AddressType]: ...
    async def validate_emergency_address(self, number: str, address: EmergencyAddress) -> None: ...
    async def emergency_address(self, number: str) -> EmergencyAddress | None: ...
    async def start_emergency_address(self, number: str, address: EmergencyAddress) -> None: ...
    async def replace_emergency_address(self, number: str, address: EmergencyAddress) -> None: ...

    async def close(self) -> None: ...
```

### 3.1 Per method: what it promises

| Method | Promise | VoIP.ms realisation (adapter-internal) |
|---|---|---|
| `propose_line(hint)` | No provider call. Credentials that meet the provider's rules; a hint that yields no valid name, or `None`, gets a generated name | Alphanumeric clean-up of the hint, else `phone%04d` (`secrets.randbelow`); a 20-character password with a letter, a digit and a special |
| `rename_line(creds)` | No provider call. A fresh generated name, **the same password** | `phone%04d` |
| `create_line(req)` | Creates **and** sets up the line. Unconfirmed → `ProviderWriteUnconfirmedError`; name in use → `LineNameTakenError`. `registrar_host` echoes the request's host | `createSubAccount` with the line settings through `create_confirmed`, then `setSubAccount` with the full set plus `max_expiry=120` through `update_confirmed`. Shared tenancy adds the reseller fields |
| `resume_line(req)` | The line an earlier attempt made with these credentials, set up as `create_line` would; or `None` | `getSubAccounts` matching name **and** password; if found, the same `setSubAccount` |
| `ensure_caller_id(access, number, check_first)` | Calls from the line show `number`. Safe to repeat. With `check_first`, a write that already took is not sent again. A check read that fails with exactly one of today's four `_PROVIDER_FAILURES` (`ProviderLookupError`, `InvalidCredentialsError`, `IpNotWhitelistedError`, `E911NotActivatableError`; `services/wizard.py:86-91`) counts as "not set" and the write is sent. Anything else, including a scope rejection (`ProviderAccessUnavailableError`), propagates and nothing is written, as today | `getSubAccounts` compare (id, settings, `max_expiry`, password, `callerid_number`), then `setSubAccount` with the full set |
| `registration_status(line)` | Whether the adapter is registered | `getRegistrationStatus(username)` |
| `delete_line(line)` | Gone. As today, a line that is already gone is not treated as success: VoIP.ms answers `invalid_id`, which raises `ProviderLookupError`, and cancel logs it | `delSubAccount(record_ref)`, `retry_once_if_indeterminate` |
| `order_number(order)` | **Never re-sent.** Bought and ringing `order.line`. A lost answer is resolved by a read: found → `read_back`; absent → `NumberOrderUnconfirmedError`. Taken → `DIDNotAvailableError` | `orderDID(did, routing=account:<username>, pop=<registrar_ref, "" allowed>, dialtime=60, cnam=0, billing_type=1\|2)`; shared tenancy adds the account and fees |
| `find_number(number)` | The number if this account holds it, and the line it rings | `getDIDsInfo`; `line_username` from the routing |
| `list_registrars()` | The servers the household may choose from | `getServersInfo` through the day-long cache, fax servers dropped |
| catalog reads | Unchanged | `getStates`/`getProvinces`; `getRateCentersUSA/CAN` (cached, `available=yes`); `getDIDsUSA/CAN` (live) |
| emergency address | Unchanged; the address is never logged | See the rules below |

**Errors each method may raise.** The subtype matters: services and
app-level handlers catch these exact classes (`E911Service.set` catches only
`E911WriteUnconfirmedError`; `main.py` maps `NumberOrderUnconfirmedError` on
its own). Carried over from today's ABC docstrings (`protocols.py:290-390`)
and implementations, and written into the new ABC's docstrings:

| Method | Unconfirmed write / unsettled read | Definite outcomes |
|---|---|---|
| `create_line` | The create step: `ProviderWriteUnconfirmedError` (`create_confirmed`, after its read-back and one retry). The settings step that follows: `ProviderLookupError` (an unsettled `update_confirmed` re-raises the indeterminate error, which `_translate` classifies as `ProviderLookupError`, kind `timeout` or `upstream`) | `LineNameTakenError` |
| `resume_line` | `ProviderLookupError`, from the read or from the settings write, as above | `None` when no line matches |
| `ensure_caller_id` | `ProviderLookupError` when the write cannot be settled (as above). `complete_wizard` depends on this: it turns exactly `ProviderLookupError` into `CallerIdUnconfirmedError` (502, `services/wizard.py:1189-1195`); the base class would escape as 503 | — |
| `order_number` | `NumberOrderUnconfirmedError` | `DIDNotAvailableError`; any other error means nothing was ordered |
| `find_number` | `NumberOrderUnconfirmedError` when the read fails. It **never** returns `None` for a failed read: `None` means the account does not hold the number, and after the 10-minute window that would allow a second, billed order | — |
| `start_emergency_address`, `replace_emergency_address` | `E911WriteUnconfirmedError` (sent, outcome unknown); any other error means it was not applied | — |
| `validate_emergency_address` | `ProviderLookupError` or a credential error for every failure that is not a refusal | `E911AddressRejectedError` **only** when the provider examined the address and refused it |
| `emergency_address` | `ProviderLookupError` when the answer does not settle it (a failure, or a success with no address) | `None` **only** when the provider says outright that the number has no 911 service |
| `delete_line` | `ProviderLookupError` (after `retry_once_if_indeterminate`). `cancel_wizard` swallows exactly `_PROVIDER_FAILURES` and still closes the session; the base class would escape as 503 and leave it open | — |

The memory provider's `lose_answer_next(op)` raises the class this table
gives for that op and step. Today's VoIP.ms classes are the contract, so a
second adapter must raise the same ones for the same situations.

**The VoIP.ms address rules** (moved verbatim from
`ConfigureE911Request.provider_params`, `models/wizard.py:181`):

1. Every field is sent as given, including `language`; nothing is stripped.
2. A unit number that is empty after stripping: on **start**, `address_number`
   and `address_type` are left out; on **replace**, both are sent as `""`.
3. A unit number with an empty unit type (after stripping): `address_type` is
   left out, on start and replace alike.
4. `e911Validate` always uses the start shape, even before a replace.
5. `e911Validate` is retried once if indeterminate; `e911Provision` and
   `e911Update` never are.

`validate_credentials` and `check_scope` leave the ABC and stay on the concrete
VoIP.ms class, used by `adapter.verify_connection` and `check_connection` as
today.

### 3.2 Capabilities: deferred (owner, Q2)

**Not built in WS8b-2.** The owner decided (2026-12-18) that setup
capabilities exist only once a second provider is added, and are designed
with it. Until then the contract always offers a registration-server choice
and both billing plans: `list_registrars()` is always called (as today),
`LineRequest.registrar_host` is always the chosen host, no 422 exists, and
the memory provider offers a small fixed server list and both plans. No
API, OpenAPI or frontend change results. The sketch below is kept only as a
starting point for that later design:

```python
registrar_choice: bool = True
number_plans: frozenset[BillingType] = frozenset(BillingType)
```

- **`registrar_choice=False`**: `GET /wizard/servers` answers
  `{servers: [], default_server: ""}` without a provider call;
  `create-sub-account` ignores `pop_server`; `LineRequest.registrar_host` is
  `None`; the adapter picks and returns the host; the order's
  `registrar_ref` is `""`. No hand-written frontend change (the generated
  types pick up the new 422, above): only the memory provider takes
  this path today (the empty picker is neutral-UI work, §13).
- **`number_plans`**: on the new-order branch only (§4.1), a plan outside it
  answers 422 (`PlanNotOfferedError`) before the strategy, the marker or any
  order. Adopting an earlier order is never blocked by it.
- (Sketch only.) VoIP.ms would keep both defaults.

### 3.3 `LineProfile` (`ProviderAdapter.line_profile`)

A class attribute on `ProviderAdapter`, beside `capabilities`, so reading it
needs no account, no bind and no client. `BoundProvider` holds no reference
to its adapter today, so it gains its own `line_profile` attribute, which
each adapter's `bind()` sets from the adapter's class attribute; a test
asserts the two are equal for every registered adapter. `LineProfile` and
both attributes arrive in **P2** (the cloud PR after the P2 release needs
them); the rest of `app/models/line_provisioning.py` arrives in P3. VoIP.ms:
`stun.voip.ms`, `Keep-Alive`, random ports on. Services never look it up:

- `adapter_settings(phone, profile)` replaces `adapter_settings(phone)`.
- `PhoneSettingsService.adapter_settings(did, profile)` takes it as an
  argument. Routers pass `get_adapter(settings.provider).line_profile`. The
  adapter-settings route stays synchronous and opens no provider access, so
  it keeps today's outcomes (200/404, never 403/503), including for a phone
  whose household has no provider account row (`tests/test_phone_settings.py`
  seeds exactly that). `PhoneSettingsService` itself still never opens
  provider access.
- `WizardService.get_ata_config` uses `self._adapter.line_profile` (the
  service already receives the deployment's `ProviderAdapter`,
  `dependencies.py`). It holds no `BoundProvider`.
- The cloud's synchronous `_setup_line` passes
  `get_adapter(settings.provider).line_profile` the same way (§9).

The constructor `PhoneSettingsService(session, account_id)` is unchanged.

---

## 4. Service mapping

### 4.1 `WizardService`

**Create line**, in this order (today's, kept exactly):

1. `name_hint` → `propose_line(username)`. Today the username clean-up and
   the `randbelow` draw happen here, before any resume check; that stays.
2. `list_registrars()` and pick the host:
   the request's `pop_server`, else the recommended server, else the first.
   Match it to a `Registrar` for `server_pop`; an unmatched host keeps the
   request's hostname and `server_pop = ""`, as today.
3. If `pending_sub_account` exists: `resume_line(LineRequest(stored, host))`.
   Found → done (the proposal from step 1 is discarded).
4. Else up to 3 attempts: store the marker, commit,
   `create_line(LineRequest(creds, host))`; on `LineNameTakenError`,
   `creds = rename_line(creds)`.
5. Store `step_data.sub_account` (§4.2 table), clear the marker, advance.

**Purchase**, in this order (today's, unchanged):

1. `_earlier_order`: only when `pending_did_order` exists, `find_number`.
2. If adopting: the adoption gate (`OwnedNumber.line_username` vs the
   session's line username, shared tenancy). The gate lives in
   `_record_number` (`_assert_did_adoptable`, `services/wizard.py:806-814`),
   so it applies to **every** number about to be recorded: an earlier order
   found here, and also a read-back from a lost answer in step 3.
3. If ordering new: held-by-another-household precheck →
   `strategy.authorize_purchase` → marker + commit →
   `order_number(NumberOrder(did, line, server_pop, plan))`. A definite
   refusal clears the marker; `ProviderWriteUnconfirmedError` keeps it.

A strategy veto leaves no marker, as today.

**Other steps.**

| Step | After | Safety rule kept |
|---|---|---|
| caller ID | `ensure_caller_id(LineAccess(line, password), did, check_first=…)` | `pending_caller_id` under the row lock; background task; `complete_wizard` requires it (502) |
| 911 | `E911Service.set`, unchanged call | row lock, settle window |
| registration | `registration_status(LineHandle(phone…))` | — |
| cancel | `delete_line(LineHandle(…))` from `step_data.sub_account` | — (limit §13: a line created but not yet recorded is left behind, as today) |
| ATA config | `adapter_settings(phone, self._adapter.line_profile)` | — |

`_LINE_SETTINGS`, `_LINE_MAX_EXPIRY`, `_generate_password`, `PASSWORD_*` and
the username clean-up move to `repositories/voipms/line_provisioning.py`.
`_ORDER_SETTLES_AFTER` and `_FINISH_REPEATABLE_FOR` stay in the service: they
are HowdyBox safety rules. Docstrings that name VoIP.ms (`get_server_ip`,
`_auto_advance`) are reworded in P3, since the guard reads every string
constant.

### 4.2 Where values live (no migration)

The neutral meaning of each existing name is documented on the model;
nothing is renamed.

| Name | Holds |
|---|---|
| `Phone.sub_account_id`, `step_data.sub_account.sub_account_id` | `LineHandle.record_ref` |
| `Phone.sub_account_name`, `…sub_account_name` | `LineHandle.username` |
| `ParentalControls.sub_account_id` | the line's routing name from WS8b-1's `attach_line` (`CallPolicy.line_ref`). For VoIP.ms it equals `LineHandle.username`; a behaviour test pins that (§8.3), but the contract does not require it (Q8) |
| `Phone.encrypted_sub_account_password`, `…encrypted_sub_account_password` | the line password, encrypted |
| `Phone.pop_server`, `…pop_server` | the registrar host |
| `…server_pop` | `Registrar.ref`, or `""` |
| `pending_sub_account` `{username, encrypted_password}` | `LineCredentials`, encrypted |

### 4.3 `E911Service`

`set` and `get` keep their flow, lock and settle window. They convert
`ConfigureE911Request` → `EmergencyAddress` field for field (no stripping
beyond what the service does today: `_as_submitted` keeps its
`address_number.strip()`, `services/e911.py:71`),
call `validate_emergency_address`, `emergency_address`, then `replace_…` or
`start_…`, then `emergency_address` for the read-back, and return
`E911Address`. `ConfigureE911Request.provider_params` is deleted. The
constructor still takes whatever `provider.provisioning()` returns, so the
cloud's `E911Service(session, account_id, provider.provisioning())` keeps
working.

### 4.4 `PhoneSettingsService`

- `adapter_settings(did, profile)` (§3.3).
- New in P2: `registration_status(did, provisioning)`. It reads the phone row
  and calls the repository it is given, as `E911Service` does. A number the
  household does not own raises `PhoneNotOwnedError` (404), as
  `adapter_settings` does. A phone with no line name answers "not
  registered" without a provider call. In P2 the argument is today's
  repository; in P3 the new one. Callers pass `provider.provisioning()`
  either way. An extension that calls the repository directly today moves
  to this method before P3 (§9). A caller that opens provider access only
  to ask this keeps its own "no line, not registered" check **before**
  opening it, so a household with no provider account still gets an answer
  rather than an access error.

---

## 5. Failure contract

No change in what happens, only in who writes it:

- **Lines.** `create_line` may leave a line created but not set up, then
  raise. The marker is still set, so the next attempt calls `resume_line`,
  which sets it up. That is today's sequence, with `setSubAccount` now inside
  the adapter.
- **Orders.** Recorded before sent, cleared only on a definite refusal, kept
  on `ProviderWriteUnconfirmedError`, settled by the confirm endpoint or a
  later purchase within 10 minutes.
- **Caller ID.** A failed background save leaves the marker; finishing tries
  again and answers 502 if it cannot confirm.
- **911.** An unconfirmed start records `e911_configured=True`; later writes
  replace, never start again.

The adapter never commits, never touches `step_data`, and never retries a
billed write (`orderDID`, `e911Provision`).

---

## 6. Concurrency

Unchanged: the `step_data` row lock (`_latest()`), the phone-row lock in
`E911Service`, and the unique `phone.did`. No new state.

---

## 7. Parity method

Reuses `tests/parity/` (WS8b-1 P1). New scenarios live in
`tests/parity/test_setup_parity.py` with their own baseline set
`baseline/setup-v0/` and `setup-v0.sha256`. The call-policy v0 stays frozen.

### 7.1 Harness additions (P1)

- **Its own baseline set.** Today's harness has one set: `REGENERATE_PARITY=v0`
  refuses to run while the call-policy `baseline/v0` or `v0.sha256` exists
  (`conftest.py:85-89`, which is always), and `check()` hard-codes the
  `V0`/`CURRENT` paths (`harness.py:540-576`). P1 generalises both to a
  named set: `check(record, baseline_set)`; modes `REGENERATE_PARITY=setup-v0`
  and later `setup-v1`; paths `baseline/setup-v0/`, `baseline/setup-current/`;
  hash file `setup-v0.sha256` with the stamped SHA; the refusal applies per
  set. A module constant `SETUP_REFERENCE` names the set setup parity checks
  against (`setup-v0`, or `setup-v1` once recorded, §7.3). The call-policy
  set keeps its names and files byte for byte; a test asserts `v0.sha256`
  still matches.
- **A setup seed.** A household with a connected provider account, an active
  wizard session at the line step, no phone, and an available-number catalog
  in the mock world. S18 uses a second seed at the account step (no
  account connected). The existing `_seed` (an active phone) stays for
  call-policy scenarios.
- **Clock.** Both sides of each window must read the frozen clock: the
  service that compares and the code that writes the stored time.
  `frozen_clock` therefore also patches `datetime` in:
  - `app.services.wizard` and `app.services.e911` (the comparisons:
    `_may_still_arrive`, `_recently_started`);
  - `app.repositories.wizard` (`pending_did_order.ordered_at`,
    `wizard_session.updated_at`);
  - `app.repositories.phone` (`phone.updated_at`);
  - `app.models.wizard` (the `created_at` / `updated_at` default factories).

  S8 then advances the clock past 10 minutes to reach "a new order is
  allowed", and S14 and S15 advance it past the 911 settle window before the
  later change. A harness self-test asserts that a value written by each
  patched module that writes one (`app.repositories.wizard`,
  `app.repositories.phone`, `app.models.wizard`) equals the frozen time, and
  that each comparing module (`app.services.wizard`, `app.services.e911`)
  reads it, so a missed module fails loudly instead of making a window
  silently always-open.
- **Secrets, as stable tokens.** The mock keeps leaving `password` out of
  recorded calls (its policy is unchanged, so the call-policy v0 stays
  valid). Every other secret is replaced, not with one shared `<secret>`, but
  with a token per distinct value, `<secret#1>`, `<secret#2>`, … in order of
  first appearance, shared across one scenario's responses (`sip_password`,
  `authenticate_password`), stored state (encrypted values are decrypted in
  the harness, then tokenised) and world objects (each sub-account's
  password, read in-process from the world). So a P3 bug that sends a fresh
  password on resume or the post-create `setSubAccount` shows up as
  `<secret#2>` where the baseline has `<secret#1>`.
- **A password spy for renames.** The tokens above cannot see a rename that
  picks a new password: the first attempt's password lives only in the
  pending marker, which is cleared by the end of the scenario. So the setup
  harness wraps the mock's `createSubAccount` handler in-process and records
  the token of each password it receives, in order, as
  `create_passwords: ["<secret#1>", "<secret#1>", …]`. S4 then shows a
  fresh password on rename as a changed token. Only tokens are recorded.
- No plaintext password reaches a committed baseline.
- **Setup-only recorders.** New functions, not changes to the shared
  `_stored_state` / `_world_objects` (`harness.py:355-466`), so the
  call-policy records, and so its v0 hashes, do not change. They record the
  `phone` row (provider columns, `did`, `e911_configured`, `billing_type`),
  `wizard_session.step_data`, sub-accounts (settings, protocol,
  `max_expiry`, `callerid_number`), DIDs and E911 records. The mock's `Did`
  gains the order's POP and billing type (a devtools change in P1, with
  defaults, so call-policy recordings are unaffected).

### 7.2 Scenarios (both tenancies unless noted)

| # | Scenario | Failure path |
|---|---|---|
| S1 | Full setup: line, number, adapter step, 911, complete | — |
| S2 | Line create answer lost; read-back adopts the new line | `createSubAccount` indeterminate |
| S3 | Line created, settings write fails; retry resumes the same line | `setSubAccount` fails once |
| S4 | Name taken twice, third name works | `used_username` ×2 |
| S5 | Marker present, earlier line not found; falls through to create with the request's name | — |
| S6 | Requested server not in the list; host kept, `pop=""` on the order | — |
| S7 | Order answer lost; the confirm endpoint finds it | `orderDID` indeterminate, applied |
| S8 | Order answer lost, number never appears; after 10 minutes a new order is allowed | `orderDID` indeterminate, not applied |
| S9 | Earlier order bought a different number; adopted | — |
| S10 | Number held by another household: refused before any order | — |
| S11 | Strategy veto: no marker left, nothing ordered | low balance |
| S12 | Background caller-ID save fails; finishing answers 502, then succeeds | `setSubAccount` fails |
| S13 | Caller-ID check read fails (IP not allowed); the write is sent | `getSubAccounts` fails |
| S14 | 911 start answer lost but applied; recorded configured; a later change replaces (the address is on file, so no clock advance is needed) | `e911Provision` indeterminate, applied |
| S14b | 911 start answer lost, not applied; a retry within the settle window is refused with `E911SaveUnconfirmedError`, never a second start | `e911Provision` indeterminate, not applied |
| S15 | 911 from Settings: read, replace; unit removed; unit number without a type | — |
| S16 | Cancel after the line: line deleted | — |
| S17 | Shared only: the read-back number rings another household's line; refused | — |
| S18 | Dedicated only: connect account (BYO) | bad credentials |
| S19 | Shared only: `complete_account_connection`, through a test-only route the parity app mounts (core has no HTTP route for it; extensions reach it through `open_wizard_service`) | — |
| S20 | Reads: registration status, adapter settings, servers, catalog | — |
| S21 | 911 change from Settings, answer lost: `E911SaveUnconfirmedError` (today's status code, as recorded); `e911_configured` unchanged; a retry replaces again | `e911Update` indeterminate |
| S22 | 911 address check answer lost once, then answered: validated once more, saved | `e911Validate` indeterminate once (rule 5) |
| S23 | Cancel after the line, delete fails: an error is logged, the session is still closed | `delSubAccount` fails on both attempts |
| S24 | Line created, its settings write unsettled twice: create-sub-account answers today's status for `ProviderLookupError` (timeout: 504); a retry resumes the same line | `setSubAccount` indeterminate ×2, not applied |
| S25 | Caller-ID write unsettled twice at finish: 502 (`CallerIdUnconfirmedError`), then finishing succeeds | `setSubAccount` indeterminate ×2, not applied |

S24 and S25 pin the error classes of §3.1 where they differ from the
create step's. With S21–S25, every provider write in the setup flow (`createSubAccount`,
`setSubAccount`, `orderDID`, `e911Validate`, `e911Provision`, `e911Update`,
`delSubAccount`) has at least one failure scenario, as R6 requires.

### 7.3 The check and the deviation list

Each recording must equal `setup-v0`. `SETUP_DEVIATIONS` starts **empty**.

**Re-recording.** `setup-v0` describes the code at its stamped SHA. If `main`
changes setup behaviour between P1 and P3 (likely under Q1 option (b)), the
baseline goes stale, and the difference would then be blamed on P3. Rule:
P3 starts by running setup parity on **unchanged `main`** against
`setup-v0`. That covers every file that shapes a call (clients, routers,
dependencies, repositories, models, the mock), not a hand-picked list. If it
passes, P3 checks against v0. If it fails, P3 first records `setup-v1` at
`main` (`REGENERATE_PARITY=setup-v1`; v0 is kept), lists the diff between
them in the trace, gets the owner's sign-off, and sets
`SETUP_REFERENCE = "setup-v1"`, all before any contract code lands.
Exact parity is expected: §3.1 moves code without changing what is sent. A
difference that proves necessary gets an id, a reason, a trace entry and the
owner's review before merge.

---

## 8. Tests

### 8.1 A restructure, as in WS8b-1

| Today | After |
|---|---|
| `test_wizard_service.py` (36) asserts VoIP.ms calls through the mock client | Provider assertions move to `test_voipms_line_provisioning.py`; the service suite uses `RecordingProvisioning` (`tests/fakes/`) |
| `test_voipms_wizard_provider_repository.py` (19) | Renamed and extended |
| `test_provider_write_reliability.py` (90) | Same assertions; call sites renamed |
| `test_phone_settings.py` (80) | E911 tests unchanged; new tests for `registration_status` and the profile |
| `test_provider_scope.py` (62; WS6 shared-tenancy coverage, ~25 references to `order_did` keywords, `configure_sub_account`, `ProvisionedDID`) | Same scope assertions, through `order_number` / `ensure_caller_id` / `OwnedNumber`; the reseller fields stay asserted on the wire |
| `test_provisioning_strategy.py` (28; ~10 references) | Call sites renamed; strategy behaviour unchanged |
| `test_provider_adapter.py` (27; ~13 references; its stub `BoundProvider.provisioning()`) | Stub returns `LineProvisioningRepository`; `line_profile` tests added |
| `tests/fakes/recording_call_policy.py` (`provisioning()` at :180) | Return type updated |
| `test_wizard_router.py` (23; imports `SubAccountUsernameTakenError`, :16, :164) | `LineNameTakenError`; the router's 502 for exhausted names (`routers/wizard.py:114`) renamed with it |
| `test_line_credentials.py` (`adapter_settings(DID)`, :116) | passes a profile |

About 375 existing tests in nine files are touched. **P3** changes every
file that imports a name P3 deletes or renames, or calls a signature it
makes required, so the suite still imports: all nine (`test_wizard_service`,
`test_phone_settings`, `test_provider_write_reliability` and
`test_voipms_wizard_provider_repository` included), as call-site changes
with the same assertions. **P4** then moves assertions between files (the
service suite onto `RecordingProvisioning`, provider assertions into
`test_voipms_line_provisioning.py`) with `p4-test-mapping.md`.

**P3 adds the adapter unit tests for everything it moves** (settings set,
password and username rules, routing string, billing codes, the five address
rules, and `ensure_caller_id`'s check: each of the four swallowed errors
sends the write, a scope rejection propagates with no write), so moved
behaviour is tested directly, not only through parity. P4
does the rest of the restructure, with a mapping file
(`p4-test-mapping.md`) listing every old service test and where it went.

### 8.2 Memory provisioning (`tests/fakes/memory_provider.py`)

`MemoryProvisioning` keeps lines, numbers (number → line username), caller
IDs and emergency addresses in `MemoryProviderState`.

- A small fixed server list, both billing plans, a `LineProfile` with no
  STUN server.
- A small fixed catalog: two regions, two areas each, three numbers per area.
- `fail_next(op)` and `lose_answer_next(op, applied=True)` (the call raises
  the class §3.1 gives for that op; with `applied` the write takes effect):
  `create_line` → `ProviderWriteUnconfirmedError` (create step) or, with
  `step="settings"`, `ProviderLookupError` with the line left created but
  not set up; `ensure_caller_id` and `delete_line` → `ProviderLookupError`;
  `order_number` → `NumberOrderUnconfirmedError`;
  `start_emergency_address` / `replace_emergency_address` →
  `E911WriteUnconfirmedError`.
- The memory variant sets `settings.provider` to the memory slug: the wizard
  dependencies pick the deployment's adapter by that setting, and the
  account row is looked up by it.

### 8.3 Setup behaviour suite (`tests/behaviour/test_setup_behaviour.py`)

The scenarios, driven over HTTP from the setup seed, asserted once through a
neutral view:

```python
@dataclass
class SetupView:
    lines: list[str]                 # usernames of lines that exist
    rings: dict[str, str]            # number → line username
    caller_id: dict[str, str]        # line username → number shown
    emergency: dict[str, str]        # number → street name of the fixture address
```

The VoIP.ms variants build it from the mock world (a line counts only when
its protocol is SIP and `max_expiry` is 120); the memory variant from its
state. Scenarios S1–S5, S7–S12, S14, S16, S17 (shared).

Key assertions: exactly one line after any retry; a number bought once; the
number rings the session's line; caller ID equals the number after
finishing; a failed request leaves the database as it was; the line's
password at the provider equals the stored (decrypted) password equals the
one the adapter-settings response shows, and is unchanged by resume (S3) and
the caller-ID write (S12) (VoIP.ms variants read it from the world
in-process, the memory variant from its state; the view never holds it, so
no assertion message prints it). A rename's password is checked by the
parity spy (§7.1), not here: the first attempt's password is gone by the
end of the scenario; and after S1 plus
turning parental controls on, the call policy's `line_ref` equals the line
username (VoIP.ms variants; §4.2).

### 8.4 Architecture guards (`tests/test_architecture.py`)

- `test_the_call_policy_services_hold_no_provider_shapes` becomes
  `test_core_services_hold_no_provider_shapes`, over `parental_controls.py`,
  `call_policy.py`, `wizard.py`, `e911.py`, `phones.py`.
- New shapes, each matched exactly (not as a substring, so prose is not
  flagged):
  - as string constants, dict keys **and keyword-argument names**
    (`ast.keyword.arg`): `protocol`, `max_expiry`, `callerid_number`,
    `dialtime`, `cnam`, `routing`. Today's leaks are mostly keywords
    (`routing=…, pop=…, dialtime=60, cnam=0`, `services/wizard.py:698-705`;
    `max_expiry=…`, `:1019-1024`), so a guard that read only strings would
    miss them coming back;
  - as string constants and dict keys only: `pop`. It stays legal as a
    keyword because the API model `ServerOption` has a `pop` field the
    service fills (§2). `billing_type` is not a shape at all: it is a
    HowdyBox column and request field;
  - any string containing `stun.`.

  Self-tests plant one of each form (a constant, a dict key, a keyword) and
  expect a failure, and check that `ServerOption(pop=…)` passes.
- `MEMORY_ALLOWED` loses `WizardProviderRepository` and gains everything
  `MemoryProvisioning` imports, listed by module:
  - `app.models.line_provisioning`: every name in §2;
  - `app.models.wizard`: `LocationOption`, `RateCenterOption`,
    `AvailableNumber`, `E911AddressType`, `RegistrationStatusResponse`,
    `BillingType`, `DIDNotAvailableError`, `E911AddressRejectedError`,
    `LineNameTakenError` (it lives in `app.models.wizard`, beside the errors
    it sits with today);
  - `app.repositories.protocols`: `LineProvisioningRepository`,
    `ProviderLookupError`, `ProviderWriteUnconfirmedError`,
    `NumberOrderUnconfirmedError`, `E911WriteUnconfirmedError`.
- `WizardProviderRepository` absent from `app/`.

---

## 9. What the cloud sees

Described by what an extension uses, not by its files (the cloud keeps
its own file-level list).

| An extension that… | Effect | Action |
|---|---|---|
| calls `WizardService` methods, `E911Service(…, provider.provisioning())`, `ConfigureE911Request`, `ServerOption` | none | — |
| calls `provisioning().get_registration_status(line)` directly | breaks at P3 | after the P2 release, call `PhoneSettingsService.registration_status(did, provider.provisioning())`, keeping any "no line" check before opening provider access (§4.4) |
| calls `PhoneSettingsService(…).adapter_settings(did)` or `adapter_settings(phone)` (code or tests) | breaks at P3 | pass `get_adapter(settings.provider).line_profile`, with no bind (P2 adds the optional argument and the attribute, P3 makes the argument required) |
| subclasses or reuses VoIP.ms scope, fee or transport helpers | none | — |
| serves the VoIP.ms mock world in its own dev tools | none (the new `Did` fields have defaults) | — |

One extension PR after the P2 release covers the breaking rows; an
extension then pins the P3 release only once it is merged.

---

## 10. Rollout (one PR per step; full gate green at each)

| Step | Content | Behaviour change |
|---|---|---|
| **P1** | Harness additions (§7.1), mock `Did` fields; `setup-v0` recorded at the stamped base SHA; hash test | none (tests) |
| **P2** | Setup behaviour suite on today's code (VoIP.ms variants); `PhoneSettingsService.registration_status`; `LineProfile` (in a new `app/models/line_provisioning.py`), `ProviderAdapter.line_profile` and `BoundProvider.line_profile` (VoIP.ms values), and an optional `profile` on `adapter_settings`, defaulting to today's values | none |
| — | *Release; cloud PR (§9); cloud pins it* | — |
| **P3** | Parity on unchanged `main` first (§7.3); the rest of `app/models/line_provisioning.py`, `LineProvisioningRepository`, `VoipMsLineProvisioning`, the service switch, `provider_params` deleted, `WizardProviderRepository` deleted, docstrings reworded, adapter unit tests for moved logic | none: **exact parity** |
| — | *Before releasing P3: one full setup on staging (owner approves the number purchase), and a read-only `getSubAccounts` compare of the new line against one made before* | — |
| **P4** | `MemoryProvisioning`, the memory variant, the rest of the restructure (§8.1). (Capabilities deferred, §3.2) | none for VoIP.ms |
| **P5** | Guards (§8.4), standards and docs (§11), final checks (§12) | none |

P3 is the largest step, as WS8b-1's P4 was. It cannot be split cleanly,
because `provisioning()` returns one type.

**Release note.** Families: nothing to notice. Self-hosters: nothing to do.
Extensions: `provider.provisioning()` returns `LineProvisioningRepository`;
use `PhoneSettingsService.registration_status`; pass the adapter's
`line_profile` to `adapter_settings`.

---

## 11. Standards

- **`backend-layered-architecture.md`**: delete the thin-command variant. Add
  "Line provisioning contract" beside "Call-policy contract": typed requests;
  the adapter owns parameter sets, rules and quirks; the service owns
  markers, windows and commits; services
  receive provider values (profile, repository) as arguments. The "enforced"
  sentence covers the five services.
- **`extension-architecture.md`**: a provider implements
  `CallPolicyRepository` and `LineProvisioningRepository` and proves them
  with the behaviour suites. Still provisional (Q6).
- **`providers/base.py`** docstring: no accessor is waiting on WS8b any more;
  provisional until a second real adapter.

---

## 12. Final checks (P5)

1. `WizardProviderRepository` absent from `app/`.
2. The shape guard passes for the five services; a planted `account:` literal
   in `services/wizard.py` fails it (then reverted).
3. Setup behaviour suite green on voipms-dedicated, voipms-shared and memory.
4. Setup parity equals `SETUP_REFERENCE` (`setup-v0`, or `setup-v1` if
   re-recorded under §7.3); call-policy parity still equals its v0.
5. `git log 47215f8..HEAD -- backend/tests/test_shared_tenancy_isolation.py`
   is empty.
6. `MEMORY_ALLOWED` has no `WizardProviderRepository`; the memory provider's
   `provisioning()` no longer raises.
7. No committed baseline contains a plaintext password (a test scans them).
8. The cloud, pinned to the release, is green (its suite and core's).

---

## 13. Non-goals and accepted limits

- **UI stays VoIP.ms-shaped** where it is BYO-VoIP.ms today: the account
  step, the 911 price line, HT801 labels, test-call tips. The server picker
  is not hidden for an empty list. Neutral UI is its own workstream.
- **`AvailableNumber` keeps two price columns**; the UI shows both plans
  unless the cloud fixes one.
- **BYO connect stays VoIP.ms-shaped**: `connect_account`'s
  `api_username`/`api_password` keys and the server-IP step (for VoIP.ms's IP
  allow-list). They belong to connecting a VoIP.ms account, which only the
  VoIP.ms adapter offers.
- **Registration tuning keeps its own `"120"`** (`services/remediation.py`,
  `TARGET_MAX_EXPIRY`), behind the `registration_tuning` capability. P3 adds a
  test that it equals the adapter's value.
- **Cancel leaves a line behind** if it comes after the line was created but
  before it was recorded (today's gap).
- **No renames, no second adapter, no inbound endpoint.** Renaming
  `sub_account`, `pop_server`, `/rate-centers` and similar to HowdyBox's
  language is a follow-up once the refactor is finished and working (Q4).
- **No setup capabilities** (Q2) and **no voicemail capability** (Q3): both
  wait for a second provider and more research on candidates.
- **`ProviderAdapter` stays provisional** (Q6).

---

## 14. Owner questions (answered 2026-12-18)

| # | Question | Recommendation | Owner's answer |
|---|---|---|---|
| Q1 | **When to build.** The 2026-12-17 re-evaluation said to start 8b-2 once a second adapter is actually going to be added. It has no value to families until one exists. Cost: five PRs; P3 is the largest step yet, and about 375 existing tests in nine files change (§8.1). Options: **(a)** build P1–P5 now; **(b)** build P1–P2 now (the baseline, the behaviour suite, and the cloud's service methods, all useful anyway) and P3–P5 if a second adapter is added; **(c)** approve the spec and wait | **(b).** It banks the safety net and fixes the cloud's layering now, and leaves the big refactor for when a second provider is real. Under (b), P3 starts with the re-recording check of §7.3 Choose (a) if you want the contract finished regardless | **(b).** Build P1–P2 now; P3–P5 wait |
| Q2 | Capabilities: only `registrar_choice` and `number_plans`? | **Yes** | **Defer.** They exist only if a second provider is added; §3.2 is not built |
| Q3 | The voicemail decision (2026-12-17: a provider without hosted voicemail offers busy only after hours) is binding on 8b-2. Add a `hosted_voicemail` capability here, or with the first call-time adapter? | **With the first call-time adapter.** Nothing exercises it before then | **Wait.** No capability schema until more research on potential providers |
| Q4 | Keep the HTTP API, the UI and the names (`sub_account`, `pop_server`, `/rate-centers`) as they are? | **Yes** | **Yes for now.** Once the refactor is finished and working, rename to HowdyBox's own language (follow-up, §13) |
| Q5 | Cloud sequencing: release after P2; one cloud PR for registration status and the profile; pin P3 only after it? | **Yes** | **Yes** |
| Q6 | `ProviderAdapter` / `BoundProvider` leave "provisional" when 8b-2 lands? | **No**, per the 2026-12-17 decision; promotion waits for a second real adapter | **No** |
| Q7 | `LineProfile` per provider (on `ProviderAdapter`), not per line? | **Per provider.** No provider in view varies it by line | **Per provider** |
| Q8 | Is "the call policy's line name equals the provisioned line's username" a contract rule, or a VoIP.ms fact pinned by a test? | **A VoIP.ms fact pinned by a test.** A provider may route calls to something other than the registration name | **Not a contract rule** (VoIP.ms fact, pinned by a test) |
| Q9 | BYO connect, the server-IP step and registration tuning's `"120"` stay as accepted limits (§13), not moved? | **Yes**; they only exist for VoIP.ms | **Yes** |
