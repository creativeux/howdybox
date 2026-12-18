"""The VoIP.ms call-policy adapter (WS8b §3.6, §4.1), against the mock.

The behaviour suite (``tests/behaviour/``) checks what callers hear; these
pin the adapter's own rules: the pure ``plan``, the failure contract
(unwrapped before the first write, ``PolicyApplyError`` with authoritative
handles after it, compensation and orphans), the D16 read-back and
``attach_line``'s choice of box.
"""

import uuid
from dataclasses import replace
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
    # The lock goes on the line attach_line found, with the config it read
    # (no second getSubAccounts), whatever line ``desired`` names. Since D11
    # the service states that same line; this pins the adapter on its own.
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


# --- what each change sends (WS8b §9.1: moved from the service tests) -----------------

OFFICE = PolicyWindow(WD, time(8), time(20))
ADMISSION = PolicyChange(aspects=frozenset({PolicyAspect.ADMISSION}))
INTERNATIONAL = PolicyChange(aspects=frozenset({PolicyAspect.INTERNATIONAL}))
BOTH_FILTERS = PolicyHandles(contacts={GRANDMA: "f1", DOCTOR: "f2"})


def _sent(world, method: str) -> list[dict[str, str]]:
    """The params of every ``method`` call so far."""
    return [params for op, params in world.calls if op == method]


def _number(world) -> str:
    return world.dids[0].routing


def _filters(world) -> dict[str, str]:
    """Each caller's filter routing, as the provider holds it."""
    return {f.callerid: f.routing for f in world.filters}


def _with_filters(world) -> None:
    _filter(world, "f1", "3035551111")
    _filter(world, "f2", "3035552222")


def _window_writes(world) -> list[str]:
    return [
        op
        for op in world.call_log.operations()
        if op in {"setTimeCondition", "delTimeCondition"}
    ]


class TestEnableSends:
    async def test_routes_to_the_box_and_locks_the_line_it_found(self, adapter, world):
        await adapter.attach_line(
            DID, requested_voicemail=None, recorded_voicemail=None
        )
        await adapter.reconcile(policy(contacts=()), PolicyHandles())

        (locked,) = _sent(world, "setSubAccount")
        assert (locked["id"], locked["lock_international"]) == ("1", "1")
        assert _number(world) == "vm:101"

    async def test_finds_the_line_by_caller_id_when_the_number_is_elsewhere(
        self, adapter, world
    ):
        world.dids[0].routing = "vm:1"

        attached = await adapter.attach_line(
            DID, requested_voicemail=None, recorded_voicemail=None
        )

        assert attached.line_ref == LINE

    async def test_no_line_with_the_numbers_caller_id_is_refused(self, adapter, world):
        world.dids[0].routing = "vm:1"
        world.sub_accounts[0].callerid_number = "3035559999"

        with pytest.raises(ValueError, match="No sub-account found"):
            await adapter.attach_line(
                DID, requested_voicemail=None, recorded_voicemail=None
            )

    async def test_a_requested_box_is_checked_against_the_listing(self, adapter, world):
        world.call_log.clear()

        attached = await adapter.attach_line(
            DID, requested_voicemail="101", recorded_voicemail="102"
        )

        assert attached.voicemail_ref == "101"
        assert "getVoicemails" in world.call_log.operations()

    @pytest.mark.parametrize("allow_all", [False, True])
    async def test_turning_back_on_rebuilds_the_hours(self, adapter, world, allow_all):
        # Disable left the window's ref empty (D8) and the filters in place.
        _with_filters(world)
        current = PolicyHandles(BOTH_FILTERS.contacts, windows={WD: ""})
        desired = policy(windows=(OFFICE,), allow_all_callers=allow_all)

        handles = await adapter.reconcile(desired, current)

        entry = f"tc:{handles.windows[WD]}"
        assert handles.windows[WD]
        assert _number(world) == (entry if allow_all else "vm:101")
        assert _filters(world) == {
            "3035551111": entry,
            "3035552222": f"account:{LINE}",
        }
        assert handles.contacts == BOTH_FILTERS.contacts
        assert "delCallerIDFiltering" not in world.call_log.operations()


