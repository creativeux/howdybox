"""WS8b parity scenarios (spec §8.2): every parental-controls operation, its
happy paths and one proven failure path, in both tenancies, recorded at the
provider boundary and compared with the frozen v0 baseline (§8.3).

Each failure row states the fault's effect, whether the write still applied,
how many times it must fire and how many matching calls it lets pass first
(``after``); the teardown check fails a scenario whose fault fired any other
number of times.
"""

import json
from datetime import date

import pytest

from app.devtools.provider_mocks.faults import drop, on, status
from app.devtools.provider_mocks.voipms.world import CallerIdFilter
from app.models.parental_controls import ScheduleType
from tests.parity.conftest import FROZEN_AT
from tests.parity.harness import (
    DID,
    DOCTOR,
    GRANDMA,
    OVERNIGHT,
    WEEKDAY,
    WEEKEND,
    Env,
    Scenario,
    Step,
    check,
    environment,
    normalise,
    run,
    unfired,
)

# A provider error the app does not treat specially: a definite failure.
FAILED = status("internal_error", "parity test failure")

LATER_WEEKDAY = {**WEEKDAY, "active_end": "21:00"}
LATER_WEEKEND = {**WEEKEND, "active_end": "22:00"}


# --- request shorthands ----------------------------------------------------------


def enable(**body: str) -> Step:
    return Step("POST", "controls/enable", body or {})


DISABLE = Step("POST", "controls/disable")


def contact(number: str, name: str, *, emergency: bool = False) -> Step:
    return Step(
        "POST",
        "contacts",
        {"phone_number": number, "display_name": name, "emergency": emergency},
    )


def emergency(index: int, value: bool) -> Step:
    return Step("PUT", f"contacts/{{contact{index}}}/emergency", {"emergency": value})


def remove(index: int) -> Step:
    return Step("DELETE", f"contacts/{{contact{index}}}")


def schedules(*windows: dict[str, str]) -> Step:
    return Step("PUT", "schedule", {"schedules": list(windows)})


REMOVE_SCHEDULES = Step("DELETE", "schedule")


def after_hours(action: str) -> Step:
    return Step("PUT", "controls/after-hours", {"after_hours_action": action})


def timezone(zone: str) -> Step:
    return Step("PUT", "timezone", {"timezone": zone})


def lock(value: bool) -> Step:
    return Step("PUT", "controls/lock-international", {"lock_international": value})


def allow_all(value: bool) -> Step:
    return Step("PUT", "controls/allow-all", {"allow_all_callers": value})


SYNC = Step("POST", f"/api/diagnostics/remediate/parental-controls-sync?did={DID}")


def on_with(
    *windows: dict[str, str], contacts: int = 0, off: bool = False
) -> tuple[Step, ...]:
    """Setup: controls on, then ``contacts`` contacts (Grandma, then the
    doctor as an emergency contact), then ``windows``; optionally off again."""
    steps: list[Step] = [enable()]
    people = [contact(GRANDMA, "Grandma"), contact(DOCTOR, "Doctor", emergency=True)]
    steps += people[:contacts]
    if windows:
        steps.append(schedules(*windows))
    if off:
        steps.append(DISABLE)
    return tuple(steps)


# --- prepare hooks (state changed behind the app's back) --------------------------


def _filter_gone(index: int):
    def prepare(env: Env) -> None:
        ref = env.contact_ref(index)
        env.world.filters = [f for f in env.world.filters if f.filtering != ref]

    return prepare


def _contact_ref_cleared(index: int):
    def prepare(env: Env) -> None:
        env.set_contact_ref(index, "")

    return prepare


def _entry_ref_cleared(env: Env) -> None:
    env.set_schedule_ref(ScheduleType.WEEKDAY, "")


def _grandma_already_filtered(env: Env) -> None:
    env.world.filters.append(
        CallerIdFilter("flt-elsewhere", GRANDMA, DID, "account:100000_kitchen", "")
    )


