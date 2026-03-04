from pydantic import BaseModel


class VoipMsBalanceResponse(BaseModel):
    """Raw VoIP.ms API response shape for getBalance."""

    status: str
    balance: dict[str, str]


class AccountBalance(BaseModel):
    """Domain model for account balance."""

    current_balance: str
    calls_in_progress: int
    calls_total: int
    time_played: str
