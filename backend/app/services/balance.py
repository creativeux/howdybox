from app.clients.voipms import VoipMsClient
from app.models.balance import AccountBalance
from app.repositories.balance import BalanceRepository


class BalanceService:
    def __init__(self, client: VoipMsClient) -> None:
        self._client = client
        self._repo = BalanceRepository()

    async def close(self) -> None:
        await self._client.close()

    async def get_balance(self) -> AccountBalance:
        raw = await self._client.get_balance()
        return self._repo.to_domain(raw)
