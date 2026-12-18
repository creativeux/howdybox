# Spec — Intent-Level Provider Contracts (WS8b-1)

**Status**: Version 2, 2026-12-17. Re-drafted after the re-evaluation in
[`respec-2026-12-17.md`](respec-2026-12-17.md). The owner chose **Path A**:
the call-policy half (8b-1) plus the cheap call-time enablers (A1–A4), and
accepted every recommendation. Version 1 (2026-11-30, against `58f2baf`) is in
git history.

**Scope**: Version 1 had two halves. This version covers only the call-policy
half. The provisioning half (`WizardProviderRepository` →
`LineProvisioningRepository`) is **8b-2**. It is out of scope here and must
be redrafted from today's wizard and `E911Service` before it is built
(re-evaluation §1.5).

**Parent**: `specs/2026-07-11_feature_openCoreManagedService/spec.md`, section
"WS8b".

**Base**: `origin/main` at `99b76a2` or later. The parity baseline stamps the
SHA it was recorded at.

> **The rule** (parent WS8): contracts state intent in HowdyBox terms, and
> adapters own mechanism. Nothing outside a provider's package names that
> provider's objects, parameters, identifier formats, limits or quirks.

---

## 0. Constraint coverage

| # | Constraint (short) | Met in | How |
|---|---|---|---|
| 1 | Convergent `apply` **and** an explicit `reconcile` | §3.3, §3.4, §5 | `apply(desired, current, change)` re-asserts the **named aspects** whether or not their value changed, so same-value re-saves still send what they send today. `reconcile` rebuilds everything; enable, disable and sync use it. There is no `previous` argument, so nothing is skipped because it looked unchanged |
| 2 | Parity against recorded sequences, plus a reviewed deviation list | §8 | A frozen **v0** baseline is recorded on today's code before any refactor. It is driven over HTTP against the devtools VoIP.ms mock in both tenancies, with one proven failure path per operation. It records calls **and** stored state, and a hash test keeps v0 frozen |
| 3 | The policy carries the label, bare-digit numbers and the line's identity; the spec says where the line handle persists | §2.1, §2.3 | `PolicyContact.label`, numbers as `normalize_phone_number` stored them, and `CallPolicy.line_ref` (stored in `parental_controls.sub_account_id`, no migration) |
| 4 | Enable must not reorder side effects | §3.2, §5 | `attach_line` resolves the line **then** the voicemail box, in today's order, in one adapter call |
| 5 | Failure semantics per operation; an authoritative handle set on failure | §4 | `desired` stays in memory until the provider work succeeds. On failure only `e.handles` for existing rows are committed |
| 6 | Concurrency: a lock or an accepted limit | §6 | **Accepted limit** |
| 7 | The test strategy is a restructure | §9.1 | Client assertions move to adapter tests; service tests use a recording double; a behaviour suite drives HTTP over both adapters |
| 8 | The fake has an observable | §3.7, §9 | `decide(policy, caller, at)` lives in `app/` and is the observable for the memory adapter. A routing oracle over the mock checks VoIP.ms. Both are held to the same assertions |
| 9 | Provisioning: typed requests and recorded sequences | — | **Deferred to 8b-2** (owner decision, Path A) |
| 10 | Limits surface as domain errors before any write | §3.5 | **Met with nothing to check.** Since overnight hours (`17c62d8`), VoIP.ms can represent every policy the API accepts, and the API already refuses `start == end` with a 422. `check` and `PolicyNotRepresentableError` are dropped. They come back when a provider has a real limit |

---

## 1. Shape of the change

```
Today                                          After 8b-1
ParentalControlsService                        ParentalControlsService
  builds tc:/account:/vm:/sys:busy               builds a CallPolicy via policy_for()
  builds TC names, chain, reference ranges       attach_line / apply / reconcile
  calls filter/TC/routing commands               commits desired + returned handles
        │                                               │
ParentalControlsProviderRepository (ABC)       CallPolicyRepository (ABC)
VoipMsParentalControlsRepository               VoipMsCallPolicyRepository
  thin commands                                  plan() + choreography
                                                   └─ VoipMsPolicyCommands (today's
                                                      commands; WS6/WS7 code unchanged)
diagnostics._is_in_active_window               app/call_decision.py
                                                 in_ringing_hours() + decide()
```

New application files:

- `app/models/call_policy.py`: domain types and errors (§2).
- `app/call_decision.py`: the pure `in_ringing_hours` and `decide` (§3.7).
- `app/services/call_policy.py`: `CallPolicyService.policy_for` (§3.8).
- `app/repositories/voipms/call_policy.py`: the adapter.
- `app/repositories/voipms/reference_clock.py`: `to_reference_ranges`,
  `WeeklyRange`, `Weekday` and `VOIPMS_REFERENCE_TZ`, moved out of core.
  `resolve_zone` stays in `app/schedule_timezone.py`.

New test files:

- `tests/parity/`
- `tests/behaviour/`
- `tests/fakes/memory_provider.py`
- `tests/voipms_routing_oracle.py`
- `tests/test_call_decision.py`

---

## 2. Domain model

### 2.1 Call policy (`app/models/call_policy.py`)

These are frozen dataclasses: domain values, not API models. The service
builds them from database rows through `policy_for` (§3.8) and keeps them
**in memory**. A policy is never stored as a whole.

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
    start: time        # line-local wall clock
    end: time          # end <= start: overnight (ends the next morning);
                       # start == end is refused by the API (422)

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

**The meaning of a policy.** This is the routing model as shipped. "Held"
means the after-hours action: voicemail or busy.

| Caller | Controls off | On, no windows | On, with windows |
|---|---|---|---|
| Emergency contact | ring | ring | ring |
| Allowed contact | ring | ring | ring in hours, else held |
| Unknown, allow-all on | ring | ring | ring in hours, else held |
| Unknown, allow-all off | ring | held | held |
| Withheld or anonymous caller ID | as unknown | as unknown | as unknown |

**In hours.** The line's local time falls in a window whose kind covers the
day the window **started** on.

- A weekday window starts Mon–Fri. A weekend window starts Sat–Sun.
- An overnight window (end ≤ start) runs from its start to its end the next
  morning. The night belongs to the day it started on, so a Friday-night
  weekday window covers Saturday morning.
- A window is half-open: `start <= t < end`. The start minute is inside it
  and the end minute is not. This is today's
  `_is_in_active_window` rule, kept unchanged.
- A day no window covers is out of hours.
- **Known one-minute difference.** VoIP.ms reads a pushed range's end
  minute as inside (verified live 2026-12-07), so a VoIP.ms line rings
  through the end minute as well. The exception is an end that falls on
  reference-clock midnight: it is pushed as 23:59, so VoIP.ms ends exactly
  at midnight and agrees with `decide`. The difference is observed and kept
  (§8.4). The oracle models VoIP.ms as it is, and the behaviour scenarios
  stay off end minutes.

