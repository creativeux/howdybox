"""VoIP.ms balance repository — provider-scoped translator.

Owns the VoIP.ms client for balance lookups and converts the provider response
into the HowdyBox ``AccountBalance`` domain model. Implements ``BalanceRepository``.

Scoped (WS6, shared tenancy): the household's ledger is its reseller client's
balance (``getResellerBalance client=``), never the operator's funds.
"""

from decimal import Decimal

from app.models.balance import AccountBalance
from app.repositories.protocols import (
    BalanceRepository,
    ProviderLookupError,
)
from app.repositories.voipms.errors import (
    classify_scoped_error,
    describe_provider_error,
)
from app.repositories.voipms.models.balance import (
    VoipMsBalanceResponse,
    VoipMsResellerBalanceResponse,
)
from app.repositories.voipms.scope import VoipMsAccess


class VoipMsBalanceRepository(BalanceRepository):
    """Implements ``BalanceRepository`` against VoIP.ms."""

    def __init__(self, access: VoipMsAccess, *, owns_client: bool = True) -> None:
        self._access = access
        self._client = access.client
        # False when a BoundProvider owns the client (it closes it once).
        self._owns_client = owns_client

    async def close(self) -> None:
        if self._owns_client:
            await self._client.close()

    async def fetch_balance(self) -> AccountBalance:
        client_id = self._access.client_id
        try:
            raw: VoipMsBalanceResponse | VoipMsResellerBalanceResponse = (
                await self._client.get_balance()
                if client_id is None
                else await self._client.get_reseller_balance(client_id)
            )
        except Exception as exc:
            kind = classify_scoped_error(exc)
            if kind is not None:
                raise ProviderLookupError(kind, describe_provider_error(exc)) from exc
            raise
        if isinstance(raw, VoipMsResellerBalanceResponse):
            return self._reseller_to_domain(raw)
        return self._to_domain(raw)

    def _reseller_to_domain(self, raw: VoipMsResellerBalanceResponse) -> AccountBalance:
        # getResellerBalance reports no calls-in-progress counter, and its
        # cumulative talk time is ``time_total``.
        balance = raw.balance
        return AccountBalance(
            current_balance=f"{Decimal(balance.get('current_balance', '0.00')):.2f}",
            calls_in_progress=0,
            calls_total=int(balance.get("calls_total", "0")),
            time_played=balance.get("time_total", "00:00:00"),
        )

    def _to_domain(self, raw: VoipMsBalanceResponse) -> AccountBalance:
        balance = raw.balance
        return AccountBalance(
            current_balance=f"{Decimal(balance.get('current_balance', '0.00')):.2f}",
            calls_in_progress=int(balance.get("calls_in_progress", "0")),
            calls_total=int(balance.get("calls_total", "0")),
            time_played=balance.get("time_played", "00:00:00"),
        )
