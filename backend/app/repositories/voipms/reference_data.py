"""VoIP.ms lists that hardly ever change, kept in memory for a day.

VoIP.ms can take 10 to 30 seconds to answer (seen 2026-12), so its servers,
states and areas are not asked for again each time. They are the same for
every account, so one copy serves the whole process. Only these belong here:
which numbers are for sale, and anything about an account or a line, is
always read live.

An empty list is not kept (the next request asks again), and neither is a
failure. Areas are kept per state, and VoIP.ms has none for a state that does
not exist, so requests can't grow this without limit.
"""

import time
from collections.abc import Awaitable, Callable

from app.clients.voipms import VoipMsClient
from app.repositories.voipms.models.diagnostics import VoipMsServersInfoResponse
from app.repositories.voipms.models.wizard import (
    VoipMsProvincesResponse,
    VoipMsRateCentersResponse,
    VoipMsStatesResponse,
)

KEEP_SECONDS = 24 * 60 * 60

_kept: dict[tuple[str, ...], tuple[float, object]] = {}


def reset_reference_data() -> None:
    """Forget everything (tests)."""
    _kept.clear()


async def _remember[T](
    key: tuple[str, ...],
    read: Callable[[], Awaitable[T]],
    has_entries: Callable[[T], bool],
) -> T:
    kept = _kept.get(key)
    if kept is not None and time.monotonic() < kept[0]:
        return kept[1]  # type: ignore[return-value]
    answer = await read()
    if has_entries(answer):
        _kept[key] = (time.monotonic() + KEEP_SECONDS, answer)
    return answer


async def servers(client: VoipMsClient) -> VoipMsServersInfoResponse:
    return await _remember(
        ("servers",), client.get_servers_info, lambda a: bool(a.servers)
    )


async def states(client: VoipMsClient) -> VoipMsStatesResponse:
    return await _remember(("states",), client.get_states, lambda a: bool(a.states))


async def provinces(client: VoipMsClient) -> VoipMsProvincesResponse:
    return await _remember(
        ("provinces",), client.get_provinces, lambda a: bool(a.provinces)
    )


async def rate_centers(
    client: VoipMsClient, country: str, location: str
) -> VoipMsRateCentersResponse:
    read = (
        client.get_rate_centers_usa if country == "US" else client.get_rate_centers_can
    )
    return await _remember(
        ("rate_centers", country, location),
        lambda: read(location),
        lambda a: bool(a.ratecenters),
    )
