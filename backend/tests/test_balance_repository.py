from unittest.mock import AsyncMock

import httpx
import pytest

from app.clients.voipms import VoipMsClient, VoipMsError
from app.repositories.protocols import BalanceRepository, ProviderLookupError
from app.repositories.voipms.balance import VoipMsBalanceRepository
from app.repositories.voipms.models.balance import VoipMsBalanceResponse
from app.repositories.voipms.scope import VoipMsAccess


def _repo(raw=None, side_effect=None) -> tuple[VoipMsBalanceRepository, AsyncMock]:
    client = AsyncMock(spec=VoipMsClient)
    if side_effect is not None:
        client.get_balance = AsyncMock(side_effect=side_effect)
    else:
        client.get_balance = AsyncMock(return_value=raw)
    return VoipMsBalanceRepository(VoipMsAccess(client)), client


def test_conforms_to_protocol():
    assert issubclass(VoipMsBalanceRepository, BalanceRepository)


@pytest.mark.asyncio
async def test_fetch_balance_maps_fields():
    raw = VoipMsBalanceResponse(
        status="success",
        balance={
            "current_balance": "25.43",
            "calls_in_progress": "2",
            "calls_total": "150",
            "time_played": "05:30:00",
        },
    )
    repo, _ = _repo(raw)
    result = await repo.fetch_balance()

    assert result.current_balance == "25.43"
    assert result.calls_in_progress == 2
    assert result.calls_total == 150
    assert result.time_played == "05:30:00"


@pytest.mark.asyncio
async def test_fetch_balance_handles_missing_fields():
    repo, _ = _repo(VoipMsBalanceResponse(status="success", balance={}))
    result = await repo.fetch_balance()

    assert result.current_balance == "0.00"
    assert result.calls_in_progress == 0
    assert result.calls_total == 0
    assert result.time_played == "00:00:00"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc,kind",
    [
        (httpx.TimeoutException("slow"), "timeout"),
        (VoipMsError("api error"), "upstream"),
        (httpx.ConnectError("down"), "unreachable"),
    ],
)
async def test_fetch_balance_translates_provider_errors(exc, kind):
    repo, _ = _repo(side_effect=exc)
    with pytest.raises(ProviderLookupError) as excinfo:
        await repo.fetch_balance()
    assert excinfo.value.kind == kind
    assert excinfo.value.__cause__ is exc


@pytest.mark.asyncio
async def test_fetch_balance_propagates_unexpected_errors():
    repo, _ = _repo(side_effect=ValueError("bug"))
    with pytest.raises(ValueError):
        await repo.fetch_balance()


@pytest.mark.asyncio
async def test_close_delegates_to_client():
    repo, client = _repo(VoipMsBalanceResponse(status="success", balance={}))
    await repo.close()
    client.close.assert_awaited_once()
