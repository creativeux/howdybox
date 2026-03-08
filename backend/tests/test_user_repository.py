import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import Session, create_engine

from app.models.user import AuthCode, OAuthProvider, SQLModel
from app.repositories.user import UserRepository

USER_ID = uuid.uuid4()


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def repo(session):
    return UserRepository(session)


class TestUserCRUD:
    def test_create_and_get_by_id(self, repo, session):
        user = repo.create("alice@example.com", "Alice", "https://img/a.png")
        session.commit()
        result = repo.get_by_id(user.id)
        assert result is not None
        assert result.email == "alice@example.com"
        assert result.name == "Alice"

    def test_get_by_email(self, repo, session):
        repo.create("bob@example.com", "Bob", "")
        session.commit()
        result = repo.get_by_email("bob@example.com")
        assert result is not None
        assert result.name == "Bob"

    def test_get_by_email_not_found(self, repo):
        result = repo.get_by_email("nobody@example.com")
        assert result is None

    def test_get_by_id_not_found(self, repo):
        result = repo.get_by_id(uuid.uuid4())
        assert result is None


class TestCreateWithPassword:
    def test_create_with_password(self, repo, session):
        user = repo.create_with_password("pw@example.com", "PW User", "$2b$12$fakehash")
        session.commit()
        result = repo.get_by_id(user.id)
        assert result is not None
        assert result.email == "pw@example.com"
        assert result.password_hash == "$2b$12$fakehash"

    def test_create_with_password_get_by_email(self, repo, session):
        repo.create_with_password("pw@example.com", "PW User", "$2b$12$hash")
        session.commit()
        result = repo.get_by_email("pw@example.com")
        assert result is not None
        assert result.password_hash is not None


class TestOAuthAccount:
    def test_create_and_get(self, repo, session):
        user = repo.create("alice@example.com", "Alice", "")
        session.flush()
        oauth = repo.create_oauth_account(
            user.id, OAuthProvider.GOOGLE, "google-123", "alice@example.com"
        )
        session.commit()
        result = repo.get_oauth_account(OAuthProvider.GOOGLE, "google-123")
        assert result is not None
        assert result.id == oauth.id
        assert result.user_id == user.id

    def test_get_nonexistent(self, repo):
        result = repo.get_oauth_account(OAuthProvider.GOOGLE, "nope")
        assert result is None


class TestAuthCode:
    def test_create_and_consume(self, repo, session):
        user = repo.create("alice@example.com", "Alice", "")
        session.flush()
        auth_code = repo.create_auth_code(user.id)
        session.commit()
        result = repo.consume_auth_code(auth_code.code)
        assert result is not None
        assert result.user_id == user.id
        assert result.used is True

    def test_consume_already_used(self, repo, session):
        user = repo.create("alice@example.com", "Alice", "")
        session.flush()
        auth_code = repo.create_auth_code(user.id)
        session.commit()
        # First consume succeeds
        result = repo.consume_auth_code(auth_code.code)
        assert result is not None
        session.commit()
        # Second consume fails (already used)
        result2 = repo.consume_auth_code(auth_code.code)
        assert result2 is None

    def test_consume_nonexistent(self, repo):
        result = repo.consume_auth_code("nonexistent-code")
        assert result is None

    def test_cleanup_expired(self, repo, session):
        user = repo.create("alice@example.com", "Alice", "")
        session.flush()
        # Create an expired code
        expired = AuthCode(
            user_id=user.id,
            expires_at=datetime.now(UTC) - timedelta(minutes=5),
        )
        session.add(expired)
        # Create a used code
        used = AuthCode(user_id=user.id, used=True)
        session.add(used)
        # Create a valid code
        repo.create_auth_code(user.id)
        session.commit()

        deleted = repo.cleanup_expired_codes()
        session.commit()
        assert deleted == 2


class TestRefreshToken:
    def test_create_and_get_by_hash(self, repo, session):
        user = repo.create("alice@example.com", "Alice", "")
        session.flush()
        raw_token = repo.create_refresh_token(user.id)
        session.commit()
        assert isinstance(raw_token, str)
        assert len(raw_token) > 32

        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        rt = repo.get_refresh_token_by_hash(token_hash)
        assert rt is not None
        assert rt.user_id == user.id
        assert rt.revoked is False

    def test_get_nonexistent_hash(self, repo):
        result = repo.get_refresh_token_by_hash("nonexistent-hash")
        assert result is None

    def test_revoke_refresh_token(self, repo, session):
        user = repo.create("alice@example.com", "Alice", "")
        session.flush()
        raw_token = repo.create_refresh_token(user.id)
        session.commit()

        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        rt = repo.get_refresh_token_by_hash(token_hash)
        assert rt is not None
        repo.revoke_refresh_token(rt)
        session.commit()

        rt2 = repo.get_refresh_token_by_hash(token_hash)
        assert rt2 is not None
        assert rt2.revoked is True

    def test_revoke_user_refresh_tokens(self, repo, session):
        user = repo.create("alice@example.com", "Alice", "")
        session.flush()
        repo.create_refresh_token(user.id)
        repo.create_refresh_token(user.id)
        repo.create_refresh_token(user.id)
        session.commit()

        count = repo.revoke_user_refresh_tokens(user.id)
        session.commit()
        assert count == 3

    def test_revoke_user_tokens_skips_already_revoked(self, repo, session):
        user = repo.create("alice@example.com", "Alice", "")
        session.flush()
        raw = repo.create_refresh_token(user.id)
        repo.create_refresh_token(user.id)
        session.commit()

        # Revoke one individually
        token_hash = hashlib.sha256(raw.encode()).hexdigest()
        rt = repo.get_refresh_token_by_hash(token_hash)
        repo.revoke_refresh_token(rt)
        session.commit()

        # Bulk revoke should only affect the un-revoked one
        count = repo.revoke_user_refresh_tokens(user.id)
        session.commit()
        assert count == 1
