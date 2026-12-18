"""Tests for schedule timezone conversion, TC naming, and active-window logic.

Covers the fix for the schedule timezone bug
(specs/2026-06-27_bugfix_scheduleTimezone/): VoIP.ms evaluates Time Conditions
in US Eastern, so line-local windows must be converted before push.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.models.parental_controls import PhoneSchedule, ScheduleType
from app.repositories.voipms.call_policy import _tc_name, _tc_ranges
from app.repositories.voipms.reference_clock import (
    VOIPMS_REFERENCE_TZ,
    Weekday,
    WeeklyRange,
    reference_offset_minutes,
    to_reference_hhmm,
    to_reference_ranges,
)
from app.schedule_timezone import EmptyWindowError, resolve_zone
from app.services.diagnostics import _is_in_active_window

SUMMER = date(2026, 6, 27)  # DST in effect for US zones
WINTER = date(2026, 1, 14)  # standard time


class TestToReferenceHHMM:
    def test_mountain_is_plus_two_hours_in_summer(self):
        # Denver (MDT, UTC-6) -> New York (EDT, UTC-4) = +2h.
        assert to_reference_hhmm(time(20, 30), "America/Denver", SUMMER) == (22, 30)

    def test_mountain_is_plus_two_hours_in_winter(self):
        # Denver (MST, UTC-7) -> New York (EST, UTC-5) = +2h (zones track DST).
        assert to_reference_hhmm(time(20, 30), "America/Denver", WINTER) == (22, 30)

    def test_eastern_is_identity(self):
        assert to_reference_hhmm(time(7, 0), "America/New_York", SUMMER) == (7, 0)

    def test_pacific_is_plus_three_hours_in_summer(self):
        assert to_reference_hhmm(time(20, 0), "America/Los_Angeles", SUMMER) == (23, 0)

    def test_arizona_offset_differs_by_season(self):
        # Phoenix has no DST (UTC-7 year-round); Eastern does.
        # Summer: +3h (NY is EDT/UTC-4). Winter: +2h (NY is EST/UTC-5).
        assert to_reference_hhmm(time(20, 0), "America/Phoenix", SUMMER) == (23, 0)
        assert to_reference_hhmm(time(20, 0), "America/Phoenix", WINTER) == (22, 0)

    def test_conversion_wraps_past_midnight(self):
        # Pacific 22:30 + 3h = 01:30 Eastern (next calendar day).
        assert to_reference_hhmm(time(22, 30), "America/Los_Angeles", SUMMER) == (1, 30)

    def test_blank_or_unknown_zone_falls_back_to_eastern_identity(self):
        assert to_reference_hhmm(time(9, 15), "", SUMMER) == (9, 15)
        assert to_reference_hhmm(time(9, 15), "Not/AZone", SUMMER) == (9, 15)


MON, TUE, WED, THU, FRI, SAT, SUN = tuple(Weekday)


def _r(start: str, end: str, first: Weekday, last: Weekday) -> WeeklyRange:
    return WeeklyRange(time.fromisoformat(start), time.fromisoformat(end), first, last)


class TestReferenceOffset:
    def test_offsets(self):
        assert reference_offset_minutes("America/New_York", SUMMER) == 0
        assert reference_offset_minutes("America/Denver", SUMMER) == 120
        assert reference_offset_minutes("Pacific/Honolulu", SUMMER) == 360
        assert reference_offset_minutes("America/Halifax", SUMMER) == -60
        assert reference_offset_minutes("America/St_Johns", SUMMER) == -90


class TestToReferenceRanges:
    def test_same_day_window_is_one_range(self):
        # Denver 07:00-20:30 -> Eastern 09:00-22:30, no wrap.
        assert to_reference_ranges(
            time(7, 0), time(20, 30), 0, 4, "America/Denver", SUMMER
        ) == [_r("09:00", "22:30", MON, FRI)]

    def test_eastern_overnight_weekday_splits_into_evening_and_morning(self):
        # 7 PM to 7 AM on weeknights: Mon-Fri evenings, Tue-Sat mornings.
        assert to_reference_ranges(
            time(19, 0), time(7, 0), 0, 4, "America/New_York", SUMMER
        ) == [_r("19:00", "23:59", MON, FRI), _r("00:00", "07:00", TUE, SAT)]

    def test_eastern_overnight_weekend_morning_lands_on_sunday_and_monday(self):
        # Sat/Sun nights end on Sun/Mon mornings; the span is split at the
        # week boundary rather than sent as an unverified wrapping "sun-mon".
        assert to_reference_ranges(
            time(21, 0), time(8, 30), 5, 6, "America/New_York", SUMMER
        ) == [
            _r("21:00", "23:59", SAT, SUN),
            _r("00:00", "08:30", MON, MON),
            _r("00:00", "08:30", SUN, SUN),
        ]

    def test_window_crossing_midnight_only_after_conversion(self):
        # Denver 16:00-22:30 -> Eastern 18:00-00:30: was refused, now split.
        assert to_reference_ranges(
            time(16, 0), time(22, 30), 0, 4, "America/Denver", SUMMER
        ) == [_r("18:00", "23:59", MON, FRI), _r("00:00", "00:30", TUE, SAT)]

    def test_window_moved_to_the_next_day_by_conversion(self):
        # Hawaii 20:00-21:00 -> Eastern 02:00-03:00 the next day (Tue-Sat).
        assert to_reference_ranges(
            time(20, 0), time(21, 0), 0, 4, "Pacific/Honolulu", SUMMER
        ) == [_r("02:00", "03:00", TUE, SAT)]

    def test_window_moved_to_the_previous_day_by_conversion(self):
        # Halifax is an hour ahead of Eastern: 00:30-06:00 there is 23:30
        # the previous evening to 05:00 in Eastern.
        assert to_reference_ranges(
            time(0, 30), time(6, 0), 0, 4, "America/Halifax", SUMMER
        ) == [
            _r("23:30", "23:59", MON, THU),
            _r("23:30", "23:59", SUN, SUN),
            _r("00:00", "05:00", MON, FRI),
        ]

    def test_window_ending_at_midnight_is_one_range_to_2359(self):
        assert to_reference_ranges(
            time(19, 0), time(0, 0), 0, 4, "America/New_York", SUMMER
        ) == [_r("19:00", "23:59", MON, FRI)]

    def test_window_ending_at_midnight_after_conversion(self):
        # Denver 19:00-22:00 -> Eastern 21:00-00:00.
        assert to_reference_ranges(
            time(19, 0), time(22, 0), 5, 6, "America/Denver", SUMMER
        ) == [_r("21:00", "23:59", SAT, SUN)]

    def test_empty_window_is_refused(self):
        with pytest.raises(EmptyWindowError):
            to_reference_ranges(time(7, 0), time(7, 0), 0, 4, "America/Denver")

    def test_tc_ranges_uses_the_schedule_types_days(self):
        wd = _tc_ranges(time(9, 0), time(17, 0), ScheduleType.WEEKDAY, "")
        we = _tc_ranges(time(9, 0), time(17, 0), ScheduleType.WEEKEND, "")
        assert [(r.first_day, r.last_day) for r in wd] == [(MON, FRI)]
        assert [(r.first_day, r.last_day) for r in we] == [(SAT, SUN)]


def _covered(ranges: list[WeeklyRange], at: datetime) -> bool:
    """Whether a time condition with ``ranges`` matches at ``at`` (Eastern):
    any range whose days include the weekday and whose inclusive minutes
    include the time."""
    day = at.weekday()
    t = at.time().replace(second=0)
    order = list(Weekday)
    return any(
        order.index(r.first_day) <= day <= order.index(r.last_day)
        and r.start <= t <= r.end
        for r in ranges
    )


class TestPushedRangesAgreeWithActiveWindow:
    """Every minute of a week: the pushed conditions (a union, as the routing
    chain makes them) ring exactly when ``_is_in_active_window`` says the
    line is in its hours. The end minute itself is skipped: the app has
    always pushed the end as-is and VoIP.ms reads it inclusively."""

    WEEK_START = date(2026, 6, 22)  # Monday, no DST change that week

    @pytest.mark.parametrize(
        "tz",
        [
            "America/New_York",
            "America/Denver",
            "Pacific/Honolulu",
            "America/Halifax",
            "America/St_Johns",
        ],
    )
    @pytest.mark.parametrize(
        ("weekday", "weekend"),
        [
            ((time(19, 0), time(7, 0)), (time(21, 0), time(9, 30))),
            ((time(7, 0), time(20, 30)), (time(22, 0), time(1, 0))),
            ((time(16, 0), time(22, 30)), (time(0, 15), time(23, 45))),
        ],
    )
    def test_every_minute_agrees(self, tz, weekday, weekend):
        scheds = [
            _schedule(ScheduleType.WEEKDAY, *weekday),
            _schedule(ScheduleType.WEEKEND, *weekend),
        ]
        ranges = [
            r
            for s in scheds
            for r in to_reference_ranges(
                s.active_start,
                s.active_end,
                *(0, 4) if s.schedule_type == ScheduleType.WEEKDAY else (5, 6),
                tz,
                self.WEEK_START,
            )
        ]
        ends = {weekday[1], weekend[1]}
        zone = ZoneInfo(tz)
        eastern = ZoneInfo(VOIPMS_REFERENCE_TZ)
        start = datetime.combine(self.WEEK_START, time(0, 0), tzinfo=zone)
        for minute in range(7 * 24 * 60):
            local = start + timedelta(minutes=minute)
            if local.time() in ends:
                continue
            expected = _is_in_active_window(scheds, tz, local)
            assert _covered(ranges, local.astimezone(eastern)) == expected, local


class TestResolveZone:
    def test_known_zone(self):
        assert resolve_zone("America/Denver").key == "America/Denver"

    def test_unknown_falls_back_to_reference(self):
        assert resolve_zone("bogus").key == VOIPMS_REFERENCE_TZ

    def test_blank_falls_back_to_reference(self):
        assert resolve_zone("").key == VOIPMS_REFERENCE_TZ


class TestTCName:
    def test_weekday_and_weekend_are_distinct(self):
        did = "3035550101"
        assert _tc_name(did, ScheduleType.WEEKDAY) != _tc_name(
            did, ScheduleType.WEEKEND
        )

    def test_names_fit_voipms_15_char_limit(self):
        for did in ["3035550101", "12345678901234567890"]:
            for st in (ScheduleType.WEEKDAY, ScheduleType.WEEKEND):
                assert len(_tc_name(did, st)) <= 15

    def test_discriminator_survives_truncation(self):
        # Even for an over-long DID, weekday/weekend stay distinct.
        did = "12345678901234567890"
        assert _tc_name(did, ScheduleType.WEEKDAY) != _tc_name(
            did, ScheduleType.WEEKEND
        )


def _schedule(stype: ScheduleType, start: time, end: time) -> PhoneSchedule:
    return PhoneSchedule(
        did="5551234567", schedule_type=stype, active_start=start, active_end=end
    )


class TestIsInActiveWindow:
    tz = "America/Denver"
    # 2026-06-24 is a Wednesday; 2026-06-27 is a Saturday.
    WED = ZoneInfo("America/Denver")

    def _now(self, day: date, t: time) -> datetime:
        return datetime.combine(day, t, tzinfo=self.WED)

    def test_no_schedules_is_always_active(self):
        assert _is_in_active_window([], self.tz) is True

    def test_inside_same_day_window(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(7, 0), time(20, 30))]
        now = self._now(date(2026, 6, 24), time(18, 30))  # Wed 6:30pm
        assert _is_in_active_window(scheds, self.tz, now) is True

    def test_outside_same_day_window(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(7, 0), time(20, 30))]
        now = self._now(date(2026, 6, 24), time(21, 0))  # Wed 9:00pm
        assert _is_in_active_window(scheds, self.tz, now) is False

    def test_overnight_window_active_before_midnight(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(20, 0), time(7, 0))]
        now = self._now(date(2026, 6, 24), time(23, 0))
        assert _is_in_active_window(scheds, self.tz, now) is True

    def test_overnight_window_active_after_midnight(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(20, 0), time(7, 0))]
        now = self._now(date(2026, 6, 24), time(3, 0))
        assert _is_in_active_window(scheds, self.tz, now) is True

    def test_overnight_window_inactive_midday(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(20, 0), time(7, 0))]
        now = self._now(date(2026, 6, 24), time(12, 0))
        assert _is_in_active_window(scheds, self.tz, now) is False

    def test_weekday_schedule_ignored_on_weekend(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(7, 0), time(20, 30))]
        now = self._now(date(2026, 6, 27), time(12, 0))  # Saturday
        assert _is_in_active_window(scheds, self.tz, now) is False

    def test_weekday_night_runs_into_saturday_morning(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(19, 0), time(7, 0))]
        now = self._now(date(2026, 6, 27), time(3, 0))  # Saturday 3am
        assert _is_in_active_window(scheds, self.tz, now) is True

    def test_monday_morning_belongs_to_sunday_night(self):
        # Monday 3am is the tail of Sunday night: the weekend schedule's.
        weekday = [_schedule(ScheduleType.WEEKDAY, time(19, 0), time(7, 0))]
        weekend = [_schedule(ScheduleType.WEEKEND, time(21, 0), time(8, 0))]
        now = self._now(date(2026, 6, 22), time(3, 0))  # Monday 3am
        assert _is_in_active_window(weekday, self.tz, now) is False
        assert _is_in_active_window(weekend, self.tz, now) is True

    def test_weekend_schedule_active_on_weekend(self):
        scheds = [_schedule(ScheduleType.WEEKEND, time(8, 0), time(21, 0))]
        now = self._now(date(2026, 6, 27), time(12, 0))  # Saturday
        assert _is_in_active_window(scheds, self.tz, now) is True