class TestHoursSends:
    async def test_an_overnight_window_is_one_condition_evening_and_morning(
        self, adapter, world
    ):
        overnight = PolicyWindow(WD, time(20), time(8))

        await adapter.apply(policy(contacts=(), windows=(overnight,)), *_none())

        (tc,) = _sent(world, "setTimeCondition")
        # Mon-Fri 20:00-23:59, then Tue-Sat 00:00-08:00.
        assert (tc["starthour"], tc["startminute"]) == ("20;00", "00;00")
        assert (tc["endhour"], tc["endminute"]) == ("23;08", "59;00")
        assert (tc["weekdaystart"], tc["weekdayend"]) == ("mon;tue", "fri;sat")

    async def test_two_overnight_windows_chain_weekend_first(self, adapter, world):
        # The weekend's Sunday-night tail (Monday morning) stays in the
        # weekend condition: the chain rings when either matches.
        windows = (
            PolicyWindow(WD, time(19), time(7)),
            PolicyWindow(WE, time(21), time(9)),
        )

        handles = await adapter.apply(policy(contacts=(), windows=windows), *_none())

        weekend, weekday = _sent(world, "setTimeCondition")  # D4: once each
        assert weekend["name"] == "HBwe_3035550100"
        assert (weekend["weekdaystart"], weekend["weekdayend"]) == (
            "sat;mon;sun",
            "sun;mon;sun",
        )
        assert (weekend["starthour"], weekend["endhour"]) == ("21;00;00", "23;09;09")
        assert weekday["name"] == "HBwd_3035550100"
        assert (weekday["weekdaystart"], weekday["weekdayend"]) == (
            "mon;tue",
            "fri;sat",
        )
        assert weekday["routing_nomatch"] == f"tc:{handles.windows[WE]}"

    @pytest.mark.parametrize("allow_all", [False, True])
    async def test_two_windows_chain_and_the_number_enters_the_weekday_one(
        self, adapter, world, allow_all
    ):
        desired = policy(
            contacts=(), windows=(OFFICE, WEEKEND), allow_all_callers=allow_all
        )
        world.call_log.clear()

        handles = await adapter.apply(desired, *_none())

        weekday = _sent(world, "setTimeCondition")[1]
        assert weekday["routing_nomatch"] == f"tc:{handles.windows[WE]}"
        assert handles.windows[WD] != handles.windows[WE]
        # The list enforced keeps the number held; the chain is what
        # contacts' filters enter. Allow-all enters at the weekday one.
        held = f"tc:{handles.windows[WD]}" if allow_all else "vm:101"
        assert _number(world) == held
        assert _window_writes(world) == ["setTimeCondition", "setTimeCondition"]

    async def test_a_re_save_deletes_each_condition_before_making_it_again(
        self, adapter, world
    ):
        _tc(world, "old-wd")
        _tc(world, "old-we")
        current = PolicyHandles(windows={WD: "old-wd", WE: "old-we"})
        world.call_log.clear()

        await adapter.apply(
            policy(contacts=(), windows=(OFFICE, WEEKEND)), current, HOURS
        )

        assert _window_writes(world) == [
            "delTimeCondition",
            "setTimeCondition",
            "delTimeCondition",
            "setTimeCondition",
        ]
        deleted = [p["timecondition"] for p in _sent(world, "delTimeCondition")]
        assert deleted == ["old-we", "old-wd"]

    async def test_a_denver_window_is_sent_on_the_eastern_clock(self, adapter, world):
        window = PolicyWindow(WD, time(7), time(20, 30))
        desired = policy(contacts=(), windows=(window,), timezone="America/Denver")

        await adapter.apply(desired, *_none())

        (tc,) = _sent(world, "setTimeCondition")
        # Denver -> New York is +2h year-round (both observe DST).
        assert (tc["starthour"], tc["startminute"]) == ("09", "00")
        assert (tc["endhour"], tc["endminute"]) == ("22", "30")
        assert tc["name"] == "HBwd_3035550100"

    @pytest.mark.parametrize(
        "after_hours", [AfterHoursAction.VOICEMAIL, AfterHoursAction.BUSY]
    )
    async def test_a_window_crossing_midnight_once_converted_is_split(
        self, adapter, world, after_hours
    ):
        # Denver 16:00-22:30 is 18:00-00:30 Eastern.
        window = PolicyWindow(WD, time(16), time(22, 30))
        desired = policy(
            contacts=(),
            windows=(window,),
            timezone="America/Denver",
            after_hours=after_hours,
        )

        await adapter.apply(desired, *_none())

        (tc,) = _sent(world, "setTimeCondition")
        assert (tc["starthour"], tc["endhour"]) == ("18;00", "23;00")
        assert tc["endminute"] == "59;30"
        assert (tc["weekdaystart"], tc["weekdayend"]) == ("mon;tue", "fri;sat")
        held = "sys:busy" if after_hours == AfterHoursAction.BUSY else "vm:101"
        assert tc["routing_nomatch"] == held
        assert _number(world) == held

    async def test_eastern_is_sent_as_entered(self, adapter, world):
        await adapter.apply(policy(contacts=(), windows=(OFFICE,)), *_none())

        (tc,) = _sent(world, "setTimeCondition")
        assert (tc["starthour"], tc["endhour"]) == ("08", "20")

    async def test_new_hours_re_route_the_filters_in_place(self, adapter, world):
        _with_filters(world)

        handles = await adapter.apply(policy(windows=(OFFICE,)), BOTH_FILTERS, HOURS)

        routed = {
            p["filter"]: p["routing"] for p in _sent(world, "setCallerIDFiltering")
        }
        assert routed == {"f1": f"tc:{handles.windows[WD]}", "f2": f"account:{LINE}"}
        assert handles.contacts == BOTH_FILTERS.contacts
        assert "delCallerIDFiltering" not in world.call_log.operations()

    @pytest.mark.parametrize(
        ("after_hours", "held"),
        [(AfterHoursAction.VOICEMAIL, "vm:101"), (AfterHoursAction.BUSY, "sys:busy")],
    )
    async def test_removing_hours_points_filters_at_the_phone_before_the_delete(
        self, adapter, world, after_hours, held
    ):
        _with_filters(world)
        _tc(world, "wd")
        current = PolicyHandles(BOTH_FILTERS.contacts, windows={WD: "wd"})
        world.call_log.clear()

        handles = await adapter.apply(policy(after_hours=after_hours), current, HOURS)

        assert _number(world) == held
        assert set(_filters(world).values()) == {f"account:{LINE}"}
        # Nothing is left pointing at the condition when it is deleted.
        ops = world.call_log.operations()
        last_filter = max(i for i, op in enumerate(ops) if op == "setCallerIDFiltering")
        assert ops.index("delTimeCondition") > last_filter
        assert handles.windows == {WD: ""}
        assert world.time_conditions == []

    @pytest.mark.parametrize(
        ("after_hours", "allow_all", "routing"),
        [
            (AfterHoursAction.VOICEMAIL, False, "vm:101"),
            (AfterHoursAction.BUSY, False, "sys:busy"),
            # The choice does not apply when anyone may call.
            (AfterHoursAction.BUSY, True, f"account:{LINE}"),
        ],
    )
    async def test_the_after_hours_choice_without_windows_routes_the_number(
        self, adapter, world, after_hours, allow_all, routing
    ):
        world.call_log.clear()
        desired = policy(
            contacts=(), after_hours=after_hours, allow_all_callers=allow_all
        )

        await adapter.apply(desired, *_none())

        assert world.call_log.operations() == ["setDIDRouting"]
        assert _number(world) == routing

    async def test_the_after_hours_choice_with_windows_remakes_them(
        self, adapter, world
    ):
        _tc(world, "wd")
        world.call_log.clear()
        desired = policy(
            contacts=(), windows=(OFFICE,), after_hours=AfterHoursAction.BUSY
        )

        await adapter.apply(desired, PolicyHandles(windows={WD: "wd"}), HOURS)

        assert _window_writes(world) == ["delTimeCondition", "setTimeCondition"]
        (tc,) = _sent(world, "setTimeCondition")
        assert tc["routing_nomatch"] == "sys:busy"
        assert _number(world) == "sys:busy"


