"""One provider mock as an HTTP server.

``MockServer`` holds the engine and the scenario state; ``build_app`` makes
the ASGI app: the provider's API at its real paths (from ``wire.routes``)
and the control routes under ``/_mock`` (``health`` here; the rest in
``control.py``).

Wire faults over a real connection, so a client sees what it would see from
the real provider:

- ``Hang``: no answer until the client gives up (disconnects), the server
  shuts down, or ten minutes pass. The client's own timeout fires.
- ``Drop``: headers with a ``content-length``, part of the body, then the
  connection is closed: a truncated response.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qsl

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import BaseRoute, Route
from starlette.types import Receive, Scope, Send

from app.devtools.provider_mocks import ProviderMock, RawRequest, World
from app.devtools.provider_mocks.clock import Clock, SystemClock
from app.devtools.provider_mocks.engine import MockEngine
from app.devtools.provider_mocks.outcome import (
    INVALID_JSON_BODY,
    Drop,
    EmptyBody,
    Hang,
    HttpStatus,
    InvalidJson,
    Outcome,
    RawResponse,
    Reply,
    StatusError,
)
from app.devtools.provider_mocks.scenarios import (
    load_world,
    scenario_names,
    validate_all,
    write_last_scenario,
)

logger = logging.getLogger(__name__)

HANG_LIMIT_SECONDS = 600.0


class MockServer:
    """One provider's mock: its current world, scenario and held requests."""

    def __init__(
        self,
        mock: ProviderMock,
        *,
        scenario: str,
        clock: Clock | None = None,
        state_dir: Path | None = None,
        extra_scenario_dirs: Iterable[Path] = (),
        hang_limit: float = HANG_LIMIT_SECONDS,
    ) -> None:
        self.mock = mock
        self.clock = clock or SystemClock()
        self.state_dir = state_dir
        self.extra_scenario_dirs = tuple(extra_scenario_dirs)
        self.hang_limit = hang_limit
        self.released = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        # A bad built-in scenario fails start-up, not a later load request.
        validate_all(mock, self.extra_scenario_dirs)
        self.scenario = scenario
        self.engine = MockEngine(mock, self._load(scenario))
        self._remember(scenario)

    @property
    def world(self) -> World:
        return self.engine.world

    def scenarios(self) -> list[str]:
        return scenario_names(self.mock, self.extra_scenario_dirs)

    def load_scenario(self, name: str) -> None:
        """Replace the world (faults and call log start empty). Calls in
        flight finish on the world they started on."""
        self.engine.replace_world(self._load(name))
        self.scenario = name
        self._remember(name)

    def release_held(self) -> None:
        """Answer every held (``Hang``) request now: the server is stopping.
        Safe from any thread."""
        loop = self._loop
        if loop is None or loop.is_closed():
            self.released.set()
        else:
            loop.call_soon_threadsafe(self.released.set)

    def bind_loop(self) -> None:
        """Called on start-up, in the loop that serves requests. A fresh
        ``released``: an earlier run's release must not answer this run's
        held requests."""
        self._loop = asyncio.get_running_loop()
        self.released = asyncio.Event()

    def _load(self, name: str) -> World:
        return load_world(self.mock, name, self.clock, self.extra_scenario_dirs)

    def _remember(self, name: str) -> None:
        if self.state_dir is not None:
            write_last_scenario(self.state_dir, self.mock.slug, name)


