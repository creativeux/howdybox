"""What happens to one call under a call policy (WS8b §2.1, §3.7).

Two pure functions, no I/O and no clock reads (the caller passes ``at``):

- ``in_ringing_hours``: the ringing-hours rule. The diagnostic reads it to
  report whether a line is in hours now; ``decide`` reads it per call.
- ``decide``: the routing model as shipped, as one function. A provider that
  decides each call as it arrives can answer with it; the test oracle uses it
  to say what a provider-side configuration should do.

Provisional: internal, like the provider contracts, until a second adapter
exists (WS8b Path B).
"""

import re
from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum

from app.models.call_policy import CallPolicy, PolicyContact, PolicyWindow
from app.models.parental_controls import AfterHoursAction, ScheduleType
from app.schedule_timezone import resolve_zone

# Matching is on the last 10 digits (NANP only, WS8b §2.1).
_MATCH_DIGITS = 10
_SATURDAY = 5


class CallOutcome(StrEnum):
    RING = "ring"
    VOICEMAIL = "voicemail"
    BUSY = "busy"


def in_ringing_hours(
    windows: Sequence[PolicyWindow], tz_name: str, at: datetime
) -> bool:
    """Whether ``at`` falls in one of ``windows`` on the line's clock.

    A timezone-aware ``at`` is converted to ``tz_name``; a naive one is read
    as the line's wall clock already. No windows means always in hours.

    Windows are half-open (``start <= t < end``). An overnight window
    (``end <= start``) runs from its start to its end the next morning, and
    the night belongs to the day it started on, as the pushed time
    conditions have it: a weekday window's Saturday-morning tail is in hours,
    and its Monday-morning one is not (that is the tail of Sunday night,
    which is the weekend window's).
    """
    if not windows:
        return True
    if at.tzinfo is not None:
        at = at.astimezone(resolve_zone(tz_name))
    now = at.time()
    today = at.weekday()  # 0 = Monday
    yesterday = (today - 1) % 7

    def covers(kind: ScheduleType, weekday: int) -> bool:
        weekend = weekday >= _SATURDAY
        return kind == (ScheduleType.WEEKEND if weekend else ScheduleType.WEEKDAY)

    for w in windows:
        if w.start < w.end:
            if covers(w.kind, today) and w.start <= now < w.end:
                return True
            continue
        # Overnight: the evening part started today, the morning part
        # yesterday.
        if covers(w.kind, today) and now >= w.start:
            return True
        if covers(w.kind, yesterday) and now < w.end:
            return True
    return False


def decide(policy: CallPolicy, caller: str | None, at: datetime) -> CallOutcome:
    """What the line does with a call from ``caller`` at ``at``.

    ``caller`` is the caller ID as received; ``None`` is a withheld one.
    ``at`` must carry a timezone; it is read on the policy's clock. A blank
    or unknown ``policy.timezone`` falls back to US Eastern
    (``resolve_zone``), as the diagnostic and the provider push do.

    | Caller                 | Off  | On, no windows | On, with windows         |
    |------------------------|------|----------------|--------------------------|
    | Emergency contact      | ring | ring           | ring                     |
    | Allowed contact        | ring | ring           | ring in hours, else held |
    | Unknown, allow-all on  | ring | ring           | ring in hours, else held |
    | Unknown, allow-all off | ring | held           | held                     |

    Withheld and anonymous callers are unknown. "Held" is the after-hours
    action: voicemail or busy.
    """
    if at.tzinfo is None:
        raise ValueError("decide needs a timezone-aware time")
    if not policy.enabled:
        return CallOutcome.RING

    contact = _matching_contact(policy, caller)
    if contact is not None and contact.emergency:
        return CallOutcome.RING
    if contact is not None or policy.allow_all_callers:
        if in_ringing_hours(policy.windows, policy.timezone, at):
            return CallOutcome.RING
    return _held(policy.after_hours)


def _held(action: AfterHoursAction) -> CallOutcome:
    if action == AfterHoursAction.BUSY:
        return CallOutcome.BUSY
    return CallOutcome.VOICEMAIL


def _matching_contact(policy: CallPolicy, caller: str | None) -> PolicyContact | None:
    key = _match_key(caller)
    if key is None:
        return None
    for contact in policy.contacts:
        if _match_key(contact.number) == key:
            return contact
    return None


def _match_key(number: str | None) -> str | None:
    """The last 10 digits, or ``None`` when there are fewer (withheld,
    anonymous, short codes and extensions never match)."""
    if number is None:
        return None
    digits = re.sub(r"\D", "", number)
    if len(digits) < _MATCH_DIGITS:
        return None
    return digits[-_MATCH_DIGITS:]