**Matching.** A caller matches a contact when the last 10 digits of both
are equal. The numbering plan is NANP only, and the spec says so. Caller
IDs shorter than 10 digits never match, and neither do withheld or
anonymous ones (`caller=None`).

### 2.2 Handles

```python
@dataclass(frozen=True)
class PolicyHandles:
    contacts: Mapping[uuid.UUID, str]      # contact id -> provider_ref ("" = none)
    windows: Mapping[ScheduleType, str]    # window kind -> provider_ref ("" = none)
```

Handles are opaque strings that the adapter owns. VoIP.ms uses filter ids
and time-condition ids. An adapter whose capabilities say
`stores_rules=False` returns `""` for every key (§3.9).

**Key rule.** `current` has a key for every contact row and window row that
**exists**, holding its stored ref, which may be `""`. Contacts and windows
the operation is adding appear in `desired` but have no key in `current`.

**Contact handles are stable.** VoIP.ms updates a filter in place, so a
contact's handle changes only when the provider no longer has the filter
(`invalid_filter` → create). Window handles still change on every rebuild:
time conditions are deleted and created again.

### 2.3 Where handles persist (no migration)

| Handle | Column | Notes |
|---|---|---|
| Line (`line_ref`) | `parental_controls.sub_account_id` | Already holds the sub-account **name**. The attribute keeps its name; renaming it is deferred to the `provider_ref` *contract* release, because Railway rolls |
| Voicemail (`voicemail_ref`) | `parental_controls.voicemail_id` | Provider-allocated (WS6) |
| Contact rule | `allowed_contact.provider_ref` | The WS8a expand mapping and mirror listener are unchanged |
| Window rule | `phone_schedule.provider_ref` | Same. `OwnedProviderRefs.time_conditions` keeps reading it |

The DB repository gains `store_handles(did, handles)`. It writes refs onto
existing rows only. A key whose row does not exist and is not in `desired`
(for example a removed contact) is silently ignored; any other key it cannot
place is logged. `update_contact_filtering_id` and `update_schedule_tc_id`
become its private helpers.

### 2.4 Errors (`app/models/call_policy.py`)

```python
class PolicyApplyError(Exception):
    handles: PolicyHandles     # full authoritative set (§4.1), never a delta
    orphans: tuple[str, ...]   # refs that may exist with no row to hold them
    cause: Exception           # the original exception, re-raised by the service
```

