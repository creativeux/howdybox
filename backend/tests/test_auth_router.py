import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.db import get_session
from app.dependencies import get_current_user_id
from app.main import app
from app.models.user import (
    EmailAlreadyRegisteredError,
    InvalidAuthCodeError,
    InvalidCredentialsError,
    User,
    UserResponse,
)

client = TestClient(app)

TEST_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@pytest.fixture(autouse=True)
def _override_session():
    app.dependency_overrides[get_session] = lambda: MagicMock(spec=Session)
    yield
    app.dependency_overrides.pop(get_session, None)


# --- GET /auth/login/{provider} ---


class TestLogin:
    @patch("app.routers.auth.oauth")
    def test_redirects_to_provider(self, mock_oauth):
        mock_client = AsyncMock()
        mock_client.authorize_redirect = AsyncMock(
            return_value=MagicMock(
                status_code=302,
                headers={"location": "https://accounts.google.com/o/oauth2/auth"},
            )
        )
        mock_oauth.create_client.return_value = mock_client

        client.get("/auth/login/google", follow_redirects=False)
        mock_client.authorize_redirect.assert_awaited_once()

    def test_422_unsupported_provider(self):
        resp = client.get("/auth/login/twitter")
        assert resp.status_code == 422
        assert "Unsupported provider" in resp.json()["detail"]

    @patch("app.routers.auth.oauth")
    def test_503_provider_not_configured(self, mock_oauth):
        mock_oauth.create_client.return_value = None
        resp = client.get("/auth/login/google")
        assert resp.status_code == 503


# --- POST /auth/token ---


class TestTokenExchange:
    @patch("app.routers.auth.create_access_token")
    @patch("app.routers.auth.AuthService")
    def test_200_valid_code(self, mock_cls, mock_create_token):
        mock_service = MagicMock()
        mock_user = MagicMock(spec=User)
        mock_user.id = TEST_USER_ID
        mock_user.email = "alice@example.com"
        mock_service.exchange_auth_code.return_value = mock_user
        mock_cls.return_value = mock_service
        mock_create_token.return_value = "jwt-token-here"

        resp = client.post("/auth/token", json={"code": "valid-code"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["access_token"] == "jwt-token-here"
        assert data["token_type"] == "bearer"
        assert data["expires_in"] > 0

    @patch("app.routers.auth.AuthService")
    def test_400_invalid_code(self, mock_cls):
        mock_service = MagicMock()
        mock_service.exchange_auth_code.side_effect = InvalidAuthCodeError()
        mock_cls.return_value = mock_service

        resp = client.post("/auth/token", json={"code": "bad-code"})
        assert resp.status_code == 400
        assert "Invalid or expired" in resp.json()["detail"]

    def test_422_missing_code(self):
        resp = client.post("/auth/token", json={})
        assert resp.status_code == 422


# --- GET /auth/me ---


class TestGetMe:
    @patch("app.routers.auth.AuthService")
    def test_200(self, mock_cls):
        mock_service = MagicMock()
        mock_service.get_user_profile.return_value = UserResponse(
            id=str(TEST_USER_ID),
            email="alice@example.com",
            name="Alice",
            avatar_url="",
            role="owner",
            has_voipms_credentials=False,
            created_at="2026-03-07T00:00:00",
        )
        mock_cls.return_value = mock_service

        resp = client.get("/auth/me")
        assert resp.status_code == 200
        data = resp.json()
        assert data["email"] == "alice@example.com"
        assert data["has_voipms_credentials"] is False

    def test_401_no_token(self):
        """Without auth override, missing token returns 401."""
        app.dependency_overrides.pop(get_current_user_id, None)
        try:
            resp = client.get("/auth/me")
            assert resp.status_code == 401
        finally:
            app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_ID


# --- POST /auth/logout ---


# --- GET /auth/config ---


class TestAuthConfig:
    def test_returns_config(self):
        resp = client.get("/auth/config")
        assert resp.status_code == 200
        data = resp.json()
        assert data["password_auth_enabled"] is True
        assert isinstance(data["oauth_providers"], list)

    @patch("app.routers.auth.settings")
    def test_includes_google_when_configured(self, mock_settings):
        mock_settings.google_client_id = "some-id"
        mock_settings.facebook_client_id = ""
        resp = client.get("/auth/config")
        data = resp.json()
        assert "google" in data["oauth_providers"]
        assert "facebook" not in data["oauth_providers"]


# --- POST /auth/register ---


class TestRegister:
    @patch("app.routers.auth.create_access_token")
    @patch("app.routers.auth.AuthService")
    def test_201_register(self, mock_cls, mock_create_token):
        mock_service = MagicMock()
        mock_user = MagicMock(spec=User)
        mock_user.id = TEST_USER_ID
        mock_user.email = "new@example.com"
        mock_service.register.return_value = mock_user
        mock_cls.return_value = mock_service
        mock_create_token.return_value = "jwt-token"

        resp = client.post(
            "/auth/register",
            json={"email": "new@example.com", "password": "pass123", "name": "New"},
        )
        assert resp.status_code == 200
        assert resp.json()["access_token"] == "jwt-token"

    @patch("app.routers.auth.AuthService")
    def test_409_duplicate_email(self, mock_cls):
        mock_service = MagicMock()
        mock_service.register.side_effect = EmailAlreadyRegisteredError()
        mock_cls.return_value = mock_service

        resp = client.post(
            "/auth/register",
            json={"email": "dup@example.com", "password": "pass123"},
        )
        assert resp.status_code == 409


# --- POST /auth/login ---


class TestLoginPassword:
    @patch("app.routers.auth.create_access_token")
    @patch("app.routers.auth.AuthService")
    def test_200_valid_credentials(self, mock_cls, mock_create_token):
        mock_service = MagicMock()
        mock_user = MagicMock(spec=User)
        mock_user.id = TEST_USER_ID
        mock_user.email = "alice@example.com"
        mock_service.authenticate_password.return_value = mock_user
        mock_cls.return_value = mock_service
        mock_create_token.return_value = "jwt-token"

        resp = client.post(
            "/auth/login",
            json={"email": "alice@example.com", "password": "secret"},
        )
        assert resp.status_code == 200
        assert resp.json()["access_token"] == "jwt-token"

    @patch("app.routers.auth.AuthService")
    def test_401_invalid_credentials(self, mock_cls):
        mock_service = MagicMock()
        mock_service.authenticate_password.side_effect = InvalidCredentialsError()
        mock_cls.return_value = mock_service

        resp = client.post(
            "/auth/login",
            json={"email": "alice@example.com", "password": "wrong"},
        )
        assert resp.status_code == 401
        assert "Invalid email or password" in resp.json()["detail"]


# --- POST /auth/logout ---


class TestLogout:
    def test_204(self):
        resp = client.post("/auth/logout")
        assert resp.status_code == 204
