"""Provider-neutral test helpers: a provider's real client talks to the
engine in-process, through httpx, with no network.

``engine_transport`` is an httpx transport. The provider's client is built
with it (VoIP.ms: ``VoipMsClient(..., http_transport=...)``), so the client's
own request building, parsing and error classification all run. Wire faults
become what httpx raises for them on a real connection.
"""

from collections.abc import Callable

import httpx

from app.devtools.provider_mocks import RawRequest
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


class EngineTransport(httpx.AsyncBaseTransport):
    def __init__(
        self, engine: MockEngine, *, on_close: Callable[[], None] | None = None
    ) -> None:
        self._engine = engine
        self._on_close = on_close

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        wire = self._engine.mock.wire
        if not any(
            route.path == request.url.path and request.method in route.methods
            for route in wire.routes
        ):
            return httpx.Response(404, request=request)
        raw = RawRequest(
            method=request.method,
            path=request.url.path,
            query=dict(request.url.params),
            body=await request.aread(),
        )
        outcome = await self._engine.handle(wire.parse(raw))
        return _respond(outcome, self._engine, request)

    async def aclose(self) -> None:
        if self._on_close is not None:
            self._on_close()


def _respond(
    outcome: Outcome, engine: MockEngine, request: httpx.Request
) -> httpx.Response:
    wire = engine.mock.wire
    raw: RawResponse
    match outcome:
        case Hang():
            # In-process there is no clock to wait on: the client's timeout
            # is what fires on a real connection, so raise it now.
            raise httpx.ReadTimeout("provider mock: no answer", request=request)
        case Drop():
            raise httpx.RemoteProtocolError(
                "provider mock: connection dropped", request=request
            )
        case HttpStatus(code=code):
            return httpx.Response(code, request=request)
        case EmptyBody():
            return httpx.Response(200, content=b"", request=request)
        case InvalidJson():
            return httpx.Response(200, content=INVALID_JSON_BODY, request=request)
        case StatusError(status=status, message=message):
            raw = wire.encode_error(status, message)
        case Reply():
            raw = wire.encode(outcome)
    return httpx.Response(
        raw.status_code,
        content=raw.body,
        headers={"content-type": raw.media_type},
        request=request,
    )


def engine_transport(
    engine: MockEngine, *, on_close: Callable[[], None] | None = None
) -> EngineTransport:
    return EngineTransport(engine, on_close=on_close)
