"""VoIP.ms encoding of a time condition's hours.

A VoIP.ms time condition carries its hours as parallel fields (``starthour``,
``startminute``, ``endhour``, ``endminute``, ``weekdaystart``,
``weekdayend``). Several ranges in one condition are sent as semicolon-
separated lists, one element per range, and ``getTimeConditions`` returns
them exactly as sent (verified live 2026-12-07 with
``starthour="19;0" ... weekdaystart="mon;tue" weekdayend="fri;sat"``). The
condition matches when the clock falls in any of its ranges; each range's
start and end minutes are inclusive.

Shared by the parental-controls repository (push and read-back) and the
diagnostic snapshot (schedule mismatch check), so both read the fields the
same way.
"""

from collections.abc import Mapping, Sequence

from app.repositories.voipms.reference_clock import WeeklyRange

RANGE_SEPARATOR = ";"

# The time-condition fields that carry the hours, in push order.
HOUR_FIELDS: tuple[str, ...] = (
    "starthour",
    "startminute",
    "endhour",
    "endminute",
    "weekdaystart",
    "weekdayend",
)


def encode_ranges(ranges: Sequence[WeeklyRange]) -> dict[str, str]:
    """The ``setTimeCondition`` hour fields for ``ranges``.

    One range encodes exactly as the app always has (``"09"``, ``"mon"``), so
    an existing single-range condition reads back unchanged.
    """
    if not ranges:
        msg = "A time condition needs at least one range"
        raise ValueError(msg)
    columns: dict[str, list[str]] = {field: [] for field in HOUR_FIELDS}
    for r in ranges:
        columns["starthour"].append(f"{r.start.hour:02d}")
        columns["startminute"].append(f"{r.start.minute:02d}")
        columns["endhour"].append(f"{r.end.hour:02d}")
        columns["endminute"].append(f"{r.end.minute:02d}")
        columns["weekdaystart"].append(str(r.first_day))
        columns["weekdayend"].append(str(r.last_day))
    return {field: RANGE_SEPARATOR.join(values) for field, values in columns.items()}


def _same_element(a: str, b: str) -> bool:
    """Compare one list element, treating numerals numerically (the provider
    may echo ``"08"`` back as ``"8"``)."""
    a, b = a.strip(), b.strip()
    if a.isdigit() and b.isdigit():
        return int(a) == int(b)
    return a.lower() == b.lower()


def same_field_value(a: str, b: str) -> bool:
    """Whether two values of a time-condition field are the same, element by
    element for a multi-range list (same count, same order)."""
    left = a.split(RANGE_SEPARATOR)
    right = b.split(RANGE_SEPARATOR)
    return len(left) == len(right) and all(
        _same_element(x, y) for x, y in zip(left, right, strict=True)
    )


def same_hours(tc: Mapping[str, str], wanted: Mapping[str, str]) -> bool:
    """Whether a time condition's hour fields equal ``wanted``'s."""
    return all(
        same_field_value(tc.get(field, ""), wanted.get(field, ""))
        for field in HOUR_FIELDS
    )


def describe_hours(tc: Mapping[str, str]) -> str:
    """Readable ranges, e.g. ``mon-fri 19:00-23:59, tue-sat 00:00-07:00``.

    For diagnostics only. Fields with mismatched list lengths are shown as far
    as they line up.
    """
    columns = [tc.get(field, "").split(RANGE_SEPARATOR) for field in HOUR_FIELDS]
    parts = []
    for sh, sm, eh, em, ds, de in zip(*columns, strict=False):
        parts.append(
            f"{ds.strip()}-{de.strip()} "
            f"{sh.strip().zfill(2)}:{sm.strip().zfill(2)}-"
            f"{eh.strip().zfill(2)}:{em.strip().zfill(2)}"
        )
    return ", ".join(parts)
