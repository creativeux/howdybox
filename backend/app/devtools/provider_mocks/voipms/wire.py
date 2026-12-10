"""VoIP.ms on the wire: every call is ``GET /api/v1/rest.php`` with the
credentials, ``method`` and the method's parameters in the query string; every
answer is a JSON object whose ``status`` is ``success`` or an error code."""

import json
from collections.abc import Mapping, Sequence

from pydantic import JsonValue

from app.devtools.provider_mocks import (
    Credentials,
    ProviderRequest,
    RawRequest,
    WireRoute,
)
from app.devtools.provider_mocks.outcome import RawResponse, Reply

API_PATH = "/api/v1/rest.php"
_CONTROL = ("api_username", "api_password", "method")


class VoipMsWire:
    routes: Sequence[WireRoute] = (WireRoute(API_PATH, ("GET", "HEAD")),)

    def parse(self, request: RawRequest) -> ProviderRequest:
        query = dict(request.query)
        username = query.get("api_username")
        password = query.get("api_password")
        credentials = (
            None
            if username is None and password is None
            else Credentials(username, password)
        )
        return ProviderRequest(
            operation=query.get("method", ""),
            params={k: v for k, v in query.items() if k not in _CONTROL},
            credentials=credentials,
        )

    def encode(self, reply: Reply) -> RawResponse:
        return _json({"status": "success", **reply.payload})

    def encode_error(self, status: str, message: str) -> RawResponse:
        body: dict[str, str] = {"status": status}
        if message:
            body["message"] = message
        return _json(body)


def _json(body: Mapping[str, JsonValue]) -> RawResponse:
    return RawResponse(200, json.dumps(body).encode())