class TestAdmissionSends:
    @pytest.mark.parametrize(
        ("allow_all", "routing"), [(True, f"account:{LINE}"), (False, "vm:101")]
    )
    async def test_without_windows_only_the_number_is_routed(
        self, adapter, world, allow_all, routing
    ):
        world.call_log.clear()

        await adapter.apply(
            policy(allow_all_callers=allow_all), BOTH_FILTERS, ADMISSION
        )

        assert world.call_log.operations() == ["setDIDRouting"]
        assert _number(world) == routing

    @pytest.mark.parametrize(
        ("allow_all", "routing"), [(True, "tc:wd"), (False, "vm:101")]
    )
    async def test_with_known_windows_the_hours_are_not_rebuilt(
        self, adapter, world, allow_all, routing
    ):
        _tc(world, "wd")
        world.call_log.clear()
        desired = policy(contacts=(), windows=(OFFICE,), allow_all_callers=allow_all)

        await adapter.apply(desired, PolicyHandles(windows={WD: "wd"}), ADMISSION)

        assert world.call_log.operations() == ["setDIDRouting"]
        assert _number(world) == routing

    async def test_windows_whose_condition_is_unknown_are_rebuilt(self, adapter, world):
        # Never fall back to ringing the phone at any hour.
        _with_filters(world)
        current = PolicyHandles(BOTH_FILTERS.contacts, windows={WD: ""})
        desired = policy(windows=(OFFICE,), allow_all_callers=True)

        handles = await adapter.apply(desired, current, ADMISSION)

        assert handles.windows[WD]
        assert _number(world) == f"tc:{handles.windows[WD]}"
        assert _filters(world)["3035551111"] == f"tc:{handles.windows[WD]}"

    async def test_an_off_line_routes_the_number_to_the_phone(self, adapter, world):
        # The service's restore after a failed re-enable.
        world.call_log.clear()
        desired = policy(enabled=False, windows=(OFFICE,))

        await adapter.apply(desired, PolicyHandles(windows={WD: ""}), ADMISSION)

        assert world.call_log.operations() == ["setDIDRouting"]
        assert _number(world) == f"account:{LINE}"