There is no `PolicyNotRepresentableError` (§0 #10). The request model
still refuses `start == end` first (422). The service's backstop becomes a
plain `start == end` check that raises `EmptyWindowError`, because the guard
test bans its old route through `to_reference_ranges`.

`LineAttachment`, `PolicyAspect` and `PolicyChange` (§3.1) also live in this
module. `protocols.py` imports them.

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
    HOURS = "hours"                  # windows, timezone, after-hours action
    INTERNATIONAL = "international"  # international dialling lock

@dataclass(frozen=True)
class PolicyChange:
    aspects: frozenset[PolicyAspect] = frozenset()
    contacts: frozenset[uuid.UUID] = frozenset()
```

There is no `ENABLED` aspect: turning controls on or off is a `reconcile` of
the new state (§3.4). `close()` is not on the ABC, because the
`BoundProvider` owns the client. `ParentalControlsService.close()` (which
`RemediationService` calls) keeps its name and closes the `BoundProvider`
the service was given.

### 3.2 `attach_line` (constraint 4)

`attach_line` makes no write before step 1 and keeps today's order.

1. **Resolve the line** (today's `resolve_sub_account`). A line that cannot
   be found raises today's `ValueError`, which surfaces as an unmapped 500.
   This is observed and left unchanged (§8.4).
2. **Pick the voicemail box.**
   - If `requested_voicemail` is given, it must be in the household's own
     listing; otherwise `attach_line` raises `UnknownVoicemailError`.
   - Otherwise, if `recorded_voicemail` is given, it is used with no
     provider call. `""` and `None` both mean "none recorded".
   - Otherwise it lists the boxes and acts on the count:
     - **0 boxes:** create one. The adapter owns mailbox `101`, the name
       "HowdyBox Voicemail" and password generation, following the WS6
       allocation rule.
     - **1 box:** use it.
     - **More than 1:** raise `MultipleVoicemailsError`.

For the rest of the request, the repository object keeps the sub-account
config it read in step 1. The `INTERNATIONAL` write uses that config, so
enable sends no extra `getSubAccounts`.

### 3.3 `apply`: convergent and scoped by aspect

`apply` makes the provider hold `desired` for every aspect in
`change.aspects` and every contact in `change.contacts`.

- It works from `current` and does no diffing.
- Aspects it is not given make no provider call.
- It returns the full new set of handles.

**Self-heal.** Controls are on, `desired` has windows, and the **entry**
window's handle is empty (for example after an earlier failure). In that
case `ADMISSION` (today) and contact changes (**D18**) also run `HOURS`.
Today, contact operations instead fall back to `account:`, so the contact
rings at all hours. `INTERNATIONAL` never triggers it, and neither does an
empty handle on a non-entry window.

### 3.4 `reconcile`: full rebuild

`reconcile` brings the whole line to `desired`.

- **On:** every aspect and every contact.
- **Off:** routing, contacts and windows only. It never touches
  `INTERNATIONAL`, as disable does not today (§3.6).

It is used by:

- enable (`desired.enabled=True`), both first enable and re-enable;
- disable (`desired.enabled=False`);
- sync (`sync_config`). For a line that is off, the service keeps today's
  early return, so sync makes no provider call;
- recovery: after any failure, sync converges the line from its stored
  handles.

### 3.5 Representability

Removed (§0 #10). If an adapter ever has a limit, a pure `check` comes back
as a separate change with its own error type and tests.

### 3.6 VoIP.ms realisation (adapter-internal, `voipms/call_policy.py`)

`plan(policy, window_refs) -> VoipMsPlan` is pure, and it is the **only**
place a routing string is built. `window_refs` maps each window kind to its
TC id: the stored handles, or the ids just created during a rebuild. The
entry TC is the weekday one when both windows exist, otherwise the only
one.

| Plan item | Rule (today's code) |
|---|---|
| Held target | `sys:busy` if BUSY, else `vm:<voicemail>` |
| Number routing | Off → `account:<line>`. On and allow-all off → held target, with or without windows. On and allow-all on → `tc:<entry>` with windows, else `account:<line>`. **Empty entry ref** → as with no windows (pinned) |
| TCs (on, with windows) | One TC per window, named `HB{wd\|we}_<did>`[:15]. Match → `account:<line>`. Ranges come from `to_reference_ranges` (the reference clock; an overnight window splits into an evening range and a next-day morning range **in its own kind's TC**, even where the morning lands on the other kind's day). With one window, nomatch is the held target. With two, the weekend nomatch is the held target and the weekday nomatch is `tc:<weekend>` |
| Contact rule | Emergency, or controls off → `account:<line>`. Otherwise `tc:<entry>` with a non-empty entry ref, else `account:<line>`. The note is the label, and the callerid is the number |

Each aspect sends the following calls, in **today's order** unless a
deviation id says otherwise.

**Contacts in `change.contacts`**, whether controls are on or off, in DB
order:

| Case | Calls |
|---|---|
| A new contact | Create (`setCallerIDFiltering`), with WS7 confirmation and `used_filter` reuse |
| An existing contact with a handle | Route in place (`setCallerIDFiltering filter=<id>`). `invalid_filter` → create |
| An existing contact with no handle | Create |
| A removed contact | Delete (`delCallerIDFiltering`), with the D16 read-back |

**`ADMISSION`:**

| State | Calls |
|---|---|
| On, entry ref present or no windows | `setDIDRouting` |
| On, windows with an empty entry ref | `HOURS` instead (today's self-heal) |
| Off | `setDIDRouting account:<line>` (only the failed re-enable restore uses it until P7; the service sends allow-all while off to the database only) |

**`HOURS`:**

| State | Calls, in order |
|---|---|
| On, with windows | 1. For each desired kind (weekend first, then weekday): delete its handle, create the TC. 2. `setDIDRouting`. 3. Route every contact (see the contacts table above). 4. Delete the handles of kinds no longer desired |
| On, no windows | 1. `setDIDRouting`. 2. Route every contact. 3. Delete the window handles |
| Off | Delete the handles of kinds no longer desired (today's remove-schedules while off). No other call (**D4**: today, saving schedules while off creates TCs that nothing uses) |

This is today's sequence for schedules, after-hours, timezone and
remove-schedules. Saving schedules while on **deletes before routing**, so
the number briefly names a deleted TC. That stays as it is (§14).

**`INTERNATIONAL`**, whether controls are on or off:

1. `getSubAccounts account=<line>`. This is skipped if `attach_line` already
   read the config.
2. `setSubAccount`. A same-value re-save sends it again, as today.

**`reconcile`, on.** First enable, re-enable and sync all follow one
sequence:

1. the `HOURS` (on) sequence;
2. `INTERNATIONAL`;
3. any contact still without a handle: create.

Step 3 is today's trailing loop. It creates with `account:<line>`, whatever
the contact or the hours, and only fires when routing a contact created
nothing.

- A first enable with no windows and no contacts sends `setDIDRouting` then
  `setSubAccount`, as today.
- Sync gains step 2 (**D7**).

**`reconcile`, off.**

1. `setDIDRouting account:<line>`.
2. If any window handle is non-empty, route **every** contact to
   `account:<line>`, emergency contacts included. A contact with no handle
   gets a filter created.
3. Delete every window handle and return `""` (**D8**; today the stored
   ids are kept).

No `INTERNATIONAL` call is made.

**Deletes.**

- If a delete's outcome is still indeterminate after its WS7 retry, the
  handle **keeps its old ref**.
- If a filter delete fails definitely, the adapter re-reads
  `getCallerIDFiltering did=<did>`. If the id is gone, the delete counts as
  done (**D16**). Otherwise the error stands. This does not depend on the
  status the provider returns (the mock says `invalid_filtering`).

**Interim mapping (P4 until P6/P7).** P4 must reproduce v0 exactly, but
three behaviours of today's code cannot be expressed through the contract.
So the service uses an interim mapping, each part named after the deviation
that removes it:

| Behaviour | Interim at P4 | Removed by |
|---|---|---|
| Sync sends no international lock | `sync_config` = `apply({HOURS}, contacts=all)` | **D7** (P7): `sync_config` = `reconcile` |
| A failed re-enable only re-routes the number | Restore = `apply(D off, H, {ADMISSION})`, with the resolved line | **D10** (P7): restore = `reconcile(off)` |
| Re-enable uses the stored line; only the restore uses the resolved one | `desired.line_ref` = the stored line | **D11** (P6): the resolved line throughout |

A failed first enable keeps today's rollback until D10: no early commit and
no restore.
- `delTimeCondition` already tolerates a missing condition.

### 3.7 `decide` and the ringing-hours rule (`app/call_decision.py`)

These two pure functions move into `app/`, so that a call-time adapter built
outside this repository can use them (A1):

```python
class CallOutcome(StrEnum):
    RING = "ring"
    VOICEMAIL = "voicemail"
    BUSY = "busy"

def in_ringing_hours(windows: Sequence[PolicyWindow], tz_name: str,
                     at: datetime) -> bool: ...
def decide(policy: CallPolicy, caller: str | None, at: datetime) -> CallOutcome: ...
```

- **`in_ringing_hours`** is today's
  `services/diagnostics.py::_is_in_active_window`, moved and typed on
  `PolicyWindow` with its behaviour unchanged:
  - half-open windows, compared at the full time of day;
  - no windows means always in hours;
  - `at` is required. An aware `at` is converted to the line's zone, and
    a naive one is read as the line's wall clock (today's behaviour). The
    diagnostics service keeps `_is_in_active_window` as a wrapper with its
    optional `now` and its clock read, so the diagnostic does not change.

  The diagnostics service calls it from its new home, so the diagnostic and
  the decision share one rule. `test_diagnostics_repository.py`'s boundary
  tests stay as they are.
- **`decide`** implements the §2.1 table.
  - `at` must carry a timezone, and is converted to `policy.timezone`
    (`resolve_zone`). It does not use the VoIP.ms reference zone, except
    as `resolve_zone`'s fallback for a blank or unknown line zone (US
    Eastern), the same fallback the diagnostic and the push use.
  - `caller=None` means withheld.
- **Both are pure:** no I/O, no clock reads. The caller passes `at`.
- **The table test** (`tests/test_call_decision.py`) pins every §2.1 cell,
  plus the following:
  - overnight windows: the evening part, the morning tail, and Fri→Sat
    and Sun→Mon;
  - the start and end minutes (half-open);
  - matching on the last 10 digits;
  - short, withheld and anonymous caller IDs;
  - Denver, Phoenix and Honolulu on pinned dates.
- **The table test lands before the memory adapter** (P2).
- **Status:** internal and provisional, like the adapter contracts. It is
  promised to extensions only if the adapter contracts are (Path B, owner
  Q6).

### 3.8 `policy_for` (`app/services/call_policy.py`)

```python
class CallPolicyService:
    def policy_for(self, provider_account_id: uuid.UUID, did: str) -> CallPolicy | None
```

- **One builder.** The single place a `CallPolicy` is built from rows.
  `ParentalControlsService` uses it for `desired` (a private `with_…`
  helper derives the changed policy), and so can a call-time webhook.
- **Database only.** It never opens provider access and never calls a
  provider.
- **Scoped like `get_provider`.** Let `pa` be the `provider_account` row
  and `phone` the row for `did` owned by `pa.account_id`. A policy is
  returned only if one of these holds:
  - `phone.provider_account_id == pa.id`;
  - `phone.provider_account_id` is null **and** `pa` is that account's
    row for `settings.provider`. This is the legacy fallback
    `app.dependencies.get_provider` uses.

  So another household's number, or a number linked to another of the same
  household's provider accounts, returns `None`. A call-time adapter
  resolves `provider_account_id` from the webhook's verified signature,
  never from the number alone, so tenancy scoping (R11) cannot be bypassed.
- **`None` result.** No controls row, or a number outside the scope. For a
  call-time adapter, `None` means ring.
- **Budget.** At most five indexed queries (provider account, phone,
  controls, contacts, schedules) and no N+1. A test asserts the query
  count, so a call-time decision stays well under the provider's webhook
  timeout.
- **Logging.** Contact numbers stay in memory only and are never logged
  (compliance-awareness).

### 3.9 Capabilities (A3, A4)

`ProviderCapabilities` gains two fields. Each has a default, so the VoIP.ms
adapter is unchanged:

```python
@dataclass(frozen=True)
class ProviderCapabilities:
    account_snapshot: bool
    shared_tenancy: bool
    stores_rules: bool = True         # provider holds rules (filters, TCs)
    registration_tuning: bool = True  # RemediationRepository is available
```

**`stores_rules=False`.** The adapter decides calls as they arrive.

- `attach_line` points the number at the adapter's decision endpoint.
- `apply` and `reconcile` only confirm that, and return `""` for every key.
- The service skips `store_handles` and orphan logging. No core code may
  read an empty `provider_ref` on such a line as degraded.
- **Fallback when unreachable** (owner decision Q2, 2026-12-17): the adapter
  must set the provider's fallback to **ring the line**. The contract
  docstring and the standards doc state this.
  - "Unreachable" covers a connection failure, a timeout and any 5xx or
    malformed answer from the decision endpoint.
  - The trade-off, accepted: during an outage the household's rules stop
    applying, and the parent is not told at that moment.

**`registration_tuning=False`.** `BoundProvider.remediation()` becomes a
concrete method, like `account_snapshot()`. It raises
`CapabilityUnavailableError` (→ 409, existing handler) before any provider
call. `_remediation_repository()` is the new abstract builder.

The memory adapter sets `stores_rules=False`, `registration_tuning=False`
and `account_snapshot=False`. Each flag is tested on it.

---

## 4. Failure contract (constraint 5)

### 4.1 What the adapter guarantees

Once its first provider write has been sent, `apply` and `reconcile` turn
**every** exception into `PolicyApplyError`, with `cause` set to the
original. That includes provider errors, `ProviderWriteUnconfirmedError`,
and the `ValueError` from a sub-account lookup inside `INTERNATIONAL`.
Exceptions raised before the first write propagate unwrapped.

- `handles` contains every key of `current`, each set to the ref that exists
  now:
  - the old ref, if the object was untouched, routed in place, or left by
    an indeterminate delete;
  - `""` if the object was destroyed;
  - the new ref, if it was re-created.
- Keys that are not in `current` never appear in `handles`. The adapter
  deletes whatever it created for them, as a best effort. If that fails, or
  the create's outcome is unknown, the ref (when known) goes into `orphans`.

### 4.2 What the service does

```
P, H = policy_for(...) + stored handles       # nothing written yet
D    = desired(P, request)                    # in memory; domain validation
try:
    H2 = await call_policy.apply(D, H, change)   # or reconcile
except PolicyApplyError as e:
    session.rollback()
    if stores_rules: store_handles(e.handles); commit   # existing rows only
    log e.orphans (did + ref only)
    raise e.cause                             # same HTTP mapping as today
write D (+ H2 if stores_rules); commit        # one commit on success
```

**Add contact.** The contact's uuid is generated in memory. A
`contact_exists(did, number)` query checks for a duplicate before `apply`
and raises `DuplicateContactError`, as today. The row is inserted, with its
handle, only on success. The unique constraint stays as a backstop.

**Enable**, from P7 (until then, see the interim mapping in §3.6), writes
before the provider work, deliberately (**D10**):

1. `attach_line` runs.
2. The row is inserted (first enable) or updated (re-enable) with
   `enabled=False`, the line and the voicemail box, and **committed**.
3. `reconcile(enabled)` runs.
4. On success, `enabled=True` and the handles are committed.
5. On failure:
   - Store the handles.
   - Call `reconcile(D with enabled=False, e.handles)` as a best effort, so
     the line **rings for everyone again**. Today a failed re-enable
     already re-routes the number. A failed first enable leaves no row, and
     the retry creates another mailbox.
   - If that also fails, log it. The parent's next enable converges the
     line.
   - Store the handles again, commit, and raise the original cause.

### 4.3 Per operation

| Operation | Calls | Stored policy after failure | Handles stored after failure | Line in the meantime | Retry |
|---|---|---|---|---|---|
| **Enable** (first or re-) | `attach_line` + `reconcile` | If `attach_line` failed: as before the request (no row on a first enable). If `reconcile` failed: the row shows off and holds the line and box (D10) | Authoritative | Routed back to ringing (best effort) | Enable again; the recorded box is reused |
| **Disable** | `reconcile` (off) | Shows on | Windows: `""` where deleted. Contacts: unchanged (routed in place), or a new id where a filter was created | The number may already ring for everyone, which is what was asked | Disable again |
| **Add contact** | `apply` contacts {new} | No row | None. An unconfirmed create is a possible orphan; a re-add adopts it through `used_filter` only | The contact is treated as unknown | Add again |
| **Set emergency** | `apply` contacts {id} | Previous flag | Unchanged, or the new id after `invalid_filter` | Old or new routing | Toggle again |
| **Remove contact** | `apply` contacts {id} | Row kept | `""` if deleted (D16); the old ref if the outcome is unknown | — | Remove again |
| **Schedules** (on) | `apply` {HOURS} | Previous windows; a newly added kind's row is not written | Each existing kind is authoritative; a new kind is compensated or becomes an orphan | The number may name a deleted TC until a retry (as today; §14) | Save again; D18 self-heals |
| **Schedules** (off) | `apply` {HOURS}: no call (D4) | — | — | — | — |
| **Remove schedules** | `apply` {HOURS} | Rows kept | Windows: `""` where deleted | Routed before any delete | Remove again |
| **After-hours action** | On: `apply` {HOURS}, with or without windows. Off: database only | Previous action | As schedules | As schedules | Resend |
| **Timezone** | On: `apply` {HOURS}. Off: database only | Previous zone | As schedules | As schedules | Resend |
| **International lock** | `apply` {INTERNATIONAL} | Previous flag | None | Old or new lock | Resend |
| **Allow-all** | On: `apply` {ADMISSION}. Off: database only | Previous flag | As schedules if it self-healed | Old or new routing | Resend |
| **Sync** | `reconcile` (on); a line that is off returns early | Unchanged | Authoritative | Partly rebuilt | Sync again. `RemediationService` already turns `ProviderLookupError` into a failed result, and `ProviderWriteUnconfirmedError` keeps its app-level 503 |

---

## 5. Service mapping (`ParentalControlsService`)

| Method | `desired` | Calls |
|---|---|---|
| `enable_controls` | `attach_line` result, `enabled=True` | `reconcile` (§4.2 enable path) |
| `disable_controls` | `enabled=False` | `reconcile` |
| `add_contact` / `set_contact_emergency` / `remove_contact` | ± contact | `apply(contacts={id})` |
| `set_schedules` | upserted windows (omitted kinds are kept, as today) | `apply({HOURS})` |
| `remove_schedules` | no windows | `apply({HOURS})` |
| `set_after_hours_action` | action | `apply({HOURS})` if on |
| `set_timezone` | zone | `apply({HOURS})` if on |
| `set_lock_international` | flag | `apply({INTERNATIONAL})` |
| `set_allow_all_callers` | flag | `apply({ADMISSION})` if on |
| `sync_config` | stored (off → return) | `reconcile` (P4–P6: `apply({HOURS}, contacts=all)`, §3.6 interim) |

---

## 6. Concurrency (constraint 6): accepted limit

**Decision: an accepted limit, with no lock in 8b.** Review showed that the
version-1 lease does not work as written:

- The DB repository flushes inside the request transaction.
- PostgreSQL makes request B wait, then proceed.
- SQLite fails with "database is locked" (a 500) instead of a 409.

A lock would also cost a migration, for a race that is rare: one household,
changes made through the UI, and mutations that are not retried
automatically.

**Failure mode.** Two overlapping changes to one line read the same
handles. The results can be:

- double deletes, which are tolerated (D16, `delTimeCondition`);
- TCs created by the losing request with no stored handle (orphans);
- contact rules or the number briefly pointing at a deleted TC.

The last commit's handles win. The next schedule save or sync converges the
line, but does not remove orphans. Two concurrent **first** enables can
create two mailboxes; the second insert fails with today's 500. Contact
filters update in place now, so overlapping contact changes no longer
orphan filters.

**What a future fix needs:**

- a claim committed in its own short transaction on a separate session,
  before any provider call;
- a lock-wait timeout mapped to 409 on both databases;
- a two-session test on a file-backed SQLite database;
- an orphan sweep (TCs named `HB*_<did>` with no stored handle), if orphans
  are ever observed.

---

## 7. Provisioning contract

**Deferred to 8b-2** (owner decision, 2026-12-17). `WizardProviderRepository`
keeps its current shape, including its `**params` methods, until then.
Before 8b-2 is built, its section must be redrafted from today's code. That
means:

- `find_did`, `find_sub_account` and `sub_account_has`;
- the `pending_*` markers and the order settle window;
- the background caller-ID save;
- `E911Service` serving Settings;
- the typed parameter bags;
- STUN in `services/phones.py`;
- the Path B items A5–A8 if the owner chooses them.

**Binding on 8b-2 and Path B** (owner decision, 2026-12-17): a provider
without hosted voicemail offers **busy only** as the after-hours action.
- A line that already uses voicemail keeps it while it stays on VoIP.ms.
- Moving a line to such a provider asks the parent to choose again.
- Recording and storing messages in HowdyBox is a separate future feature.

See re-evaluation §1.5 and §2.

---

## 8. Parity method (constraint 2)

### 8.1 Harness (test-only; lands before any refactor)

**Fake account.** The devtools mock: `app/devtools/provider_mocks/voipms/`
(`world.py`, `handlers.py`, `FaultEngine` in `faults.py`). It already
records calls and filter notes, supports `apply`, `times` and `after` on
faults with a `fired` counter, and handles `invalid_filter` and
`invalid_timecondition`. P1 adds:

- **`used_filter` on create:** `setCallerIDFiltering` without a filter id
  returns `used_filter` when a filter for the same callerid and DID exists.
  Today's code reaches it on add-contact, and on re-enable and sync for
  contacts with an empty ref.
- **A teardown check** that every armed fault fired **exactly** `times`
  times (`fired == times`). A fault that fired fewer times fails the test.
- **Pinned behaviour,** each with a mock test:
  - an in-place filter update changes only `routing`;
  - `delTimeCondition` with an unknown id succeeds;
  - sub-accounts keep `lock_international`.
- **A pinned clock.** HTTP-driven scenarios cannot pass `on_date`, and
  `reference_offset_minutes` reads `datetime.now`. A `frozen_clock(at)`
  fixture therefore monkeypatches the `datetime` name in
  `app.schedule_timezone` (and in `app.services.diagnostics` until P2) with
  a subclass whose `now()` returns `at`. No new dependency is added.

**Environments.** The tenancy wiring lives inside
`tests/test_shared_tenancy_isolation.py` (`_env`, `_world`, the autouse
`_key`, and the `shared_env`/`dedicated_env` fixtures). Its `_seed` creates
controls that are already on, which would turn a first enable into a 409.

- Scenarios **import** the wiring helpers from that module, without editing
  it.
- They seed through their own `seed_*` functions, not `_seed`.
- R11 ("unedited") holds as long as nobody refactors that module. If it
  ever must change, the wiring is copied into `tests/parity/` first.

**Driver.** Scenarios drive HTTP through `TestClient`, so they survive any
internal refactor.

**Recorded per scenario:**

- the calls;
- the response status and body;
- the stored state afterwards: controls fields, and contacts and windows
  with their `provider_ref`;
- the household's world objects: number routing, filters with notes, TCs
  with their raw `;`-joined ranges, mailboxes, and sub-accounts with their
  lock state.

**Normalisation.**

- World ids become symbolic names in first-seen order (`<id#1>`, `<id#2>`;
  the kind shows in the `tc:` prefix and the field names).
