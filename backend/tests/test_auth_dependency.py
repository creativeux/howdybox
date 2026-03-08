import uuid

import pytest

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
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-that-is-long-enough")
    from app.config import Settings

    monkeypatch.setattr("app.jwt.settings", Settings())


class TestGetCurrentUserId:
    def test_valid_token(self, _set_jwt_secret):
        from fastapi.security import HTTPAuthorizationCredentials

        user_id = uuid.uuid4()
        token = create_access_token(user_id, "alice@example.com")
        creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        result = get_current_user_id(creds)
        assert result == user_id

    def test_invalid_token(self, _set_jwt_secret):
        from fastapi import HTTPException
        from fastapi.security import HTTPAuthorizationCredentials

        creds = HTTPAuthorizationCredentials(
            scheme="Bearer", credentials="invalid-token"
        )
        with pytest.raises(HTTPException) as exc_info:
            get_current_user_id(creds)
        assert exc_info.value.status_code == 401

    def test_malformed_sub(self, _set_jwt_secret):
        """Token with non-UUID sub should raise 401."""
        from datetime import UTC, datetime, timedelta

        import jwt as pyjwt
        from fastapi import HTTPException
        from fastapi.security import HTTPAuthorizationCredentials

        from app.config import settings

        payload = {
            "sub": "not-a-uuid",
            "email": "test@example.com",
            "exp": datetime.now(UTC) + timedelta(hours=1),
        }
        token = pyjwt.encode(payload, settings.jwt_secret, algorithm="HS256")
        creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        with pytest.raises(HTTPException) as exc_info:
            get_current_user_id(creds)
        assert exc_info.value.status_code == 401
