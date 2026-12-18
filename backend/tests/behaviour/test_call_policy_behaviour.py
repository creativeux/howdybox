"""The behaviour suite (WS8b §9.4): after each operation, the provider does
what HowdyBox means, for every caller all week. On VoIP.ms that is the
oracle over the mock's world; on the memory (call-time) provider it is
``decide`` over ``policy_for``, so there the suite checks the policy the
service builds and that no handle is stored.

Expected failures are strict xfails that cite the deviation (§8.4) that
fixes them, on the variants it affects; a fixed deviation turns its xfail
into a failure, which is the cue to remove it.
"""

from datetime import UTC, date, datetime, time, timedelta

import pytest

from app.devtools.provider_mocks.faults import drop, on, status
from app.models.parental_controls import ScheduleType
from tests.behaviour.conftest import VOIPMS
from tests.behaviour.suite import (
    BUSY,
    RING,
    STRANGER,
    SUMMER_WEEK,
    SYNC,
    VOICEMAIL,
    WINTER_WEEK,
    add_contact,
    add_family,
    agree,
    assert_no_orphans,
    assert_refs_exist,
    assert_sound,
    at,
    call,
    clear_provider_calls,
    done,
    enable,
    expect,
    held_policy,
    inject,
    ok,
    probes,
    provider_calls,
    set_windows,
    stored_policy,
    sync,
    window,
)
from tests.parity.harness import DID, DOCTOR, GRANDMA, Env
from tests.voipms_routing_oracle import BROKEN

FAILED = status("internal_error", "behaviour test failure")

WED, FRI, SAT, SUN, MON = (date(2026, 7, d) for d in (15, 17, 18, 19, 20))

DAY = window("weekday", "07:00", "20:00")
WEEKEND = window("weekend", "09:00", "21:00")
NIGHT = window("weekday", "19:00", "07:00")
WEEKEND_NIGHT = window("weekend", "21:00", "08:00")


def deviation(deviation_id: str, why: str, variants=VOIPMS):
    return pytest.mark.deviation(deviation_id, why, variants=variants)


voipms_only = pytest.mark.voipms_only


def fails(env: Env, method: str, path: str, body=None) -> None:
    """The request fails, and says why in a ``detail`` string (§9.4)."""
    status_code, payload = call(env, method, path, body)
    assert status_code >= 500, (status_code, payload)
    assert isinstance(payload, dict) and isinstance(payload.get("detail"), str)
    assert payload["detail"].strip()


def _on_with(env: Env, *windows: dict[str, str]) -> None:
    enable(env)
    add_family(env)
    if windows:
        set_windows(env, *windows)


# --- B1-B4: the basics ----------------------------------------------------------------


@pytest.mark.smoke
def test_b1_enable_with_no_windows(env: Env) -> None:
    agree(env)  # before: the line rings for everyone
    expect(env, STRANGER, at(WED, 12, 17), RING)
    enable(env)
    add_family(env)
    agree(env)
    assert_sound(env)
    expect(env, GRANDMA, at(WED, 3, 17), RING)
    expect(env, STRANGER, at(WED, 12, 17), VOICEMAIL)


def test_b2_allow_all(env: Env) -> None:
    _on_with(env)
    ok(env, "PUT", "controls/allow-all", {"allow_all_callers": True})
    agree(env)
    expect(env, STRANGER, at(WED, 3, 17), RING)
    set_windows(env, DAY)
    agree(env)
    assert_sound(env)
    expect(env, STRANGER, at(WED, 12, 17), RING)
    expect(env, STRANGER, at(WED, 22, 17), VOICEMAIL)


@pytest.mark.parametrize("allow_all", [False, True])
@pytest.mark.parametrize("action, held", [("voicemail", VOICEMAIL), ("busy", BUSY)])
def test_b3_one_weekday_window(env: Env, allow_all, action, held) -> None:
    _on_with(env, DAY)
    ok(env, "PUT", "controls/after-hours", {"after_hours_action": action})
    ok(env, "PUT", "controls/allow-all", {"allow_all_callers": allow_all})
    agree(env)
    assert_sound(env)
    in_hours, out, saturday = at(WED, 12, 17), at(WED, 22, 17), at(SAT, 12, 17)
    for when in (in_hours, out, saturday):
        expect(env, DOCTOR, when, RING)
    expect(env, GRANDMA, in_hours, RING)
    expect(env, GRANDMA, out, held)
    expect(env, GRANDMA, saturday, held)
    expect(env, STRANGER, in_hours, RING if allow_all else held)
    expect(env, STRANGER, out, held)
    expect(env, STRANGER, saturday, held)


