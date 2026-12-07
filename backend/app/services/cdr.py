"""Call-log service — HowdyBox business logic, provider-agnostic.

Depends on the ``CdrRepository`` protocol; it never sees provider clients,
methods, or response types. Owns the call-log policy (default window, sorting,
disposition filtering, stats, response assembly).
"""

import logging
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.duration import format_duration
from app.models.cdr import (
    CallDirection,
    CallDisposition,
    CallLogResponse,
    CallReason,
    CallRecord,
    CallStats,
    TopCaller,
)
from app.phone import phone_match_key
from app.repositories.protocols import CdrRepository

logger = logging.getLogger(__name__)

_DEFAULT_LOOKBACK_DAYS = 7


def _match_name(
    phone_number: str, contact_names: Mapping[str, str] | None
) -> str | None:
    """Resolve a phone number to a saved contact's display name, or ``None``."""
    if not contact_names:
        return None
    key = phone_match_key(phone_number)
    if key is None:
        return None
    return contact_names.get(key)


def compute_stats(
    calls: list[CallRecord],
    top_n: int = 5,
    contact_names: Mapping[str, str] | None = None,
) -> CallStats:
    incoming = sum(1 for c in calls if c.direction == CallDirection.INCOMING)
    outgoing = sum(1 for c in calls if c.direction == CallDirection.OUTGOING)
    missed = sum(1 for c in calls if c.disposition == CallDisposition.MISSED)
    # Only an answered call is talk time. A missed call can still carry
    # seconds (a caller leaving a voicemail), and those are not talking.
    total_seconds = sum(
        c.duration_seconds for c in calls if c.disposition == CallDisposition.ANSWERED
    )

    counter: Counter[str] = Counter()
    for c in calls:
        counter[c.phone_number] += 1
    top_callers = [
        TopCaller(
            phone_number=num,
            contact_name=_match_name(num, contact_names),
            call_count=count,
        )
        for num, count in counter.most_common(top_n)
    ]

    return CallStats(
        total_calls=len(calls),
        incoming_calls=incoming,
        outgoing_calls=outgoing,
        missed_calls=missed,
        total_talk_seconds=total_seconds,
        total_talk_display=format_duration(total_seconds),
        top_callers=top_callers,
    )


def _call_instant(call: CallRecord) -> datetime | None:
    """The call's UTC instant, or ``None`` when its date could not be read."""
    try:
        parsed = datetime.fromisoformat(call.date)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


class CDRService:
    def __init__(self, repo: CdrRepository) -> None:
        self._repo = repo

    async def close(self) -> None:
        await self._repo.close()

    async def get_call_log(
        self,
        date_from: str | None = None,
        date_to: str | None = None,
        disposition_filter: CallDisposition | None = None,
        did: str | None = None,
        reason_filter: CallReason | None = None,
        contact_names: Mapping[str, str] | None = None,
        timezone: str | None = None,
        caller_list_enforced: bool = False,
        line: str | None = None,
    ) -> CallLogResponse:
        """The call log between two dates, inclusive.

        ``timezone`` is an IANA zone name. When given, ``date_from`` and
        ``date_to`` (and the default window) are calendar days in that zone.

        ``caller_list_enforced`` says the phone (``did``) rings only for its
        listed callers. A call is reported as ``not_on_list`` only then, and
        only when its caller is not one of ``contact_names``.
        """
        # With a timezone the dates are calendar days in that zone (the phone's);
        # without one they are the provider's days, as before.
        zone = ZoneInfo(timezone) if timezone else None
        today = datetime.now(zone).date() if zone else date.today()
        if date_from is None:
            date_from = (today - timedelta(days=_DEFAULT_LOOKBACK_DAYS)).isoformat()
        if date_to is None:
            date_to = today.isoformat()

        if zone is None:
            calls = await self._repo.fetch_calls(
                date_from=date_from, date_to=date_to, did=did, line=line
            )
        else:
            first = date.fromisoformat(date_from)
            last = date.fromisoformat(date_to)
            # Call dates are UTC and a local day straddles two UTC days, so ask
            # for a day more on each side and keep exactly the local days.
            fetched = await self._repo.fetch_calls(
                date_from=(first - timedelta(days=1)).isoformat(),
                date_to=(last + timedelta(days=1)).isoformat(),
                did=did,
                line=line,
            )
            start = datetime.combine(first, time.min, tzinfo=zone)
            end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=zone)
            calls = []
            for call in fetched:
                instant = _call_instant(call)
                # A date that cannot be read is kept rather than hidden.
                if instant is None or start <= instant < end:
                    calls.append(call)
        calls.sort(key=lambda c: c.date, reverse=True)

        if contact_names:
            for call in calls:
                call.contact_name = _match_name(call.phone_number, contact_names)

        # The repository reports what the routing log looks like; whether the
        # caller really was kept out by the list is decided here. Without an
        # enforced list, or for a caller who is on it, the log's look is
        # explained by something else (controls off, a missing filter), so
        # no reason is given. This judges by the list as it is now, not as
        # it was when the call came in.
        for call in calls:
            if call.reason == CallReason.NOT_ON_LIST and not (
                caller_list_enforced
                and did
                and _match_name(call.phone_number, contact_names) is None
            ):
                call.reason = None

        stats = compute_stats(calls, contact_names=contact_names)

        if disposition_filter is not None:
            filtered = [c for c in calls if c.disposition == disposition_filter]
        else:
            filtered = calls
        if reason_filter is not None:
            filtered = [c for c in filtered if c.reason == reason_filter]

        return CallLogResponse(calls=filtered, total=len(filtered), stats=stats)
