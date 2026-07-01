"""VoIP.ms balance repository — provider-scoped translator.

Owns the VoIP.ms client for balance lookups and converts the provider response
into the HowdyBox ``AccountBalance`` domain model. Implements ``BalanceRepository``.
"""

from decimal import Decimal

from app.clients.voipms import VoipMsClient
from app.models.balance import AccountBalance, VoipMsBalanceResponse
from app.repositories.protocols import (
    BalanceRepository,
    ProviderLookupError,
    classify_provider_error,
)


class VoipMsBalanceRepository(BalanceRepository):
    """Implements ``BalanceRepository`` against VoIP.ms."""

    def __init__(self, client: VoipMsClient) -> None:
        self._client = client

    async def close(self) -> None:
        await self._client.close()

    async def fetch_balance(self) -> AccountBalance:
        try:
            raw = await self._client.get_balance()
        except Exception as exc:
            kind = classify_provider_error(exc)
            if kind is not None:
                raise ProviderLookupError(kind) from exc
            raise
        return self._to_domain(raw)

    def _to_domain(self, raw: VoipMsBalanceResponse) -> AccountBalance:
        balance = raw.balance
        return AccountBalance(
            current_balance=f"{Decimal(balance.get('current_balance', '0.00')):.2f}",
            calls_in_progress=int(balance.get("calls_in_progress", "0")),
            calls_total=int(balance.get("calls_total", "0")),
            time_played=balance.get("time_played", "00:00:00"),
        )