- Generated passwords, random mailboxes and timestamps become `<random>` or
  `<ts>`.
- Zones are pinned with dates.

**Storage.**

- `tests/parity/baseline/v0/` is **frozen**. `tests/parity/v0.sha256` holds
  a hash per file plus the base SHA (`99b76a2` or later). A test fails if
  any v0 file changes, is added or is removed.
- `tests/parity/baseline/current/` is the working baseline.
- `REGENERATE_PARITY=D<n>` rewrites `current/` and stamps `D<n>` on **every**
  scenario it changed. It refuses an id that is not in
  `tests/parity/deviations.py`.

### 8.2 Scenarios (both tenancies unless noted)

Each failure is injected at a call that **fires on today's code**, and P1
proves it with the teardown check. Each row's setup states:

- the seeded state;
- the fault's **effect**: a definite status, an applied-then-dropped
  answer, or a dropped answer with nothing applied;
- its `after=` value. Faults match by method only, so "second" and
  "weekday" are encoded as `after=`.

Where a retry or read-back is meant to be defeated, the row says how many
firings it expects:

- **Add contact.** A definite status, and three indeterminate runs:
  - `apply`, `times=1`: the read-back adopts the filter;
  - `apply=False`, `times=2`: the second firing defeats the single retry,
    giving 503 unconfirmed;
  - an existing filter: `used_filter`.
