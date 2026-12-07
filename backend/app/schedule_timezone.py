"""Timezone conversion for phone schedules.

VoIP.ms evaluates Time Conditions in its own fixed system clock — US Eastern
(``America/New_York``, DST-observing) — and does not honor a per-account
timezone setting. Schedule windows are stored as naive local times in the
phone line's own timezone, so they must be converted to the reference clock
before the hour/minute values are pushed to VoIP.ms.

Confirmed empirically against the live VoIP.ms account (2026-06-27): a
Mountain-time line's window was enforced 2 hours early. See
``specs/2026-06-27_bugfix_scheduleTimezone/``.
"""

from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# The clock VoIP.ms uses to evaluate Time Conditions. Not configurable on their
# side — keep this assumption explicit and pinned by tests.
VOIPMS_REFERENCE_TZ = "America/New_York"


def resolve_zone(tz_name: str) -> ZoneInfo:
    """Return a ZoneInfo for ``tz_name``, falling back to the reference zone.

    An unknown/blank zone falls back to US Eastern, which makes conversion an
    identity operation — the pre-fix behavior — rather than raising.
    """
    try:
        return ZoneInfo(tz_name or VOIPMS_REFERENCE_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(VOIPMS_REFERENCE_TZ)


def to_reference_hhmm(
    local_t: time, tz_name: str, on_date: date | None = None
) -> tuple[int, int]:
    """Convert a naive local time in ``tz_name`` to (hour, minute) in US Eastern.

    The conversion is anchored to ``on_date`` (today in ``tz_name`` if omitted)
    so DST is resolved correctly for the current season. Recurring schedules in
    zones whose DST does not track Eastern (e.g. Arizona) need a re-push at DST
    transitions — tracked as a known limitation in the fix plan.
    """
    local_zone = resolve_zone(tz_name)
    reference_zone = ZoneInfo(VOIPMS_REFERENCE_TZ)
    if on_date is None:
        on_date = datetime.now(local_zone).date()
    local_dt = datetime.combine(on_date, local_t, tzinfo=local_zone)
    reference_dt = local_dt.astimezone(reference_zone)
    return reference_dt.hour, reference_dt.minute


# --- Weekly ranges on the reference clock ------------------------------------
#
# A ringing window is stored as one line-local daily window (start, end) on a
# span of days (weekday = Mon-Fri, weekend = Sat-Sun). When end <= start the
# window runs overnight: it starts on a scheduled day and ends the next
# morning ("7:00 PM to 7:00 AM"). The night belongs to the day it started on.
#
# VoIP.ms cannot express "until tomorrow" in one range, but one time condition
# accepts several ranges (semicolon-separated parallel lists, verified live
# 2026-12-07), each "from start to end on every day from first_day to
# last_day". So a window is converted to the reference clock and, if it then
# crosses midnight there, split into an evening range (start..23:59) on the
# scheduled days and a morning range (00:00..end) on the day after each.
#
# Converting can also move a window that does not cross midnight locally onto
# another reference-clock day (a Hawaii 20:00-21:00 window is 01:00-02:00 in
# Eastern, the next day), or make a local same-day window cross midnight
# there (Denver 16:00-22:30 is 18:00-00:30 Eastern). Working in minutes from
# the start of the scheduled day handles every case the same way.

_MINUTES_PER_DAY = 24 * 60
_LAST_MINUTE = time(23, 59)


class Weekday(StrEnum):
    """Day of week; values are the lowercase abbreviations, Monday first."""

    MON = "mon"
    TUE = "tue"
    WED = "wed"
    THU = "thu"
    FRI = "fri"
    SAT = "sat"
    SUN = "sun"


_WEEK: tuple[Weekday, ...] = tuple(Weekday)


@dataclass(frozen=True)
class WeeklyRange:
    """A daily window on the reference clock, repeated on a span of days.

    ``start`` and ``end`` are inclusive minutes, the way VoIP.ms reads a time
    condition (an end of 23:59 means "until midnight"); ``start <= end``
    always. ``first_day <= last_day`` in Monday-first order: a span never
    wraps from Sunday to Monday (see ``_day_runs``).
    """

    start: time
    end: time
    first_day: Weekday
    last_day: Weekday


class EmptyWindowError(ValueError):
    """A window whose start equals its end (neither a day nor a night)."""

    def __init__(self) -> None:
        super().__init__("Active hours start and end must differ")


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _clock(minutes: int) -> time:
    return time(minutes // 60, minutes % 60)


def _day_runs(days: list[int]) -> list[tuple[Weekday, Weekday]]:
    """Group day indexes (0=Mon..6=Sun) into contiguous Monday-first spans.

    A span that would wrap from Sunday to Monday is split at the week
    boundary: VoIP.ms's own weekday order is not documented and a wrapping
    span ("sun".."mon") is unverified, whereas Monday-first spans are what the
    app has always pushed (the weekend condition is "sat".."sun"). Splitting
    costs only an extra range in the same condition.
    """
    ordered = sorted({d % 7 for d in days})
    runs: list[tuple[int, int]] = []
    for d in ordered:
        if runs and runs[-1][1] == d - 1:
            runs[-1] = (runs[-1][0], d)
        else:
            runs.append((d, d))
    return [(_WEEK[a], _WEEK[b]) for a, b in runs]


def reference_offset_minutes(tz_name: str, on_date: date | None = None) -> int:
    """Minutes the reference clock is ahead of ``tz_name`` (negative if behind).

    Anchored like ``to_reference_hhmm`` (today in ``tz_name`` by default), at
    noon so a DST change in the small hours does not affect it.
    """
    local_zone = resolve_zone(tz_name)
    if on_date is None:
        on_date = datetime.now(local_zone).date()
    local_dt = datetime.combine(on_date, time(12, 0), tzinfo=local_zone)
    reference_dt = local_dt.astimezone(ZoneInfo(VOIPMS_REFERENCE_TZ))
    shift = reference_dt.replace(tzinfo=None) - local_dt.replace(tzinfo=None)
    return int(shift.total_seconds() // 60)


def to_reference_ranges(
    start: time,
    end: time,
    first_day: int,
    last_day: int,
    tz_name: str,
    on_date: date | None = None,
) -> list[WeeklyRange]:
    """Convert a line-local window on days ``first_day..last_day`` (0=Mon) to
    reference-clock ranges.

    ``end <= start`` is an overnight window ending the next morning. Raises
    ``EmptyWindowError`` if ``start == end``.

    End times: a window that ends before midnight on the reference clock keeps
    its end minute as-is (as the app has always pushed it); one that runs to
    or past midnight is cut at 23:59 and, if it goes on, continues with a
    00:00 range on the following days.
    """
    length = (_minutes(end) - _minutes(start)) % _MINUTES_PER_DAY
    if length == 0:
        raise EmptyWindowError
    shifted = _minutes(start) + reference_offset_minutes(tz_name, on_date)
    day_shift, ref_start = divmod(shifted, _MINUTES_PER_DAY)
    ref_end = ref_start + length
    days = list(range(first_day, last_day + 1))

    def ranges(begin: int, finish: int, shift: int) -> list[WeeklyRange]:
        # ``finish`` of a whole day (midnight) is pushed as 23:59, inclusive.
        end_t = _clock(finish) if finish < _MINUTES_PER_DAY else _LAST_MINUTE
        return [
            WeeklyRange(_clock(begin), end_t, a, b)
            for a, b in _day_runs([d + shift for d in days])
        ]

    if ref_end <= _MINUTES_PER_DAY:
        return ranges(ref_start, ref_end, day_shift)
    # Crosses midnight on the reference clock: the evening part on the
    # scheduled days, the morning part on the day after each of them.
    return ranges(ref_start, _MINUTES_PER_DAY, day_shift) + ranges(
        0, ref_end - _MINUTES_PER_DAY, day_shift + 1
    )