class TestContactSends:
    @pytest.mark.parametrize(
        ("emergency", "windows", "routing"),
        [
            (True, (OFFICE,), f"account:{LINE}"),
            (False, (OFFICE,), "tc:wd"),
            (False, (), f"account:{LINE}"),
        ],
    )
    async def test_a_new_contacts_filter(
        self, adapter, world, emergency, windows, routing
    ):
        new = PolicyContact(GRANDMA, "3035551111", "Grandma", emergency)
        desired = policy(contacts=(new,), windows=windows)
        current = PolicyHandles(windows={WD: "wd"} if windows else {})
        change = PolicyChange(contacts=frozenset({GRANDMA}))

        handles = await adapter.apply(desired, current, change)

        (created,) = _sent(world, "setCallerIDFiltering")
        assert "filter" not in created
        assert created["routing"] == routing
        assert handles.contacts[GRANDMA]

    async def test_a_contact_added_while_off_rings_the_phone(self, adapter, world):
        # Rows disabled before D8 may still hold a condition's id.
        desired = policy(enabled=False, windows=(OFFICE,))
        change = PolicyChange(contacts=frozenset({GRANDMA}))

        await adapter.apply(desired, PolicyHandles(windows={WD: "stale"}), change)

        (created,) = _sent(world, "setCallerIDFiltering")
        assert created["routing"] == f"account:{LINE}"

    async def test_an_emergency_toggle_re_routes_the_filter_in_place(
        self, adapter, world
    ):
        _filter(world, "f1")
        toggled = PolicyContact(GRANDMA, "3035551111", "Grandma", True)
        desired = policy(contacts=(toggled,), windows=(OFFICE,))
        current = PolicyHandles(contacts={GRANDMA: "f1"}, windows={WD: "wd"})
        world.call_log.clear()

        handles = await adapter.apply(
            desired, current, PolicyChange(contacts=frozenset({GRANDMA}))
        )

        (routed,) = _sent(world, "setCallerIDFiltering")
        assert (routed["filter"], routed["routing"]) == ("f1", f"account:{LINE}")
        assert handles.contacts[GRANDMA] == "f1"
        assert "delCallerIDFiltering" not in world.call_log.operations()

    async def test_sync_makes_a_filter_for_a_contact_without_one(self, adapter, world):
        _filter(world, "f2", "3035552222")
        _tc(world, "wd")
        current = PolicyHandles({GRANDMA: "", DOCTOR: "f2"}, {WD: "wd"})
        change = PolicyChange(
            aspects=frozenset({PolicyAspect.HOURS}),
            contacts=frozenset({GRANDMA, DOCTOR}),
        )

        handles = await adapter.apply(policy(windows=(OFFICE,)), current, change)

        created = [p for p in _sent(world, "setCallerIDFiltering") if "filter" not in p]
        assert [p["callerid"] for p in created] == ["3035551111"]
        assert handles.contacts[GRANDMA]
        assert handles.contacts[DOCTOR] == "f2"


