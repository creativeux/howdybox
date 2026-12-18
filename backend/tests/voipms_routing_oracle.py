"""What VoIP.ms would do with a call, read off the mock's world (WS8b §9.4).

The oracle models VoIP.ms as it is, not as HowdyBox means it:

1. A caller-ID filter on the number that matches the caller wins; otherwise
   the number's own routing applies. A filter matches on the last 10 digits
   (§2.1; open live check §15.3), and a withheld caller never matches.
2. ``account:`` rings the phone, ``vm:`` is voicemail, ``sys:busy`` is busy.
3. ``tc:`` is evaluated on the reference clock (US Eastern) by reading the
   condition's ``;``-joined ranges, with the end minute **inclusive**, as
   VoIP.ms reads it (verified live 2026-12-07). It is followed to a depth of
   ``MAX_DEPTH``.
4. A ``tc:`` target that does not exist, or anything else unreadable, is
   ``BROKEN``.

Compare with ``app.call_decision.decide``, which is half-open: the two
disagree only on a window's end minute (§2.1), which the behaviour
scenarios stay off.
"""

import re
from dataclasses import dataclass
from datetime import datetime, time
from enum import StrEnum
from zoneinfo import ZoneInfo

from app.call_decision import CallOutcome
from app.devtools.provider_mocks.voipms.world import TimeCondition, VoipMsWorld
from app.schedule_timezone import VOIPMS_REFERENCE_TZ, Weekday

MAX_DEPTH = 4
_MATCH_DIGITS = 10
_WEEK = list(Weekday)
_REFERENCE = ZoneInfo(VOIPMS_REFERENCE_TZ)


class Broken(StrEnum):
    BROKEN = "broken"


BROKEN = Broken.BROKEN
Outcome = CallOutcome | Broken


@dataclass(frozen=True)
class Range:
    start: time
    end: time  # inclusive minute
    first_day: int  # 0 = Monday
    last_day: int

    def covers(self, at: datetime) -> bool:
        minute = at.time().replace(second=0, microsecond=0)
        return (
            self.first_day <= at.weekday() <= self.last_day
            and self.start <= minute <= self.end
        )


def ranges(tc: TimeCondition) -> list[Range]:
    """A time condition's ranges, as the API's parallel ``;``-lists."""
    fields = [
        tc.starthour,
        tc.startminute,
        tc.endhour,
        tc.endminute,
        tc.weekdaystart,
        tc.weekdayend,
    ]
    columns = [f.split(";") for f in fields]
    if len({len(c) for c in columns}) != 1:
        raise ValueError(f"time condition {tc.timecondition}: ragged ranges")
    out = []
    for sh, sm, eh, em, ds, de in zip(*columns, strict=True):
        out.append(
            Range(
                time(int(sh), int(sm)),
                time(int(eh), int(em)),
                _WEEK.index(Weekday(ds)),
                _WEEK.index(Weekday(de)),
            )
        )
    return out


def decide(world: VoipMsWorld, did: str, caller: str | None, at: datetime) -> Outcome:
    """What the number ``did`` does with a call from ``caller`` at ``at``."""
    if at.tzinfo is None:
        raise ValueError("the oracle needs a timezone-aware time")
    numbers = [d for d in world.dids if d.did == did]
    if len(numbers) != 1:
        return BROKEN
    routing = numbers[0].routing
    key = _match_key(caller)
    if key is not None:
        for f in world.filters:
            if f.did == did and _match_key(f.callerid) == key:
                routing = f.routing
                break
    return _follow(world, routing, at.astimezone(_REFERENCE), MAX_DEPTH)


def _follow(world: VoipMsWorld, routing: str, at: datetime, depth: int) -> Outcome:
    kind, _, target = routing.partition(":")
    if kind == "account" and target:
        return CallOutcome.RING
    if kind == "vm" and target:
        return CallOutcome.VOICEMAIL
    if routing == "sys:busy":
        return CallOutcome.BUSY
    if kind != "tc" or depth == 0:
        return BROKEN
    tcs = [t for t in world.time_conditions if t.timecondition == target]
    if len(tcs) != 1:
        return BROKEN
    tc = tcs[0]
    try:
        inside = any(r.covers(at) for r in ranges(tc))
    except ValueError:
        return BROKEN
    nxt = tc.routing_match if inside else tc.routing_nomatch
    return _follow(world, nxt, at, depth - 1)


def _match_key(number: str | None) -> str | None:
    if number is None:
        return None
    digits = re.sub(r"\D", "", number)
    if len(digits) < _MATCH_DIGITS:
        return None
    return digits[-_MATCH_DIGITS:]