@pytest.mark.smoke
def test_b4_two_windows(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    agree(env)
    assert_sound(env)
    expect(env, GRANDMA, at(SAT, 10, 17), RING)
    expect(env, GRANDMA, at(SAT, 8, 17), VOICEMAIL)


# --- B5-B7: disable, re-enable, remove windows ----------------------------------------


def test_b5_disable(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    ok(env, "POST", "controls/disable")
    agree(env)
    expect(env, STRANGER, at(SAT, 3, 17), RING)
    assert_no_orphans(env)


def test_b5_disable_leaves_no_stale_refs(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    ok(env, "POST", "controls/disable")
    assert_refs_exist(env)


def test_b6_reenable_with_windows(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    ok(env, "POST", "controls/disable")
    enable(env)
    agree(env)
    assert_sound(env)


@pytest.mark.boxes(2)
def test_b6_reenable_with_an_explicit_box(env: Env) -> None:
    enable(env, voicemail_id="101")
    add_family(env)
    ok(env, "POST", "controls/disable")
    enable(env, voicemail_id="102")
    agree(env)
    assert held_policy(env).voicemail_ref == "102"
    if env.memory is None:
        assert {d.routing for d in env.world.dids if d.did == DID} == {"vm:102"}


def test_b7_remove_windows(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    ok(env, "DELETE", "schedule")
    agree(env)
    assert_sound(env)
    expect(env, GRANDMA, at(SAT, 3, 17), RING)
    expect(env, STRANGER, at(WED, 12, 17), VOICEMAIL)


# --- B8-B11 ---------------------------------------------------------------------------


def test_b8_denver(env: Env) -> None:
    _on_with(env, window("weekday", "16:00", "22:30"))
    ok(env, "PUT", "timezone", {"timezone": "America/Denver"})
    agree(env)
    assert_sound(env)
    # 22:17 in Denver is 00:17 Eastern: the window splits only on VoIP.ms's
    # clock, and Friday night runs into Saturday there.
    expect(env, GRANDMA, at(FRI, 22, 17, "America/Denver"), RING)
    expect(env, GRANDMA, at(SAT, 16, 17, "America/Denver"), VOICEMAIL)
    expect(env, GRANDMA, at(MON, 15, 43, "America/Denver"), VOICEMAIL)


def test_b8_eastern_then_denver_moves_the_hours(env: Env) -> None:
    _on_with(env, DAY)
    expect(env, GRANDMA, at(WED, 7, 17), RING)
    ok(env, "PUT", "timezone", {"timezone": "America/Denver"})
    agree(env)
    expect(env, GRANDMA, at(WED, 7, 17), VOICEMAIL)  # 05:17 in Denver
    expect(env, GRANDMA, at(WED, 21, 17), RING)  # 19:17 in Denver


def test_b9_emergency_toggle(env: Env) -> None:
    _on_with(env, DAY)
    ok(env, "PUT", "contacts/{contact0}/emergency", {"emergency": True})
    agree(env)
    expect(env, GRANDMA, at(WED, 22, 17), RING)
    ok(env, "PUT", "contacts/{contact0}/emergency", {"emergency": False})
    agree(env)
    assert_sound(env)
    expect(env, GRANDMA, at(WED, 22, 17), VOICEMAIL)


def test_b10_a_removed_contact_is_unknown(env: Env) -> None:
    _on_with(env, DAY)
    ok(env, "DELETE", "contacts/{contact0}")
    agree(env)
    assert_sound(env)
    expect(env, GRANDMA, at(WED, 12, 17), VOICEMAIL)


def test_b11_an_empty_window_changes_nothing(env: Env) -> None:
    _on_with(env, DAY)
    before = held_policy(env)
    clear_provider_calls(env)
    status_code, _ = call(
        env, "PUT", "schedule", {"schedules": [window("weekday", "08:00", "08:00")]}
    )
    assert status_code == 422
    assert provider_calls(env) == []
    assert held_policy(env) == before
    agree(env)


# --- B12: a failure, then a retry -----------------------------------------------------


def _retry_heals(env: Env, method: str, path: str, body=None) -> None:
    before = stored_policy(env)
    fails(env, method, path, body)
    # A failed request leaves the stored policy as it was (§4.2).
    if before is not None:
        assert stored_policy(env) == before
    ok(env, method, path, body)
    agree(env)


def test_b12_first_enable_failure_leaves_the_line_ringing(env: Env) -> None:
    if env.memory is None:
        # A line that starts unlocked, so the lock's state is observable.
        for sub in env.world.sub_accounts:
            sub.settings["lock_international"] = "0"
    inject(env, on("setSubAccount", effect=FAILED))
    fails(env, "POST", "controls/enable", {})
    # The row shows controls off, holding the line and the box (§4.2).
    stored = stored_policy(env)
    assert stored is not None and not stored.enabled
    agree(env)  # nothing changed for callers: the line still rings
    if env.memory is None:
        # The lock shown is the lock the line has (the failed write was it).
        line = next(a for a in env.world.sub_accounts if a.account == stored.line_ref)
        expected = "1" if stored.lock_international else "0"
        assert line.settings.get("lock_international") == expected


def test_b12_first_enable_retry_heals(env: Env) -> None:
    inject(env, on("setSubAccount", effect=FAILED))
    _retry_heals(env, "POST", "controls/enable", {})
    assert_sound(env)


def test_b12_add_contact_fails_then_retry(env: Env) -> None:
    _on_with(env, DAY)
    inject(env, on("setCallerIDFiltering", effect=FAILED))
    body = {"phone_number": STRANGER, "display_name": "Aunt", "emergency": False}
    fails(env, "POST", "contacts", body)
    agree(env)
    ok(env, "POST", "contacts", body)
    agree(env)
    assert_sound(env)


@voipms_only
def test_b12_schedules_fail_after_a_delete(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    later = [window("weekday", "07:00", "21:00"), window("weekend", "09:00", "22:00")]
    # The weekend condition's create fails after its delete.
    inject(env, on("setTimeCondition", effect=FAILED, after=1))
    fails(env, "PUT", "schedule", {"schedules": later})
    # Until the retry, a contact's route leads to a deleted condition.
    assert BROKEN in {done(env, GRANDMA, w) for w in probes()}
    ok(env, "PUT", "schedule", {"schedules": later})
    agree(env)


def test_b12_schedules_failure_leaves_sound_refs(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    later = [window("weekday", "07:00", "21:00"), window("weekend", "09:00", "22:00")]
    inject(env, on("setTimeCondition", effect=FAILED, after=1))
    call(env, "PUT", "schedule", {"schedules": later})
    assert_sound(env)


def test_b12_remove_contact_applied_but_answer_lost(env: Env) -> None:
    _on_with(env, DAY)
    inject(env, on("delCallerIDFiltering", effect=drop(), apply=True))
    call(env, "DELETE", "contacts/{contact0}")
    ok(env, "DELETE", "contacts/{contact0}")
    agree(env)
    assert_sound(env)


def test_b12_remove_contact_lost_twice_then_retry(env: Env) -> None:
    _on_with(env, DAY)
    inject(env, on("delCallerIDFiltering", effect=drop(), times=2))
    fails(env, "DELETE", "contacts/{contact0}")
    agree(env)  # Grandma is still a contact on both sides
    ok(env, "DELETE", "contacts/{contact0}")
    agree(env)
    assert_sound(env)


def test_b12_disable_fails_then_retry(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    inject(env, on("delTimeCondition", effect=FAILED, after=1))
    _retry_heals(env, "POST", "controls/disable")
    assert_sound(env)


def test_b12_remove_windows_fails_then_retry(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    inject(env, on("delTimeCondition", effect=FAILED))
    _retry_heals(env, "DELETE", "schedule")
    assert_sound(env)


def _reenable_fails(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    ok(env, "POST", "controls/disable")
    inject(env, on("setTimeCondition", effect=FAILED, after=1))
    _retry_heals(env, "POST", "controls/enable", {})


def test_b12_reenable_fails_then_retry(env: Env) -> None:
    _reenable_fails(env)
    assert_refs_exist(env)


def test_b12_reenable_failure_leaves_no_orphan(env: Env) -> None:
    _reenable_fails(env)
    assert_no_orphans(env)


def _sync_fails(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    inject(env, on("setTimeCondition", effect=FAILED, after=1))
    # Sync reports a failure in its body, with a 200.
    status_code, report = call(env, "POST", SYNC)
    assert status_code == 200 and report["success"] is False, report
    assert sync(env)["success"] is True
    agree(env)


def test_b12_sync_fails_then_retry(env: Env) -> None:
    _sync_fails(env)
    assert_refs_exist(env)


def test_b12_sync_failure_leaves_no_orphan(env: Env) -> None:
    _sync_fails(env)
    assert_no_orphans(env)


@pytest.mark.parametrize(
    "path, body, fault",
    [
        (
            "controls/after-hours",
            {"after_hours_action": "busy"},
            on("setTimeCondition", effect=FAILED, after=1),
        ),
        (
            "timezone",
            {"timezone": "America/Denver"},
            on("setTimeCondition", effect=FAILED),
        ),
        (
            "controls/allow-all",
            {"allow_all_callers": True},
            on("setDIDRouting", effect=FAILED),
        ),
        (
            "contacts/{contact0}/emergency",
            {"emergency": True},
            on("setCallerIDFiltering", effect=FAILED),
        ),
    ],
    ids=["after_hours", "timezone", "allow_all", "emergency"],
)
def test_b12_change_fails_then_retry(env: Env, path, body, fault) -> None:
    _on_with(env, DAY, WEEKEND)
    inject(env, fault)
    _retry_heals(env, "PUT", path, body)
    if path == "controls/after-hours":
        assert_refs_exist(env)  # its orphan is D6, below
    else:
        assert_sound(env)


def test_b12_after_hours_failure_leaves_no_orphan(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    inject(env, on("setTimeCondition", effect=FAILED, after=1))
    _retry_heals(env, "PUT", "controls/after-hours", {"after_hours_action": "busy"})
    assert_no_orphans(env)


# --- B13: drift, then sync ------------------------------------------------------------


@pytest.mark.smoke
@voipms_only
def test_b13_sync_restores_routing(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    for d in env.world.dids:
        if d.did == DID:
            d.routing = f"account:{d.routing}"  # hand-edited to ring
    for f in env.world.filters:
        f.routing = "sys:busy"
    report = sync(env)
    assert report["success"] is True
    agree(env)
    assert_sound(env)


@voipms_only
def test_b13_sync_restores_a_deleted_time_condition(env: Env) -> None:
    _on_with(env, DAY, WEEKEND)
    env.world.time_conditions.pop()
    sync(env)
    agree(env)
    assert_sound(env)


@voipms_only
def test_b13_sync_restores_the_international_lock(env: Env) -> None:
    _on_with(env, DAY)
    for sub in env.world.sub_accounts:
        sub.settings["lock_international"] = "0"
    sync(env)
    assert {s.settings["lock_international"] for s in env.world.sub_accounts} == {"1"}


def test_b13_contact_added_with_an_empty_entry_ref(env: Env) -> None:
    _on_with(env, DAY)
    env.set_schedule_ref(ScheduleType.WEEKDAY, "")
    add_contact(env, STRANGER, "Aunt")
    agree(env)


# --- B16-B19: overnight, the other kind's day, busy, odd caller IDs -------------------


def test_b16_overnight(env: Env) -> None:
    _on_with(env, NIGHT)
    agree(env)
    assert_sound(env)
    expect(env, GRANDMA, at(WED, 19, 17), RING)
    expect(env, GRANDMA, at(WED, 23, 43), RING)
    expect(env, GRANDMA, at(WED, 3, 17), RING)
    expect(env, GRANDMA, at(WED, 12, 17), VOICEMAIL)


@pytest.mark.parametrize(
    "windows",
    [(NIGHT,), (WEEKEND_NIGHT,), (NIGHT, WEEKEND_NIGHT)],
    ids=["weekday_only", "weekend_only", "both"],
)
def test_b17_morning_tail_on_the_other_kinds_day(env: Env, windows) -> None:
    _on_with(env, *windows)
    agree(env)
    weekday = NIGHT in windows
    weekend = WEEKEND_NIGHT in windows
    expect(env, GRANDMA, at(SAT, 3, 17), RING if weekday else VOICEMAIL)
    expect(env, GRANDMA, at(MON, 3, 17), RING if weekend else VOICEMAIL)


def test_b18_busy_for_unknown_callers_at_any_hour(env: Env) -> None:
    _on_with(env, DAY)
    ok(env, "PUT", "controls/after-hours", {"after_hours_action": "busy"})
    agree(env)
    for hh in (3, 12, 22):
        expect(env, STRANGER, at(WED, hh, 17), BUSY)
        expect(env, STRANGER, at(SUN, hh, 17), BUSY)


def test_b19_withheld_anonymous_and_short(env: Env) -> None:
    _on_with(env, DAY)
    ok(env, "PUT", "controls/allow-all", {"allow_all_callers": True})
    agree(env)
    for caller in (None, "anonymous", "5551111"):
        expect(env, caller, at(WED, 12, 17), RING)
        expect(env, caller, at(WED, 22, 17), VOICEMAIL)


# --- B20: zones without DST -----------------------------------------------------------


def _pushed_in(week: date) -> datetime:
    """The Wednesday of ``week``, at 17:00 UTC."""
    return datetime.combine(week + timedelta(days=2), time(17, 0), tzinfo=UTC)


@pytest.mark.parametrize("zone", ["America/Phoenix", "Pacific/Honolulu"])
@pytest.mark.parametrize("week", [SUMMER_WEEK, WINTER_WEEK], ids=["summer", "winter"])
def test_b20_same_side_of_a_dst_change(env: Env, clock, zone, week) -> None:
    clock(_pushed_in(week))
    _on_with(env, DAY)
    ok(env, "PUT", "timezone", {"timezone": zone})
    agree(env, week)


@pytest.mark.parametrize("zone", ["America/Phoenix", "Pacific/Honolulu"])
@deviation("CD-006", "pushed before a US DST change, VoIP.ms's hours shift an hour")
def test_b20_across_a_dst_change(env: Env, clock, zone) -> None:
    clock(_pushed_in(SUMMER_WEEK))
    _on_with(env, DAY)
    ok(env, "PUT", "timezone", {"timezone": zone})
    agree(env, WINTER_WEEK)
