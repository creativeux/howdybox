"""The mock over a real connection (spec §5.4 HTTP, §10.2): a real uvicorn
bound to a free port, the real VoIP.ms client pointed at it through
``set_api_origin``, exactly as a backend with ``PROVIDER_MOCK`` is."""

import asyncio
import time
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest

from app.clients import voipms_transport
from app.clients.voipms import VoipMsClient, VoipMsError, VoipMsIndeterminateError
from app.clients.voipms_transport import set_api_origin
from app.devtools.provider_mocks import faults as F
from app.devtools.provider_mocks.__main__ import main, start_scenario
from app.devtools.provider_mocks.faults import FaultEffect
from app.devtools.provider_mocks.scenarios import write_last_scenario
from app.devtools.provider_mocks.server import MockServer
from app.devtools.provider_mocks.testing import running_server
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK
from app.devtools.provider_mocks.voipms.testing import voipms_client
from app.devtools.provider_mocks.voipms.world import VoipMsWorld

TIMEOUT = 0.2


@pytest.fixture
def server(tmp_path: Path) -> MockServer:
    return MockServer(VOIPMS_MOCK, scenario="fresh-account", state_dir=tmp_path)


@pytest.fixture
def origin(server: MockServer) -> Iterator[str]:
    with running_server(server) as url:
        set_api_origin(url)
        yield url


def _http_client() -> VoipMsClient:
    return VoipMsClient("operator@example.com", "pw", timeout=TIMEOUT)


def _world(server: MockServer) -> VoipMsWorld:
    world = server.world
    assert isinstance(world, VoipMsWorld)
    return world


async def test_health(origin: str) -> None:
    async with httpx.AsyncClient() as http:
        body = (await http.get(f"{origin}/_mock/health")).json()
    assert body == {"status": "ok", "provider": "voipms", "scenario": "fresh-account"}


async def test_head_is_reachability_only(server: MockServer, origin: str) -> None:
    async with httpx.AsyncClient() as http:
        resp = await http.head(f"{origin}/api/v1/rest.php")
    assert resp.status_code == 200
    assert server.world.call_log.entries == []


async def test_the_real_client_is_served_over_http(server, origin) -> None:
    client = _http_client()
    assert (await client.get_balance()).balance["current_balance"] == "50.00"
    await client.close()
    assert [e.operation for e in server.world.call_log.entries] == ["getBalance"]


async def test_the_app_ping_reaches_the_mock(origin: str) -> None:
    from app.providers.registry import PROVIDERS

    assert await PROVIDERS["voipms"].ping() is True


# --- every wire fault, the same failure over HTTP as in-process ---------------

FAULTS = {
    "status": F.status("invalid_did"),
    "http_500": F.http(500),
    "http_404": F.http(404),
    "empty": F.empty(),
    "invalid_json": F.invalid_json(),
    "hang": F.hang(),
    "drop": F.drop(),
}


def _failure(exc: BaseException) -> tuple[str, str, str]:
    reason = exc.reason if isinstance(exc, VoipMsIndeterminateError) else ""
    status = exc.status if isinstance(exc, VoipMsError) else ""
    return (type(exc).__name__, str(reason), status)


async def _fail(client: VoipMsClient) -> tuple[str, str, str]:
    try:
        await client.get_balance()
    except Exception as exc:  # noqa: BLE001 — the failure is what is compared
        return _failure(exc)
    finally:
        await client.close()
    raise AssertionError("the fault did not fire")


@pytest.mark.parametrize("name", list(FAULTS))
async def test_a_wire_fault_fails_the_same_way_both_ways(
    name: str, server: MockServer, origin: str
) -> None:
    effect: FaultEffect = FAULTS[name]
    in_process = VoipMsWorld()
    in_process.faults.add(F.on("getBalance", effect=effect))
    expected = await _fail(voipms_client(in_process, timeout=TIMEOUT))

    _world(server).faults.add(F.on("getBalance", effect=effect))
    started = time.monotonic()
    assert await _fail(_http_client()) == expected
    assert time.monotonic() - started < 5  # a hang ends at the client's timeout