- **Remove contact.** A dropped answer with nothing applied, `times=2`.
  Plus **D16**: a stale ref (the filter is already gone), or applied then
  dropped. Today the retry fails with `invalid_filtering`.

| Operation | Happy paths | Failure injected at (seed) |
|---|---|---|
| enable | first (auto box, one box, explicit box); re-enable with two windows and contacts; re-enable with an explicit box | first: `setSubAccount`; re-enable: weekday `setTimeCondition` |
| disable | two windows and two contacts | second `delTimeCondition` |
| add contact | normal; emergency; while off; an existing filter (`used_filter`) | `setCallerIDFiltering`: definite; applied+dropped `times=1`; not-applied+dropped `times=2` |
| set emergency | to true; same-value re-save; a stale handle (`invalid_filter`) | the in-place `setCallerIDFiltering` |
| remove contact | with a ref; without; a stale ref (D16) | `delCallerIDFiltering`: not-applied+dropped `times=2`; applied+dropped (D16) |
| schedules | one window; two windows; overnight; while off; adding a second kind | **two windows, on**: second `setTimeCondition` (after its delete) |
| remove schedules | two windows, on; while off | `setDIDRouting` |
| after-hours | on with windows; on without windows | `setDIDRouting` (no windows); weekday `setTimeCondition` (two windows) |
| timezone | Denver with windows; on with no windows; off | first `setTimeCondition` |
| international lock | lock, unlock, same value | `setSubAccount` |
| allow-all | on without windows; on with windows; with windows and an empty entry ref (self-heal) | `setDIDRouting` |
| sync | on with two windows and contacts; off (no-op) | first in-place `setCallerIDFiltering` |
| empty window (`start == end`) | schedules | — (asserts a 422 and zero writes) |

