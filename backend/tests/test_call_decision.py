"""The call decision table (WS8b §2.1, §3.7): every cell, the hours rule at
its edges, matching, and zones on pinned dates."""

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.call_decision import CallOutcome, decide, in_ringing_hours
from app.models.call_policy import CallPolicy, PolicyContact, PolicyWindow
from app.models.parental_controls import AfterHoursAction, ScheduleType

RING, VOICEMAIL, BUSY = CallOutcome.RING, CallOutcome.VOICEMAIL, CallOutcome.BUSY
WEEKDAY, WEEKEND = ScheduleType.WEEKDAY, ScheduleType.WEEKEND

NY = ZoneInfo("America/New_York")
# Wednesday 15 July 2026 (summer); 18 July is a Saturday, 20 July a Monday.
WED, FRI, SAT, SUN, MON = (date(2026, 7, d) for d in (15, 17, 18, 19, 20))

GRANDMA = "3035551111"
DOCTOR = "3035552222"
STRANGER = "3035559999"

DAY = PolicyWindow(WEEKDAY, time(7, 0), time(20, 0))
WEEKEND_DAY = PolicyWindow(WEEKEND, time(9, 0), time(21, 0))
NIGHT = PolicyWindow(WEEKDAY, time(19, 0), time(7, 0))
WEEKEND_NIGHT = PolicyWindow(WEEKEND, time(21, 0), time(8, 0))


def policy(
    *,
    enabled: bool = True,
    allow_all: bool = False,
    after_hours: AfterHoursAction = AfterHoursAction.VOICEMAIL,
    windows: tuple[PolicyWindow, ...] = (),
    timezone: str = "America/New_York",
) -> CallPolicy:
    return CallPolicy(
        number="3035550100",
        line_ref="line",
        voicemail_ref="101",
        timezone=timezone,
        enabled=enabled,
        allow_all_callers=allow_all,
        after_hours=after_hours,
        lock_international=True,
        contacts=(
            PolicyContact(uuid.uuid4(), GRANDMA, "Grandma", emergency=False),
            PolicyContact(uuid.uuid4(), DOCTOR, "Doctor", emergency=True),
        ),
        windows=windows,
    )


def at(day: date, t: time, zone: ZoneInfo = NY) -> datetime:
    return datetime.combine(day, t, tzinfo=zone)


IN_HOURS = at(WED, time(12, 0))
OUT_OF_HOURS = at(WED, time(22, 0))


# --- every cell of the table, for both after-hours actions --------------------

# (caller, allow-all) -> outcome when off, on with no windows, on in hours,
# on out of hours. ``None`` is "held": the after-hours action.
CELLS = [
    ("emergency", DOCTOR, False, (RING, RING, RING, RING)),
    ("emergency_allow_all", DOCTOR, True, (RING, RING, RING, RING)),
    ("allowed", GRANDMA, False, (RING, RING, RING, None)),
    ("allowed_allow_all", GRANDMA, True, (RING, RING, RING, None)),
    ("unknown_allow_all", STRANGER, True, (RING, RING, RING, None)),
    ("unknown", STRANGER, False, (RING, None, None, None)),
    ("withheld_allow_all", None, True, (RING, RING, RING, None)),
    ("withheld", None, False, (RING, None, None, None)),
    ("anonymous", "anonymous", False, (RING, None, None, None)),
    ("anonymous_allow_all", "Anonymous", True, (RING, RING, RING, None)),
]


@pytest.mark.parametrize(
    "action, held",
    [(AfterHoursAction.VOICEMAIL, VOICEMAIL), (AfterHoursAction.BUSY, BUSY)],
)
@pytest.mark.parametrize(
    "caller, allow_all, expected", [c[1:] for c in CELLS], ids=[c[0] for c in CELLS]
)
def test_every_cell(caller, allow_all, expected, action, held) -> None:
    off, no_windows, in_hours, out_of_hours = (e or held for e in expected)
    base = policy(allow_all=allow_all, after_hours=action)
    windowed = replace(base, windows=(DAY,))
    assert decide(replace(base, enabled=False), caller, IN_HOURS) == off
    assert decide(replace(windowed, enabled=False), caller, OUT_OF_HOURS) == off
    assert decide(base, caller, OUT_OF_HOURS) == no_windows
    assert decide(windowed, caller, IN_HOURS) == in_hours
    assert decide(windowed, caller, OUT_OF_HOURS) == out_of_hours


# --- the hours rule ----------------------------------------------------------------


