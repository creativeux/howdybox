"""Helpers for the behaviour suite (WS8b §9.4).

The observable is the call decision. For VoIP.ms it is read two ways and
the two must agree:

- **meant**: ``app.call_decision.decide`` over the policy HowdyBox holds
  (built from the household's rows here; ``policy_for`` replaces this at P4);
- **done**: the VoIP.ms oracle over the mock's world.

``agree`` compares them for every caller in ``CALLERS`` at every probe in a
week. Probes fall at :17 and :43 past each hour, never on a window's end
minute, the one minute where the two rules differ by design (§2.1).
"""

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlmodel import select

from app.call_decision import CallOutcome, decide
from app.devtools.provider_mocks.faults import Fault
from app.models.call_policy import CallPolicy
from app.models.parental_controls import (
    AfterHoursAction,
    AllowedContact,
    PhoneSchedule,
)
from app.models.provider import ProviderAccount
from app.services.call_policy import CallPolicyService
from tests.parity.harness import (
    ACCOUNT_ID,
    DID,
    DOCTOR,
    GRANDMA,
    SUB,
    Env,
    Step,
    send,
)
from tests.voipms_routing_oracle import Outcome, route
from tests.voipms_routing_oracle import decide as oracle

RING, VOICEMAIL, BUSY = CallOutcome.RING, CallOutcome.VOICEMAIL, CallOutcome.BUSY
STRANGER = "3035559999"
# Contact, emergency contact, unknown, withheld, anonymous, short. All
# numbers are 10 digits until open live check §15.3 settles matching.
CALLERS: tuple[str | None, ...] = (
    GRANDMA,
    DOCTOR,
    STRANGER,
    None,
    "anonymous",
    "5551111",
)

EASTERN = ZoneInfo("America/New_York")
SUMMER_WEEK = date(2026, 7, 13)  # a Monday; the default push is on the 15th
WINTER_WEEK = date(2026, 1, 12)  # a Monday


def at(day: date, hh: int, mm: int, zone: str = "America/New_York") -> datetime:
    return datetime.combine(day, time(hh, mm), tzinfo=ZoneInfo(zone))


def probes(week: date = SUMMER_WEEK) -> list[datetime]:
    """Two a hour, at :17 and :43 Eastern, all week."""
    start = datetime.combine(week, time(0, 0), tzinfo=EASTERN)
    return [
        start + timedelta(hours=h, minutes=m) for h in range(7 * 24) for m in (17, 43)
    ]


def edge_probes(policy: CallPolicy, week: date = SUMMER_WEEK) -> list[datetime]:
    """Around each window's edges on the line's clock, every day of the week:
    the minute before and of its start, and the minutes either side of its
    end. Not the end minute itself, where the two rules differ by design."""
    zone = ZoneInfo(policy.timezone)
    out = []
    for w in policy.windows:
        for edge, offsets in ((w.start, (-1, 0)), (w.end, (-1, 1))):
            for days in range(7):
                base = datetime.combine(week + timedelta(days=days), edge, zone)
                out += [base + timedelta(minutes=m, seconds=30) for m in offsets]
    return out


# --- the API --------------------------------------------------------------------------


def call(env: Env, method: str, path: str, body: dict[str, Any] | None = None):
    """One request (paths as in the parity harness); returns (status, body)."""
    return send(env, Step(method, path, body))


def ok(env: Env, method: str, path: str, body: dict[str, Any] | None = None):
    status, payload = call(env, method, path, body)
    assert status < 300, f"{method} {path}: {status} {payload}"
    return payload


def enable(env: Env, **body: str) -> None:
    ok(env, "POST", "controls/enable", body or {})


def add_contact(env: Env, number: str, name: str, *, emergency: bool = False):
    return ok(
        env,
        "POST",
        "contacts",
        {"phone_number": number, "display_name": name, "emergency": emergency},
    )


def add_family(env: Env) -> None:
    """Grandma (a contact) and the doctor (an emergency contact)."""
    add_contact(env, GRANDMA, "Grandma")
    add_contact(env, DOCTOR, "Doctor", emergency=True)


def window(kind: str, start: str, end: str) -> dict[str, str]:
    return {"schedule_type": kind, "active_start": start, "active_end": end}


def set_windows(env: Env, *windows: dict[str, str]) -> None:
    ok(env, "PUT", "schedule", {"schedules": list(windows)})


SYNC = f"/api/diagnostics/remediate/parental-controls-sync?did={DID}"


def sync(env: Env) -> dict[str, Any]:
    payload: dict[str, Any] = ok(env, "POST", SYNC)
    return payload


# --- the policy HowdyBox holds --------------------------------------------------------


def stored_policy(env: Env) -> CallPolicy | None:
    """``CallPolicyService.policy_for`` for the household's number, as the
    provider account sees it; ``None`` without a controls row."""
    with env.session() as s:
        pa = s.exec(
            select(ProviderAccount).where(ProviderAccount.account_id == ACCOUNT_ID)
        ).one()
        return CallPolicyService(s).policy_for(pa.id, DID)


def held_policy(env: Env) -> CallPolicy:
    """The household's policy (``stored_policy``). No controls row: a line
    that is off."""
    policy = stored_policy(env)
    if policy is not None:
        return policy
    return _off_policy()


