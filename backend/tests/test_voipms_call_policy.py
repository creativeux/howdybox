"""The VoIP.ms call-policy adapter (WS8b §3.6, §4.1), against the mock.

The behaviour suite (``tests/behaviour/``) checks what callers hear; these
pin the adapter's own rules: the pure ``plan``, the failure contract
(unwrapped before the first write, ``PolicyApplyError`` with authoritative
handles after it, compensation and orphans), the D16 read-back and
``attach_line``'s choice of box.
"""

import uuid
from datetime import time

import pytest

from app.devtools.provider_mocks.faults import drop, on, status
from app.devtools.provider_mocks.voipms.testing import voipms_client, voipms_world
from app.devtools.provider_mocks.voipms.world import (
    CallerIdFilter,
    Did,
    Mailbox,
    SubAccount,
    TimeCondition,
)
from app.models.call_policy import (
    CallPolicy,
    PolicyApplyError,
    PolicyAspect,
    PolicyChange,
    PolicyContact,
    PolicyHandles,
    PolicyWindow,
)
from app.models.parental_controls import (
    AfterHoursAction,
    MultipleVoicemailsError,
    ScheduleType,
    UnknownVoicemailError,
)
from app.repositories.voipms.call_policy import VoipMsCallPolicyRepository, plan
from app.repositories.voipms.scope import VoipMsAccess
from app.schedule_timezone import EmptyWindowError

DID = "3035550100"
LINE = "100000_kitchen"
GRANDMA = uuid.UUID("00000000-0000-0000-0000-00000000000a")
DOCTOR = uuid.UUID("00000000-0000-0000-0000-00000000000b")
WD = ScheduleType.WEEKDAY
WE = ScheduleType.WEEKEND
FAILED = status("internal_error", "adapter test failure")
HOURS = PolicyChange(aspects=frozenset({PolicyAspect.HOURS}))


def policy(**overrides: object) -> CallPolicy:
    base: dict[str, object] = {
        "number": DID,
        "line_ref": LINE,
        "voicemail_ref": "101",
        "timezone": "America/New_York",
        "enabled": True,
        "allow_all_callers": False,
        "after_hours": AfterHoursAction.VOICEMAIL,
        "lock_international": True,
        "contacts": (
            PolicyContact(GRANDMA, "3035551111", "Grandma", False),
            PolicyContact(DOCTOR, "3035552222", "Doctor", True),
        ),
        "windows": (),
    }
    base.update(overrides)
    return CallPolicy(**base)  # type: ignore[arg-type]


DAY = PolicyWindow(WD, time(7), time(20))
WEEKEND = PolicyWindow(WE, time(9), time(21))


# --- plan (pure) -------------------------------------------------------------------


class TestPlan:
    def test_off_routes_everything_to_the_line(self) -> None:
        p = plan(policy(enabled=False, windows=(DAY,)), {WD: "7"})
        assert p.number_routing == f"account:{LINE}"
        assert set(p.contact_routing.values()) == {f"account:{LINE}"}

    def test_list_enforced_holds_unlisted_callers(self) -> None:
        assert plan(policy(), {}).number_routing == "vm:101"
        busy = policy(after_hours=AfterHoursAction.BUSY)
        assert plan(busy, {}).number_routing == "sys:busy"

    def test_allow_all_enters_the_weekday_condition(self) -> None:
        p = plan(
            policy(allow_all_callers=True, windows=(DAY, WEEKEND)), {WD: "1", WE: "2"}
        )
        assert p.number_routing == "tc:1"
        assert p.time_conditions[WD].routing_nomatch == "tc:2"
        assert p.time_conditions[WE].routing_nomatch == "vm:101"
        assert p.time_conditions[WD].routing_match == f"account:{LINE}"

    def test_one_window_holds_on_no_match(self) -> None:
        p = plan(policy(windows=(WEEKEND,)), {WE: "2"})
        assert p.time_conditions[WE].routing_nomatch == "vm:101"
        assert p.contact_routing[GRANDMA] == "tc:2"

    def test_an_empty_entry_ref_reads_as_no_windows(self) -> None:
        p = plan(policy(allow_all_callers=True, windows=(DAY,)), {WD: ""})
        assert p.number_routing == f"account:{LINE}"
        assert p.contact_routing[GRANDMA] == f"account:{LINE}"

    def test_emergency_contacts_always_ring(self) -> None:
        p = plan(policy(windows=(DAY,)), {WD: "1"})
        assert p.contact_routing == {GRANDMA: "tc:1", DOCTOR: f"account:{LINE}"}

    def test_names_fit_fifteen_characters(self) -> None:
        p = plan(policy(windows=(DAY, WEEKEND)), {})
        assert p.time_conditions[WD].name == "HBwd_3035550100"
        assert p.time_conditions[WE].name == "HBwe_3035550100"

    def test_an_empty_window_is_refused(self) -> None:
        with pytest.raises(EmptyWindowError):
            plan(policy(windows=(PolicyWindow(WD, time(7), time(7)),)), {})


