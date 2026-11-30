from pydantic import BaseModel


class AccountBalance(BaseModel):
    """Domain model for account balance."""

    current_balance: str
    calls_in_progress: int
    calls_total: int
    time_played: str
