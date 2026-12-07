import logging
from decimal import Decimal, InvalidOperation

from app.models.balance import LOW_BALANCE_THRESHOLD, AccountBalance
from app.repositories.protocols import BalanceRepository

logger = logging.getLogger(__name__)


def is_low_balance(balance: str) -> bool:
    """Whether a balance (a decimal string) is under the low-balance line.
    An unreadable balance counts as low: better a prompt than silence."""
    try:
        return Decimal(balance) < Decimal(LOW_BALANCE_THRESHOLD)
    except InvalidOperation:
        logger.warning("Could not parse balance, assuming low")
        return True


class BalanceService:
    """HowdyBox-centric balance logic. Depends only on ``BalanceRepository``."""

    def __init__(self, repo: BalanceRepository) -> None:
        self._repo = repo

    async def close(self) -> None:
        await self._repo.close()

    async def get_balance(self) -> AccountBalance:
        balance = await self._repo.fetch_balance()
        return balance.model_copy(
            update={"is_low": is_low_balance(balance.current_balance)}
        )
