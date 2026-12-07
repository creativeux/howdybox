"""Raw VoIP.ms response shapes for call records (client layer)."""

from pydantic import BaseModel, field_validator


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
    # The provider's routing narrative for the call, one step per line. It
    # names numbers and accounts: parse it, never store or log it.
    call_logs: str = ""

    @field_validator("call_logs", mode="before")
    @classmethod
    def _narrative_or_nothing(cls, value: object) -> str:
        # Absent, null or oddly shaped on some records and endpoints. One bad
        # narrative must not fail the whole call log (nor reach an error log).
        return value if isinstance(value, str) else ""


class VoipMsCDRResponse(BaseModel):
    """Raw VoIP.ms API response shape for getCDR."""

    status: str
    cdr: list[VoipMsCDREntry]
