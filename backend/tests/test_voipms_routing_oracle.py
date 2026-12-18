"""The VoIP.ms routing oracle's own rules (WS8b §9.3, §9.4), including the
one minute where it and ``decide`` disagree."""

from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

from app.call_decision import CallOutcome, in_ringing_hours
from app.devtools.provider_mocks.voipms.world import (
    CallerIdFilter,
    Did,
    Mailbox,
    SubAccount,
    TimeCondition,
    VoipMsWorld,
)
from app.models.call_policy import PolicyWindow
from app.models.parental_controls import ScheduleType
from tests.voipms_routing_oracle import BROKEN, decide, route

NY = ZoneInfo("America/New_York")
DID = "3035550100"
GRANDMA = "3035551111"
RING, VOICEMAIL, BUSY = CallOutcome.RING, CallOutcome.VOICEMAIL, CallOutcome.BUSY


def tc(tc_id: str, start: str, end: str, days: str = "mon;fri", **kw) -> TimeCondition:
    (sh, sm), (eh, em) = start.split(":"), end.split(":")
    first, last = days.split(";")
    return TimeCondition(
        timecondition=tc_id,
        name=f"HB_{tc_id}",
        routing_match=kw.get("match", "account:line"),
        routing_nomatch=kw.get("nomatch", "vm:101"),
        starthour=sh,
        startminute=sm,
        endhour=eh,
        endminute=em,
        weekdaystart=first,
        weekdayend=last,
    )


def world(routing: str, *tcs: TimeCondition, filters=()) -> VoipMsWorld:
    w = VoipMsWorld()
    w.dids.append(Did(DID, routing))
    w.sub_accounts.append(SubAccount("1", "line"))
    w.mailboxes.append(Mailbox("101"))
    w.time_conditions.extend(tcs)
    w.filters.extend(filters)
    return w


def ny(day: int, hh: int, mm: int, ss: int = 0) -> datetime:
    return datetime(2026, 7, day, hh, mm, ss, tzinfo=NY)  # 13 July = Monday


def test_targets() -> None:
    at = ny(15, 12, 0)
    assert decide(world("account:line"), DID, None, at) == RING
    assert decide(world("vm:101"), DID, None, at) == VOICEMAIL
    assert decide(world("sys:busy"), DID, None, at) == BUSY
    assert decide(world("tc:404"), DID, None, at) == BROKEN
    assert decide(world("fwd:9"), DID, None, at) == BROKEN
    assert decide(world("account:"), DID, None, at) == BROKEN


def test_a_matching_filter_wins_over_the_number() -> None:
    w = world(
        "vm:101", filters=[CallerIdFilter("f1", GRANDMA, DID, "account:line", "")]
    )
    at = ny(15, 12, 0)
    assert decide(w, DID, GRANDMA, at) == RING
    assert decide(w, DID, "1" + GRANDMA, at) == RING
    assert decide(w, DID, "3035559999", at) == VOICEMAIL
    assert decide(w, DID, None, at) == VOICEMAIL
    assert decide(w, DID, "5551111", at) == VOICEMAIL


def test_a_filter_on_another_number_does_not_apply() -> None:
    w = world(
        "vm:101",
        filters=[CallerIdFilter("f1", GRANDMA, "3035550199", "account:line", "")],
    )
    assert decide(w, DID, GRANDMA, ny(15, 12, 0)) == VOICEMAIL


def test_the_end_minute_is_inclusive_unlike_decide() -> None:
    w = world("tc:1", tc("1", "07:00", "20:00"))
    assert decide(w, DID, None, ny(15, 7, 0)) == RING
    assert decide(w, DID, None, ny(15, 6, 59, 59)) == VOICEMAIL
    assert decide(w, DID, None, ny(15, 20, 0)) == RING  # VoIP.ms: inside
    assert decide(w, DID, None, ny(15, 20, 0, 59)) == RING
    assert decide(w, DID, None, ny(15, 20, 1)) == VOICEMAIL
    # decide: the end minute is outside (half-open, §2.1).
    window = (PolicyWindow(ScheduleType.WEEKDAY, time(7, 0), time(20, 0)),)
    assert in_ringing_hours(window, "America/New_York", ny(15, 20, 0)) is False