@pytest.mark.parametrize(
    "windows, when, expected",
    [
        # Half-open: the start minute is in, the end minute is out.
        ((DAY,), at(WED, time(7, 0)), True),
        ((DAY,), at(WED, time(6, 59, 59)), False),
        ((DAY,), at(WED, time(19, 59, 59)), True),
        ((DAY,), at(WED, time(20, 0)), False),
        # A day no window covers is out of hours.
        ((DAY,), at(SAT, time(12, 0)), False),
        ((WEEKEND_DAY,), at(WED, time(12, 0)), False),
        ((WEEKEND_DAY,), at(SUN, time(12, 0)), True),
        ((DAY, WEEKEND_DAY), at(SAT, time(10, 0)), True),
        # Overnight: the evening part and the morning tail.
        ((NIGHT,), at(WED, time(19, 0)), True),
        ((NIGHT,), at(WED, time(23, 30)), True),
        ((NIGHT,), at(WED, time(3, 0)), True),
        ((NIGHT,), at(WED, time(6, 59)), True),
        ((NIGHT,), at(WED, time(7, 0)), False),
        ((NIGHT,), at(WED, time(12, 0)), False),
        ((NIGHT,), at(WED, time(18, 59)), False),
        # Friday night is a weekday night: it runs into Saturday morning...
        ((NIGHT,), at(FRI, time(23, 0)), True),
        ((NIGHT,), at(SAT, time(3, 0)), True),
        ((NIGHT,), at(SAT, time(19, 30)), False),
        # ...and Monday morning is the tail of Sunday night, the weekend's.
        ((NIGHT,), at(MON, time(3, 0)), False),
        ((WEEKEND_NIGHT,), at(MON, time(3, 0)), True),
        ((WEEKEND_NIGHT,), at(MON, time(8, 0)), False),
        ((WEEKEND_NIGHT,), at(SAT, time(3, 0)), False),
        ((WEEKEND_NIGHT,), at(SUN, time(3, 0)), True),
        # Midnight as an end: overnight up to, not including, midnight.
        (
            (PolicyWindow(WEEKDAY, time(18, 0), time(0, 0)),),
            at(WED, time(23, 59)),
            True,
        ),
        ((PolicyWindow(WEEKDAY, time(18, 0), time(0, 0)),), at(WED, time(0, 0)), False),
        # No windows: always in hours.
        ((), at(SAT, time(3, 0)), True),
    ],
)
def test_ringing_hours(windows, when, expected) -> None:
    assert in_ringing_hours(windows, "America/New_York", when) is expected


def test_hours_are_read_on_the_line_clock() -> None:
    # 12:00 UTC is 08:00 in New York (in hours) and 05:00 in Denver (not).
    noon_utc = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)
    assert in_ringing_hours((DAY,), "America/New_York", noon_utc) is True
    assert in_ringing_hours((DAY,), "America/Denver", noon_utc) is False


def test_a_naive_time_is_the_line_wall_clock() -> None:
    naive = datetime(2026, 7, 15, 7, 0)
    assert in_ringing_hours((DAY,), "America/Denver", naive) is True


# --- zones on pinned dates ---------------------------------------------------------

# Each instant is 07:00 local on the pinned date, the start of DAY.
ZONES = [
    # Denver: summer (UTC-6) and winter (UTC-7).
    ("America/Denver", datetime(2026, 7, 15, 13, 0, tzinfo=UTC)),
    ("America/Denver", datetime(2026, 1, 14, 14, 0, tzinfo=UTC)),
    # Phoenix keeps UTC-7 all year.
    ("America/Phoenix", datetime(2026, 7, 15, 14, 0, tzinfo=UTC)),
    ("America/Phoenix", datetime(2026, 1, 14, 14, 0, tzinfo=UTC)),
    # Honolulu keeps UTC-10 all year.
    ("Pacific/Honolulu", datetime(2026, 7, 15, 17, 0, tzinfo=UTC)),
    ("Pacific/Honolulu", datetime(2026, 1, 14, 17, 0, tzinfo=UTC)),
]


@pytest.mark.parametrize("zone, start", ZONES)
def test_zones_on_pinned_dates(zone: str, start: datetime) -> None:
    line = policy(windows=(DAY,), timezone=zone)
    just_before = start - timedelta(minutes=1)
    assert decide(line, GRANDMA, start) == RING
    assert decide(line, GRANDMA, just_before) == VOICEMAIL


def test_the_decision_never_uses_the_provider_clock() -> None:
    # 06:30 in Honolulu is 12:30 in New York: the line is out of hours,
    # though the provider's Eastern clock is inside DAY.
    line = policy(windows=(DAY,), timezone="Pacific/Honolulu")
    assert decide(line, GRANDMA, datetime(2026, 7, 15, 16, 30, tzinfo=UTC)) == VOICEMAIL


# --- matching ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "caller, matches",
    [
        (GRANDMA, True),
        ("1" + GRANDMA, True),  # a leading country digit
        ("+1 (303) 555-1111", True),
        ("+44" + GRANDMA, True),  # last 10 digits: NANP only, by design
        ("5551111", False),  # short: never matches
        ("", False),
        ("anonymous", False),
        (None, False),  # withheld
        ("3035551112", False),
    ],
)
def test_matching_on_the_last_ten_digits(caller, matches) -> None:
    line = policy(windows=(DAY,))
    assert (decide(line, caller, OUT_OF_HOURS) == RING) is False  # after hours
    assert (decide(line, caller, IN_HOURS) == RING) is matches


def test_a_stored_number_with_a_country_digit_matches() -> None:
    line = policy()
    line = replace(
        line,
        contacts=(PolicyContact(uuid.uuid4(), "1" + STRANGER, "Aunt", False),),
    )
    assert decide(line, STRANGER, IN_HOURS) == RING


def test_a_short_stored_number_never_matches() -> None:
    line = replace(
        policy(), contacts=(PolicyContact(uuid.uuid4(), "911", "Short", True),)
    )
    assert decide(line, "911", IN_HOURS) == VOICEMAIL


def test_decide_needs_a_timezone() -> None:
    with pytest.raises(ValueError, match="timezone"):
        decide(policy(), GRANDMA, datetime(2026, 7, 15, 12, 0))