class _ProviderApi:
    """The provider's API at one path: a raw ASGI app, so a fault can hold
    the connection or cut it part-way."""

    def __init__(self, server: MockServer) -> None:
        self.server = server

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["method"] == "HEAD":
            # Reachability only (the app's health check): never a call.
            await _send(send, RawResponse(200, b""), head=True)
            return
        body = await _read_body(receive)
        # Blank values are kept: the app sends a field it read back blank
        # (``reseller_client=`` means "no client"), as the in-process
        # transport passes it.
        query = dict(
            parse_qsl(scope["query_string"].decode("latin-1"), keep_blank_values=True)
        )
        raw = RawRequest(scope["method"], scope["path"], query, body)
        wire = self.server.mock.wire
        outcome = await self.server.engine.handle(wire.parse(raw))
        match outcome:
            case Hang():
                await self._hold(receive, send)
            case Drop():
                await _drop(send, _encode(self.server.mock, outcome))
            case _:
                await _send(send, _encode(self.server.mock, outcome))

    async def _hold(self, receive: Receive, send: Send) -> None:
        gone = asyncio.ensure_future(_wait_for_disconnect(receive))
        released = asyncio.ensure_future(self.server.released.wait())
        done, pending = await asyncio.wait(
            {gone, released},
            timeout=self.server.hang_limit,
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        if gone in done:
            return  # nobody to answer
        await _send(send, RawResponse(503, b"", "text/plain"))


def _encode(mock: ProviderMock, outcome: Outcome) -> RawResponse:
    match outcome:
        case HttpStatus(code=code):
            return RawResponse(code, b"", "text/plain")
        case EmptyBody():
            return RawResponse(200, b"", "text/plain")
        case InvalidJson():
            return RawResponse(200, INVALID_JSON_BODY, "text/html")
        case StatusError(status=status, message=message):
            return mock.wire.encode_error(status, message)
        case Reply():
            return mock.wire.encode(outcome)
        case Drop():
            # What would have been sent; only part of it is.
            return RawResponse(200, b'{"status": "success", "dropped": true}')
        case Hang():
            raise AssertionError("a held request has no body")


async def _read_body(receive: Receive) -> bytes:
    chunks: list[bytes] = []
    while True:
        message = await receive()
        if message["type"] != "http.request":
            break
        chunks.append(message.get("body", b""))
        if not message.get("more_body", False):
            break
    return b"".join(chunks)


async def _wait_for_disconnect(receive: Receive) -> None:
    while (await receive())["type"] != "http.disconnect":
        pass


def _headers(raw: RawResponse) -> list[tuple[bytes, bytes]]:
    return [
        (b"content-type", raw.media_type.encode()),
        (b"content-length", str(len(raw.body)).encode()),
    ]


async def _send(send: Send, raw: RawResponse, *, head: bool = False) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": raw.status_code,
            "headers": _headers(raw),
        }
    )
    await send({"type": "http.response.body", "body": b"" if head else raw.body})


async def _drop(send: Send, raw: RawResponse) -> None:
    """Promise the whole body, send half, and stop: the server closes the
    connection and the client reads a truncated response."""
    await send({"type": "http.response.start", "status": 200, "headers": _headers(raw)})
    await send(
        {
            "type": "http.response.body",
            "body": raw.body[: len(raw.body) // 2],
            "more_body": True,
        }
    )


def build_app(server: MockServer, extra_routes: Iterable[BaseRoute] = ()) -> Starlette:
    api = _ProviderApi(server)

    async def health(request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "provider": server.mock.slug,
                "scenario": server.scenario,
            }
        )

    routes: list[BaseRoute] = [
        Route(route.path, api, methods=list(route.methods))
        for route in server.mock.wire.routes
    ]
    routes.append(Route("/_mock/health", health, methods=["GET"]))
    routes.extend(extra_routes)

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        server.bind_loop()
        yield

    return Starlette(routes=routes, lifespan=lifespan)


def server_config(
    server: MockServer, *, host: str, port: int, log_level: str = "info"
) -> uvicorn.Config:
    """uvicorn's settings for a mock. No access log: a request's URL carries
    the API credentials in its query string (VoIP.ms), and a developer may
    have typed real ones. The mock logs each call itself, without values."""
    return uvicorn.Config(
        build_app(server),
        host=host,
        port=port,
        log_level=log_level,
        access_log=False,
    )


class MockUvicornServer(uvicorn.Server):
    """Releases held requests when asked to stop, so stopping is prompt."""

    def __init__(self, config: uvicorn.Config, mock_server: MockServer) -> None:
        super().__init__(config)
        self.mock_server = mock_server

    def handle_exit(self, sig: int, frame: object) -> None:
        self.mock_server.release_held()
        super().handle_exit(sig, frame)  # type: ignore[arg-type]