# --- the adapter against the mock ---------------------------------------------------


@pytest.fixture
def world():
    w = voipms_world()
    w.dids.append(Did(did=DID, routing=f"account:{LINE}"))
    w.sub_accounts.append(SubAccount(id="1", account=LINE, callerid_number=DID))
    w.mailboxes.append(Mailbox(mailbox="101"))
    return w


@pytest.fixture
async def adapter(world):
    client = voipms_client(world)
    yield VoipMsCallPolicyRepository(VoipMsAccess(client))
    await client.close()


def _filter(world, ref: str, callerid: str = "3035551111") -> None:
    world.filters.append(
        CallerIdFilter(filtering=ref, callerid=callerid, did=DID, routing="x")
    )


def _tc(world, ref: str) -> None:
    world.time_conditions.append(TimeCondition(timecondition=ref, name="old"))


def _ids(items, attr: str) -> set[str]:
    return {getattr(i, attr) for i in items}


async def test_a_failure_before_any_write_is_not_wrapped(adapter, world) -> None:
    world.faults.add(on("getSubAccounts", effect=FAILED))
    change = PolicyChange(aspects=frozenset({PolicyAspect.INTERNATIONAL}))
    with pytest.raises(Exception) as info:
        await adapter.apply(policy(), PolicyHandles(), change)
    assert not isinstance(info.value, PolicyApplyError)
    assert "setSubAccount" not in world.call_log.operations()


async def test_aspects_not_given_make_no_call(adapter, world) -> None:
    world.call_log.clear()
    handles = await adapter.apply(policy(), PolicyHandles(), PolicyChange())
    assert handles == PolicyHandles()
    assert world.call_log.operations() == []


async def test_a_failure_after_a_write_reports_what_exists(adapter, world) -> None:
    # Weekday exists; the save adds the weekend kind. The weekend create
    # succeeds (new key: compensated), the weekday create fails after its
    # old condition was deleted.
    _tc(world, "old-wd")
    current = PolicyHandles(windows={WD: "old-wd"})
    world.faults.add(on("setTimeCondition", effect=FAILED, after=1))
    with pytest.raises(PolicyApplyError) as info:
        await adapter.apply(policy(windows=(DAY, WEEKEND)), current, HOURS)
    err = info.value
    assert err.handles == PolicyHandles(contacts={}, windows={WD: ""})
    assert err.orphans == ()
    assert world.time_conditions == []  # old deleted, new weekend compensated
    assert err.cause is not None and not isinstance(err.cause, PolicyApplyError)


async def test_a_failed_compensation_is_an_orphan(adapter, world) -> None:
    world.faults.add(on("setTimeCondition", effect=FAILED, after=1))
    world.faults.add(on("delTimeCondition", effect=FAILED))
    with pytest.raises(PolicyApplyError) as info:
        await adapter.apply(policy(windows=(DAY, WEEKEND)), PolicyHandles(), HOURS)
    (orphan,) = info.value.orphans
    assert _ids(world.time_conditions, "timecondition") == {orphan}
    assert info.value.handles == PolicyHandles()  # no key in current


async def test_reconcile_off_clears_window_refs(adapter, world) -> None:
    _tc(world, "wd")
    _filter(world, "f1")
    current = PolicyHandles(contacts={GRANDMA: "f1"}, windows={WD: "wd"})
    desired = policy(enabled=False, windows=(DAY,), contacts=policy().contacts[:1])
    world.call_log.clear()
    handles = await adapter.reconcile(desired, current)
    assert handles == PolicyHandles(contacts={GRANDMA: "f1"}, windows={WD: ""})
    assert world.time_conditions == []
    assert world.filters[0].routing == f"account:{LINE}"
    assert world.dids[0].routing == f"account:{LINE}"
    assert "setSubAccount" not in world.call_log.operations()