# --- the scenarios ----------------------------------------------------------------

SCENARIOS = [
    # enable
    Scenario("enable_first_auto_box", [enable()], boxes=0),
    Scenario("enable_first_one_box", [enable()], boxes=1),
    Scenario("enable_first_explicit_box", [enable(voicemail_id="102")], boxes=2),
    Scenario(
        "reenable_two_windows_and_contacts",
        [enable()],
        setup=on_with(WEEKDAY, WEEKEND, contacts=2, off=True),
    ),
    Scenario(
        "reenable_explicit_box",
        [enable(voicemail_id="102")],
        setup=(enable(voicemail_id="101"), DISABLE),
        boxes=2,
    ),
    Scenario(
        "enable_first_box_number_taken",
        [enable()],
        boxes=0,
        foreign_boxes=1,
        # Mailbox numbers are shared across the provider account: 101 is a
        # neighbour's, so the household's box is created under another.
        tenancies=("shared",),
    ),
    Scenario(
        "enable_first_explicit_box_not_ours",
        [enable(voicemail_id="101")],
        boxes=1,
        foreign_boxes=1,
        tenancies=("shared",),
    ),
    Scenario(
        "enable_first_fails_at_set_sub_account",
        [enable()],
        faults=[on("setSubAccount", effect=FAILED)],
    ),
    Scenario(
        "reenable_fails_at_weekday_time_condition",
        [enable()],
        setup=on_with(WEEKDAY, WEEKEND, contacts=2, off=True),
        # Weekend is rebuilt first, so the weekday create is the second.
        faults=[on("setTimeCondition", effect=FAILED, after=1)],
    ),
    # disable
    Scenario(
        "disable_two_windows_two_contacts",
        [DISABLE],
        setup=on_with(WEEKDAY, WEEKEND, contacts=2),
    ),
    Scenario(
        "disable_fails_at_second_time_condition_delete",
        [DISABLE],
        setup=on_with(WEEKDAY, WEEKEND, contacts=2),
        faults=[on("delTimeCondition", effect=FAILED, after=1)],
    ),
    # add contact
    Scenario("add_contact", [contact(GRANDMA, "Grandma")], setup=on_with(WEEKDAY)),
    Scenario(
        "add_emergency_contact",
        [contact(DOCTOR, "Doctor", emergency=True)],
        setup=on_with(WEEKDAY),
    ),
    Scenario(
        "add_contact_while_off",
        [contact(GRANDMA, "Grandma")],
        setup=on_with(WEEKDAY, off=True),
    ),
    Scenario(
        "add_contact_with_an_existing_filter",
        [contact(GRANDMA, "Grandma")],
        setup=on_with(WEEKDAY),
        prepare=_grandma_already_filtered,
    ),
    Scenario(
        "add_contact_fails_definitely",
        [contact(GRANDMA, "Grandma")],
        setup=on_with(WEEKDAY),
        faults=[on("setCallerIDFiltering", effect=FAILED)],
    ),
    Scenario(
        "add_contact_applied_but_answer_lost",
        [contact(GRANDMA, "Grandma")],
        setup=on_with(WEEKDAY),
        # The read-back finds the filter and adopts it: one firing.
        faults=[on("setCallerIDFiltering", effect=drop(), apply=True)],
    ),
    Scenario(
        "add_contact_lost_twice",
        [contact(GRANDMA, "Grandma")],
        setup=on_with(WEEKDAY),
        # Not applied either time: the single retry is defeated.
        faults=[on("setCallerIDFiltering", effect=drop(), times=2)],
    ),
    # set emergency
    Scenario(
        "set_emergency_on", [emergency(0, True)], setup=on_with(WEEKDAY, contacts=1)
    ),
    Scenario(
        "set_emergency_same_value",
        [emergency(0, False)],
        setup=on_with(WEEKDAY, contacts=1),
    ),
    Scenario(
        "set_emergency_with_a_stale_handle",
        [emergency(0, True)],
        setup=on_with(WEEKDAY, contacts=1),
        prepare=_filter_gone(0),
    ),
    Scenario(
        "set_emergency_fails_in_place",
        [emergency(0, True)],
        setup=on_with(WEEKDAY, contacts=1),
        faults=[on("setCallerIDFiltering", effect=FAILED)],
    ),
    # remove contact
    Scenario("remove_contact", [remove(0)], setup=on_with(WEEKDAY, contacts=1)),
    Scenario(
        "remove_contact_without_a_ref",
        [remove(0)],
        setup=on_with(WEEKDAY, contacts=1),
        prepare=_contact_ref_cleared(0),
    ),
    Scenario(
        "remove_contact_already_gone",
        [remove(0)],
        setup=on_with(WEEKDAY, contacts=1),
        prepare=_filter_gone(0),
    ),
    Scenario(
        "remove_contact_lost_twice",
        [remove(0)],
        setup=on_with(WEEKDAY, contacts=1),
        faults=[on("delCallerIDFiltering", effect=drop(), times=2)],
    ),
    Scenario(
        "remove_contact_applied_but_answer_lost",
        [remove(0)],
        setup=on_with(WEEKDAY, contacts=1),
        faults=[on("delCallerIDFiltering", effect=drop(), apply=True)],
    ),
    # schedules
    Scenario("schedules_one_window", [schedules(WEEKDAY)], setup=on_with(contacts=2)),
    Scenario(
        "schedules_two_windows",
        [schedules(WEEKDAY, WEEKEND)],
        setup=on_with(contacts=2),
    ),
    Scenario("schedules_overnight", [schedules(OVERNIGHT)], setup=on_with(contacts=1)),
    Scenario(
        "schedules_while_off",
        [schedules(WEEKDAY)],
        setup=on_with(contacts=1, off=True),
    ),
    Scenario(
        "schedules_add_second_kind",
        [schedules(WEEKEND)],
        setup=on_with(WEEKDAY, contacts=1),
    ),
    Scenario(
        "schedules_fail_at_second_time_condition",
        [schedules(LATER_WEEKDAY, LATER_WEEKEND)],
        setup=on_with(WEEKDAY, WEEKEND, contacts=2),
        # Each window is deleted, then created: this fails the weekend
        # create after its delete, with the weekday already replaced.
        faults=[on("setTimeCondition", effect=FAILED, after=1)],
    ),
    Scenario(
        "schedules_first_save_fails_at_second_time_condition",
        [schedules(WEEKDAY, WEEKEND)],
        setup=on_with(contacts=2),
        faults=[on("setTimeCondition", effect=FAILED, after=1)],
    ),
    Scenario(
        "schedules_empty_window",
        [
            schedules(
                {
                    "schedule_type": "weekday",
                    "active_start": "08:00",
                    "active_end": "08:00",
                }
            )
        ],
        setup=on_with(WEEKDAY, contacts=1),
    ),
    # remove schedules
    Scenario(
        "remove_schedules_two_windows",
        [REMOVE_SCHEDULES],
        setup=on_with(WEEKDAY, WEEKEND, contacts=2),
    ),
    Scenario(
        "remove_schedules_while_off",
        [REMOVE_SCHEDULES],
        setup=on_with(WEEKDAY, WEEKEND, contacts=1, off=True),
    ),
    Scenario(
        "remove_schedules_fails_at_routing",
        [REMOVE_SCHEDULES],
        setup=on_with(WEEKDAY, WEEKEND, contacts=2),
        faults=[on("setDIDRouting", effect=FAILED)],
    ),
    # after-hours action
    Scenario(
        "after_hours_with_windows",
        [after_hours("busy")],
        setup=on_with(WEEKDAY, WEEKEND, contacts=1),
    ),
    Scenario(
        "after_hours_without_windows",
        [after_hours("busy")],
        setup=on_with(contacts=1),
    ),
    Scenario(
        "after_hours_while_off",
        [after_hours("busy")],
        setup=on_with(WEEKDAY, contacts=1, off=True),
    ),
    Scenario(
        "after_hours_fails_at_routing_without_windows",
        [after_hours("busy")],
        setup=on_with(contacts=1),
        faults=[on("setDIDRouting", effect=FAILED)],
    ),
    Scenario(
        "after_hours_fails_at_weekday_time_condition",
        [after_hours("busy")],
        setup=on_with(WEEKDAY, WEEKEND, contacts=1),
        faults=[on("setTimeCondition", effect=FAILED, after=1)],
    ),
    # timezone
    Scenario(
        "timezone_denver_with_windows",
        [timezone("America/Denver")],
        setup=on_with(WEEKDAY, WEEKEND, contacts=1),
    ),
    Scenario(
        "timezone_on_without_windows",
        [timezone("America/Denver")],
        setup=on_with(contacts=1),
    ),
    Scenario(
        "timezone_while_off",
        [timezone("America/Denver")],
        setup=on_with(WEEKDAY, contacts=1, off=True),
    ),
    Scenario(
        "timezone_fails_at_first_time_condition",
        [timezone("America/Denver")],
        setup=on_with(WEEKDAY, WEEKEND, contacts=1),
        faults=[on("setTimeCondition", effect=FAILED)],
    ),
    # international lock
    Scenario(
        "lock_international_off_then_on", [lock(False), lock(True)], setup=on_with()
    ),
    Scenario("lock_international_same_value", [lock(True)], setup=on_with()),
    Scenario(
        "lock_international_fails",
        [lock(False)],
        setup=on_with(),
        faults=[on("setSubAccount", effect=FAILED)],
    ),
    # allow all callers
    Scenario("allow_all_without_windows", [allow_all(True)], setup=on_with(contacts=1)),
    Scenario(
        "allow_all_with_windows",
        [allow_all(True)],
        setup=on_with(WEEKDAY, WEEKEND, contacts=1),
    ),
    Scenario(
        "allow_all_with_an_empty_entry_ref",
        [allow_all(True)],
        setup=on_with(WEEKDAY, WEEKEND, contacts=1),
        prepare=_entry_ref_cleared,
    ),
    Scenario(
        "allow_all_fails_at_routing",
        [allow_all(True)],
        setup=on_with(contacts=1),
        faults=[on("setDIDRouting", effect=FAILED)],
    ),
    # sync
    Scenario(
        "sync_two_windows_and_contacts",
        [SYNC],
        setup=on_with(WEEKDAY, WEEKEND, contacts=2),
    ),
    Scenario("sync_while_off", [SYNC], setup=on_with(WEEKDAY, contacts=1, off=True)),
    Scenario(
        "sync_fails_at_first_contact",
        [SYNC],
        setup=on_with(WEEKDAY, WEEKEND, contacts=2),
        faults=[on("setCallerIDFiltering", effect=FAILED)],
    ),
]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.name)
def test_parity(scenario: Scenario, tenancy: str, tmp_path, frozen_clock) -> None:
    if tenancy not in scenario.tenancies:
        pytest.skip(f"{scenario.name} runs in {scenario.tenancies} only")
    with environment(tmp_path, tenancy, scenario.boxes, scenario.foreign_boxes) as env:
        record = normalise(run(env, scenario), env.allocated)
    today = date.today().isoformat()
    if today != FROZEN_AT.date().isoformat():
        assert today not in json.dumps(record), (
            "the recording holds today's date: a clock read is not frozen"
        )
    assert not unfired(record), f"faults did not fire as declared: {unfired(record)}"
    check(record)


def test_scenario_names_are_unique() -> None:
    names = [s.name for s in SCENARIOS]
    assert len(names) == len(set(names))
