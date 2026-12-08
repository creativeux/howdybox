"""Email confirmation: links, the Google shortcut, and the HTTP surface."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.config import settings
from app.db import get_session
from app.email import register_email_sender
from app.main import app
from app.models.account_token import AccountToken, TokenPurpose
from app.models.email import OutgoingEmail
from app.models.email_confirmation import (
    ConfirmationRateLimitedError,
    EmailAlreadyConfirmedError,
    EmailConfirmationUnavailableError,
    InvalidConfirmationTokenError,
)
from app.models.user import OAuthProvider, User
from app.password import hash_password
from app.repositories.account_token import AccountTokenRepository
from app.services.auth import AuthService
from app.services.email_confirmation import (
    EmailConfirmationService,
    send_confirmation_detached,
)
from tests.conftest import CSRF_HEADERS, TEST_USER_ID
from tests.onboarding_db import fk_engine  # noqa: F401 — registers every table


class FakeSender:
    def __init__(self) -> None:
        self.sent: list[OutgoingEmail] = []

    def send(self, email: OutgoingEmail) -> None:
        self.sent.append(email)


@pytest.fixture(autouse=True)
def _settings(monkeypatch):
    monkeypatch.setattr(settings, "password_auth_enabled", True)
    monkeypatch.setattr(settings, "frontend_url", "https://app.example.com")
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "smtp_from", "")


@pytest.fixture
def engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture
def sender() -> FakeSender:
    fake = FakeSender()
    register_email_sender(fake)
    return fake


@pytest.fixture
def client(engine, monkeypatch):
    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    monkeypatch.setattr("app.services.email_confirmation.get_engine", lambda: engine)
    yield TestClient(app)


def _user(session: Session, email: str = "alice@example.com", **kw) -> User:
    user = User(
        id=kw.pop("user_id", uuid.uuid4()),
        email=email,
        name="Alice",
        password_hash=hash_password("old-password-1"),
        **kw,
    )
    session.add(user)
    session.commit()
    return user


def _token(email: OutgoingEmail) -> str:
    assert "https://app.example.com/confirm-email#token=" in email.body
    return email.body.split("#token=", 1)[1].split()[0]


class TestService:
    def test_sends_a_24_hour_link(self, session, sender):
        user = _user(session)
        notice = EmailConfirmationService(session).prepare_confirmation(user.id)
        assert notice.email.to == "alice@example.com"
        assert notice.kind == "email_confirmation"
        _token(notice.email)
        row = session.exec(select(AccountToken)).one()
        assert row.purpose == TokenPurpose.EMAIL_CONFIRMATION
        lifetime = row.expires_at - row.created_at.replace(tzinfo=None)
        assert timedelta(hours=23, minutes=59) < lifetime <= timedelta(hours=24)

    def test_unavailable_without_email(self, session):
        user = _user(session)
        with pytest.raises(EmailConfirmationUnavailableError):
            EmailConfirmationService(session).prepare_confirmation(user.id)

    def test_already_confirmed(self, session, sender):
        user = _user(session, email_verified_at=datetime.now(UTC).replace(tzinfo=None))
        with pytest.raises(EmailAlreadyConfirmedError):
            EmailConfirmationService(session).prepare_confirmation(user.id)

    def test_rate_limited(self, session, sender):
        user = _user(session)
        svc = EmailConfirmationService(session)
        for _ in range(3):
            svc.prepare_confirmation(user.id)
        with pytest.raises(ConfirmationRateLimitedError):
            svc.prepare_confirmation(user.id)

    def test_confirm_once(self, session, sender):
        user = _user(session)
        svc = EmailConfirmationService(session)
        raw = _token(svc.prepare_confirmation(user.id).email)
        svc.confirm(raw)
        session.refresh(user)
        confirmed_at = user.email_verified_at
        assert confirmed_at is not None
        # Opening it again (after a mail scanner, say) is still a success,
        # and changes nothing.
        svc.confirm(raw)
        session.refresh(user)
        assert user.email_verified_at == confirmed_at

    def test_an_older_link_succeeds_once_confirmed(self, session, sender):
        user = _user(session)
        svc = EmailConfirmationService(session)
        older = _token(svc.prepare_confirmation(user.id).email)
        newer = _token(svc.prepare_confirmation(user.id).email)
        svc.confirm(newer)
        svc.confirm(older)  # ended by the newer one, but the address is confirmed

    def test_a_reset_token_never_counts_as_confirmed(self, session):
        user = _user(session, email_verified_at=datetime.now(UTC).replace(tzinfo=None))
        raw, _ = AccountTokenRepository(session).create(
            user.id, TokenPurpose.PASSWORD_RESET, timedelta(hours=1)
        )
        session.commit()
        with pytest.raises(InvalidConfirmationTokenError):
            EmailConfirmationService(session).confirm(raw)

    def test_unknown_link(self, session):
        with pytest.raises(InvalidConfirmationTokenError):
            EmailConfirmationService(session).confirm("no-such-token")

    def test_a_reset_token_cannot_confirm(self, session):
        user = _user(session)
        raw, _ = AccountTokenRepository(session).create(
            user.id, TokenPurpose.PASSWORD_RESET, timedelta(hours=1)
        )
        session.commit()
        with pytest.raises(InvalidConfirmationTokenError):
            EmailConfirmationService(session).confirm(raw)
        session.refresh(user)
        assert user.email_verified_at is None

    def test_expired_link(self, session, sender):
        user = _user(session)
        svc = EmailConfirmationService(session)
        raw = _token(svc.prepare_confirmation(user.id).email)
        row = session.exec(select(AccountToken)).one()
        row.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1)
        session.add(row)
        session.commit()
        with pytest.raises(InvalidConfirmationTokenError):
            svc.confirm(raw)


class TestGoogleConfirms:
    def test_google_sign_in_confirms_the_matching_address(self, session):
        user, _ = AuthService(session).oauth_login(
            OAuthProvider.GOOGLE,
            "g-1",
            "Gina@Example.com",
            "Gina",
            "",
            email_verified=True,
        )
        assert user.email_verified_at is not None

    def test_facebook_does_not(self, session):
        user, _ = AuthService(session).oauth_login(
            OAuthProvider.FACEBOOK, "f-1", "fred@example.com", "Fred", ""
        )
        assert user.email_verified_at is None


class TestHttp:
    def test_registration_sends_a_link_when_email_is_on(self, client, sender):
        resp = client.post(
            "/auth/register",
            json={"email": "new@example.com", "password": "fresh-pw-9"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        assert [m.to for m in sender.sent] == ["new@example.com"]
        assert sender.sent[0].subject == "Confirm your email for HowdyBox"

    def test_registration_sends_nothing_when_email_is_off(self, client, monkeypatch):
        calls: list[object] = []
        monkeypatch.setattr("app.routers.auth.send_confirmation_detached", calls.append)
        resp = client.post(
            "/auth/register",
            json={"email": "new@example.com", "password": "fresh-pw-9"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        assert calls == []

    def test_signed_in_person_asks_for_a_link(self, client, session, sender):
        _user(session, user_id=TEST_USER_ID)
        resp = client.post("/auth/email/confirmation", headers=CSRF_HEADERS)
        assert resp.status_code == 202
        assert len(sender.sent) == 1

    def test_ask_404_without_email(self, client, session):
        _user(session, user_id=TEST_USER_ID)
        resp = client.post("/auth/email/confirmation", headers=CSRF_HEADERS)
        assert resp.status_code == 404

    def test_ask_409_when_confirmed(self, client, session, sender):
        _user(
            session,
            user_id=TEST_USER_ID,
            email_verified_at=datetime.now(UTC).replace(tzinfo=None),
        )
        resp = client.post("/auth/email/confirmation", headers=CSRF_HEADERS)
        assert resp.status_code == 409

    def test_confirm_endpoint(self, client, session, sender):
        user = _user(session)
        raw = _token(
            EmailConfirmationService(session).prepare_confirmation(user.id).email
        )
        ok = client.post(
            "/auth/email/confirm", json={"token": raw}, headers=CSRF_HEADERS
        )
        again = client.post(
            "/auth/email/confirm", json={"token": raw}, headers=CSRF_HEADERS
        )
        assert ok.status_code == 204
        assert again.status_code == 204
        unknown = client.post(
            "/auth/email/confirm", json={"token": "nope"}, headers=CSRF_HEADERS
        )
        assert unknown.status_code == 400

    def test_detached_send_skips_without_email(self, session):
        user = _user(session)
        send_confirmation_detached(user.id)  # no sender: nothing, no error
