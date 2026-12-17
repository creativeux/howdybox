"""VoIP.ms lists kept in memory: asked for once a day, not once a request."""

from unittest.mock import AsyncMock

import pytest

from app.clients.voipms import VoipMsError
from app.repositories.voipms import reference_data
from app.repositories.voipms.models.diagnostics import (
    VoipMsServerInfo,
    VoipMsServersInfoResponse,
)
from app.repositories.voipms.models.wizard import VoipMsRateCentersResponse


def _servers(*names: str) -> VoipMsServersInfoResponse:
    return VoipMsServersInfoResponse(
        status="success",
        servers=[VoipMsServerInfo(server_hostname=n, server_pop="1") for n in names],
    )


@pytest.mark.asyncio
async def test_kept_for_every_account_until_it_is_old(monkeypatch):
    now = 1000.0
    monkeypatch.setattr(reference_data.time, "monotonic", lambda: now)
    one, other = AsyncMock(), AsyncMock()
    one.get_servers_info.return_value = _servers("a")
    other.get_servers_info.return_value = _servers("b")

    assert await reference_data.servers(one) == _servers("a")
    assert await reference_data.servers(other) == _servers("a")
    other.get_servers_info.assert_not_awaited()

    now += reference_data.KEEP_SECONDS
    assert await reference_data.servers(other) == _servers("b")


@pytest.mark.asyncio
async def test_failures_and_empty_lists_are_not_kept():
    client = AsyncMock()
    client.get_servers_info.side_effect = [
        VoipMsError(status="down"),
        _servers(),
        _servers("a"),
    ]
    with pytest.raises(VoipMsError):
        await reference_data.servers(client)
    assert (await reference_data.servers(client)).servers == []
    assert await reference_data.servers(client) == _servers("a")


@pytest.mark.asyncio
async def test_areas_are_kept_per_place():
    client = AsyncMock()

    def areas(place: str) -> VoipMsRateCentersResponse:
        return VoipMsRateCentersResponse(
            status="success", ratecenters=[{"ratecenter": place, "available": "yes"}]
        )

    client.get_rate_centers_usa.side_effect = areas
    client.get_rate_centers_can.side_effect = areas
    for _ in range(2):
        for country, place in (("US", "CO"), ("US", "TX"), ("CA", "ON")):
            got = await reference_data.rate_centers(client, country, place)
            assert got.ratecenters[0].ratecenter == place
    assert client.get_rate_centers_usa.await_count == 2
    assert client.get_rate_centers_can.await_count == 1
