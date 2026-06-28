import logging
from collections import Counter

from app.clients.voipms import cdr_datetime_to_utc
from app.models.cdr import (
    CallDirection,
    CallDisposition,
    CallRecord,
    CallStats,
    TopCaller,
    VoipMsCDREntry,
    VoipMsCDRResponse,
)

logger = logging.getLogger(__name__)


DISPOSITION_MAP: dict[str, CallDisposition] = {
    "ANSWERED": CallDisposition.ANSWERED,
    "NOANSWER": CallDisposition.MISSED,
    "BUSY": CallDisposition.BUSY,
    "FAILED": CallDisposition.FAILED,
}


def format_duration(seconds: int) -> str:
    if seconds < 0:
        seconds = 0
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        m, s = divmod(seconds, 60)
        return f"{m}m {s}s"
    h, remainder = divmod(seconds, 3600)
    m = remainder // 60
    return f"{h}h {m}m"


def _safe_seconds(entry: VoipMsCDREntry) -> int:
    # Pydantic guarantees entry.seconds is int; guard only against negative values.
    if entry.seconds < 0:
        logger.warning(
            "Negative seconds for CDR %s, defaulting to 0",
            entry.uniqueid,
        )
        return 0
    return entry.seconds


def _map_disposition(raw: str) -> CallDisposition:
    mapped = DISPOSITION_MAP.get(raw.upper())
    if mapped is None:
        logger.warning("Unknown CDR disposition '%s', defaulting to FAILED", raw)
        return CallDisposition.FAILED
    return mapped


class CDRRepository:
    def _entry_to_call_record(
        self, entry: VoipMsCDREntry, direction: CallDirection
    ) -> CallRecord:
        seconds = _safe_seconds(entry)
        caller_id = entry.callerid.strip()
        phone_number = (
            entry.callerid if direction == CallDirection.INCOMING else entry.destination
        )
        return CallRecord(
            id=entry.uniqueid,
            # The VoIP.ms provider owns the source-timezone conversion; the
            # domain contract is that this is always UTC. See clients/voipms.py.
            date=cdr_datetime_to_utc(entry.date),
            direction=direction,
            phone_number=phone_number,
            caller_id=caller_id,
            contact_name=None,
            disposition=_map_disposition(entry.disposition),
            duration_seconds=seconds,
            duration_display=format_duration(seconds),
        )

    def to_domain(
        self, raw: VoipMsCDRResponse, direction: CallDirection
    ) -> list[CallRecord]:
        return [self._entry_to_call_record(e, direction) for e in raw.cdr]

    def compute_stats(self, calls: list[CallRecord], top_n: int = 5) -> CallStats:
        incoming = sum(1 for c in calls if c.direction == CallDirection.INCOMING)
        outgoing = sum(1 for c in calls if c.direction == CallDirection.OUTGOING)
        missed = sum(1 for c in calls if c.disposition == CallDisposition.MISSED)
        total_seconds = sum(c.duration_seconds for c in calls)

        counter: Counter[str] = Counter()
        for c in calls:
            counter[c.phone_number] += 1
        top_callers = [
            TopCaller(phone_number=num, contact_name=None, call_count=count)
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