### 8.3 The check

- Every scenario must equal its `current/` file.
- Where `current/` differs from `v0/`, the scenario's `deviations` list must
  be non-empty and every id in it must be listed.
- The review artefact is the `current/` diff in the PR that cites the id.
- Adding or editing a deviation entry needs a line in `README.md`.

### 8.4 Deviation list

**Owner approvals.** The owner approved D7 and D10 on 2026-12-17. The
remaining ids need no owner approval. Until a deviation's step lands, the
behaviour suite marks the affected cases
`xfail(strict=True, reason="D<n>")`.

| Id | Operation(s) | Today | After 8b-1 | What the parent notices | Step |
|---|---|---|---|---|---|
| D4 | schedules | When on, each submitted TC is created, then created again by the rebuild. When off, TCs that nothing uses are created | Created once; no call while off | None (fewer provider calls) | P4 |
| D6 | all failure paths | Rollback discards created ids and keeps deleted ones | Authoritative handles are stored (§4) | Retrying after a failed schedule or contact change no longer errors on items that are already gone | P4 |
| D7 | sync | Does not touch the international lock | `reconcile` re-asserts it (+`getSubAccounts`, `setSubAccount`) | A lost lock is restored by a sync, instead of waiting for the parent to save again | P7 |
| D8 | disable | Keeps the deleted TC ids | Stores `""` | None | P4 |
| D10 | enable, failure | A failed **first** enable leaves no row (a WS6 mailbox leak on retry). A failed re-enable re-routes the number only | The row is kept off with the line and box, and `reconcile(off)` routes everything back to ringing | After a failed first setup, controls show **off** and the phone rings as before. Retrying reuses the same box | P7 |
| D11 | re-enable | Routes with the **stored** line. The freshly resolved line is used only for the failure restore and for trailing contact creates | The resolved line is used throughout and stored on success | Normally none. If the line was changed at the provider, calls now go to the current line instead of the old one | P6 |
| D12 | re-enable with an explicit box | The box is validated, but neither routed to nor stored | Routed to and stored on success | The chosen box takes effect | P6 |
| D16 | contact deletes | An unknown filter id is an error | A definite delete error is followed by a read: an absent filter counts as deleted | Removing a contact that is already gone at the provider no longer shows an error | P4 |
| D18 | contact operations while on with windows | An empty entry ref makes the contact route to the line (rings at all hours) | `HOURS` is forced, rebuilding the chain | Hours apply again after an earlier failure | P6 |

These ids were withdrawn and are not reused:

- D1, D2, D3 and D5 shipped before 8b-1;
- D13 and D19 have no trigger since overnight hours;
- D9, D14, D15 and D17 were withdrawn in version 1.

**Observed and deliberately not changed:**

- An unresolvable DID on enable is a 500.
- Saving schedules while on deletes a TC before the number is re-routed
  (§14).
- An overnight window's morning tail stays in its own kind's TC.
- A VoIP.ms line rings through a window's end minute, while `decide` and the
  diagnostic treat that minute as out of hours (§2.1). The exception is an
  end on reference midnight.
- D7 adds `getSubAccounts` and `setSubAccount` to every sync. This is
  accepted, and P7 checks it against the per-call metrics
  (`app.metrics.voipms`).
- Zones whose DST does not track Eastern drift by an hour until the next
  push (CD-006).

---

## 9. Tests (constraints 7 and 8)

### 9.1 A restructure

The router suites mock the services. `test_parental_controls_service.py`
asserts provider behaviour through a mock VoIP.ms client. P5 recounts its
call-assertion sites before it writes its mapping table.

