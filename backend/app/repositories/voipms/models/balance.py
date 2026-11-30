"""Raw VoIP.ms response shapes for balance (client layer)."""

from pydantic import BaseModel


class VoipMsBalanceResponse(BaseModel):
    """Raw VoIP.ms API response shape for getBalance."""

    status: str
    balance: dict[str, str]
