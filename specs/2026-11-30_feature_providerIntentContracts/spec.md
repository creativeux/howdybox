# Spec — Intent-Level Provider Contracts (WS8b)

**Status**: Draft, 2026-11-30. Revised the same day after three persona
reviews (see `README.md`). Standards gate passed (`README.md`). References
re-checked against `main` at 58f2baf after the PR #42 review.
**Parent**: `specs/2026-07-11_feature_openCoreManagedService/spec.md`, section
"WS8b".
**Depends on**: WS1, WS6, WS7 and WS8a as merged to
`main` (PR #40, including its review fixes). Scheduled after the contract-anchoring tag
(see the parent's Rollout section).

> **The rule** (parent WS8): contracts state intent in HowdyBox terms, and
> adapters own mechanism. Nothing outside a provider's package names that
> provider's objects, parameters, identifier formats, limits or quirks.

---

## 0. Constraint coverage

| # | Constraint (short) | Met in | How |
|---|---|---|---|
| 1 | A diff of previous and desired policy is not enough. The contract needs a convergent `apply` and an explicit `reconcile` | §3.3, §3.4, §5 | `apply(desired, handles, change)` re-asserts the **named aspects** whether or not their value changed. Same-value re-saves therefore send what they send today. `reconcile` rebuilds everything and is used for enable, disable, sync and recovery. There is no `previous` argument, so the adapter cannot skip a call because nothing looked different |
| 2 | Parity is measured against recorded sequences, plus a reviewed deviation list | §8 | A frozen **v0** baseline is recorded on today's code before any refactor. It is driven over HTTP against the recording fake account, in both tenancies, with one failure path per operation that is proven to fire. It records calls **and** stored state. Each scenario that differs from v0 must cite a deviation id. A hash test enforces that v0 stays frozen |
| 3 | The policy carries the label, bare-digit numbers and the line's identity, and the spec says where the line handle persists | §2.1, §2.3 | `PolicyContact.label`, numbers exactly as `normalize_phone_number` stored them, and `CallPolicy.line_ref`. The line handle lives in `parental_controls.sub_account_id`, so no migration is needed |
| 4 | Enable must not reorder side effects | §3.2, §5 | `attach_line` resolves the line **then** the voicemail box, in today's order, in one adapter call |
| 5 | Failure semantics per operation, with an authoritative handle set on failure | §4 | `desired` stays in memory until the provider work succeeds. On failure, only `e.handles` for rows that already exist are committed. Rows the operation would have created are never written, and the adapter compensates for them. Every exception after the first provider write is wrapped |
| 6 | Concurrency: a lock or version check with a test, **or an accepted limit** | §6 | **Accepted limit**, with the failure mode stated and what a future fix would need (orchestrator decision; see README Decision 4) |
| 7 | The test strategy is a restructure | §9.1 | Client assertions move to adapter tests. Service tests run against a recording fake. A new behaviour suite drives HTTP over both adapters |
| 8 | The fake has an observable | §9.2–§9.4 | The memory adapter has a pure `decide(policy, caller, at)`. The VoIP.ms adapter is checked by a routing interpreter over the fake account. The same assertions run for both |
| 9 | Provisioning: typed requests and recorded sequences | §7, §8 | `LineProvisioningRepository` takes typed requests. The billing plan and the server stay inputs. Exact parity is required. This half can be shipped separately (§11.1) |
| 10 | Limits surface as domain errors before any write | §3.5 | `check(policy)` is pure and raises `PolicyNotRepresentableError`. An app-level handler maps it to **400** with today's message. Today the error already returns 400 on `/schedule` and `/timezone`, but it is an unmapped **500** on `/controls/after-hours` and `/controls/enable`. That change is deviation **D19**. The parent text said 422, but the status in use today is 400 |

---

## 1. Shape of the change

```
Today                                          After 8b
ParentalControlsService                        ParentalControlsService
  builds tc:/account:/vm:/sys:busy               builds a CallPolicy (HowdyBox terms)
  builds TC names, chain, Eastern hours          attach_line / apply / reconcile
  calls filter/TC/routing commands               commits desired + returned handles
        │                                               │
ParentalControlsProviderRepository (ABC)       CallPolicyRepository (ABC)
VoipMsParentalControlsRepository               VoipMsCallPolicyRepository
  thin commands                                  plan() + choreography
                                                   └─ VoipMsPolicyCommands (today's
                                                      commands; WS6/WS7 code unchanged)
WizardService                                  WizardService
  password rules, order codes, STUN host        typed LineRequest / NumberOrder
WizardProviderRepository (**params)            LineProvisioningRepository
```

New application files:

- `app/models/call_policy.py`: domain types and errors.
- `app/repositories/voipms/call_policy.py`: the adapter.
- `app/repositories/voipms/reference_clock.py`: the reference-clock conversion,
  moved out of core.
- `app/models/provisioning_requests.py`: the typed provisioning requests.

New test files:

- `tests/parity/`
- `tests/behaviour/`
- `tests/fakes/memory_provider.py`
- `tests/voipms_routing_oracle.py`

---

## 2. Domain model

### 2.1 Call policy (`app/models/call_policy.py`)

These are frozen dataclasses. They are domain values, not API models. The
service builds them from database rows and keeps them **in memory**; a policy
is never stored as a whole.

```python
@dataclass(frozen=True)
class PolicyContact:
    contact_id: uuid.UUID
    number: str        # bare digits exactly as stored (normalize_phone_number);
                       # may carry a leading country digit; NOT E.164
    label: str         # AllowedContact.display_name (VoIP.ms: the filter note)
    emergency: bool

@dataclass(frozen=True)
class PolicyWindow:
    kind: ScheduleType # WEEKDAY = Mon–Fri, WEEKEND = Sat–Sun
    start: time        # line-local wall clock, start < end (API-validated)
    end: time

@dataclass(frozen=True)
class CallPolicy:
    number: str                    # the line's DID, bare digits
    line_ref: str                  # opaque line handle (§2.3)
    voicemail_ref: str             # opaque mailbox handle (§2.3)
    timezone: str                  # IANA zone of the phone's location
    enabled: bool
    allow_all_callers: bool
    after_hours: AfterHoursAction  # VOICEMAIL | BUSY
    lock_international: bool
    contacts: tuple[PolicyContact, ...]   # DB order (created_at)
    windows: tuple[PolicyWindow, ...]     # 0–2, distinct kinds
```

**The meaning of a policy.** This is the user-confirmed routing model from
`specs/2026-06-28_feature_timezoneAndTrustedCallers/`.

| Caller | Controls off | On, no windows | On, with windows |
|---|---|---|---|
| Emergency contact | ring | ring | ring |
| Allowed contact | ring | ring | ring in hours, else the after-hours action |
| Unknown, allow-all on | ring | ring | ring in hours, else the after-hours action |
| Unknown, allow-all off | ring | voicemail | voicemail (**today: rings in hours, see D1**) |

"In hours" means the line's local time falls inside a window whose kind covers
that local weekday. A day that no window covers is out of hours.

### 2.2 Handles

```python
@dataclass(frozen=True)
class PolicyHandles:
    contacts: Mapping[uuid.UUID, str]      # contact id -> provider_ref ("" = none)
    windows: Mapping[ScheduleType, str]    # window kind -> provider_ref ("" = none)
```

Handles are opaque strings owned by the adapter. VoIP.ms uses filter ids and
time-condition ids. The memory adapter always returns `""`.

**Key rule.** `current` contains a key for every contact row and window row
that **exists** (its stored ref, which may be `""`). Contacts and windows that
the operation is adding appear in `desired` but have no key in `current`.

### 2.3 Where handles persist (no migration)

| Handle | Column | Notes |
|---|---|---|
| Line (`line_ref`) | `parental_controls.sub_account_id` | Already holds the sub-account **name**. The attribute keeps its name; renaming it is deferred to the `provider_ref` *contract* release, because Railway rolls |
| Voicemail (`voicemail_ref`) | `parental_controls.voicemail_id` | Provider-allocated (WS6) |
| Contact rule | `allowed_contact.provider_ref` | WS8a expand mapping and mirror listener are unchanged |
| Window rule | `phone_schedule.provider_ref` | Same. `OwnedProviderRefs.time_conditions` keeps reading it |

The DB repository gains `store_handles(did, handles)`, which writes refs onto
existing rows only. It silently ignores keys whose row does not exist and that
are not in `desired`, for example a contact that was removed. Any other key it
cannot place is logged. `update_contact_filtering_id` and
`update_schedule_tc_id` become its private helpers.

### 2.4 Errors (`app/models/call_policy.py`)

```python
class PolicyNotRepresentableError(Exception):
    """The provider cannot represent this policy. Raised before any write.

    Deliberately not a ``ValueError``: the contact routes map ``ValueError``
    to 404 "Contact not found", and this error must never be read as that."""

class PolicyApplyError(Exception):
    handles: PolicyHandles     # full authoritative set (§4.1), never a delta
    orphans: tuple[str, ...]   # refs that may exist with no row to hold them
    cause: Exception           # the original exception, re-raised by the service
```

An **app-level handler** maps `PolicyNotRepresentableError` to 400 with
`detail = str(exc)`, for every route. That covers enable, after-hours and
sync, which have no mapping today (D19). Because the error is not a
`ValueError`, the routers' existing `except ValueError` blocks no longer see
it: on `/schedule` and `/timezone` it reaches the app-level handler and still
returns 400 with the same detail, and the contact routes' `except ValueError →
404` can never turn it into "Contact not found". The VoIP.ms adapter raises
this error with the exact text of today's `ScheduleWrapsMidnightError`.
Tests: the 400 body is unchanged on `/schedule` and `/timezone`; contact
add, edit and delete on a legacy line that holds an unrepresentable window
behave exactly as today (no `check` runs; §3.5).

---

## 3. Call-policy contract

### 3.1 The ABC (`app/repositories/protocols.py`)

```python
class CallPolicyRepository(ABC):
    """What a household wants its line to do with incoming calls.
    Obtained from BoundProvider.call_policy(), which owns the client."""

    @abstractmethod
    async def attach_line(self, number: str, *, requested_voicemail: str | None,
                          recorded_voicemail: str | None) -> LineAttachment: ...
    @abstractmethod
    def check(self, policy: CallPolicy) -> None: ...
    @abstractmethod
    async def apply(self, desired: CallPolicy, current: PolicyHandles,
                    change: PolicyChange) -> PolicyHandles: ...
    @abstractmethod
    async def reconcile(self, desired: CallPolicy,
                        current: PolicyHandles) -> PolicyHandles: ...

@dataclass(frozen=True)
class LineAttachment:
    line_ref: str
    voicemail_ref: str

class PolicyAspect(StrEnum):
    ADMISSION = "admission"          # allow-all-callers
    HOURS = "hours"                  # windows, timezone
    INTERNATIONAL = "international"  # international dialling lock

@dataclass(frozen=True)
class PolicyChange:
    aspects: frozenset[PolicyAspect] = frozenset()
    contacts: frozenset[uuid.UUID] = frozenset()
```

There is no `ENABLED` aspect, because turning controls on or off is a
`reconcile` of the new state (§3.4). An adapter that decides calls as they
arrive can ignore `change` and store `desired`.

### 3.2 `attach_line` (constraint 4)

`attach_line` makes no write before step 1 and runs in today's order:

1. **Resolve the line** (today's `resolve_sub_account`). If the line is not
   found, it raises today's `ValueError`, which surfaces as an unmapped 500
   (observed and unchanged, §8.4).
2. **Pick the voicemail box.**
   - If `requested_voicemail` is given, it must be in the household's own
     listing. Otherwise `attach_line` raises `UnknownVoicemailError`.
   - Otherwise, if `recorded_voicemail` is given, it is used with no provider
     call. `""` and `None` both mean "none recorded".
   - Otherwise it lists the boxes and acts on the count:
     - 0 boxes: create one. Mailbox `101`, the name "HowdyBox Voicemail" and
       the password generation move into the adapter, with the WS6
       allocation rule.
     - 1 box: use it.
     - More than 1: raise `MultipleVoicemailsError`.

The repository object keeps the sub-account config it read in step 1 for the
rest of the request. The `INTERNATIONAL` write uses that config, so enable
sends no extra `getSubAccounts`.

### 3.3 `apply`: convergent and scoped by aspect

`apply` makes the provider hold `desired` for every aspect in `change.aspects`
and every contact in `change.contacts`.

- It works from `current` and does no diffing.
- Aspects that are not named make no provider call.
- It returns the full new set of handles.

**Self-heal (D18).** Suppose controls are enabled, `desired` has windows, and
any desired window has an empty or missing handle (for example after an
earlier failure). The adapter then treats `HOURS` as changed. Without this,
non-emergency contacts would be routed by the empty-entry fallback, which
today means they ring at all hours.

### 3.4 `reconcile`: full rebuild

`reconcile` treats every aspect and every contact as changed and deletes what
`current` names. It is used by:

- enable (`desired.enabled=True`), for both the first enable and re-enables;
- disable (`desired.enabled=False`);
- sync (`sync_config`). For a disabled line the service keeps today's early
  return, so no provider call is made;
- recovery: after any failure, sync converges the line from its stored
  handles.

### 3.5 `check`: limits before any write (constraint 10)

`check` is pure. It runs only for operations that change HOURS
(`desired.windows` or `desired.timezone`), **whether or not controls are on**
(D13), and on enable. Contact-only operations (add, remove, set emergency)
and disable never call it. When it runs, the service calls it on `desired`
before any provider call and before any DB write, and `apply` and `reconcile`
call it again first under the same rule.

In the VoIP.ms adapter, `check` raises when a window converted to the
reference clock has `start >= end`. It also runs on enable, so a disabled line that already holds a window
that cannot be represented is refused at enable with the 400 and its message.
The parent fixes the schedule first. Such lines can only exist if the
timezone changed while controls were off before 8b.

### 3.6 VoIP.ms realisation (adapter-internal, `voipms/call_policy.py`)

`plan(policy, window_refs) -> VoipMsPlan` is pure. It is the **only** place
that builds a routing string. `window_refs` maps each window kind to its TC
id: the stored handles, or the ids just created during a rebuild. The entry
TC is the weekday one when both windows exist, otherwise the only one.

| Plan item | Rule |
|---|---|
| after-hours target | `sys:busy` if BUSY, else `vm:<voicemail>` |
| DID routing | off → `account:<line>`. On, no windows → `account:<line>` if allow-all, else `vm:<vm>`. On, with windows → `tc:<entry>` (after **D1**: `tc:<entry>` if allow-all, else `vm:<vm>`). **Empty entry ref** → as on with no windows (today's `_entry_tc_routing` fallback, pinned) |
| TCs (on, with windows) | One TC per window. Name `HB{wd\|we}_<did>`[:15]. Match `account:<line>`. Hours converted to the reference clock. Weekdays `mon–fri` / `sat–sun`. With a single window, nomatch is the after-hours target. With two, the weekend nomatch is the after-hours target and the weekday nomatch is `tc:<weekend>` |
| contact rule | Emergency → `account:<line>`. Otherwise, on with a non-empty entry ref → `tc:<entry>`, else `account:<line>`. The note is the label; callerid is the number |

Each aspect sends the following calls, in today's order unless a deviation id
says otherwise.

**`INTERNATIONAL`**, whether controls are on or off:
1. `getSubAccounts account=<line>`, skipped if `attach_line` already read the
   config.
2. `setSubAccount`. It sends the same call again on a same-value re-save, as
   today.

**Contacts in `change.contacts`**, whether controls are on or off: for each
contact in DB order, delete its handle if it has one, then create the rule
again if the contact is still desired. Creation uses WS7 confirmation and the
`used_filter` reuse.

**`ADMISSION`:**
- On, no windows: `setDIDRouting`.
- On, with windows: **no call, as today**. After D1: `setDIDRouting`.
- Off: no call.

**`HOURS`:**
- On, with windows:
  1. For each window kind (weekend first, then weekday): delete its handle,
     then create the TC.
  2. Delete handles for window kinds no longer desired.
  3. `setDIDRouting`.
  4. Refresh **all** contacts (delete and create each).
- On, no windows:
  1. Delete the window handles.
  2. `setDIDRouting`.
  3. Refresh all contacts.

  This is today's `set_timezone` sequence. For remove-schedules, the refresh
  is new (D5).
- Off: **no call**. Today, saving schedules while off creates TCs; that
  change is D4.

**`reconcile`, on:** the TC rebuild (step 1 of `HOURS`), then `setDIDRouting`,
then `INTERNATIONAL` (for sync this is D7), then refresh all contacts. Before
D2, a re-enable keeps today's sequence (no-window routing, and new rules only
for contacts with empty refs) as a named, commented quirk branch.

**`reconcile`, off:**
1. `setDIDRouting account:<line>`.
2. Point non-emergency contacts at the line (D3; before D3, no contact call).
3. Delete every window handle and return `""` (D8; before D8, the stored ids
   are kept).

**Deletes.**
- If a delete's outcome is still indeterminate after its WS7 retry, the
  handle **keeps its old ref**.
- If a filter delete fails definitely, the adapter re-reads
  `getCallerIDFiltering did=<did>`. If the id is gone, the delete counts as
  done; otherwise the error stands (**D16**). This holds whatever status the
  provider returns, so no live check is needed.
- `delTimeCondition` already tolerates a missing condition.

The reference-clock conversion (`to_reference_hhmm`, `VOIPMS_REFERENCE_TZ`)
moves to `voipms/reference_clock.py`. `resolve_zone` stays in core, where
`services/diagnostics.py` uses it.

---

## 4. Failure contract (constraint 5)

### 4.1 What the adapter guarantees

Once its first provider write has been sent, `apply` and `reconcile` turn
**every** exception into `PolicyApplyError` with `cause` set to the original.
That includes provider errors, `ProviderWriteUnconfirmedError`, and the
`ValueError` from a sub-account lookup inside `INTERNATIONAL`. Exceptions
raised before the first write propagate unwrapped.

- `handles` contains every key of `current`, each set to the ref that exists
  now:
  - the old ref, if untouched or if an indeterminate delete left it;
  - `""` if the object was destroyed;
  - the new ref, if the object was re-created.
- Keys that are not in `current` never appear in `handles`. For those, the
  adapter deletes whatever it created as a best effort. If that fails, or the
  create's outcome is unknown, the ref (when known) goes into `orphans`.

### 4.2 What the service does

```
P, H = load stored policy + handles          # nothing written yet
D    = desired(P, request)                    # in memory; domain validation
if touches_hours(change) or is_enable(request):
    call_policy.check(D)                      # 400, no write (§3.5)
try:
    H2 = await call_policy.apply(D, H, change)   # or reconcile
except PolicyApplyError as e:
    session.rollback()                        # discards nothing of ours: D was never written
    store_handles(e.handles); commit          # existing rows only
    log e.orphans (did + ref only)
    raise e.cause                             # same HTTP mapping as today
write D + H2; commit                          # one commit on success
```

The service never writes `desired` before the provider work. The
rollback-then-second-commit design from the first draft is gone. The DB
repository's mid-transaction flushes therefore have nothing to undo.

**Add contact** generates the contact's uuid in memory. It checks for a
duplicate before `apply` (a new `contact_exists(did, number)` query, which
raises `DuplicateContactError` as today) and inserts the row with its handle
only on success. The unique constraint stays as a backstop.

**Enable** writes before the provider work, deliberately (D10):

1. `attach_line` runs.
2. The row is inserted (first enable) or updated (re-enable) with
   `enabled=False`, the line and the voicemail box, and **committed**.
3. `reconcile(enabled)` runs.
4. On success, `enabled=True` and the handles are committed.
5. On failure:
   - Store the handles.
   - Call `reconcile(D with enabled=False, e.handles)` as a best effort, so
     the line **rings for everyone again**. This matches the "off" the parent
     sees.
   - If that also fails, log it. The mismatch is accepted: the line may route
     unknown callers to voicemail while showing "off". The parent's next
     enable converges it. Sync cannot, because it skips disabled lines.
   - Store the handles again and commit.
   - Raise the original cause.

### 4.3 Per operation

| Operation | Calls | Stored policy after failure | Handles stored after failure | Line in the meantime | Retry |
|---|---|---|---|---|---|
| **Enable** (first or re-) | `attach_line` + `reconcile` | `attach_line` failed: as before the request, so no row on a first enable. `reconcile` failed: the row shows off and holds the line and box (D10) | Authoritative (windows and contacts that existed) | Routed back to ringing (best effort, §4.2) | Enable again. The recorded box is reused |
| **Disable** | `reconcile` (off) | Shows on | Windows: `""` where deleted. Contacts: re-pointed id, or `""` where the delete succeeded but the create failed | The DID may already ring for everyone, which is what was asked | Disable again |
| **Add contact** | `apply` contacts {new} | No row | None. A definite failure created nothing. An unconfirmed create is a possible orphan, which a re-add adopts through `used_filter` only: since PR #40 the WS7 read-back never adopts a filter that existed before the create | The contact is treated as unknown | Add again |
| **Set emergency** | `apply` contacts {id} | Previous flag | `""` if the delete succeeded and the create failed, otherwise the new id | In the `""` case, the contact is treated as unknown | Toggle again (any value) |
| **Remove contact** | `apply` contacts {id} | Row kept | `""` if deleted (D16), the old ref if the outcome is unknown | — | Remove again |
| **Schedules, two windows** (on) | `apply` {HOURS} | Previous windows; a newly added kind's row is not written | Each existing kind is authoritative. A new kind is compensated or becomes an orphan. Contacts are authoritative | The DID may name a deleted TC, so calls fail until a retry (as today; §14) | Save again. The next `apply` also self-heals through D18 |
| **Schedules, one window** (on) | as above | as above | as above | as above | as above |
| **Schedules** (off) | `apply` {HOURS}: no call (D4) | — | — | — | — |
| **Remove schedules** | `apply` {HOURS} | Rows kept | Windows `""` where deleted. Contacts authoritative | as schedules | Remove again |
| **After-hours action** | On with windows: `apply` {HOURS}. Otherwise **database only, no provider call (as today)** | Previous action | as schedules | as schedules | Resend |
| **Timezone** | On: `apply` {HOURS}. Off: `check`, then database only | Previous zone | as schedules | as schedules | Resend |
| **International lock** | `apply` {INTERNATIONAL} | Previous flag | None | Old or new lock | Resend |
| **Allow-all** | `apply` {ADMISSION} | Previous flag | None | Old or new DID routing | Resend |
| **Sync** | `reconcile` (on); a line that is off returns early | Unchanged | Authoritative | Partly rebuilt | Sync again. `RemediationService` already turns `ProviderLookupError` into a failed result. `ProviderWriteUnconfirmedError` keeps its app-level 503, and `PolicyNotRepresentableError` now returns 400 (D19) |

---

## 5. Service mapping (`ParentalControlsService`)

| Method | `desired` | Calls |
|---|---|---|
| `enable_controls` | `attach_line` result, `enabled=True` | `reconcile` (§4.2 enable path) |
| `disable_controls` | `enabled=False` | `reconcile` |
| `add_contact` / `set_contact_emergency` / `remove_contact` | ± contact | `apply(contacts={id})` |
| `set_schedules` | upserted windows (omitted kinds are kept, as today) | `apply({HOURS})` |
| `remove_schedules` | no windows | `apply({HOURS})` |
| `set_after_hours_action` | action | `apply({HOURS})` only if on with windows |
| `set_timezone` | zone (`check` always runs) | `apply({HOURS})` only if on |
| `set_lock_international` | flag | `apply({INTERNATIONAL})` |
| `set_allow_all_callers` | flag | `apply({ADMISSION})` |
| `sync_config` | stored (off → return) | `reconcile` |

---

## 6. Concurrency (constraint 6): accepted limit

**Decision: record this as an accepted limit (no lock in 8b).** The first
draft proposed a lease, and review showed it does not work as written:

- The DB repository flushes inside the request transaction, so the claim is
  not a short, separately committed statement.
- On PostgreSQL, request B waits for A's transaction and then proceeds.
- On SQLite, B gets "database is locked" (a 500) instead of a 409.

A lock would also need a migration for a race that happens rarely: one
household, changes made through the UI, mutations that are not retried
automatically.

**Failure mode, stated.** Two overlapping changes to one line read the same
handles. The results can be:

- double deletes, which are tolerated (D16, `delTimeCondition`);
- provider objects created by the losing request with no stored handle
  (orphans);
- contact rules or the DID briefly pointing at a deleted time condition.

The last commit's handles win. The next schedule save or sync converges the
line, but it does not remove orphans. Two concurrent **first** enables can
create two mailboxes, and the second insert fails with today's 500.

**What a future fix needs:**

- a claim committed in its own short transaction on a separate session,
  before any provider call. The DB repository must not hold the request
  transaction open across that claim;
- a lock-wait timeout mapped to 409 on both databases (SQLite `busy_timeout`
  plus catching `OperationalError`; on PostgreSQL, `lock_timeout` or
  `NOWAIT`);
- a test with two real sessions on a file-backed SQLite database;
- an orphan sweep (VoIP.ms: TCs named `HB*_<did>` and filters on the DID
  with no stored handle) if orphans are ever observed.

This is logged as a known limit in `README.md`.

---

## 7. Provisioning contract (constraint 9)

### 7.1 The ABC

`LineProvisioningRepository` replaces `WizardProviderRepository`. The catalog
reads (`list_locations`, `list_rate_centers`, `list_available_numbers`,
`list_servers`, `list_e911_address_types`, `get_registration_status`) keep
their domain-typed signatures. The ABC's `validate_credentials` method is
removed, and the adapter uses it internally for
`verify_connection`. `check_scope` and `from_credentials` were never on the
ABC; they stay on the concrete class.

```python
class LineProvisioningRepository(ABC):
    async def purchase_balance(self) -> str            # was get_balance; raw string
    async def create_line(self, request: LineRequest) -> ProvisionedLine
    async def assign_number(self, line: LineSecret, number: str) -> None
    async def order_number(self, order: NumberOrder) -> DIDOrderResult
    async def find_number(self, number: str) -> ProvisionedDID | None
    async def validate_emergency_address(self, number: str, address: EmergencyAddress) -> None
    async def register_emergency_address(self, number: str, address: EmergencyAddress) -> None
    async def delete_line(self, line_id: str) -> None

@dataclass(frozen=True)
class LineRequest:      name_hint: str | None; server: ServerOption
@dataclass(frozen=True)
class ProvisionedLine:  line_id: str; line_name: str; sip_password: str
                        server_hostname: str; server_ref: str
@dataclass(frozen=True)
class LineSecret:       line_id: str; sip_password: str
@dataclass(frozen=True)
class NumberOrder:      number: str; line_name: str; billing: BillingType; server_ref: str
EmergencyAddress = ConfigureE911Request
```

### 7.2 Inputs and internals

| Stays an input (the parent's choice) | Becomes adapter-internal (hard-coded today) |
|---|---|
| Billing plan (`BillingType`) | Billing code `1`/`2`, `dialtime=60`, `cnam=0`, the `account:` routing |
| Registration server (`ServerOption`; the service picks the recommended default, as today) | Point-of-presence lookup. The service passes the `ServerOption` it already listed, so there is no extra call |
| Line name hint | Alphanumeric clean-up, the `phoneNNNN` fallback, the taken-name retry (3 attempts) |
| — | SIP password rules, the `setSubAccount` field set, `max_expiry=120` |
| — | STUN host: `ProviderAdapter.stun_server: str \| None`, read by `get_ata_config` |

Step-data keys are unchanged (`server_pop` now holds `server_ref`), so
sessions that are in flight keep working. `connect_account` takes
`credentials: Mapping[str, str]`. The API's `ConnectAccountRequest` is
unchanged.

### 7.3 Failure semantics

WS7 behaviour is unchanged:

- An order is never re-sent. An unconfirmed order leaves a pending marker,
  and the next submission reads back first.
- A line create is confirmed by read-back, adopting only a line that is new
  since the snapshot.
- A number another household already holds a `phone` row for is refused
  before any order (`owners_by_did` precheck → `DIDNotAvailableError`).
- If recording a purchased number loses a race (`DidAlreadyRecordedError`),
  the row is completed when it belongs to the same household; otherwise the
  error is logged and raised after the purchase.
- An `assign_number` failure is logged and swallowed.
- An E911 register failure raises `E911ProvisioningError`.
- A failed delete on cancel is logged.

**No provisioning deviation is expected.** Parity must be exact.

---

## 8. Parity method (constraints 2 and 9)

### 8.1 Harness (test-only; lands before any refactor)

- **Recorder.** `FakeVoipMs` already records `(method, params)`. It gains
  the following:
  - **Failure injection**:
    `world.fail(method, *, nth=1, times=1, error=..., applied=False)`.
    - `times` makes the next `times` matching calls fail, which lets a test
      defeat the WS7 single retry.
    - `applied=True` makes the write take effect in the world before the
      error is raised. This is the indeterminate-but-done case.
    - Each injection **asserts that it fired** by the end of the scenario.
      An injection that never fires fails the test.
  - `setCallerIDFiltering` returns `used_filter` when a filter for the same
    callerid and DID exists.
  - Filters record their `note`.
  - Sub-accounts keep `lock_international` in the world state.
- **Environments.** Import the dedicated and shared environment builders
  from `tests/test_shared_tenancy_isolation.py` without moving them. That
  suite stays **unedited**.
- **Driver.** Scenarios drive HTTP through `TestClient`, so they survive any
  internal refactor.
- **Recorded per scenario:**
  - the calls;
  - the response status and body;
  - the stored state afterwards: controls fields, contacts and windows with
    their `provider_ref`, and the wizard's `step_data` keys;
  - the household's world objects: DID routing, filters with notes, TCs,
    mailboxes, and sub-accounts with their lock state.
- **Normalisation:**
  - World ids are mapped to symbolic names in first-seen order (`<tc#1>`,
    `<filter#2>`, …).
  - Generated passwords, random mailboxes, random `phoneNNNN` names and
    timestamps are replaced with `<random>` or `<ts>`.
  - Zones are limited to `America/New_York` and `America/Denver`, whose
    offset to the reference clock does not depend on the season.
- **Storage:**
  - `tests/parity/baseline/v0/` is **frozen**. `tests/parity/v0.sha256`
    lists a hash per file, and a test fails if any v0 file changes, is added
    or is removed.
  - `tests/parity/baseline/current/` holds the working baseline.
  - `REGENERATE_PARITY=D<n>` rewrites `current/` and stamps `D<n>` into the
    `deviations` list of **every** scenario it changed. It refuses an id that
    is not in `tests/parity/deviations.py`.

### 8.2 Scenarios (both tenancies unless noted)

Each failure is injected at a call that **fires on today's code**, and the
setup states the seeded state.

| Operation | Happy paths | Failure injected at (seed) |
|---|---|---|
| enable | first (auto box, one box, explicit box); re-enable with two windows and contacts | first: `setSubAccount`; re-enable: `setSubAccount` |
| disable | two windows and two contacts | second `delTimeCondition` |
| add contact | normal; emergency; while off | `setCallerIDFiltering` (definite); a second run with `applied=True`, indeterminate, `times=2` |
| set emergency | to true; same-value re-save | `setCallerIDFiltering` after the delete (contact with a ref) |
| remove contact | with a ref; without | `delCallerIDFiltering` (with a ref, `times=2`) |
| schedules | one window; two windows; while off; adding a second kind | **two windows, on**: second `setTimeCondition` |
| remove schedules | two windows, on | `setDIDRouting` |
| after-hours | with windows; without (no call) | weekday `setTimeCondition` (two windows) |
| timezone | Denver with windows; on with no windows; off | first `setTimeCondition` (windows) |
| international lock | lock, unlock, same value | `setSubAccount` |
| allow-all | without windows; with windows (no call) | `setDIDRouting` (**without windows**) |
| sync | on with two windows and contacts; off (no-op) | first `setCallerIDFiltering` |
| window that cannot be represented | schedules, after-hours, timezone, enable | — (asserts zero writes; records today's 400/500) |

Provisioning (both tenancies; connect is dedicated only,
`complete-account-connection` is shared only):

- **create line**: normal, a taken name, and an indeterminate create that is
  adopted;
- **purchase**: normal, unconfirmed, re-submit adopts, a different number
  adopts, scoped fees, a number held by another household (refused before
  any order), and a lost recording race (same household completes, other
  household raises);
- **assign failure**: swallowed;
- **E911**: normal, and a register failure;
- **cancel with a line**;
- **connect**;
- **`complete-account-connection`**.

### 8.3 The check

- Every scenario must equal its `current/` file.
- Where `current/` differs from `v0/`, the scenario's `deviations` list must
  be non-empty and every id in it must be listed.
- The review artefact is the `current/` diff in the PR that cites the id.
- Adding or editing a deviation entry needs a line in `README.md`.

### 8.4 Deviation list

"Owner" means the change needs the owner's confirmation before its step
merges. Until a deviation's step lands, the behaviour suite marks the
affected cases `xfail(strict=True, reason="D<n>")`. If the owner declines
one, the quirk stays as a named branch of `plan()`/`reconcile`. Its xfail
reason then becomes "accepted quirk D<n>", and the two adapters deliberately
disagree on that cell; the memory adapter keeps the model in §2.1.

| Id | Operation(s) | Today | After 8b | What the parent notices | Step | Owner |
|---|---|---|---|---|---|---|
| D1 | allow-all, schedules, enable | With windows, the DID routes to the TC whatever allow-all says | With allow-all off and windows, the DID goes to `vm:`. Contacts still go through the TC | Unknown callers go to voicemail during hours when allow-all is off. Today they ring | P7 | **yes** |
| D2 | re-enable | Pushes no-window routing although windows exist (their TCs were deleted at disable). Only refs that are empty are re-pushed | `reconcile`: TCs, routing, lock, all contacts | Schedules work again after turning controls off and on. Today they silently stop | P5 | no |
| D3 | disable | Non-emergency filters are left pointing at the TCs it deletes | Re-pointed to the line first | Turning controls off reliably lets everyone ring | P5 | **yes** |
| D4 | schedules | When on, each submitted TC is created twice. When off, TCs nothing uses are created | Created once. No call while off | None | P3 | no |
| D5 | remove schedules | Non-emergency filters are left pointing at deleted TCs | `HOURS` refreshes all contacts | Allowed contacts ring again after schedules are removed. Today they may not | P5 | no |
| D6 | all failure paths | Rollback discards created ids and keeps deleted ones | Authoritative handles are stored (§4) | Fewer "phone service" errors on retry | P3 | no |
| D7 | sync | Does not touch the international lock | `reconcile` re-asserts it (+`getSubAccounts`, `setSubAccount`) | No visible change | P6 | **yes** |
| D8 | disable | Keeps the deleted TC ids | Stores `""` | None | P3 | no |
| D10 | enable, failure | A first enable leaves no row (a WS6 mailbox leak on retry). The line may stay partly controlled | The row is kept off with the line and box. The line is routed back to ringing (§4.2) | After a failed first setup, the screen shows controls **off** instead of "not set up". The phone keeps ringing as before | P6 | **yes** |
| D11 | re-enable | Routes with the freshly resolved line but keeps the old one stored | Stored on success | None | P5 | no |
| D12 | re-enable with an explicit box | Routes to the box but does not store it | Stored on success | The chosen box shows up in the status | P5 | no |
| D13 | timezone | A window that can no longer be represented is only rejected while on | Rejected on or off | A timezone change can be refused while controls are off | P6 | **yes** |
| D16 | contact deletes | An unknown filter id is an error | A definite delete error is followed by a read: if the filter is absent, the delete counts as done | Retries stop failing | P3 | no |
| D18 | apply while on with windows | An empty entry handle makes contacts route to the line (ring at all hours) | `HOURS` is forced, rebuilding the chain | Hours apply again after an earlier failure | P5 | no |
| D19 | after-hours, enable, sync | A window that cannot be represented is an unmapped 500 | 400 with today's message (app-level handler) | A clear message instead of "something went wrong" | P3 | no |

(D9, D14, D15 and D17 were withdrawn and their ids are not reused.)

**D1 rollout.** Before P7 merges:

1. Run a read-only count of affected lines on each deployment: controls on,
   allow-all off, at least one `phone_schedule` row. That is a single SQL
   query on HowdyBox's own database, with no provider call.
2. Add a self-host release-note entry: "Unknown callers now go to voicemail
   during active hours when 'allow all callers' is off, as the setting
   describes. Turn 'allow all callers' on to keep the previous behaviour."
3. If any hosted households are affected, the owner decides whether to tell
   them, and does so before the deploy.

**Observed and deliberately not changed:**

- An unresolvable DID on enable is a 500.
- The post-purchase `setSubAccount` omits `max_expiry`. It is unverified
  whether that resets it (§15).
- Filters cannot be made before the old ones are broken, because of
  `used_filter`.

---

## 9. Tests (constraints 7 and 8)

### 9.1 A restructure

The router suites mock the services. `test_parental_controls_service.py`
asserts provider behaviour through the mock VoIP.ms client: there are 202
references to it and about 37 call-assertion sites (16 of them `assert_*`). `test_wizard_service.py`
does the same for provisioning.

| Suite | After 8b |
|---|---|
| `test_voipms_call_policy.py` (new) | Adapter level: `(desired, current, change)` → exact client calls and returned handles; `plan()` table tests, including the empty-entry rule; `check()`; wrapping and compensation on failure. **Receives the client assertions** |
| `test_parental_controls_service.py` | Rewritten against `RecordingCallPolicy`, which records the arguments and can raise `PolicyApplyError`. Covers: the `desired`/`change` per operation, `check` before any write, nothing written before success, handles stored on failure, the D10 enable path, the duplicate check |
| `test_voipms_parental_controls_repository.py`, `test_provider_write_reliability.py`, `test_provider_scope.py` | Import rename only (`VoipMsPolicyCommands`) |
| Wizard provider assertions | Move to `test_voipms_wizard_provider_repository.py`. The service suite uses an in-memory provisioning double |
| Router suites | Wiring only, plus a test for the app-level 400 handler |
| `test_shared_tenancy_isolation.py` | **Unedited at every step** (R11) |

The P4 PR carries a mapping table: each old test, its new location or
"deleted because …".

### 9.2 In-memory adapter (`tests/fakes/memory_provider.py`)

`MemoryAdapter` (slug `"memory"`): `account_snapshot=False`,
`shared_tenancy=True`, `stun_server=None`. It is registered through the
registry fixture.

`MemoryCallPolicy`:
- `attach_line` returns `line_ref=number`; voicemail behaviour is
  configurable.
- `apply`/`reconcile` store `desired` per number and return `""` for every
  key. **It holds no provider objects.**
- `check` accepts everything unless the test sets an `unrepresentable` rule.
- `fail_next()` raises `PolicyApplyError`.

`MemoryProvisioning` keeps lines and numbers in memory and supports
`fail_next` on orders. The observable is `decide(number, caller, at)`.

### 9.3 `decide`

`decide(policy, caller, at) -> CallOutcome` (RING, BUSY or VOICEMAIL)
implements the §2.1 table.

- **Matching.** A caller matches on its last 10 digits. `at` is converted to
  the policy's timezone.
- **Windows.** A window covers `start <= t < end`. Tests stay off the exact
  end minute.
- **Placement.** It lives in `tests/` and moves to core when a call-time
  adapter needs it.
- **Pinning.** A table test checks each cell.

### 9.4 Behaviour suite (`tests/behaviour/`)

**Setup.**
- A real SQLite session, with the auth dependencies overridden.
- Each test gets a real `provider_account` row for the adapter under test, so
  `get_provider` runs unpatched.

**Variants.**
- `voipms-dedicated` (on `FakeVoipMs`) and `memory` run every scenario.
- `voipms-shared` runs a smoke subset: enable, add contact, schedules, sync.

**VoIP.ms oracle** (`tests/voipms_routing_oracle.py::decide(world, did,
caller, at)`):
1. A matching filter is used if one exists, otherwise the DID routing.
2. `account:<line>` gives RING, `vm:` gives VOICEMAIL, `sys:busy` gives BUSY.
3. `tc:` is evaluated in US Eastern and followed recursively, to a depth of
   4.
4. A missing `tc:` target gives `BROKEN`, which fails any assertion.

**Scenarios.**

| Id | Scenario |
|---|---|
| B1 | Enable with no windows |
| B2 | Allow-all on |
| B3 | One weekday window × in/out of hours × contact / emergency / unknown (allow-all on and off) × voicemail or busy, plus Saturday |
| B4 | Two windows |
| B5 | Disable (D3) |
| B6 | Re-enable with windows (D2) |
| B7 | Remove windows (D5) |
| B8 | Denver vs Eastern |
| B9 | Emergency toggle |
| B10 | Removed contact becomes unknown |
| B11 | A window that cannot be represented: 400 plus message, nothing changed, zero writes, on both adapters |
| B12 | Per operation: injected failure, then retry, then correct decisions |
| B13 | Hand-edited drift, then sync, then decisions restored |
| B14 | _Withdrawn during persona review; the number is kept free so later references stay stable._ |
| B15 | Wizard happy path, cancel, unconfirmed order then re-submit (provisioning) |

**Invariants after each step (VoIP.ms):**
- Every stored ref exists in the world. On P2 this is xfail after a disable
  (D8: stale ids).
- No orphans: every household TC and filter is referenced. On P2 this is
  xfail after injected failures (D6), except for expected orphans.

**What green over the memory adapter proves, and does not.**

It proves that the service:
- builds the right policy for every operation;
- states its intent through the contract and needs no handle content;
- leaves stored state correct on failure.

It does **not** prove:
- that VoIP.ms realises the policy; the VoIP.ms variant and the oracle cover
  that;
- shared-tenancy scoping; the isolation suite covers that;
- anything about a real provider. No live calls are made.

**User-visible errors (success criterion).** For every failure path above,
the response carries a `detail` string that the existing frontend shows. No
mutation is retried automatically: TanStack mutations default to no retry,
and only queries set `retry: 1`. A frontend test checks this for one
parental-controls mutation.

---

## 10. WS6 and WS7 move unchanged

- `VoipMsParentalControlsRepository` is renamed **`VoipMsPolicyCommands`**
  and no longer implements a public ABC. Its WS6 and WS7 logic is unchanged:
  scoped fallback, `owned_voicemails`, mailbox allocation, `used_filter`
  reuse, `create_confirmed`, the TC and CallerID-filter snapshots, and the
  single retry.
  `VoipMsCallPolicyRepository` composes it and adds `plan`, ordering, handle
  bookkeeping, wrapping and the D16 read.
- `VoipMsAccess`, `VoipMsScope` and `OwnedProviderRefs` are unchanged.
- `VoipMsWizardProviderRepository` becomes `VoipMsLineProvisioning`. Its
  scoped parameters and WS7 rules are unchanged.
- `BoundProvider.parental_controls()` becomes `call_policy()`.
  `provisioning()` returns the new ABC.
- The snapshot drift check (`_check_routing_config_drift`) switches to
  `plan(policy, window_refs)` in P7, built from `pc_context` and the stored
  refs. When the entry ref is empty, it uses the same fallback rule as
  `plan`. It must not flag D1-fixed lines.

---

## 11. Rollout (one PR per step; full gate green at each)

| Step | Content | Behaviour change |
|---|---|---|
| **P1** | Harness and fake additions (§8.1); **v0 baseline**; hash test | none (tests) |
| **P2** | Oracle and behaviour suite on today's code (VoIP.ms only); xfails cite D1, D2, D3, D5, D6, D8 | none (tests) |
| **P3** | Domain types, `CallPolicyRepository`, the VoIP.ms adapter (with `plan`, the reference-clock move, voicemail auto-create, wrapping, D16), the new write model, the app-level 400 handler, the service switch. The old service tests are kept, with wiring changes and deviation-cited edits only | D4, D6, D8, D16, D19 |
| **P4** | Test restructure (§9.1); memory adapter added to the behaviour suite | none |
| **P5** | Routing-chain consistency | D2, D5, D11, D12, D18; D3 (owner) |
| **P6** | Enable and sync robustness | D7, D10, D13 (owner) |
| **P7** | D1 plus the drift check via `plan()`, after the D1 rollout checks | D1 (owner) |
| **P8** | `LineProvisioningRepository`, typed requests, the VoIP.ms adapter, the wizard switch, `stun_server`, neutral connect credentials. **Exact** parity | none |
| **P9** | `MemoryProvisioning` and wizard behaviour flows | none |
| **P10** | Removal and checks (§12) | none |

### 11.1 The provisioning half can ship separately

P8–P9 and the wizard half of P10 are independent of P1–P7. The owner may ship
**"8b-1"** on its own: P1–P7 plus the call-policy half of P10 (delete
`ParentalControlsProviderRepository`, remove the thin-command exception, add
the guard test for `services/parental_controls.py`). Provisioning would follow
as "8b-2".

The trade-off is this. 8b-1 delivers every user-visible fix (D1–D19) and ends
the standards exception, and that is the part a call-time provider needs.
Until 8b-2 lands, though, `WizardProviderRepository` keeps its `**params`
shape, and the success criterion 9b is only half met. A second provider still
could not be added without touching `services/wizard.py`. Deferring
provisioning loses no safety, because its parity requirement is "exact".

---

## 12. Standards, enforcement and the final 9b checks

- `backend-layered-architecture.md`:
  - delete the "Thin-command variant" paragraph;
  - replace the "Until WS8b replaces …" sentence: a provider implements
    `CallPolicyRepository` and `LineProvisioningRepository` and proves it with
    the behaviour suite;
  - add a short "Call-policy contract" section covering aspects, handles, the
    failure contract and the concurrency limit.
- **Guard test**, in `tests/test_architecture.py`, with its own fixture
  self-test: `services/parental_controls.py` and `services/wizard.py` contain
  no string literal starting `tc:`, `account:`, `vm:` or `sys:busy`, no
  `stun.`, and no import of `to_reference_hhmm`.
- `ProviderAdapter` and `BoundProvider` **stay provisional** until a second
  adapter exists (PM). The parent's contracts table is unchanged.
- `timezone-strategy.md`: the conversion's new path. The rule itself is
  unchanged.

**P10's exact 9b checks** (each one recorded in the trace):
1. `ParentalControlsProviderRepository` and `WizardProviderRepository` are
   absent from `app/`.
2. The guard test passes and its self-test fails on the fixture.
3. The behaviour suite passes for `voipms-dedicated`, `voipms-shared` (smoke
   subset) and `memory`, with no xfail other than an "accepted quirk" the
   owner declined.
4. The parity tests pass: v0 hashes intact, and every changed scenario cites
   ids that exist.
5. `test_shared_tenancy_isolation.py` has had no edits since the 8b base
   commit (`git diff --exit-code <base> -- <file>`).
6. The standards doc no longer contains "Thin-command".
7. The full backend and frontend gate is green.

---

## 13. Non-goals

- No second provider. The memory adapter exists only in tests.
- No inbound call-decision endpoint.
- No UI or copy change.
- No API schema change.
- No column rename or handle-format change.
- No unified balance read.
- No real fees in `PurchaseRequest`.
- No change to the diagnostics API.
- No concurrency lock (§6).

---

## 14. Kept small on purpose

| Idea | Why not now |
|---|---|
| `apply(previous, desired)` with plan diffing | That is constraint 1's failure mode. Aspects plus `reconcile` are simpler |
| Make-before-break TC rebuild | It needs a persisted "retired refs" set, and there is no column for it. Retry, sync and D18 cover recovery |
| In-place TC or filter update | Unverified provider behaviour (§15). It is the best follow-up: TC ids would stay stable and the contact refresh would go away |
| Lease, advisory lock or `FOR UPDATE` | §6. The lease did not work as drafted, it costs a migration, and the race is rare |
| `decide` in `app/` | No production caller yet |
| `ensure_voicemail` | Forbidden by constraint 4 |
| Shared-tenancy behaviour for every scenario | The isolation suite already covers scoping |
| Renames | They need expand/contract |

---

## 15. Open live checks (none blocks the refactor)

1. Whether a filter routed to a deleted TC fails the call. This sets how
   urgent D3 and D5 are.
2. Whether `setTimeCondition` with an id updates in place. If it does, the
   §14 follow-up becomes possible.
3. Whether a post-purchase `setSubAccount` without `max_expiry` resets it.
4. Whether a TC's end minute is inclusive. Only the oracle's boundary
   handling depends on this.

D16 no longer needs a live check, because absence is verified by a read
whatever status the provider returns. Any live check must be read-only, and must never touch objects HowdyBox
did not create.
