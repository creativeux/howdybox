import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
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
    InvalidRefreshTokenError,
    User,
    UserNotFoundError,
    UserResponse,
)
from tests.conftest import CSRF_HEADERS

client = TestClient(app)

TEST_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@pytest.fixture(autouse=True)
def _override_session():
    app.dependency_overrides[get_session] = lambda: MagicMock(spec=Session)
    yield
    app.dependency_overrides.pop(get_session, None)


def _assert_auth_cookie(resp, expected_token):
    """Assert that the response sets an httpOnly auth cookie."""
    cookies = resp.headers.get_list("set-cookie")
    combined = " ".join(cookies)
    assert f"access_token={expected_token}" in combined
    assert "httponly" in combined.lower()
    assert "samesite=lax" in combined.lower()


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
    @patch("app.auth_session.create_access_token")
    @patch("app.routers.auth.AuthService")
    def test_200_valid_code(self, mock_cls, mock_create_token):
        mock_service = MagicMock()
        mock_user = MagicMock(spec=User)
        mock_user.id = TEST_USER_ID
        mock_user.email = "alice@example.com"
        mock_service.exchange_code_with_refresh.return_value = (
            mock_user,
            "refresh-raw",
        )
        mock_cls.return_value = mock_service
        mock_create_token.return_value = "jwt-token-here"

        resp = client.post(
            "/auth/token",
            json={"code": "valid-code"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" not in data
        assert data["expires_in"] > 0
        _assert_auth_cookie(resp, "jwt-token-here")

    @patch("app.routers.auth.AuthService")
    def test_400_invalid_code(self, mock_cls):
        mock_service = MagicMock()
        mock_service.exchange_code_with_refresh.side_effect = InvalidAuthCodeError()
        mock_cls.return_value = mock_service

        resp = client.post(
            "/auth/token",
            json={"code": "bad-code"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 400
        assert "Invalid or expired" in resp.json()["detail"]

    def test_422_missing_code(self):
        resp = client.post("/auth/token", json={}, headers=CSRF_HEADERS)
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
            has_provider_connection=False,
            has_voipms_credentials=False,
            account_id="",
            account_name="",
            created_at="2026-03-07T00:00:00",
        )
        mock_cls.return_value = mock_service

        resp = client.get("/auth/me")
        assert resp.status_code == 200
        data = resp.json()
        assert data["email"] == "alice@example.com"
        assert data["has_voipms_credentials"] is False

    def test_401_no_token(self):
        """Without auth override, missing cookie returns 401."""
        app.dependency_overrides.pop(get_current_user_id, None)
        try:
            resp = client.get("/auth/me")
            assert resp.status_code == 401
        finally:
            app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_ID


# --- POST /auth/logout ---


class TestLogout:
    def test_204_clears_cookie(self):
        resp = client.post("/auth/logout", headers=CSRF_HEADERS)
        assert resp.status_code == 204
        cookie_header = resp.headers.get("set-cookie", "")
        assert "access_token=" in cookie_header
        # Cookie is being deleted (max-age=0 or expires in past)
        lower = cookie_header.lower()
        assert "max-age=0" in lower or "expires=" in lower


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
    @patch("app.auth_session.create_access_token")
    @patch("app.routers.auth.AuthService")
    def test_201_register(self, mock_cls, mock_create_token):
        mock_service = MagicMock()
        mock_user = MagicMock(spec=User)
        mock_user.id = TEST_USER_ID
        mock_user.email = "new@example.com"
        mock_service.register_with_refresh.return_value = (
            mock_user,
            "refresh-raw",
        )
        mock_cls.return_value = mock_service
        mock_create_token.return_value = "jwt-token"

        resp = client.post(
            "/auth/register",
            json={"email": "new@example.com", "password": "pass1234", "name": "New"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        assert "access_token" not in resp.json()
        _assert_auth_cookie(resp, "jwt-token")

    @patch("app.routers.auth.AuthService")
    def test_409_duplicate_email(self, mock_cls):
        mock_service = MagicMock()
        mock_service.register_with_refresh.side_effect = EmailAlreadyRegisteredError()
        mock_cls.return_value = mock_service

        resp = client.post(
            "/auth/register",
            json={"email": "dup@example.com", "password": "pass1234"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 409


# --- POST /auth/login ---


class TestLoginPassword:
    @patch("app.auth_session.create_access_token")
    @patch("app.routers.auth.AuthService")
    def test_200_valid_credentials(self, mock_cls, mock_create_token):
        mock_service = MagicMock()
        mock_user = MagicMock(spec=User)
        mock_user.id = TEST_USER_ID
        mock_user.email = "alice@example.com"
        mock_service.login_with_refresh.return_value = (
            mock_user,
            "refresh-raw",
        )
        mock_cls.return_value = mock_service
        mock_create_token.return_value = "jwt-token"

        resp = client.post(
            "/auth/login",
            json={"email": "alice@example.com", "password": "secret"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        assert "access_token" not in resp.json()
        _assert_auth_cookie(resp, "jwt-token")

    @patch("app.routers.auth.AuthService")
    def test_401_invalid_credentials(self, mock_cls):
        mock_service = MagicMock()
        mock_service.login_with_refresh.side_effect = InvalidCredentialsError()
        mock_cls.return_value = mock_service

        resp = client.post(
            "/auth/login",
            json={"email": "alice@example.com", "password": "wrong"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 401
        assert "Invalid email or password" in resp.json()["detail"]


# --- GET /auth/callback/{provider} ---


class TestOAuthCallback:
    @patch("app.routers.auth.AuthService")
    @patch("app.routers.auth.oauth")
    def test_google_callback_success(self, mock_oauth, mock_auth_cls):
        mock_client = AsyncMock()
        mock_client.authorize_access_token = AsyncMock(
            return_value={
                "userinfo": {
                    "email_verified": True,
                    "email": "alice@example.com",
                    "name": "Alice",
                    "picture": "https://img/a.png",
                    "sub": "google-123",
                }
            }
        )
        mock_oauth.create_client.return_value = mock_client

        mock_service = MagicMock()
        mock_user = MagicMock(spec=User)
        mock_user.id = TEST_USER_ID
        mock_service.oauth_login.return_value = (mock_user, "test-auth-code")
        mock_auth_cls.return_value = mock_service

        resp = client.get("/auth/callback/google", follow_redirects=False)
        assert resp.status_code == 307
        assert "code=test-auth-code" in resp.headers["location"]

    @patch("app.routers.auth.oauth")
    def test_callback_oauth_denied(self, mock_oauth):
        mock_client = AsyncMock()
        mock_client.authorize_access_token = AsyncMock(
            side_effect=httpx.HTTPError("OAuth denied")
        )
        mock_oauth.create_client.return_value = mock_client

        resp = client.get("/auth/callback/google", follow_redirects=False)
        assert resp.status_code == 307
        assert "error=oauth_denied" in resp.headers["location"]

    @patch("app.routers.auth.oauth")
    def test_callback_missing_email(self, mock_oauth):
        mock_client = AsyncMock()
        mock_client.authorize_access_token = AsyncMock(
            return_value={"userinfo": {"name": "No Email", "sub": "g-456"}}
        )
        mock_oauth.create_client.return_value = mock_client

        resp = client.get("/auth/callback/google", follow_redirects=False)
        assert resp.status_code == 307
        assert "error=email_required" in resp.headers["location"]

    @patch("app.routers.auth.AuthService")
    @patch("app.routers.auth.oauth")
    def test_callback_email_taken(self, mock_oauth, mock_auth_cls):
        mock_client = AsyncMock()
        mock_client.authorize_access_token = AsyncMock(
            return_value={
                "userinfo": {
                    "email_verified": True,
                    "email": "taken@example.com",
                    "name": "Taken",
                    "sub": "g-789",
                }
            }
        )
        mock_oauth.create_client.return_value = mock_client

        mock_service = MagicMock()
        mock_service.oauth_login.side_effect = EmailAlreadyRegisteredError()
        mock_auth_cls.return_value = mock_service

        resp = client.get("/auth/callback/google", follow_redirects=False)
        assert resp.status_code == 307
        assert "error=email_taken" in resp.headers["location"]

    @pytest.mark.parametrize("verified", [False, None, "true"])
    @patch("app.routers.auth.AuthService")
    @patch("app.routers.auth.oauth")
    def test_google_unverified_email_is_refused_before_sign_in(
        self, mock_oauth, mock_auth_cls, verified
    ):
        # Only a Google-verified address proves control of the address; an
        # unverified one must never reach oauth_login (sign-in, auto-link or
        # invitation fulfilment). Anything but a literal True is refused.
        userinfo = {"email": "invited@example.com", "name": "I", "sub": "g-9"}
        if verified is not None:
            userinfo["email_verified"] = verified
        mock_client = AsyncMock()
        mock_client.authorize_access_token = AsyncMock(
            return_value={"userinfo": userinfo}
        )
        mock_oauth.create_client.return_value = mock_client

        resp = client.get("/auth/callback/google", follow_redirects=False)
        assert resp.status_code in (302, 307)
        assert "error=email_unverified" in resp.headers["location"]
        mock_auth_cls.return_value.oauth_login.assert_not_called()

    def test_callback_unsupported_provider(self):
        resp = client.get("/auth/callback/twitter", follow_redirects=False)
        assert resp.status_code == 422


# --- GET /auth/me (UserNotFoundError) ---


class TestGetMeUserNotFound:
    @patch("app.routers.auth.AuthService")
    def test_401_deleted_user(self, mock_cls):
        mock_service = MagicMock()
        mock_service.get_user_profile.side_effect = UserNotFoundError()
        mock_cls.return_value = mock_service

        resp = client.get("/auth/me")
        assert resp.status_code == 401
        assert "no longer exists" in resp.json()["detail"]


# --- Password Auth Guard ---


class TestPasswordAuthGuard:
    @patch("app.routers.auth.settings")
    def test_register_403_when_disabled(self, mock_settings):
        mock_settings.password_auth_enabled = False
        resp = client.post(
            "/auth/register",
            json={
                "email": "test@example.com",
                "password": "pass1234",
                "name": "Test",
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 403
        assert "disabled" in resp.json()["detail"]

    @patch("app.routers.auth.settings")
    def test_login_403_when_disabled(self, mock_settings):
        mock_settings.password_auth_enabled = False
        resp = client.post(
            "/auth/login",
            json={"email": "test@example.com", "password": "pass1234"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 403
        assert "disabled" in resp.json()["detail"]


# --- Rate Limiting ---


class TestRateLimiting:
    # Counter isolation is handled globally by the autouse _reset_rate_limiter
    # fixture in conftest.py.

    @patch("app.auth_session.create_access_token")
    @patch("app.routers.auth.AuthService")
    def test_register_rate_limited_after_limit(self, mock_cls, mock_create_token):
        """/auth/register is capped at 5/minute; the 6th call returns 429."""
        mock_service = MagicMock()
        mock_user = MagicMock(spec=User)
        mock_user.id = TEST_USER_ID
        mock_service.register_with_refresh.return_value = (mock_user, "refresh-raw")
        mock_cls.return_value = mock_service
        mock_create_token.return_value = "jwt-token-here"

        def _register(i):
            return client.post(
                "/auth/register",
                json={"email": f"user{i}@example.com", "password": "pass1234"},
                headers=CSRF_HEADERS,
            )

        # The limit is 5/minute, so the first five calls are allowed through.
        for i in range(5):
            assert _register(i).status_code == 200, f"call {i} should be allowed"

        # The sixth call within the window is rejected by the limiter, not the
        # service — register_with_refresh is never invoked for it.
        sixth = _register(5)
        assert sixth.status_code == 429
        assert mock_service.register_with_refresh.call_count == 5


# --- Validation ---


class TestValidation:
    @patch("app.routers.auth.AuthService")
    def test_register_short_password_rejected(self, mock_cls):
        resp = client.post(
            "/auth/register",
            json={"email": "test@example.com", "password": "short"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 422

    @patch("app.routers.auth.AuthService")
    def test_register_invalid_email_rejected(self, mock_cls):
        resp = client.post(
            "/auth/register",
            json={"email": "not-an-email", "password": "longpassword123"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 422

    @patch("app.routers.auth.AuthService")
    def test_register_low_complexity_password_rejected(self, mock_cls):
        resp = client.post(
            "/auth/register",
            json={"email": "test@example.com", "password": "aaaaaaaa"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 422


# --- POST /auth/refresh ---


class TestRefreshToken:
    @patch("app.auth_session.create_access_token")
    @patch("app.routers.auth.AuthService")
    def test_200_valid_refresh(self, mock_cls, mock_create_token):
        mock_service = MagicMock()
        mock_user = MagicMock(spec=User)
        mock_user.id = TEST_USER_ID
        mock_service.rotate_refresh_token.return_value = (mock_user, "new-raw-token")
        mock_cls.return_value = mock_service
        mock_create_token.return_value = "new-jwt-token"

        fresh_client = TestClient(app)
        fresh_client.cookies.set("refresh_token", "old-raw-token")
        resp = fresh_client.post("/auth/refresh", headers=CSRF_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert data["expires_in"] > 0
        _assert_auth_cookie(resp, "new-jwt-token")
        mock_service.rotate_refresh_token.assert_called_once_with("old-raw-token")

    def test_401_missing_cookie(self):
        # Use a fresh client to avoid cookie leakage from other tests
        from fastapi.testclient import TestClient as TC

        fresh_client = TC(app)
        resp = fresh_client.post("/auth/refresh", headers=CSRF_HEADERS)
        assert resp.status_code == 401
        assert "No refresh token" in resp.json()["detail"]

    @patch("app.routers.auth.AuthService")
    def test_401_invalid_token(self, mock_cls):
        mock_service = MagicMock()
        mock_service.rotate_refresh_token.side_effect = InvalidRefreshTokenError()
        mock_cls.return_value = mock_service

        fresh_client = TestClient(app)
        fresh_client.cookies.set("refresh_token", "bad-token")
        resp = fresh_client.post("/auth/refresh", headers=CSRF_HEADERS)
        assert resp.status_code == 401
        assert "Invalid or expired" in resp.json()["detail"]


# --- POST /auth/logout (refresh token revocation) ---


class TestLogoutRevocation:
    @patch("app.routers.auth.AuthService")
    @patch("app.routers.auth.decode_access_token")
    def test_logout_revokes_refresh_tokens(self, mock_decode, mock_cls):
        mock_decode.return_value = {"sub": str(TEST_USER_ID)}
        mock_service = MagicMock()
        mock_cls.return_value = mock_service

        fresh_client = TestClient(app)
        fresh_client.cookies.set("access_token", "valid-jwt")
        resp = fresh_client.post("/auth/logout", headers=CSRF_HEADERS)
        assert resp.status_code == 204
        mock_service.revoke_user_refresh_tokens.assert_called_once_with(TEST_USER_ID)


# --- S1: registration policy, against a real database ---


@pytest.fixture
def real_db():
    """Each request gets its own session that is closed without a commit
    unless the route commits — as in production."""
    from tests.onboarding_db import fk_engine

    engine = fk_engine()

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    yield engine
    app.dependency_overrides.pop(get_session, None)


@pytest.fixture
def policy(monkeypatch):
    from app.config import settings

    def _set(value: str) -> None:
        from app.models.user import RegistrationPolicy

        monkeypatch.setattr(settings, "registration_policy", RegistrationPolicy(value))

    return _set


def _seed(engine, *, invite: str | None = None, extra_user: str | None = None):
    from app.models.account import AccountInvitation
    from app.services.account_service import AccountService

    with Session(engine) as s:
        owner = User(email="owner@example.com", name="Owner")
        s.add(owner)
        s.flush()
        account = AccountService(s).create_account_for_user(owner.id, "Owners")
        if invite:
            s.add(
                AccountInvitation(
                    account_id=account.id, invited_by_user_id=owner.id, email=invite
                )
            )
        if extra_user:
            s.add(User(email=extra_user, name="X", password_hash="x"))
        s.commit()


def _user_count(engine) -> int:
    from sqlmodel import select

    with Session(engine) as s:
        return len(s.exec(select(User)).all())


def _register(email: str):
    return client.post(
        "/auth/register",
        json={"email": email, "password": "pass1234"},
        headers=CSRF_HEADERS,
    )


class TestRegistrationPolicyRouter:
    def test_uninvited_403_and_no_rows(self, real_db, policy):
        policy("invitation_only")
        _seed(real_db)
        resp = _register("stranger@example.com")
        assert resp.status_code == 403
        assert resp.json() == {
            "detail": (
                "Sign-up is by invitation only. "
                "Use the email address you were invited with."
            )
        }
        assert "set-cookie" not in resp.headers
        assert _user_count(real_db) == 1

    def test_registered_uninvited_gets_403_not_409(self, real_db, policy):
        policy("invitation_only")
        _seed(real_db, extra_user="taken@example.com")
        before = _user_count(real_db)
        resp = _register("taken@example.com")
        assert resp.status_code == 403
        assert "set-cookie" not in resp.headers
        assert _user_count(real_db) == before

    def test_registered_invited_gets_409(self, real_db, policy):
        policy("invitation_only")
        _seed(real_db, invite="taken@example.com", extra_user="taken@example.com")
        assert _register("taken@example.com").status_code == 409

    def test_invited_registers(self, real_db, policy):
        policy("invitation_only")
        _seed(real_db, invite="new@example.com")
        assert _register("new@example.com").status_code == 200
        assert _user_count(real_db) == 2

    def test_409_unchanged_under_open(self, real_db):
        _seed(real_db, extra_user="taken@example.com")
        assert _register("taken@example.com").status_code == 409

    def test_bootstrap_first_signup_allowed(self, real_db, policy):
        policy("invitation_only")
        assert _register("first@example.com").status_code == 200
        assert _register("second@example.com").status_code == 403

    def test_403_counts_toward_the_rate_limit(self, real_db, policy):
        policy("invitation_only")
        _seed(real_db)
        for i in range(5):
            assert _register(f"s{i}@example.com").status_code == 403
        assert _register("s5@example.com").status_code == 429


class TestAuthConfigRegistrationOpen:
    def test_default_policy_is_open(self, monkeypatch):
        from app.config import Settings
        from app.models.user import RegistrationPolicy

        monkeypatch.delenv("REGISTRATION_POLICY", raising=False)
        assert (
            Settings(testing=True, _env_file=None).registration_policy
            == RegistrationPolicy.OPEN
        )

    def test_open(self, real_db):
        _seed(real_db)
        assert client.get("/auth/config").json()["registration_open"] is True

    def test_invitation_only_with_users(self, real_db, policy):
        policy("invitation_only")
        _seed(real_db)
        assert client.get("/auth/config").json()["registration_open"] is False

    def test_invitation_only_bootstrap(self, real_db, policy):
        policy("invitation_only")
        assert client.get("/auth/config").json()["registration_open"] is True

    def test_reported_independently_of_password_auth(
        self, real_db, policy, monkeypatch
    ):
        from app.config import settings

        policy("invitation_only")
        monkeypatch.setattr(settings, "password_auth_enabled", False)
        _seed(real_db)
        data = client.get("/auth/config").json()
        assert data["password_auth_enabled"] is False
        assert data["registration_open"] is False


class TestInvitationOnlyEndToEnd:
    """Requirements criterion 2: a member invites from the API; the invited
    address signs up (password or OAuth) under invitation_only and lands in
    the inviting household."""

    @pytest.fixture
    def inviter(self, real_db, policy):
        from app.models.account import Account, AccountMembership
        from tests.conftest import TEST_ACCOUNT_ID
        from tests.conftest import TEST_USER_ID as OWNER_ID

        policy("invitation_only")
        with Session(real_db) as s:
            s.add(Account(id=TEST_ACCOUNT_ID, name="Inviters"))
            s.add(User(id=OWNER_ID, email="owner@example.com", name="Owner"))
            s.flush()
            s.add(AccountMembership(account_id=TEST_ACCOUNT_ID, user_id=OWNER_ID))
            s.commit()
        return TEST_ACCOUNT_ID

    def _invite(self, email: str) -> None:
        resp = client.post(
            "/api/account/invitations", json={"email": email}, headers=CSRF_HEADERS
        )
        assert resp.status_code in (200, 201), resp.text

    def _account_of(self, engine, email: str):
        from sqlmodel import select

        from app.models.account import AccountMembership

        with Session(engine) as s:
            user = s.exec(select(User).where(User.email == email)).one()
            return (
                s.exec(
                    select(AccountMembership).where(
                        AccountMembership.user_id == user.id
                    )
                )
                .one()
                .account_id
            )

    def test_password(self, real_db, inviter):
        assert _register("stranger@example.com").status_code == 403
        self._invite("invited@example.com")
        assert _register("invited@example.com").status_code == 200
        assert self._account_of(real_db, "invited@example.com") == inviter

    def test_oauth(self, real_db, inviter):
        self._invite("invited@example.com")
        oauth_client = AsyncMock()
        oauth_client.authorize_access_token = AsyncMock(
            return_value={
                "userinfo": {
                    "email": "invited@example.com",
                    "email_verified": True,
                    "name": "I",
                    "sub": "g",
                }
            }
        )
        with patch("app.routers.auth.oauth") as mock_oauth:
            mock_oauth.create_client.return_value = oauth_client
            resp = client.get("/auth/callback/google", follow_redirects=False)
        assert resp.status_code == 307
        assert "/auth/callback?code=" in resp.headers["location"]
        assert self._account_of(real_db, "invited@example.com") == inviter
