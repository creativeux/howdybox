"""Line timezones that are not any provider's (WS8b).

``resolve_zone`` reads a line's stored zone; ``EmptyWindowError`` is the
domain's refusal of a window whose start equals its end. Converting windows to
a provider's clock is the provider's business: VoIP.ms's lives in
``app/repositories/voipms/reference_clock.py``.
"""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# A line with no usable zone is read as US Eastern (the zone every line had
# before per-line timezones; see specs/2026-06-27_bugfix_scheduleTimezone/).
_FALLBACK_TZ = "America/New_York"


def resolve_zone(tz_name: str) -> ZoneInfo:
    """Return a ZoneInfo for ``tz_name``, falling back to US Eastern.

    An unknown/blank zone falls back to US Eastern, the zone every line had
    before per-line timezones, rather than raising.
    """
    try:
        return ZoneInfo(tz_name or _FALLBACK_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(_FALLBACK_TZ)


class EmptyWindowError(ValueError):
    """A window whose start equals its end (neither a day nor a night)."""

    def __init__(self) -> None:
        super().__init__("Active hours start and end must differ")