async def test_a_held_request_lets_go_when_the_client_gives_up(
    server: MockServer, origin: str
) -> None:
    _world(server).faults.add(F.on("getBalance", effect=F.hang()))
    await _fail(_http_client())
    # The server is free again: the next call is answered.
    client = _http_client()
    assert (await client.get_balance()).balance["current_balance"] == "50.00"
    await client.close()


def test_stopping_releases_held_requests(server: MockServer) -> None:
    _world(server).faults.add(F.on("getBalance", effect=F.hang(), times=None))
    started = time.monotonic()
    with running_server(server) as url:

        async def call() -> int:
            async with httpx.AsyncClient(timeout=30) as http:
                resp = await http.get(
                    f"{url}/api/v1/rest.php",
                    params={
                        "api_username": "u",
                        "api_password": "p",
                        "method": "getBalance",
                    },
                )
                return resp.status_code

        async def stop_soon() -> None:
            await asyncio.sleep(0.3)
            server.release_held()

        async def both() -> int:
            status, _ = await asyncio.gather(call(), stop_soon())
            return status

        assert asyncio.run(both()) == 503
    assert time.monotonic() - started < 10


def test_a_restarted_server_holds_again(server: MockServer) -> None:
    """The last run's release must not answer the next run's held calls."""
    _world(server).faults.add(F.on("getBalance", effect=F.hang(), times=None))
    with running_server(server):
        pass  # stopping releases (none held)

    async def call(url: str) -> str:
        async with httpx.AsyncClient(timeout=1) as http:
            try:
                await http.get(
                    f"{url}/api/v1/rest.php",
                    params={
                        "api_username": "u",
                        "api_password": "p",
                        "method": "getBalance",
                    },
                )
            except httpx.ReadTimeout:
                return "held"
            return "answered"

    with running_server(server) as url:
        assert asyncio.run(call(url)) == "held"


# --- scenarios on a running server --------------------------------------------


def test_loading_a_scenario_replaces_the_world(server: MockServer, tmp_path) -> None:
    old = server.world
    old.faults.add(F.on("getBalance", effect=F.hang()))
    server.load_scenario("fresh-account")
    assert server.world is not old
    assert server.world.faults.armed() == []
    assert server.world.call_log.entries == []
    assert (tmp_path / "voipms" / "last-scenario").read_text().strip() == (
        "fresh-account"
    )


def test_a_remembered_scenario_that_is_gone_falls_back(tmp_path: Path) -> None:
    write_last_scenario(tmp_path, "voipms", "retired-scenario")
    assert start_scenario(VOIPMS_MOCK, None, {}, tmp_path) == "fresh-account"
    write_last_scenario(tmp_path, "voipms", "fresh-account")
    assert start_scenario(VOIPMS_MOCK, None, {}, tmp_path) == "fresh-account"


def test_an_explicit_unknown_scenario_fails_start_up(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PROVIDER_MOCK_STATE_DIR", str(tmp_path))
    assert main(["serve", "voipms", "--scenario", "nope"]) == 2


def test_an_unknown_provider_fails_start_up() -> None:
    assert main(["serve", "nope"]) == 2


def test_the_server_keeps_no_access_log(server: MockServer) -> None:
    """A request URL carries the API password (VoIP.ms puts it in the query
    string); a developer may have typed a real one."""
    from app.devtools.provider_mocks.server import server_config

    assert server_config(server, host="127.0.0.1", port=0).access_log is False


def test_the_backend_health_reaches_the_mock(server: MockServer, monkeypatch) -> None:
    """The app as ``PROVIDER_MOCK=voipms`` configures it: its health check
    reaches the mock, not VoIP.ms."""
    from fastapi.testclient import TestClient

    from app.config import settings
    from app.db import get_session
    from app.main import create_app

    with running_server(server) as url:
        monkeypatch.setattr(settings, "provider_mock", "voipms")
        monkeypatch.setattr(settings, "provider_mock_url", url)
        app = create_app()
        # The database is not what this checks (and CI has none configured).
        app.dependency_overrides[get_session] = lambda: MagicMock()
        body = TestClient(app).get("/api/health").json()
        assert voipms_transport.api_url() == f"{url}/api/v1/rest.php"
    assert body["provider"] == "reachable"
