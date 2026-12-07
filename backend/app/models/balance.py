from pydantic import BaseModel

# Below this the household should add funds: the same line the setup wizard
# uses before buying a number. A decimal string, like every money value.
LOW_BALANCE_THRESHOLD = "5.00"


class AccountBalance(BaseModel):
    """Domain model for account balance."""

    current_balance: str
    calls_in_progress: int
    calls_total: int
    time_played: str
    # Set by ``BalanceService``; a repository leaves the default.
    is_low: bool = False
