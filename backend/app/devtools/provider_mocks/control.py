"""The control API under ``/_mock`` (spec §7): lifecycle, the call log,
faults, events and settings. Provider-neutral; a provider's events and
settings come from its ``ProviderMock``.

No authentication: the mock is for one developer's machine. Every route
refuses a request whose ``Host`` is not local (the same rule as
``PROVIDER_MOCK_URL``), which blunts DNS rebinding from a web page in the
developer's browser. Bodies are validated with Pydantic; a bad one is 422.
Changes to the world run under its lock, between calls.
"""

import json
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from pydantic import BaseModel, ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import BaseRoute, Route

from app.devtools.provider_mocks import EventError
from app.devtools.provider_mocks.faults import Fault
from app.devtools.provider_mocks.scenarios import ScenarioError, UnknownScenarioError
from app.local_origin import is_local_mock_origin

if TYPE_CHECKING:
    from app.devtools.provider_mocks.server import MockServer

Endpoint = Callable[[Request], Awaitable[Response]]


def _local_host_only(endpoint: Endpoint) -> Endpoint:
    async def checked(request: Request) -> Response:
        host = request.headers.get("host", "")
        if not host or not is_local_mock_origin(f"http://{host}"):
            return JSONResponse({"detail": "Host is not local"}, status_code=403)
        return await endpoint(request)

    return checked


def _problem(status: int, detail: object) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status)


async def _body[M: BaseModel](request: Request, model: type[M]) -> M | JSONResponse:
    try:
        raw = await request.body()
        return model.model_validate(json.loads(raw or b"{}"))
    except json.JSONDecodeError:
        return _problem(422, "the body is not JSON")
    except ValidationError as exc:
        return _problem(
            422, json.loads(exc.json(include_input=False, include_url=False))
        )


def control_routes(server: "MockServer") -> list[BaseRoute]:
    """Every ``/_mock`` route for ``server``."""

    async def health(request: Request) -> Response:
        return JSONResponse(
            {"status": "ok", "provider": server.mock.slug, "scenario": server.scenario}
        )

    # --- lifecycle --------------------------------------------------------

    async def scenarios(request: Request) -> Response:
        return JSONResponse(
            {"current": server.scenario, "available": server.scenarios()}
        )

    async def load(request: Request) -> Response:
        name = request.path_params["name"]
        try:
            async with server.world.lock.get():
                server.load_scenario(name)
        except UnknownScenarioError as exc:
            return _problem(
                404, {"message": f"No scenario {name!r}", "available": exc.available}
            )
        except ScenarioError as exc:
            return _problem(422, str(exc))
        return JSONResponse({"scenario": server.scenario})

    async def reset(request: Request) -> Response:
        async with server.world.lock.get():
            server.load_scenario(server.scenario)
        return JSONResponse({"scenario": server.scenario})

    async def state(request: Request) -> Response:
        async with server.world.lock.get():
            snapshot = server.world.snapshot().model_dump(mode="json")
        return JSONResponse(
            {"provider": server.mock.slug, "scenario": server.scenario, **snapshot}
        )

    # --- call log ---------------------------------------------------------

    async def calls(request: Request) -> Response:
        operation = request.query_params.get("operation")
        try:
            since = int(request.query_params.get("since", "0"))
        except ValueError:
            return _problem(422, "since is a sequence number")
        entries = [
            {
                "seq": e.seq,
                "at": e.at.isoformat(),
                "operation": e.operation,
                "params": e.params,  # secrets were dropped when recorded
                "outcome": e.outcome,
            }
            for e in list(server.world.call_log.entries)
            if e.seq > since and (operation is None or e.operation == operation)
        ]
        return JSONResponse({"calls": entries})

    async def clear_calls(request: Request) -> Response:
        async with server.world.lock.get():
            server.world.call_log.clear()
        return Response(status_code=204)

    # --- faults -----------------------------------------------------------

    async def faults(request: Request) -> Response:
        return JSONResponse(
            {
                "faults": [
                    {
                        "id": a.id,
                        **a.fault.model_dump(mode="json"),
                        "seen": a.seen,
                        "fired": a.fired,
                        "exhausted": a.exhausted,
                    }
                    for a in server.world.faults.armed()
                ]
            }
        )

    async def add_fault(request: Request) -> Response:
        fault = await _body(request, Fault)
        if isinstance(fault, JSONResponse):
            return fault
        async with server.world.lock.get():
            fault_id = server.world.faults.add(fault)
        return JSONResponse({"id": fault_id}, status_code=201)

    async def clear_faults(request: Request) -> Response:
        async with server.world.lock.get():
            server.world.faults.clear()
        return Response(status_code=204)

    async def remove_fault(request: Request) -> Response:
        try:
            fault_id = int(request.path_params["fault_id"])
        except ValueError:
            return _problem(404, "No such fault")
        async with server.world.lock.get():
            removed = server.world.faults.remove(fault_id)
        return Response(status_code=204) if removed else _problem(404, "No such fault")

    # --- events and settings (the provider's) -----------------------------

    async def event(request: Request) -> Response:
        name = request.path_params["name"]
        spec = server.mock.events.get(name)
        if spec is None:
            return _problem(
                404,
                {
                    "message": f"No event {name!r}",
                    "available": sorted(server.mock.events),
                },
            )
        body = await _body(request, spec.model)
        if isinstance(body, JSONResponse):
            return body
        try:
            async with server.world.lock.get():
                result = spec.apply(server.world, body)
        except EventError as exc:
            return _problem(409, str(exc))
        return JSONResponse({"event": name, "result": result})

    async def settings(request: Request) -> Response:
        spec = server.mock.settings
        if spec is None:
            return _problem(404, f"{server.mock.slug} has no settings")
        body = await _body(request, spec.model)
        if isinstance(body, JSONResponse):
            return body
        async with server.world.lock.get():
            result = spec.apply(server.world, body)
        return JSONResponse({"settings": result})

    table: list[tuple[str, Endpoint, str]] = [
        ("/_mock/health", health, "GET"),
        ("/_mock/scenarios", scenarios, "GET"),
        ("/_mock/scenario/{name}", load, "POST"),
        ("/_mock/reset", reset, "POST"),
        ("/_mock/state", state, "GET"),
        ("/_mock/calls", calls, "GET"),
        ("/_mock/calls", clear_calls, "DELETE"),
        ("/_mock/faults", faults, "GET"),
        ("/_mock/faults", add_fault, "POST"),
        ("/_mock/faults", clear_faults, "DELETE"),
        ("/_mock/faults/{fault_id}", remove_fault, "DELETE"),
        ("/_mock/events/{name}", event, "POST"),
        ("/_mock/settings", settings, "PUT"),
    ]
    return [
        Route(path, _local_host_only(endpoint), methods=[method])
        for path, endpoint, method in table
    ]