| Suite | After 8b-1 |
|---|---|
| `test_voipms_call_policy.py` (new) | Adapter level: `(desired, current, change)` → exact client calls and returned handles; `plan()` table tests, including the empty-entry rule and overnight ranges; wrapping and compensation on failure. **Receives the client assertions** |
| `test_parental_controls_service.py` | Rewritten against `RecordingCallPolicy`, which records arguments and can raise `PolicyApplyError`. Covers `desired`/`change` per operation, nothing written before success, handles stored on failure, the D10 enable path, the duplicate check, and the `stores_rules=False` skip |
| `test_call_decision.py` (new) | §3.7 table test |
| `test_call_policy_service.py` (new) | `policy_for`: scoping (another account's number → `None`), the query count, and no provider access |
| `test_voipms_parental_controls_repository.py`, `test_provider_write_reliability.py`, `test_provider_scope.py` | Import rename only (`VoipMsPolicyCommands`) |
| Router suites | Wiring only, plus the remediation 409 when `registration_tuning=False` |
| `test_shared_tenancy_isolation.py` | **Unedited at every step** (R11) |

### 9.2 In-memory adapter (`tests/fakes/memory_provider.py`)

`MemoryAdapter` (slug `"memory"`) models a call-time provider. Its
capabilities are `account_snapshot=False`, `shared_tenancy=True`,
`stores_rules=False` and `registration_tuning=False`. A test extension's
`register(app)` registers it through `register_provider`, as an outside
package would (§12 check 7).

`MemoryCallPolicy`:

- `attach_line` returns `line_ref=number`. Its voicemail behaviour is
  configurable.
- `apply` and `reconcile` store nothing and return `""` for every key.
- `fail_next()` raises `PolicyApplyError`.

**The observable.** `decide(policy_for(account, number), caller, at)`: the
production `decide` (§3.7) over the stored policy.

### 9.3 `decide`

`decide` is in `app/` (§3.7). The behaviour suite compares it with the
VoIP.ms oracle on every scenario. The scenarios stay off end minutes,
because that is the one minute where the two rules **disagree** (§2.1).
Two tests pin that minute: the table test (half-open) and an oracle unit
test (inclusive, except at reference midnight).

### 9.4 Behaviour suite (`tests/behaviour/`)

**Setup.**

- A real SQLite session, with the auth dependencies overridden.
- Each test gets a real `provider_account` row for the adapter under test,
  so `get_provider` runs unpatched.
- The clock is pinned.

**Variants.**

- `voipms-dedicated` (on the devtools mock) and `memory` run every scenario.
- `voipms-shared` runs a smoke subset: enable, add contact, schedules, sync.

**VoIP.ms oracle** (`tests/voipms_routing_oracle.py::decide(world, did,
caller, at)`):

1. A matching filter is used if one exists; otherwise the number's routing.
   A filter matches by §2.1's rule: the last 10 digits, and `caller=None`
   (withheld) never matches.
2. `account:<line>` gives RING, `vm:` gives VOICEMAIL, `sys:busy` gives
   BUSY, when that line or mailbox exists. The oracle also returns the
   target, and the suite checks it is the household's own line or box.
3. `tc:` is evaluated on the reference clock (US Eastern, held by the
   oracle, not read from the app) by parsing the TC's `;`-joined ranges,
   end minute inclusive. It is followed recursively, to a depth of 4.
4. Anything else gives `BROKEN`: a missing target, a day span that wraps
   the week, or two filters for one caller. `BROKEN` fails any assertion
   except where a scenario expects it (B12).

**Scenarios.**

| Id | Scenario |
|---|---|
| B1 | Enable with no windows |
| B2 | Allow-all on |
| B3 | One weekday window × in/out of hours × contact / emergency / unknown (allow-all on and off) × voicemail or busy, plus Saturday |
| B4 | Two windows |
| B5 | Disable |
| B6 | Re-enable with windows; re-enable with an explicit box (D12) |
| B7 | Remove windows |
| B8 | Denver vs Eastern; a window that splits only because of the offset (Denver 16:00–22:30) |
| B9 | Emergency toggle |
| B10 | A removed contact becomes unknown |
| B11 | An empty window (`start == end`): 422, nothing changed, zero writes, on both adapters |
| B12 | Per operation: injected failure, then retry, then correct decisions. Includes a failure at `setTimeCondition` after its delete, where the oracle shows `BROKEN` until the retry, and a remove-contact delete that was applied but whose answer was lost (D16) |
| B13 | Hand-edited drift, then sync, then decisions restored, including a lost international lock (D7) |
| B14 | _Withdrawn in version 1; the number is kept free._ |
| B15 | _Moved to 8b-2 (wizard flows)._ |
| B16 | Overnight windows: the evening part, the morning tail, crossing midnight |
| B17 | Morning tail on the other kind's day: weekday-only Fri→Sat, weekend-only Sun→Mon, both kinds |
| B18 | Busy as the held target for unknown callers, allow-all off, at any hour |
| B19 | Withheld, anonymous and short caller IDs |
| B20 | Phoenix and Honolulu. **Same side:** push and decide on the same pinned date, before or after a US DST change; both variants pass. **Across:** push on a date before the change and decide after it; only this case is `xfail(strict=True)` for VoIP.ms as the accepted quirk CD-006, and memory passes |

**Xfails by variant.** An xfail covers only the variants its deviation
affects:

| Deviation | Variants affected |
|---|---|
| D6, D8, D16 | VoIP.ms only (provider objects) |
| D7, D12, D18 | VoIP.ms only (provider state). The memory adapter stores no rules |
| D10 | Both (service behaviour) |

From P5, the memory variant carries only the D10 xfail until P7.

**Invariants after each step (VoIP.ms):**

- Every stored ref exists in the world. In P3 this is xfail after a disable
  (D8).
- No orphans: every household TC and filter is referenced. In P3 this is
  xfail after injected failures (D6), except for expected orphans.

**What green over the memory adapter proves:**

- the service builds the right policy for every operation;
- it states its intent through the contract and needs no handle content;
- stored state is correct on failure;
- a `stores_rules=False` adapter works end to end.

**What it does not prove:**

- that VoIP.ms realises the policy (the VoIP.ms variant and the oracle do);
- shared-tenancy scoping (the isolation suite does);
- anything about a real provider.

**User-visible errors.** For every failure path, the response carries a
non-empty `detail` string; the behaviour suite asserts it on every injected
failure. The parental-controls screens show their own wording for a failed
change (for example "We couldn't add Theo."), not the `detail`, and
`Controls.test.tsx` pins that for one mutation. No mutation is retried
automatically (TanStack Query's mutation default).

---

## 10. WS6 and WS7 move unchanged

- `VoipMsParentalControlsRepository` is renamed **`VoipMsPolicyCommands`**
  and no longer implements a public ABC. Its WS6 and WS7 logic is
  unchanged: the scoped fallback, `owned_voicemails`, mailbox allocation,
  `used_filter` reuse, in-place routing, `create_confirmed`, the TC and
  CallerID-filter snapshots, and the single retry.
  `VoipMsCallPolicyRepository` composes it and adds `plan`, ordering,
  handle bookkeeping, wrapping and the D16 read.
- `VoipMsAccess`, `VoipMsScope` and `OwnedProviderRefs` are unchanged.
- `BoundProvider.parental_controls()` becomes `call_policy()`.
  `provisioning()` is unchanged until 8b-2.
- The snapshot drift check (`_check_routing_config_drift`) switches to
  `plan(policy, window_refs)` in P6.
  - `services/snapshot.py::_build_pc_context` builds the policy with
    `policy_for` and passes it in; the repository never calls the service.
  - Today's skip when the weekday ref is empty
    (`repositories/voipms/snapshot.py:357-363`) is kept as an explicit rule,
    so the check flags nothing new.

---

## 11. Rollout (one PR per step; full gate green at each)

| Step | Content | Behaviour change |
|---|---|---|
| **P1** | Mock additions (§8.1); **v0 baseline** at the stamped base SHA; hash test | none (tests) |
| **P2** | `app/call_decision.py`: `in_ringing_hours` moved from diagnostics, `decide`, `CallOutcome`; the table test | none |
| **P3** | Oracle and behaviour suite on today's code (VoIP.ms only); xfails cite D6, D7, D8, D10, D12, D16, D18 | none (tests) |
| **P4** | Domain types, `CallPolicyRepository`, `policy_for`, the VoIP.ms adapter (with `plan`, the reference-clock move, voicemail auto-create, wrapping, D16), the new write model, the service switch, and the §3.6 interim mapping. The old service tests are kept, with only wiring changes and deviation-cited edits | D4, D6, D8, D16 |
| **P5** | Test restructure (§9.1); the capabilities (§3.9) and the remediation gate; the memory adapter joins the behaviour suite | none |
| **P6** | Routing consistency, and the drift check through `plan()` | D11, D12, D18 |
| **P7** | Enable and sync robustness (removes the interim mapping) | D7, D10 |
| **P8** | Removal and checks (§12) | none |

**Release note.** The release that ships P4–P7 carries one self-host note
listing what a parent may notice:

- a lost international lock is restored by a sync (D7);
- a failed first setup shows controls off, with the phone ringing (D10);
- a chosen voicemail box takes effect on re-enable (D12);
- removing a contact that is already gone no longer errors (D16);
- hours recover after an earlier failure (D18).

P7 drafts it, and P8 checks it is in the changelog.

---

## 12. Standards, enforcement and the final checks

**`backend-layered-architecture.md`.**

- Narrow the "Thin-command variant" paragraph to the provisioning contract
  only, until 8b-2.
- Replace "Until WS8b replaces …" for call policy: a provider implements
  `CallPolicyRepository` and proves it with the behaviour suite.
- Add a short "Call-policy contract" section covering aspects, handles,
  `stores_rules`, the ring-on-unreachable fallback, the failure contract and
  the concurrency limit.

**Guard test** in `tests/test_architecture.py`, with a fixture self-test.
`services/parental_controls.py` and `services/call_policy.py` must contain
none of the following:

- a string literal starting `tc:`, `account:`, `vm:` or `sys:busy`;
- a `.voip.ms` host;
- an import of `to_reference_ranges`, `WeeklyRange` or
  `VOIPMS_REFERENCE_TZ`.

Core outside `repositories/voipms/` no longer imports
`VOIPMS_REFERENCE_TZ`.

**Stays provisional.** `ProviderAdapter`, `BoundProvider`,
`CallPolicyRepository`, `decide` and `policy_for` stay **provisional**
(owner decision Q6: promote only on Path B, once a second adapter exists).
`extension-architecture.md` says so in one line.

**`timezone-strategy.md`.** Update two paths:

- the conversion now lives in `repositories/voipms/reference_clock.py`;
- the in-hours rule is now `app/call_decision.py::in_ringing_hours`.

The rules themselves are unchanged.

**P8's exact checks** (each recorded in the trace):

1. `ParentalControlsProviderRepository` is absent from `app/`.
2. The guard test passes, and its self-test fails on the fixture.
3. The behaviour suite passes for `voipms-dedicated`, `voipms-shared`
   (smoke subset) and `memory`. Its only xfail is B20's VoIP.ms variant
   (CD-006).
4. The parity tests pass: the v0 hashes are intact, and every changed
   scenario cites ids that exist.
5. `test_shared_tenancy_isolation.py` has had no edits since the base SHA.
6. The standards doc's thin-command text covers provisioning only.
7. The success measure holds: `MemoryAdapter` passes the behaviour suite as
   an outside package would. That means all three of the following:
   - it is registered through `register_provider` from a test extension's
     `register(app)`, not by a registry fixture;
   - it imports only the contract names: `CallPolicyRepository`,
     `BoundProvider`, `ProviderAdapter`, `ProviderCapabilities`, the
     `app.models.call_policy` types, `decide`, `in_ringing_hours` and
     `CallPolicyService`. A guard test enforces that import list;
   - it needs no core edit after P7.

   This proves the contract is sufficient. It proves nothing about any real
   provider's timing or reliability.
8. The full backend and frontend gate is green.

---

## 13. Non-goals

- No second provider adapter, and no webhook endpoint. An extension can
  mount one through `register(app)`.
- No provisioning change (8b-2).
- No hosted-voicemail capability, neutral number catalog or adapter-settings
  profile (Path B). The busy-only rule for providers without hosted
  voicemail (§7) is decided but not built here.
- No promised extension contract (Path B).
- No outbound call decisions: `lock_international` is the only outbound
  aspect.
- No UI or copy change, and no API schema change.
- No column rename or handle-format change.
- No concurrency lock (§6).

---

## 14. Kept small on purpose

| Idea | Why not now |
|---|---|
| `apply(previous, desired)` with plan diffing | That is constraint 1's failure mode. Aspects plus `reconcile` are simpler |
| Route-first schedule save, or make-before-break TC rebuild | Today's save deletes before it re-routes. Changing the order changes v0 and needs its own deviation, and make-before-break needs a persisted "retired refs" set. Retry, sync and D18 cover recovery |
| In-place TC update | Unverified provider behaviour (§15). It is the best follow-up: TC ids would stay stable, and contacts would no longer need refreshing |
| A lease, advisory lock or `FOR UPDATE` | §6 |
| `check` / representability | Nothing to check (§0 #10) |
| `ensure_voicemail` | Forbidden by constraint 4 |
| Shared-tenancy behaviour for every scenario | The isolation suite covers scoping |
| Renames | They need expand/contract |

---

## 15. Open live checks (none blocks the refactor)

1. Whether a filter routed to a deleted TC fails the call. This sets how
   much the brief window during a schedule save matters.
2. Whether `setTimeCondition` with an id updates in place. If it does, the
   §14 follow-up becomes possible.
3. How VoIP.ms matches a CallerID filter against the incoming caller ID:
   on the last 10 digits, as `decide` and the oracle assume, or exactly.
   It matters only for a contact stored with a leading country digit
   (11 digits) or a caller presenting one. Needs a controlled test call,
   not an API read. Until it is checked, the behaviour suite keeps its
   contacts and callers to 10 digits (P3).

Two earlier checks are closed: the post-purchase `max_expiry` is now sent
with the caller ID, and the TC end minute was verified inclusive on
2026-12-07. Any live check must be read-only, and must never touch objects
HowdyBox did not create.
