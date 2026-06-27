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

from datetime import date, datetime, time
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
