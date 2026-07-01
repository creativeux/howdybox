import pytest

from app.models.balance import AccountBalance
from app.repositories.protocols import BalanceRepository, ProviderLookupError


class FakeBalanceRepository(BalanceRepository):
    def __init__(self, balance=None, error=None):
        self._balance = balance
        self._error = error
        self.closed = False

    async def fetch_balance(self) -> AccountBalance:
        if self._error is not None:
            raise self._error
        return self._balance

    async def close(self) -> None:
        self.closed = True


def _balance() -> AccountBalance:
    return AccountBalance(
        current_balance="12.00",
        calls_in_progress=0,
        calls_total=3,
        time_played="00:10:00",
    )


@pytest.mark.asyncio
async def test_get_balance_delegates_to_repo():
    from app.services.balance import BalanceService

    expected = _balance()
    service = BalanceService(FakeBalanceRepository(balance=expected))
    assert await service.get_balance() == expected


@pytest.mark.asyncio
async def test_get_balance_propagates_provider_error():
    from app.services.balance import BalanceService

    service = BalanceService(
        FakeBalanceRepository(error=ProviderLookupError("upstream"))
    )
    with pytest.raises(ProviderLookupError):
        await service.get_balance()


@pytest.mark.asyncio
async def test_close_delegates_to_repo():
    from app.services.balance import BalanceService

    repo = FakeBalanceRepository(balance=_balance())
    service = BalanceService(repo)
    await service.close()
    assert repo.closed is True