class TestContactSelfHeal:
    """§3.3 self-heal for contact changes (D18): controls on, windows set
    and the entry condition unknown, so the hours are rebuilt rather than
    the contact ringing at every hour."""

    @pytest.mark.parametrize("operation", ["add", "remove", "emergency"])
    async def test_a_contact_change_rebuilds_unknown_hours(
        self, adapter, world, operation
    ):
        _with_filters(world)
        grandma, doctor = policy().contacts
        contacts = {
            "add": (grandma, doctor),
            "remove": (doctor,),
            "emergency": (replace(grandma, emergency=True), doctor),
        }[operation]
        current = PolicyHandles(
            {GRANDMA: "f1", DOCTOR: "f2"} if operation != "add" else {DOCTOR: "f2"},
            {WD: ""},
        )
        if operation == "add":
            world.filters[:] = [f for f in world.filters if f.filtering == "f2"]
        desired = policy(contacts=contacts, windows=(OFFICE,))

        handles = await adapter.apply(
            desired, current, PolicyChange(contacts=frozenset({GRANDMA}))
        )

        tc = handles.windows[WD]
        assert tc, "the hours were rebuilt"
        assert _number(world) == "vm:101"  # strangers: voicemail
        routing = _filters(world)
        if operation == "remove":
            assert "3035551111" not in routing
        else:
            expected = f"account:{LINE}" if operation == "emergency" else f"tc:{tc}"
            assert routing["3035551111"] == expected
        assert routing["3035552222"] == f"account:{LINE}"  # the emergency one

    async def test_known_hours_are_not_rebuilt(self, adapter, world):
        _with_filters(world)
        _tc(world, "wd")
        world.call_log.clear()
        desired = policy(windows=(OFFICE,))
        current = PolicyHandles({GRANDMA: "f1", DOCTOR: "f2"}, {WD: "wd"})
        toggled = replace(desired, contacts=(desired.contacts[1],))

        await adapter.apply(
            toggled, current, PolicyChange(contacts=frozenset({GRANDMA}))
        )

        assert "setTimeCondition" not in world.call_log.operations()

    async def test_the_lock_never_rebuilds_hours(self, adapter, world):
        world.call_log.clear()
        desired = policy(windows=(OFFICE,))

        await adapter.apply(
            desired, PolicyHandles(BOTH_FILTERS.contacts, {WD: ""}), INTERNATIONAL
        )

        assert "setTimeCondition" not in world.call_log.operations()


class TestOffAndLockSends:
    async def test_turning_off_points_filters_at_the_phone_then_deletes(
        self, adapter, world
    ):
        _with_filters(world)
        _tc(world, "wd")
        _tc(world, "we")
        current = PolicyHandles(BOTH_FILTERS.contacts, {WD: "wd", WE: "we"})
        world.call_log.clear()

        handles = await adapter.reconcile(
            policy(enabled=False, windows=(OFFICE, WEEKEND)), current
        )

        assert _number(world) == f"account:{LINE}"
        assert set(_filters(world).values()) == {f"account:{LINE}"}
        ops = world.call_log.operations()
        last_filter = max(i for i, op in enumerate(ops) if op == "setCallerIDFiltering")
        assert ops.index("delTimeCondition") > last_filter
        assert "delCallerIDFiltering" not in ops
        assert handles == PolicyHandles(BOTH_FILTERS.contacts, {WD: "", WE: ""})

    async def test_a_failed_turn_off_keeps_the_filter_refs(self, adapter, world):
        _with_filters(world)
        _tc(world, "wd")
        current = PolicyHandles(BOTH_FILTERS.contacts, {WD: "wd"})
        world.faults.add(on("delTimeCondition", effect=FAILED))

        with pytest.raises(PolicyApplyError) as info:
            await adapter.reconcile(policy(enabled=False, windows=(OFFICE,)), current)

        assert info.value.handles == current

    async def test_filters_are_never_deleted_across_off_and_on(self, adapter, world):
        """No caller (an emergency contact above all) is ever without a
        filter, and the refs this app holds stay the provider's."""
        _with_filters(world)
        busy = policy(windows=(OFFICE,), after_hours=AfterHoursAction.BUSY)
        handles = await adapter.apply(busy, BOTH_FILTERS, HOURS)
        handles = await adapter.reconcile(replace(busy, enabled=False), handles)
        handles = await adapter.reconcile(busy, handles)
        handles = await adapter.apply(replace(busy, windows=()), handles, HOURS)

        assert "delCallerIDFiltering" not in world.call_log.operations()
        assert handles.contacts == BOTH_FILTERS.contacts
        assert _ids(world.filters, "filtering") == {"f1", "f2"}

    @pytest.mark.parametrize(("locked", "sent"), [(False, "0"), (True, "1")])
    async def test_the_lock_is_sent_with_the_lines_config(
        self, adapter, world, locked, sent
    ):
        world.call_log.clear()

        await adapter.apply(
            policy(lock_international=locked), PolicyHandles(), INTERNATIONAL
        )

        assert world.call_log.operations()[-2:] == ["getSubAccounts", "setSubAccount"]
        (written,) = _sent(world, "setSubAccount")
        # The line's own config, as read: its id and its settings.
        assert (written["id"], written["callerid_number"]) == ("1", DID)
        assert written["lock_international"] == sent


def _none() -> tuple[PolicyHandles, PolicyChange]:
    """No stored handles, change the hours."""
    return PolicyHandles(), HOURS
