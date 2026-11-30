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


class VoipMsCDRResponse(BaseModel):
    """Raw VoIP.ms API response shape for getCDR."""

    status: str
    cdr: list[VoipMsCDREntry]