class TestRemoveContact:
    """D16: a filter delete whose answer was lost is read back."""

    @staticmethod
    def _removed() -> CallPolicy:
        return policy(contacts=policy().contacts[1:])

    async def test_applied_but_unanswered_counts_as_deleted(self, adapter, world):
        _filter(world, "f1")
        world.faults.add(on("delCallerIDFiltering", effect=drop(), apply=True))
        change = PolicyChange(contacts=frozenset({GRANDMA}))
        handles = await adapter.apply(
            self._removed(), PolicyHandles(contacts={GRANDMA: "f1"}), change
        )
        assert handles.contacts[GRANDMA] == ""
        assert "getCallerIDFiltering" in world.call_log.operations()

    async def test_a_definite_failure_with_the_filter_present_stands(
        self, adapter, world
    ):
        _filter(world, "f1")
        world.faults.add(on("delCallerIDFiltering", effect=FAILED))
        change = PolicyChange(contacts=frozenset({GRANDMA}))
        with pytest.raises(PolicyApplyError) as info:
            await adapter.apply(
                self._removed(), PolicyHandles(contacts={GRANDMA: "f1"}), change
            )
        assert info.value.handles.contacts[GRANDMA] == "f1"

    async def test_an_unknown_outcome_keeps_the_ref(self, adapter, world):
        _filter(world, "f1")
        world.faults.add(on("delCallerIDFiltering", effect=drop(), times=2))
        world.call_log.clear()
        change = PolicyChange(contacts=frozenset({GRANDMA}))
        with pytest.raises(PolicyApplyError) as info:
            await adapter.apply(
                self._removed(), PolicyHandles(contacts={GRANDMA: "f1"}), change
            )
        assert info.value.handles.contacts[GRANDMA] == "f1"
        assert "getCallerIDFiltering" not in world.call_log.operations()


class TestAttachLine:
    async def test_a_requested_box_must_be_the_households(self, adapter) -> None:
        with pytest.raises(UnknownVoicemailError):
            await adapter.attach_line(
                DID, requested_voicemail="999", recorded_voicemail=None
            )

    async def test_a_recorded_box_is_used_without_listing(self, adapter, world):
        world.call_log.clear()
        attached = await adapter.attach_line(
            DID, requested_voicemail=None, recorded_voicemail="101"
        )
        assert (attached.line_ref, attached.voicemail_ref) == (LINE, "101")
        assert "getVoicemails" not in world.call_log.operations()

    async def test_no_box_creates_one(self, adapter, world) -> None:
        world.mailboxes.clear()
        attached = await adapter.attach_line(
            DID, requested_voicemail=None, recorded_voicemail=""
        )
        assert _ids(world.mailboxes, "mailbox") == {attached.voicemail_ref}

    async def test_several_boxes_need_a_choice(self, adapter, world) -> None:
        world.mailboxes.append(Mailbox(mailbox="102"))
        with pytest.raises(MultipleVoicemailsError):
            await adapter.attach_line(
                DID, requested_voicemail=None, recorded_voicemail=None
            )

    async def test_enable_reads_the_line_config_once(self, adapter, world) -> None:
        await adapter.attach_line(
            DID, requested_voicemail=None, recorded_voicemail=None
        )
        world.call_log.clear()
        await adapter.reconcile(policy(contacts=()), PolicyHandles())
        ops = world.call_log.operations()
        assert "getSubAccounts" not in ops
        assert ops[-1] == "setSubAccount"


async def test_enable_locks_the_line_it_found(adapter, world) -> None:
    # Interim (§3.6): re-enable states the stored line, but the lock goes on
    # the line the number routes to now, with the config attach_line read
    # (as v0). D11 (P6) makes the found line the desired one throughout.
    world.sub_accounts.append(SubAccount(id="2", account="100000_old"))
    await adapter.attach_line(DID, requested_voicemail=None, recorded_voicemail="101")
    world.call_log.clear()
    await adapter.reconcile(
        policy(line_ref="100000_old", contacts=(), lock_international=False),
        PolicyHandles(),
    )
    assert "getSubAccounts" not in world.call_log.operations()
    lines = {s.account: s for s in world.sub_accounts}
    assert lines[LINE].settings.get("lock_international") == "0"
    assert lines["100000_old"].settings.get("lock_international") != "0"


async def test_a_failure_before_any_write_keeps_its_own_chain(adapter, world) -> None:
    world.faults.add(on("getSubAccounts", effect=FAILED))
    change = PolicyChange(aspects=frozenset({PolicyAspect.INTERNATIONAL}))
    with pytest.raises(Exception) as info:
        await adapter.apply(policy(), PolicyHandles(), change)
    assert info.value.__cause__ is not info.value


async def test_disable_without_window_refs_leaves_filters_alone(adapter, world):
    _filter(world, "f1")
    world.call_log.clear()
    desired = policy(enabled=False, contacts=policy().contacts[:1])
    await adapter.reconcile(desired, PolicyHandles(contacts={GRANDMA: "f1"}))
    assert world.call_log.operations() == ["setDIDRouting"]


async def test_hours_while_off_delete_refs_no_longer_wanted(adapter, world) -> None:
    # Rows disabled before D8 still hold their conditions' ids.
    _tc(world, "wd")
    world.call_log.clear()
    handles = await adapter.apply(
        policy(enabled=False), PolicyHandles(windows={WD: "wd"}), HOURS
    )
    assert handles.windows == {WD: ""}
    assert world.time_conditions == []
    assert world.call_log.operations() == ["delTimeCondition"]
