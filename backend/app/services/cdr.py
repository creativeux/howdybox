"""Call-log service — HowdyBox business logic, provider-agnostic.

Depends on the ``CdrRepository`` protocol; it never sees provider clients,
methods, or response types. Owns the call-log policy (default window, sorting,
disposition filtering, stats, response assembly).
"""

import logging
from collections import Counter
from collections.abc import Mapping
from datetime import date, timedelta

from app.duration import format_duration
from app.models.cdr import (
    CallDirection,
    CallDisposition,
    CallLogResponse,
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
    total_seconds = sum(c.duration_seconds for c in calls)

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
        contact_names: Mapping[str, str] | None = None,
    ) -> CallLogResponse:
        today = date.today()
        if date_from is None:
            date_from = (today - timedelta(days=_DEFAULT_LOOKBACK_DAYS)).isoformat()
        if date_to is None:
            date_to = today.isoformat()

        calls = await self._repo.fetch_calls(
            date_from=date_from, date_to=date_to, did=did
        )
        calls.sort(key=lambda c: c.date, reverse=True)

        if contact_names:
            for call in calls:
                call.contact_name = _match_name(call.phone_number, contact_names)

        stats = compute_stats(calls, contact_names=contact_names)

        if disposition_filter is not None:
            filtered = [c for c in calls if c.disposition == disposition_filter]
        else:
            filtered = calls

        return CallLogResponse(calls=filtered, total=len(filtered), stats=stats)