def _off_policy() -> CallPolicy:
    """A line with controls off: it rings for everyone."""
    return CallPolicy(
        number=DID,
        line_ref=SUB,
        voicemail_ref="",
        timezone="America/New_York",
        enabled=False,
        allow_all_callers=False,
        after_hours=AfterHoursAction.VOICEMAIL,
        lock_international=True,
        contacts=(),
        windows=(),
    )


# --- the checks -----------------------------------------------------------------------


def done(env: Env, caller: str | None, when: datetime) -> Outcome:
    """What the provider does with the call. VoIP.ms: the oracle over the
    world. Memory (a call-time provider): ``decide`` over the last policy a
    write succeeded with, which is what such a provider runs (§9.2). Both
    are independent of the database, so a row the provider was never told
    about (or one a failure left behind) shows up as a disagreement."""
    if env.memory is not None:
        return decide(_provider_policy(env), caller, when)
    return oracle(env.world, DID, caller, when)


def _provider_policy(env: Env) -> CallPolicy:
    assert env.memory is not None
    return env.memory.held or _off_policy()


def _route(env: Env, caller: str | None, when: datetime) -> tuple[Outcome, str]:
    if env.memory is not None:
        policy = _provider_policy(env)
        outcome = decide(policy, caller, when)
        return outcome, {
            CallOutcome.RING: f"account:{policy.line_ref}",
            CallOutcome.VOICEMAIL: f"vm:{policy.voicemail_ref}",
            CallOutcome.BUSY: "sys:busy",
        }[outcome]
    return route(env.world, DID, caller, when)


def meant(env: Env, caller: str | None, when: datetime) -> CallOutcome:
    return decide(held_policy(env), caller, when)


def agree(
    env: Env,
    week: date = SUMMER_WEEK,
    callers: Iterable[str | None] = CALLERS,
) -> None:
    """VoIP.ms does what HowdyBox means, for every caller all week, and a call
    that rings or goes to voicemail reaches the household's own line or box.
    """
    policy = held_policy(env)
    targets = {
        CallOutcome.RING: f"account:{policy.line_ref}",
        CallOutcome.VOICEMAIL: f"vm:{policy.voicemail_ref}",
        CallOutcome.BUSY: "sys:busy",
    }
    wrong = []
    for caller in callers:
        for when in probes(week) + edge_probes(policy, week):
            want = decide(policy, caller, when)
            got, target = _route(env, caller, when)
            if got != want or target != targets[want]:
                wrong.append((caller, when.strftime("%a %H:%M %Z"), want, target))
    assert not wrong, (
        f"{len(wrong)} decisions differ (caller, when, meant, VoIP.ms): {wrong[:8]}"
    )


def expect(env: Env, caller: str | None, when: datetime, outcome: CallOutcome) -> None:
    """Both readings give ``outcome``."""
    assert (meant(env, caller, when), done(env, caller, when)) == (outcome, outcome), (
        caller,
        when,
    )


# --- invariants (VoIP.ms) -------------------------------------------------------------


def stored_refs(env: Env) -> tuple[set[str], set[str]]:
    """(time-condition refs, filter refs) the household's rows hold."""
    with env.session() as s:
        tcs = {
            w.provider_ref
            for w in s.exec(select(PhoneSchedule).where(PhoneSchedule.did == DID))
            if w.provider_ref
        }
        filters = {
            c.provider_ref
            for c in s.exec(select(AllowedContact).where(AllowedContact.did == DID))
            if c.provider_ref
        }
    return tcs, filters


def assert_no_handles(env: Env) -> None:
    """A provider that keeps no rules leaves every handle empty (§3.9)."""
    assert stored_refs(env) == (set(), set())


def assert_refs_exist(env: Env) -> None:
    """Every stored ref names an object that exists (§9.4)."""
    if env.memory is not None:
        assert_no_handles(env)
        return
    tcs, filters = stored_refs(env)
    missing_tcs = tcs - {t.timecondition for t in env.world.time_conditions}
    missing_filters = filters - {f.filtering for f in env.world.filters}
    assert not (missing_tcs or missing_filters), (missing_tcs, missing_filters)


def assert_no_orphans(env: Env) -> None:
    """Every household time condition and filter is referenced (§9.4)."""
    if env.memory is not None:
        assert_no_handles(env)
        return
    tcs, filters = stored_refs(env)
    orphan_tcs = {t.timecondition for t in env.world.time_conditions} - tcs
    orphan_filters = {f.filtering for f in env.world.filters if f.did == DID} - filters
    assert not (orphan_tcs or orphan_filters), (orphan_tcs, orphan_filters)


def assert_sound(env: Env) -> None:
    assert_refs_exist(env)
    assert_no_orphans(env)


# --- provider-neutral fault injection -------------------------------------------------


def inject(env: Env, fault: Fault) -> None:
    """Make the next write fail: ``fault`` on the VoIP.ms mock; on the memory
    provider, its next ``apply`` or ``reconcile`` raises."""
    if env.memory is not None:
        env.memory.fail_next()
    else:
        env.world.faults.add(fault)


def clear_provider_calls(env: Env) -> None:
    if env.memory is not None:
        env.memory.calls.clear()
    else:
        env.world.clear_calls()


def provider_calls(env: Env) -> list[str]:
    """Every provider call since ``clear_provider_calls``."""
    if env.memory is not None:
        return list(env.memory.calls)
    return [str(c) for c in env.world.calls]
