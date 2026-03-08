import uuid
from datetime import UTC, datetime, timedelta

import jwt as pyjwt
import pytest
from starlette.requests import Request

from app.dependencies import get_current_user_id
from app.jwt import create_access_token
from app.main import app


@pytest.fixture(autouse=True)
def _no_auth_override():
    """Remove the global auth override so we test the real dependency."""
    app.dependency_overrides.pop(get_current_user_id, None)
    yield


@pytest.fixture
def _set_jwt_secret(monkeypatch):
    secret = "x" * 48
    monkeypatch.setenv("JWT_SECRET", secret)
    monkeypatch.setenv("SESSION_SECRET", secret)
    from app.config import Settings

    monkeypatch.setattr("app.jwt.settings", Settings())


def _make_request(cookies: dict[str, str] | None = None) -> Request:
    """Build a minimal ASGI Request with optional cookies."""
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [],
    }
    if cookies:
        cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
        scope["headers"] = [(b"cookie", cookie_str.encode())]
    return Request(scope)


class TestGetCurrentUserId:
    def test_valid_token(self, _set_jwt_secret):
        user_id = uuid.uuid4()
        token = create_access_token(user_id)
        request = _make_request(cookies={"access_token": token})
        result = get_current_user_id(request)
        assert result == user_id

    def test_missing_cookie(self, _set_jwt_secret):
        from fastapi import HTTPException

        request = _make_request()
        with pytest.raises(HTTPException) as exc_info:
            get_current_user_id(request)
        assert exc_info.value.status_code == 401

    def test_invalid_token(self, _set_jwt_secret):
        from fastapi import HTTPException

        request = _make_request(cookies={"access_token": "invalid-token"})
        with pytest.raises(HTTPException) as exc_info:
            get_current_user_id(request)
        assert exc_info.value.status_code == 401

    def test_malformed_sub(self, _set_jwt_secret):
        """Token with non-UUID sub should raise 401."""
        from fastapi import HTTPException

        from app.config import settings

        payload = {
            "sub": "not-a-uuid",
            "exp": datetime.now(UTC) + timedelta(hours=1),
        }
        token = pyjwt.encode(payload, settings.jwt_secret, algorithm="HS256")
        request = _make_request(cookies={"access_token": token})
        with pytest.raises(HTTPException) as exc_info:
            get_current_user_id(request)
        assert exc_info.value.status_code == 401

    def test_expired_token(self, _set_jwt_secret):
        """Expired token should raise 401."""
        from fastapi import HTTPException

        from app.config import settings

        payload = {
            "sub": str(uuid.uuid4()),
            "exp": datetime.now(UTC) - timedelta(hours=1),
            "iat": datetime.now(UTC) - timedelta(hours=2),
        }
        token = pyjwt.encode(payload, settings.jwt_secret, algorithm="HS256")
        request = _make_request(cookies={"access_token": token})
        with pytest.raises(HTTPException) as exc_info:
            get_current_user_id(request)
        assert exc_info.value.status_code == 401

    def test_wrong_secret_token(self, _set_jwt_secret):
        """Token signed with wrong secret should raise 401."""
        from fastapi import HTTPException

        payload = {
            "sub": str(uuid.uuid4()),
            "exp": datetime.now(UTC) + timedelta(hours=1),
        }
        token = pyjwt.encode(payload, "wrong-secret" * 3, algorithm="HS256")
        request = _make_request(cookies={"access_token": token})
        with pytest.raises(HTTPException) as exc_info:
            get_current_user_id(request)
        assert exc_info.value.status_code == 401
