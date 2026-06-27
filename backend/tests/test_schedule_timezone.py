"""Tests for schedule timezone conversion, TC naming, and active-window logic.

Covers the fix for the schedule timezone bug
(specs/2026-06-27_bugfix_scheduleTimezone/): VoIP.ms evaluates Time Conditions
in US Eastern, so line-local windows must be converted before push.
"""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from app.models.parental_controls import PhoneSchedule, ScheduleType
from app.repositories.diagnostics import DiagnosticsRepository
from app.schedule_timezone import (
    VOIPMS_REFERENCE_TZ,
    resolve_zone,
    to_reference_hhmm,
)
from app.services.parental_controls import (
    ScheduleWrapsMidnightError,
    _tc_hours,
    _tc_name,
)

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


class TestTCHoursWrap:
    def test_non_wrapping_window_returns_params(self):
        # Denver 07:00-20:30 -> Eastern 09:00-22:30, no wrap.
        params = _tc_hours(time(7, 0), time(20, 30), "America/Denver")
        assert params == {
            "starthour": "09",
            "startminute": "00",
            "endhour": "22",
            "endminute": "30",
        }

    def test_window_crossing_midnight_is_rejected(self):
        # Denver 16:00-22:30 -> Eastern 18:00-00:30 (wraps midnight).
        with pytest.raises(ScheduleWrapsMidnightError):
            _tc_hours(time(16, 0), time(22, 30), "America/Denver")


class TestResolveZone:
    def test_known_zone(self):
        assert resolve_zone("America/Denver").key == "America/Denver"

    def test_unknown_falls_back_to_reference(self):
        assert resolve_zone("bogus").key == VOIPMS_REFERENCE_TZ

    def test_blank_falls_back_to_reference(self):
        assert resolve_zone("").key == VOIPMS_REFERENCE_TZ


class TestTCName:
    def test_weekday_and_weekend_are_distinct(self):
        did = "7207221131"
        assert _tc_name(did, ScheduleType.WEEKDAY) != _tc_name(
            did, ScheduleType.WEEKEND
        )

    def test_names_fit_voipms_15_char_limit(self):
        for did in ["7207221131", "12345678901234567890"]:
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
    repo = DiagnosticsRepository()
    tz = "America/Denver"
    # 2026-06-24 is a Wednesday; 2026-06-27 is a Saturday.
    WED = ZoneInfo("America/Denver")

    def _now(self, day: date, t: time) -> datetime:
        return datetime.combine(day, t, tzinfo=self.WED)

    def test_no_schedules_is_always_active(self):
        assert self.repo._is_in_active_window([], self.tz) is True

    def test_inside_same_day_window(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(7, 0), time(20, 30))]
        now = self._now(date(2026, 6, 24), time(18, 30))  # Wed 6:30pm
        assert self.repo._is_in_active_window(scheds, self.tz, now) is True

    def test_outside_same_day_window(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(7, 0), time(20, 30))]
        now = self._now(date(2026, 6, 24), time(21, 0))  # Wed 9:00pm
        assert self.repo._is_in_active_window(scheds, self.tz, now) is False

    def test_overnight_window_active_before_midnight(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(20, 0), time(7, 0))]
        now = self._now(date(2026, 6, 24), time(23, 0))
        assert self.repo._is_in_active_window(scheds, self.tz, now) is True

    def test_overnight_window_active_after_midnight(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(20, 0), time(7, 0))]
        now = self._now(date(2026, 6, 24), time(3, 0))
        assert self.repo._is_in_active_window(scheds, self.tz, now) is True

    def test_overnight_window_inactive_midday(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(20, 0), time(7, 0))]
        now = self._now(date(2026, 6, 24), time(12, 0))
        assert self.repo._is_in_active_window(scheds, self.tz, now) is False

    def test_weekday_schedule_ignored_on_weekend(self):
        scheds = [_schedule(ScheduleType.WEEKDAY, time(7, 0), time(20, 30))]
        now = self._now(date(2026, 6, 27), time(12, 0))  # Saturday
        assert self.repo._is_in_active_window(scheds, self.tz, now) is False

    def test_weekend_schedule_active_on_weekend(self):
        scheds = [_schedule(ScheduleType.WEEKEND, time(8, 0), time(21, 0))]
        now = self._now(date(2026, 6, 27), time(12, 0))  # Saturday
        assert self.repo._is_in_active_window(scheds, self.tz, now) is True
