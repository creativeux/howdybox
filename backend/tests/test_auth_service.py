import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import Session, create_engine

from app.models.account import Account, AccountMembership
from app.models.provider import ProviderAccount  # noqa: F401 — registers table
from app.models.user import (
    AuthCode,
    EmailAlreadyRegisteredError,
    InvalidAuthCodeError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    OAuthProvider,
    SQLModel,
    User,
    UserNotFoundError,
)
from app.repositories.user import UserRepository
from app.services.auth import AuthService


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def auth_service(session):
    return AuthService(session)


def _create_user(session: Session, email: str = "alice@example.com") -> User:
    repo = UserRepository(session)
    user = repo.create(email, "Alice", "https://img/a.png")
    session.flush()
    return user


class TestAuthenticate:
    def test_new_user_created(self, auth_service, session):
        user = auth_service._authenticate(
            OAuthProvider.GOOGLE, "g-123", "alice@example.com", "Alice", ""
        )
        session.commit()
        assert user.email == "alice@example.com"
        assert user.name == "Alice"

    def test_existing_oauth_account_returns_user(self, auth_service, session):
        user1 = auth_service._authenticate(
            OAuthProvider.GOOGLE, "g-123", "alice@example.com", "Alice", ""
        )
        session.commit()
        user2 = auth_service._authenticate(
            OAuthProvider.GOOGLE, "g-123", "alice@example.com", "Alice", ""
        )
        session.commit()
        assert user1.id == user2.id

    def test_cross_provider_linking_oauth_only(self, auth_service, session):
        """OAuth-only accounts can be linked across providers by email."""
        user1 = auth_service._authenticate(
            OAuthProvider.GOOGLE, "g-123", "alice@example.com", "Alice", ""
        )
        session.commit()
        user2 = auth_service._authenticate(
            OAuthProvider.FACEBOOK,
            "fb-456",
            "alice@example.com",
            "Alice",
            "",
        )
        session.commit()
        assert user1.id == user2.id

    def test_cross_provider_blocked_for_password_user(self, auth_service, session):
        """OAuth cannot auto-link to a password-registered account."""
        auth_service._register("alice@example.com", "securepassword1", "Alice")
        session.commit()
        with pytest.raises(EmailAlreadyRegisteredError):
            auth_service._authenticate(
                OAuthProvider.GOOGLE,
                "g-999",
                "alice@example.com",
                "Alice",
                "",
            )


class TestAuthCodeExchange:
    def test_valid_exchange(self, auth_service, session):
        user = _create_user(session)
        code = auth_service._create_auth_code(user.id)
        session.commit()
        result = auth_service._exchange_auth_code(code)
        session.commit()
        assert result.id == user.id

    def test_expired_code_raises(self, auth_service, session):
        user = _create_user(session)
        expired = AuthCode(
            user_id=user.id,
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
        )
        session.add(expired)
        session.commit()
        with pytest.raises(InvalidAuthCodeError):
            auth_service._exchange_auth_code(expired.code)

    def test_used_code_raises(self, auth_service, session):
        user = _create_user(session)
        code_str = auth_service._create_auth_code(user.id)
        session.commit()
        # First exchange succeeds
        auth_service._exchange_auth_code(code_str)
        session.commit()
        # Second exchange fails
        with pytest.raises(InvalidAuthCodeError):
            auth_service._exchange_auth_code(code_str)

    def test_nonexistent_code_raises(self, auth_service):
        with pytest.raises(InvalidAuthCodeError):
            auth_service._exchange_auth_code("fake-code")


class TestGetUserProfile:
    def test_returns_profile_without_account(self, auth_service, session):
        user = _create_user(session)
        session.commit()
        profile = auth_service.get_user_profile(user.id)
        assert profile.email == "alice@example.com"
        assert profile.has_voipms_credentials is False
        assert profile.account_id == ""
        assert profile.account_name == ""

    def test_returns_profile_with_account(self, auth_service, session):
        user = _create_user(session)
        account = Account(name="Stone Family")
        session.add(account)
        session.flush()
        membership = AccountMembership(account_id=account.id, user_id=user.id)
        session.add(membership)
        session.commit()
        profile = auth_service.get_user_profile(user.id)
        assert profile.account_id == str(account.id)
        assert profile.account_name == "Stone Family"
        assert profile.has_voipms_credentials is False

    def test_user_not_found_raises(self, auth_service):
        with pytest.raises(UserNotFoundError):
            auth_service.get_user_profile(uuid.uuid4())


class TestRegister:
    def test_creates_user_with_password(self, auth_service, session):
        user = auth_service._register("new@example.com", "pass123", "New User")
        session.commit()
        assert user.email == "new@example.com"
        assert user.name == "New User"
        assert user.password_hash is not None

    def test_duplicate_email_raises(self, auth_service, session):
        auth_service._register("dup@example.com", "pass123", "First")
        session.commit()
        with pytest.raises(EmailAlreadyRegisteredError):
            auth_service._register("dup@example.com", "pass456", "Second")


