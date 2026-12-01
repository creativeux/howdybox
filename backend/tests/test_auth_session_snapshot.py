"""Set-Cookie snapshot for core's session-issuing routes (S3).

Recorded against the router's private ``_token_response`` *before* the
``session_response`` refactor; the refactor must leave every byte of the body
and the Set-Cookie headers (names, flags, paths, max-age) unchanged. The
access token is a JWT that varies per call, so its value is replaced by a
placeholder after checking it decodes to the user.
"""

import re
import uuid
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.config import settings
from app.db import get_session
from app.jwt import decode_access_token
from app.main import app
from app.models.user import User
from tests.conftest import CSRF_HEADERS

USER_ID = uuid.UUID("00000000-0000-0000-0000-00000000abcd")
REFRESH = "refresh-raw-token"

EXPECTED_BODY = b'{"expires_in":3600}'
EXPECTED_SET_COOKIE = {
    True: [
        "access_token=<jwt>; HttpOnly; Max-Age=3600; Path=/; SameSite=lax; Secure",
        "refresh_token=refresh-raw-token; HttpOnly; Max-Age=604800; Path=/auth; "
        "SameSite=lax; Secure",
    ],
    False: [
        "access_token=<jwt>; HttpOnly; Max-Age=3600; Path=/; SameSite=lax",
        "refresh_token=refresh-raw-token; HttpOnly; Max-Age=604800; Path=/auth; "
        "SameSite=lax",
    ],
}


@pytest.fixture(autouse=True)
def _session():
    app.dependency_overrides[get_session] = lambda: MagicMock(spec=Session)
    yield
    app.dependency_overrides.pop(get_session, None)


def _normalised(resp) -> list[str]:
    # httpx (TestClient) spells it get_list; Starlette's response, getlist.
    headers = resp.headers
    getter = getattr(headers, "get_list", None) or headers.getlist
    cookies = getter("set-cookie")
    token = re.match(r"access_token=([^;]+);", cookies[0])
    assert token is not None
    assert decode_access_token(token.group(1))["sub"] == str(USER_ID)
    return [cookies[0].replace(token.group(1), "<jwt>"), *cookies[1:]]


def _service() -> MagicMock:
    user = MagicMock(spec=User)
    user.id = USER_ID
    service = MagicMock()
    for method in (
        "register_with_refresh",
        "login_with_refresh",
        "exchange_code_with_refresh",
        "rotate_refresh_token",
    ):
        getattr(service, method).return_value = (user, REFRESH)
    return service


@pytest.mark.parametrize("secure", [True, False])
@pytest.mark.parametrize(
    ("path", "body"),
    [
        (
            "/auth/register",
            {"email": "new@example.com", "password": "pass1234", "name": "N"},
        ),
        ("/auth/login", {"email": "new@example.com", "password": "pass1234"}),
        ("/auth/token", {"code": "abc"}),
        ("/auth/refresh", None),
    ],
)
def test_session_routes_match_snapshot(path, body, secure, monkeypatch):
    monkeypatch.setattr(settings, "secure_cookies", secure)
    with patch("app.routers.auth.AuthService", return_value=_service()):
        client = TestClient(app)
        client.cookies.set("refresh_token", "old-raw-token")
        resp = client.post(path, json=body, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.content == EXPECTED_BODY
    assert resp.headers["content-type"] == "application/json"
    assert _normalised(resp) == EXPECTED_SET_COOKIE[secure]


@pytest.mark.parametrize("secure", [True, False])
def test_session_response_matches_snapshot(secure, monkeypatch):
    """The public helper an extension calls returns exactly what core does."""
    from app.auth_session import session_response

    monkeypatch.setattr(settings, "secure_cookies", secure)
    resp = session_response(USER_ID, REFRESH)
    assert resp.status_code == 200
    assert resp.body == EXPECTED_BODY
    assert resp.headers["content-type"] == "application/json"
    assert _normalised(resp) == EXPECTED_SET_COOKIE[secure]