def test_reference_midnight_agrees_with_decide() -> None:
    # An end on reference-clock midnight is pushed as 23:59 inclusive: the
    # window ends exactly at midnight, as decide's half-open 00:00 does.
    w = world("tc:1", tc("1", "18:00", "23:59", days="mon;sun"))
    assert decide(w, DID, None, ny(15, 23, 59, 59)) == RING
    assert decide(w, DID, None, ny(16, 0, 0)) == VOICEMAIL
    window = (PolicyWindow(ScheduleType.WEEKDAY, time(18, 0), time(0, 0)),)
    assert in_ringing_hours(window, "America/New_York", ny(15, 23, 59, 59)) is True
    assert in_ringing_hours(window, "America/New_York", ny(16, 0, 0)) is False


def test_days_and_several_ranges() -> None:
    # A weekday night as the app pushes it: Mon-Fri evenings, Tue-Sat mornings.
    night = TimeCondition(
        timecondition="1",
        routing_match="account:line",
        routing_nomatch="vm:101",
        starthour="19;00",
        startminute="00;00",
        endhour="23;06",
        endminute="59;59",
        weekdaystart="mon;tue",
        weekdayend="fri;sat",
    )
    w = world("tc:1", night)
    assert decide(w, DID, None, ny(17, 22, 0)) == RING  # Friday evening
    assert decide(w, DID, None, ny(18, 3, 0)) == RING  # Saturday morning
    assert decide(w, DID, None, ny(18, 22, 0)) == VOICEMAIL  # Saturday evening
    assert decide(w, DID, None, ny(13, 3, 0)) == VOICEMAIL  # Monday morning


def test_ranges_are_read_on_the_reference_clock() -> None:
    w = world("tc:1", tc("1", "09:00", "17:00"))
    # 08:30 in Denver is 10:30 Eastern: inside.
    assert decide(w, DID, None, datetime(2026, 7, 15, 14, 30, tzinfo=UTC)) == RING


def test_conditions_chain_and_stop() -> None:
    w = world(
        "tc:1",
        tc("1", "07:00", "12:00", nomatch="tc:2"),
        tc("2", "13:00", "18:00", nomatch="sys:busy"),
    )
    assert decide(w, DID, None, ny(15, 9, 0)) == RING
    assert decide(w, DID, None, ny(15, 15, 0)) == RING
    assert decide(w, DID, None, ny(15, 12, 30)) == BUSY
    loop = world("tc:1", tc("1", "07:00", "08:00", nomatch="tc:1"))
    assert decide(loop, DID, None, ny(15, 12, 0)) == BROKEN


def test_a_ragged_condition_is_broken() -> None:
    bad = tc("1", "07:00", "20:00")
    bad.starthour = "07;08"
    assert decide(world("tc:1", bad), DID, None, ny(15, 12, 0)) == BROKEN


def test_a_target_that_does_not_exist_is_broken() -> None:
    at = ny(15, 12, 0)
    assert decide(world("vm:999"), DID, None, at) == BROKEN
    assert decide(world("account:someone_else"), DID, None, at) == BROKEN
    assert route(world("vm:101"), DID, None, at) == (VOICEMAIL, "vm:101")
    assert route(world("tc:404"), DID, None, at) == (BROKEN, "tc:404")


def test_a_wrapping_day_span_is_broken() -> None:
    w = world("tc:1", tc("1", "07:00", "20:00", days="sun;mon"))
    assert decide(w, DID, None, ny(19, 12, 0)) == BROKEN


def test_two_filters_for_one_caller_are_broken() -> None:
    w = world(
        "vm:101",
        filters=[
            CallerIdFilter("f1", GRANDMA, DID, "account:line", ""),
            CallerIdFilter("f2", "1" + GRANDMA, DID, "sys:busy", ""),
        ],
    )
    assert decide(w, DID, GRANDMA, ny(15, 12, 0)) == BROKEN
    assert decide(w, DID, "3035559999", ny(15, 12, 0)) == VOICEMAIL
