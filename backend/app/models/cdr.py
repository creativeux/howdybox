from enum import StrEnum

from pydantic import BaseModel


class CallDirection(StrEnum):
    INCOMING = "incoming"
    OUTGOING = "outgoing"


class CallDisposition(StrEnum):
    ANSWERED = "answered"
    MISSED = "missed"
    BUSY = "busy"
    FAILED = "failed"


# --- Raw API response models (Client layer) ---


class VoipMsCDREntry(BaseModel):
    """Single CDR entry as returned by VoIP.ms getCDR."""

    date: str
    callerid: str
    destination: str
    description: str
    account: str
    disposition: str
    duration: str
    seconds: int
    rate: str
    total: str
    uniqueid: str


class VoipMsCDRResponse(BaseModel):
    """Raw VoIP.ms API response shape for getCDR."""

    status: str
    cdr: list[VoipMsCDREntry]


# --- Domain models (Repository/Service layer) ---


class CallRecord(BaseModel):
    """A single call record in parent-friendly format."""

    id: str
    # Always UTC ISO 8601 (e.g. "2026-06-28T18:02:59Z"). Provider adapters are
    # responsible for normalizing their source timezone to UTC before this point.
    date: str
    direction: CallDirection
    phone_number: str
    caller_id: str
    contact_name: str | None = None
    disposition: CallDisposition
    duration_seconds: int
    duration_display: str  # e.g., "2m 34s"


class TopCaller(BaseModel):
    """A frequently-calling phone number."""

    phone_number: str
    contact_name: str | None = None
    call_count: int


class CallStats(BaseModel):
    """Aggregate stats for the selected date range."""

    total_calls: int
    incoming_calls: int
    outgoing_calls: int
    missed_calls: int
    total_talk_seconds: int
    total_talk_display: str  # e.g., "1h 23m"
    top_callers: list[TopCaller]


class CallLogResponse(BaseModel):
    """API response for GET /api/calls.

    Note: ``total`` is the count of calls after applying any disposition
    filter, while ``stats.total_calls`` always reflects the unfiltered
    total for the date range.
    """

    calls: list[CallRecord]
    total: int
    stats: CallStats
