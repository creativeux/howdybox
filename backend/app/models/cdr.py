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


class CallReason(StrEnum):
    """Why an incoming call did not ring through to a person, when known."""

    # The phone (its adapter) was not connected when the call came in. Not
    # set from call records any more: VoIP.ms logged a call that rang the
    # phone (the caller hung up while it rang) the same way as one that never
    # reached the adapter (``Channel not available``, failover
    # ``Unreachable``; seen 2026-12-07). Kept so the API's values stay stable.
    PHONE_UNREACHABLE = "phone_unreachable"
    # The call came outside the hours the phone is set to ring.
    AFTER_HOURS = "after_hours"
    NOT_ON_LIST = "not_on_list"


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
    # Incoming only: voicemail took the call (not just a caller who hung up
    # while the call was being passed to it).
    sent_to_voicemail: bool = False
    # Incoming only: why nobody was reached, when the provider's record says.
    reason: CallReason | None = None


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