class TestAuthenticatePassword:
    def test_valid_credentials(self, auth_service, session):
        auth_service._register("login@example.com", "secret", "Login User")
        session.commit()
        user = auth_service._authenticate_password("login@example.com", "secret")
        assert user.email == "login@example.com"

    def test_wrong_password_raises(self, auth_service, session):
        auth_service._register("login@example.com", "secret", "Login User")
        session.commit()
        with pytest.raises(InvalidCredentialsError):
            auth_service._authenticate_password("login@example.com", "wrong")

    def test_nonexistent_user_raises(self, auth_service):
        with pytest.raises(InvalidCredentialsError):
            auth_service._authenticate_password("nobody@example.com", "any")

    def test_oauth_only_user_raises(self, auth_service, session):
        """User created via OAuth (no password_hash) cannot password-login."""
        _create_user(session)  # creates user without password_hash
        session.commit()
        with pytest.raises(InvalidCredentialsError):
            auth_service._authenticate_password("alice@example.com", "any")


class TestOrphanedOAuthAccount:
    def test_orphaned_oauth_raises_runtime(self, auth_service, session):
        """Orphaned OAuth account (user deleted) raises RuntimeError."""
        user = auth_service._authenticate(
            OAuthProvider.GOOGLE, "g-123", "alice@example.com", "Alice", ""
        )
        session.commit()
        # Simulate orphan by deleting user
        session.delete(user)
        session.commit()
        with pytest.raises(RuntimeError, match="Orphaned"):
            auth_service._authenticate(
                OAuthProvider.GOOGLE,
                "g-123",
                "alice@example.com",
                "Alice",
                "",
            )


class TestDeletedUserDuringCodeExchange:
    def test_deleted_user_during_exchange(self, auth_service, session):
        """If user is deleted between code creation and exchange."""
        user = _create_user(session)
        code = auth_service._create_auth_code(user.id)
        session.commit()
        session.delete(user)
        session.commit()
        with pytest.raises(InvalidAuthCodeError):
            auth_service._exchange_auth_code(code)


class TestEmailNormalization:
    def test_register_normalizes_email(self, auth_service, session):
        user = auth_service._register("  ALICE@Example.COM  ", "pass123", "Alice")
        session.commit()
        assert user.email == "alice@example.com"

    def test_login_normalizes_email(self, auth_service, session):
        auth_service._register("alice@example.com", "secret123", "Alice")
        session.commit()
        user = auth_service._authenticate_password("  Alice@Example.COM  ", "secret123")
        assert user.email == "alice@example.com"


class TestCreateRefreshToken:
    def test_returns_raw_token(self, auth_service, session):
        user = _create_user(session)
        session.commit()
        raw = auth_service._create_refresh_token(user.id)
        assert isinstance(raw, str)
        assert len(raw) > 32


class TestRotateRefreshToken:
    def test_valid_rotation(self, auth_service, session):
        user = _create_user(session)
        session.commit()
        raw = auth_service._create_refresh_token(user.id)
        session.commit()

        returned_user, new_raw = auth_service.rotate_refresh_token(raw)

        assert returned_user.id == user.id
        assert new_raw != raw

        # Old token should be revoked
        old_hash = hashlib.sha256(raw.encode()).hexdigest()
        repo = UserRepository(session)
        old_rt = repo.get_refresh_token_by_hash(old_hash)
        assert old_rt is not None
        assert old_rt.revoked is True

    def test_revoked_token_raises(self, auth_service, session):
        user = _create_user(session)
        session.commit()
        raw = auth_service._create_refresh_token(user.id)
        session.commit()

        # Rotate once (revokes old)
        auth_service.rotate_refresh_token(raw)

        # Try to reuse the old token
        with pytest.raises(InvalidRefreshTokenError):
            auth_service.rotate_refresh_token(raw)

    def test_expired_token_raises(self, auth_service, session):
        user = _create_user(session)
        session.commit()
        raw = auth_service._create_refresh_token(user.id)
        session.commit()

        # Manually expire the token
        token_hash = hashlib.sha256(raw.encode()).hexdigest()
        repo = UserRepository(session)
        rt = repo.get_refresh_token_by_hash(token_hash)
        rt.expires_at = datetime.now(UTC) - timedelta(days=1)
        session.add(rt)
        session.commit()

        with pytest.raises(InvalidRefreshTokenError):
            auth_service.rotate_refresh_token(raw)

    def test_nonexistent_token_raises(self, auth_service):
        with pytest.raises(InvalidRefreshTokenError):
            auth_service.rotate_refresh_token("fake-token-that-does-not-exist")

    def test_deleted_user_raises(self, auth_service, session):
        user = _create_user(session)
        session.commit()
        raw = auth_service._create_refresh_token(user.id)
        session.commit()

        # Delete the user
        session.delete(user)
        session.commit()

        with pytest.raises(InvalidRefreshTokenError):
            auth_service.rotate_refresh_token(raw)


class TestRevokeUserRefreshTokens:
    def test_revokes_all(self, auth_service, session):
        user = _create_user(session)
        session.commit()
        auth_service._create_refresh_token(user.id)
        auth_service._create_refresh_token(user.id)
        session.commit()

        count = auth_service.revoke_user_refresh_tokens(user.id)
        assert count == 2
