from app.models.balance import AccountBalance
from app.repositories.protocols import BalanceRepository


class BalanceService:
    """HowdyBox-centric balance logic. Depends only on ``BalanceRepository``."""

    def __init__(self, repo: BalanceRepository) -> None:
        self._repo = repo

    async def close(self) -> None:
        await self._repo.close()

    async def get_balance(self) -> AccountBalance:
        return await self._repo.fetch_balance()
