"""Raw VoIP.ms response shapes for call records (client layer)."""

from pydantic import BaseModel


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


class VoipMsCDRResponse(BaseModel):
    """Raw VoIP.ms API response shape for getCDR."""

    status: str
    cdr: list[VoipMsCDREntry]
