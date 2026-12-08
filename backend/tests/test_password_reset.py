"""Password reset: emailed links, member-made links, and using a link."""

import hashlib
import logging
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
from app.models.account import MemberNotFoundError
from app.models.account_token import AccountToken, TokenPurpose
from app.models.email import EmailDeliveryError, OutgoingEmail
from app.models.password_reset import (
    EmailResetUnavailableError,
    InvalidResetTokenError,
    IssuerPasswordError,
    NoPasswordToResetError,
    PasswordResetSource,
    SelfResetLinkError,
)
from app.models.user import (
    OAuthProvider,
    PasswordAuthDisabledError,
    RefreshToken,
    SignInMethod,
    User,
)
from app.password import hash_password, verify_password
from app.repositories.account import AccountRepository
from app.repositories.user import UserRepository
from app.services.account_service import AccountService
from app.services.password_reset import (
    PasswordResetService,
    TooManyPasswordAttemptsError,
    send_email_reset_detached,
)
from tests.conftest import CSRF_HEADERS, TEST_ACCOUNT_ID, TEST_USER_ID
from tests.onboarding_db import fk_engine  # noqa: F401 — registers every table

OLD_PASSWORD = "old-password-1"
NEW_PASSWORD = "new-password-2"


class FakeSender:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[OutgoingEmail] = []
        self.fail = fail

    def send(self, email: OutgoingEmail) -> None:
        if self.fail:
            raise EmailDeliveryError() from ConnectionRefusedError("boom")
        self.sent.append(email)


def _register(sender: FakeSender) -> FakeSender:
    register_email_sender(sender)
    return sender


@pytest.fixture(autouse=True)
def _settings(monkeypatch):
    """Settings of their own, so the file does not depend on a local .env."""
    monkeypatch.setattr(settings, "password_auth_enabled", True)
    monkeypatch.setattr(settings, "frontend_url", "https://app.example.com")
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "smtp_from", "")


@pytest.fixture
def engine():
    # One shared in-memory database for the test and the app under test
    # (TestClient runs requests in another thread).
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


def _user(
    session: Session,
    email: str,
    *,
    password: str | None = OLD_PASSWORD,
    user_id: uuid.UUID | None = None,
    verified: bool = True,
) -> User:
    user = User(
        id=user_id or uuid.uuid4(),
        email=email,
        name=email.split("@")[0].title(),
        password_hash=hash_password(password) if password else None,
        email_verified_at=datetime.now(UTC).replace(tzinfo=None) if verified else None,
    )
    session.add(user)
    session.flush()
    return user


def _household(session: Session, *users: User, account_id=None) -> uuid.UUID:
    repo = AccountRepository(session)
    account = repo.create_account("Household")
    if account_id is not None:
        account.id = account_id
        session.add(account)
        session.flush()
    for user in users:
        repo.create_membership(account.id, user.id)
    session.commit()
    return account.id


def _token_from(url: str) -> str:
    assert "#token=" in url
    return url.split("#token=", 1)[1]


# --- Email ("Forgot password?") ---


class TestEmailReset:
    def test_sends_a_one_hour_link_and_stores_only_its_hash(self, session):
        user = _user(session, "alice@example.com")
        session.commit()
        sender = _register(FakeSender())

        PasswordResetService(session).send_email_reset(" Alice@Example.com ")

        assert len(sender.sent) == 1
        message = sender.sent[0]
        assert message.to == "alice@example.com"
        assert "https://app.example.com/reset-password#token=" in message.body
        assert "1 hour" in message.body
        raw = message.body.split("#token=", 1)[1].split()[0]
        row = session.exec(select(AccountToken)).one()
        assert row.user_id == user.id
        assert row.source == PasswordResetSource.EMAIL
        assert row.token_hash == hashlib.sha256(raw.encode()).hexdigest()
        assert raw not in row.token_hash
        assert len(raw) >= 40
        lifetime = row.expires_at - row.created_at.replace(tzinfo=None)
        assert timedelta(minutes=59) < lifetime <= timedelta(hours=1)

    def test_unknown_address_sends_nothing_and_stores_nothing(self, session):
        sender = _register(FakeSender())
        PasswordResetService(session).send_email_reset("nobody@example.com")
        assert sender.sent == []
        assert session.exec(select(AccountToken)).all() == []

    def test_provider_only_user_is_told_how_they_sign_in(self, session):
        user = _user(session, "gina@example.com", password=None)
        UserRepository(session).create_oauth_account(
            user.id, OAuthProvider.GOOGLE, "g-1", user.email
        )
        session.commit()
        sender = _register(FakeSender())

        PasswordResetService(session).send_email_reset(user.email)

        assert len(sender.sent) == 1
        assert "sign in with Google" in sender.sent[0].body
        assert "#token=" not in sender.sent[0].body
        assert session.exec(select(AccountToken)).all() == []

    def test_address_is_rate_limited_silently(self, session):
        _user(session, "alice@example.com")
        session.commit()
        sender = _register(FakeSender())
        svc = PasswordResetService(session)
        for _ in range(5):
            svc.send_email_reset("alice@example.com")
        assert len(sender.sent) == 3

    def test_unavailable_without_a_sender(self, session):
        with pytest.raises(EmailResetUnavailableError):
            PasswordResetService(session).send_email_reset("alice@example.com")

    def test_delivery_failure_is_logged_without_the_address(self, session, caplog):
        _user(session, "alice@example.com")
        session.commit()
        caplog.set_level(logging.DEBUG)
        _register(FakeSender(fail=True))
        PasswordResetService(session).send_email_reset("alice@example.com")
        assert "not delivered" in caplog.text
        assert "ConnectionRefusedError" in caplog.text
        assert "alice" not in caplog.text

    def test_detached_send_never_raises(self, monkeypatch, caplog):
        def broken_engine():
            raise RuntimeError("alice@example.com leaked")

        monkeypatch.setattr("app.services.password_reset.get_engine", broken_engine)
        send_email_reset_detached("alice@example.com")
        assert "RuntimeError" in caplog.text
        assert "alice" not in caplog.text


# --- Links made for a household member ---


class TestMemberLink:
    def test_member_makes_a_24_hour_link_for_another_member(self, session):
        alice = _user(session, "alice@example.com")
        bob = _user(session, "bob@example.com")
        account_id = _household(session, alice, bob)

        link = PasswordResetService(session).create_member_link(
            account_id, alice.id, bob.id, OLD_PASSWORD
        )

        assert link.url.startswith("https://app.example.com/reset-password#token=")
        row = session.exec(select(AccountToken)).one()
        assert row.user_id == bob.id
        assert row.issued_by_user_id == alice.id
        assert row.source == PasswordResetSource.MEMBER
        remaining = link.expires_at - datetime.now(UTC)
        assert timedelta(hours=23, minutes=59) < remaining <= timedelta(hours=24)

    def test_never_for_yourself(self, session):
        alice = _user(session, "alice@example.com")
        account_id = _household(session, alice)
        with pytest.raises(SelfResetLinkError):
            PasswordResetService(session).create_member_link(
                account_id, alice.id, alice.id, OLD_PASSWORD
            )

    def test_never_for_someone_outside_the_household(self, session):
        alice = _user(session, "alice@example.com")
        mallory = _user(session, "mallory@example.com")
        account_id = _household(session, alice)
        _household(session, mallory)
        with pytest.raises(MemberNotFoundError):
            PasswordResetService(session).create_member_link(
                account_id, alice.id, mallory.id, OLD_PASSWORD
            )
        with pytest.raises(MemberNotFoundError):
            PasswordResetService(session).create_member_link(
                account_id, alice.id, uuid.uuid4(), OLD_PASSWORD
            )

    def test_provider_only_member_has_no_password_to_reset(self, session):
        alice = _user(session, "alice@example.com")
        fred = _user(session, "fred@example.com", password=None)
        UserRepository(session).create_oauth_account(
            fred.id, OAuthProvider.FACEBOOK, "f-1", fred.email
        )
        account_id = _household(session, alice, fred)
        with pytest.raises(NoPasswordToResetError) as exc:
            PasswordResetService(session).create_member_link(
                account_id, alice.id, fred.id, OLD_PASSWORD
            )
        assert exc.value.sign_in_methods == [SignInMethod.FACEBOOK]

    def test_refused_when_password_sign_in_is_off(self, session, monkeypatch):
        alice = _user(session, "alice@example.com")
        bob = _user(session, "bob@example.com")
        account_id = _household(session, alice, bob)
        monkeypatch.setattr(settings, "password_auth_enabled", False)
        with pytest.raises(PasswordAuthDisabledError):
            PasswordResetService(session).create_member_link(
                account_id, alice.id, bob.id, OLD_PASSWORD
            )

    def test_extension_seam_flushes_without_committing(self, session):
        alice = _user(session, "alice@example.com")
        account_id = _household(session, alice)

        link = PasswordResetService(session).issue_link(account_id, alice.id)

        assert _token_from(link.url)
        row = session.exec(select(AccountToken)).one()
        assert row.source == PasswordResetSource.EXTENSION
        assert row.issued_by_user_id is None
        session.rollback()
        assert session.exec(select(AccountToken)).all() == []

    def test_removing_a_member_ends_links_by_and_for_them(self, session):
        alice = _user(session, "alice@example.com")
        bob = _user(session, "bob@example.com")
        carol = _user(session, "carol@example.com")
        account_id = _household(session, alice, bob, carol)
        svc = PasswordResetService(session)
        for_bob = _token_from(
            svc.create_member_link(account_id, alice.id, bob.id, OLD_PASSWORD).url
        )
        by_bob = _token_from(
            svc.create_member_link(account_id, bob.id, carol.id, OLD_PASSWORD).url
        )
        by_alice = _token_from(
            svc.create_member_link(account_id, alice.id, carol.id, OLD_PASSWORD).url
        )

        AccountService(session).remove_member(account_id, bob.id, alice.id)

        for token in (for_bob, by_bob):
            with pytest.raises(InvalidResetTokenError):
                svc.check_token(token)
        assert svc.check_token(by_alice) == "carol@example.com"


# --- Using a link ---


class TestUseLink:
    def _link(self, session) -> tuple[User, str]:
        alice = _user(session, "alice@example.com")
        bob = _user(session, "bob@example.com")
        account_id = _household(session, alice, bob)
        link = PasswordResetService(session).create_member_link(
            account_id, alice.id, bob.id, OLD_PASSWORD
        )
        return bob, _token_from(link.url)

    def test_check_names_whose_password_it_resets(self, session):
        _, token = self._link(session)
        assert PasswordResetService(session).check_token(token) == "bob@example.com"

    def test_unknown_token_is_invalid(self, session):
        with pytest.raises(InvalidResetTokenError):
            PasswordResetService(session).check_token("not-a-token")

    def test_expired_token_is_invalid(self, session):
        bob, token = self._link(session)
        row = session.exec(select(AccountToken)).one()
        row.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1)
        session.add(row)
        session.commit()
        svc = PasswordResetService(session)
        with pytest.raises(InvalidResetTokenError):
            svc.check_token(token)
        with pytest.raises(InvalidResetTokenError):
            svc.complete_reset(token, NEW_PASSWORD)

    def test_complete_sets_the_password_once_and_ends_everything_else(self, session):
        bob, token = self._link(session)
        users = UserRepository(session)
        users.create_refresh_token(bob.id)
        session.commit()
        _register(FakeSender())
        svc = PasswordResetService(session)
        svc.send_email_reset("bob@example.com")
        account_id = AccountRepository(session).get_membership_by_user(bob.id)
        assert account_id is not None
        svc.issue_link(account_id.account_id, bob.id)
        session.commit()
        assert len(session.exec(select(AccountToken)).all()) == 3

        user, refresh = svc.complete_reset(token, NEW_PASSWORD)

        assert user.id == bob.id
        session.refresh(bob)
        assert verify_password(NEW_PASSWORD, bob.password_hash or "")
        assert not verify_password(OLD_PASSWORD, bob.password_hash or "")
        # Single use.
        with pytest.raises(InvalidResetTokenError):
            svc.complete_reset(token, "another-pass-3")
        # Every other outstanding link for the person is over.
        outstanding = session.exec(
            select(AccountToken).where(
                AccountToken.user_id == bob.id,
                AccountToken.used_at.is_(None),  # type: ignore[union-attr]
            )
        ).all()
        assert outstanding == []
        # Old refresh tokens are revoked; only the new session's is live.
        live = session.exec(
            select(RefreshToken).where(
                RefreshToken.user_id == bob.id,
                RefreshToken.revoked.is_(False),  # type: ignore[union-attr]
            )
        ).all()
        assert [rt.token_hash for rt in live] == [
            hashlib.sha256(refresh.encode()).hexdigest()
        ]

    def test_complete_refused_when_password_sign_in_is_off(self, session, monkeypatch):
        _, token = self._link(session)
        monkeypatch.setattr(settings, "password_auth_enabled", False)
        with pytest.raises(PasswordAuthDisabledError):
            PasswordResetService(session).complete_reset(token, NEW_PASSWORD)

    def test_logs_carry_no_token_or_address(self, session, caplog):
        caplog.set_level(logging.DEBUG)
        _, token = self._link(session)
        PasswordResetService(session).complete_reset(token, NEW_PASSWORD)
        assert token not in caplog.text
        assert "@example.com" not in caplog.text
        assert NEW_PASSWORD not in caplog.text


# --- HTTP ---


@pytest.fixture
def client(engine):
    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    yield TestClient(app)


@pytest.fixture
def family(session):
    """The signed-in test user (conftest ids) and a second member, Bob."""
    me = _user(session, "me@example.com", user_id=TEST_USER_ID)
    bob = _user(session, "bob@example.com")
    _household(session, me, bob, account_id=TEST_ACCOUNT_ID)
    return me, bob


class TestAuthConfig:
    def test_email_reset_off_by_default(self, client):
        assert client.get("/auth/config").json()["password_reset_email"] is False

    def test_on_when_smtp_is_configured(self, client, monkeypatch):
        monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
        monkeypatch.setattr(settings, "smtp_from", "howdybox@example.com")
        assert client.get("/auth/config").json()["password_reset_email"] is True

    def test_off_when_password_sign_in_is_off(self, client, monkeypatch):
        monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
        monkeypatch.setattr(settings, "smtp_from", "howdybox@example.com")
        monkeypatch.setattr(settings, "password_auth_enabled", False)
        assert client.get("/auth/config").json()["password_reset_email"] is False


class TestForgotPasswordEndpoint:
    URL = "/auth/password-reset/request"

    def test_404_when_email_is_not_available(self, client):
        resp = client.post(
            self.URL, json={"email": "a@example.com"}, headers=CSRF_HEADERS
        )
        assert resp.status_code == 404

    def test_same_answer_for_known_and_unknown_addresses(
        self, client, engine, session, monkeypatch
    ):
        sender = _register(FakeSender())
        monkeypatch.setattr("app.services.password_reset.get_engine", lambda: engine)
        _user(session, "alice@example.com")
        session.commit()

        known = client.post(
            self.URL, json={"email": "alice@example.com"}, headers=CSRF_HEADERS
        )
        unknown = client.post(
            self.URL, json={"email": "nobody@example.com"}, headers=CSRF_HEADERS
        )

        assert known.status_code == unknown.status_code == 202
        assert known.content == unknown.content == b""
        # The background task ran (TestClient waits for it).
        assert [m.to for m in sender.sent] == ["alice@example.com"]

    def test_rate_limited_per_ip(self, client, monkeypatch):
        calls: list[str] = []
        monkeypatch.setattr("app.routers.auth.send_email_reset_detached", calls.append)
        monkeypatch.setattr("app.routers.auth.email_reset_available", lambda: True)
        codes = [
            client.post(
                self.URL, json={"email": f"p{i}@example.com"}, headers=CSRF_HEADERS
            ).status_code
            for i in range(6)
        ]
        assert codes == [202] * 5 + [429]
        assert len(calls) == 5


class TestResetEndpoints:
    def _token(self, session, family) -> str:
        me, bob = family
        link = PasswordResetService(session).create_member_link(
            TEST_ACCOUNT_ID, me.id, bob.id, OLD_PASSWORD
        )
        return _token_from(link.url)

    def test_check(self, client, session, family):
        token = self._token(session, family)
        resp = client.post(
            "/auth/password-reset/check", json={"token": token}, headers=CSRF_HEADERS
        )
        assert resp.status_code == 200
        assert resp.json() == {"email": "bob@example.com"}

    def test_check_invalid(self, client):
        resp = client.post(
            "/auth/password-reset/check", json={"token": "nope"}, headers=CSRF_HEADERS
        )
        assert resp.status_code == 400
        assert "expired" in resp.json()["detail"]

    def test_complete_signs_in(self, client, session, family):
        token = self._token(session, family)
        resp = client.post(
            "/auth/password-reset/complete",
            json={"token": token, "password": NEW_PASSWORD},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        cookies = " ".join(resp.headers.get_list("set-cookie"))
        assert "access_token=" in cookies
        assert "refresh_token=" in cookies
        again = client.post(
            "/auth/password-reset/complete",
            json={"token": token, "password": NEW_PASSWORD},
            headers=CSRF_HEADERS,
        )
        assert again.status_code == 400

    @pytest.mark.parametrize("password", ["Pw1-sm", "aaaaaaaaaa", "x" * 73])
    def test_password_rules_match_registration_and_are_not_echoed(
        self, client, session, family, password
    ):
        token = self._token(session, family)
        resp = client.post(
            "/auth/password-reset/complete",
            json={"token": token, "password": password},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 422
        assert password not in resp.text
        assert token not in resp.text


class TestMemberEndpoints:
    def _url(self, user_id) -> str:
        return f"/api/account/members/{user_id}/password-reset-link"

    def test_members_list_says_how_each_signs_in(self, client, family):
        resp = client.get("/api/account/members")
        assert resp.status_code == 200
        methods = {m["email"]: m["sign_in_methods"] for m in resp.json()}
        assert methods == {
            "me@example.com": ["password"],
            "bob@example.com": ["password"],
        }

    def test_201_link_for_another_member(self, client, family):
        _, bob = family
        resp = client.post(
            self._url(bob.id), json={"password": OLD_PASSWORD}, headers=CSRF_HEADERS
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["url"].startswith("https://app.example.com/reset-password#token=")
        assert datetime.fromisoformat(body["expires_at"]) > datetime.now(UTC)

    def test_400_for_yourself(self, client, family):
        resp = client.post(
            self._url(TEST_USER_ID),
            json={"password": OLD_PASSWORD},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 400

    def test_404_outside_the_household(self, client, session, family):
        stranger = _user(session, "stranger@example.com")
        _household(session, stranger)
        resp = client.post(
            self._url(stranger.id),
            json={"password": OLD_PASSWORD},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 404

    def test_409_for_provider_only_member(self, client, session, family):
        fred = _user(session, "fred@example.com", password=None)
        AccountRepository(session).create_membership(TEST_ACCOUNT_ID, fred.id)
        session.commit()
        resp = client.post(
            self._url(fred.id), json={"password": OLD_PASSWORD}, headers=CSRF_HEADERS
        )
        assert resp.status_code == 409


def test_auth_validation_errors_never_echo_the_input(client):
    resp = client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": "Pw1-sm"},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 422
    assert "Pw1-sm" not in resp.text
    assert resp.json()["detail"][0]["loc"] == ["body", "password"]


def test_no_validation_error_echoes_the_input(client):
    # Outside /auth/ too: contacts, 911 addresses and passwords are posted to
    # /api/ paths.
    resp = client.post(
        "/api/account/invitations",
        json={"email": "not-an-address-555"},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 422
    assert "not-an-address-555" not in resp.text
    assert "input" not in resp.json()["detail"][0]
    assert resp.json()["detail"][0]["loc"] == ["body", "email"]


# --- Review follow-ups: confirmed addresses, re-authentication, notices ---


class TestOnlyConfirmedAddresses:
    def test_unconfirmed_address_gets_nothing(self, session):
        _user(session, "alice@example.com", verified=False)
        session.commit()
        sender = _register(FakeSender())
        PasswordResetService(session).send_email_reset("alice@example.com")
        assert sender.sent == []
        assert session.exec(select(AccountToken)).all() == []

    def test_unconfirmed_provider_user_gets_nothing(self, session):
        user = _user(session, "fred@example.com", password=None, verified=False)
        UserRepository(session).create_oauth_account(
            user.id, OAuthProvider.FACEBOOK, "f-1", user.email
        )
        session.commit()
        sender = _register(FakeSender())
        PasswordResetService(session).send_email_reset(user.email)
        assert sender.sent == []

    def test_forgot_endpoint_answers_the_same_for_unconfirmed(
        self, client, engine, session, monkeypatch
    ):
        sender = _register(FakeSender())
        monkeypatch.setattr("app.services.password_reset.get_engine", lambda: engine)
        _user(session, "conf@example.com")
        _user(session, "unconf@example.com", verified=False)
        session.commit()
        answers = [
            client.post(
                "/auth/password-reset/request",
                json={"email": address},
                headers=CSRF_HEADERS,
            )
            for address in ("conf@example.com", "unconf@example.com")
        ]
        assert [a.status_code for a in answers] == [202, 202]
        assert answers[0].content == answers[1].content == b""
        assert [m.to for m in sender.sent] == ["conf@example.com"]


class TestIssuerReauthentication:
    def _pair(self, session, **issuer):
        alice = _user(session, "alice@example.com", **issuer)
        bob = _user(session, "bob@example.com")
        return alice, bob, _household(session, alice, bob)

    def test_wrong_password_gets_no_link(self, session):
        alice, bob, account_id = self._pair(session)
        with pytest.raises(IssuerPasswordError) as exc:
            PasswordResetService(session).create_member_link(
                account_id, alice.id, bob.id, "not-my-password"
            )
        assert exc.value.has_password is True
        assert session.exec(select(AccountToken)).all() == []

    def test_provider_only_issuer_is_refused(self, session):
        alice, bob, account_id = self._pair(session, password=None)
        with pytest.raises(IssuerPasswordError) as exc:
            PasswordResetService(session).create_member_link(
                account_id, alice.id, bob.id, "anything"
            )
        assert exc.value.has_password is False

    def test_attempts_are_rate_limited_per_issuer(self, session):
        alice, bob, account_id = self._pair(session)
        svc = PasswordResetService(session)
        for _ in range(5):
            with pytest.raises(IssuerPasswordError):
                svc.create_member_link(account_id, alice.id, bob.id, "wrong-pass")
        with pytest.raises(TooManyPasswordAttemptsError):
            svc.create_member_link(account_id, alice.id, bob.id, OLD_PASSWORD)

    def test_http_wrong_password_is_a_generic_403(self, client, family):
        _, bob = family
        resp = client.post(
            f"/api/account/members/{bob.id}/password-reset-link",
            json={"password": "not-my-password"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 403
        assert resp.json() == {"detail": "We couldn't confirm your password."}
        assert "url" not in resp.text

    def test_http_password_is_required(self, client, family):
        _, bob = family
        resp = client.post(
            f"/api/account/members/{bob.id}/password-reset-link",
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 422

    def test_http_too_long_password_is_not_echoed(self, client, family):
        _, bob = family
        long_password = "p" * 73
        resp = client.post(
            f"/api/account/members/{bob.id}/password-reset-link",
            json={"password": long_password},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 422
        assert long_password not in resp.text


class TestNotices:
    def test_target_is_told_when_a_link_is_made(self, client, family):
        sender = _register(FakeSender())
        _, bob = family
        resp = client.post(
            f"/api/account/members/{bob.id}/password-reset-link",
            json={"password": OLD_PASSWORD},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 201
        assert [m.to for m in sender.sent] == ["bob@example.com"]
        body = sender.sent[0].body
        assert "Me, a member of your household" in body
        assert "#token=" not in body

    def test_no_notice_to_an_unconfirmed_address(self, session):
        sender = _register(FakeSender())
        alice = _user(session, "alice@example.com")
        bob = _user(session, "bob@example.com", verified=False)
        account_id = _household(session, alice, bob)
        svc = PasswordResetService(session)
        svc.create_member_link(account_id, alice.id, bob.id, OLD_PASSWORD)
        assert svc.notices == []
        svc.send_notices()
        assert sender.sent == []

    def test_no_notice_without_email(self, session):
        alice = _user(session, "alice@example.com")
        bob = _user(session, "bob@example.com")
        account_id = _household(session, alice, bob)
        svc = PasswordResetService(session)
        svc.create_member_link(account_id, alice.id, bob.id, OLD_PASSWORD)
        assert svc.notices == []

    def test_password_change_is_announced(self, client, session, family):
        me, bob = family
        link = PasswordResetService(session).create_member_link(
            TEST_ACCOUNT_ID, me.id, bob.id, OLD_PASSWORD
        )
        sender = _register(FakeSender())
        resp = client.post(
            "/auth/password-reset/complete",
            json={"token": _token_from(link.url), "password": NEW_PASSWORD},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        assert [m.subject for m in sender.sent] == [
            "Your HowdyBox password was changed"
        ]
        assert "If this wasn't you" in sender.sent[0].body

    def test_extension_sends_notices_after_committing(self, session):
        sender = _register(FakeSender())
        alice = _user(session, "alice@example.com")
        account_id = _household(session, alice)
        svc = PasswordResetService(session)
        svc.issue_link(account_id, alice.id)
        session.commit()
        svc.send_notices()
        assert len(sender.sent) == 1
        assert "Someone acting for your household" in sender.sent[0].body
        assert svc.notices == []


class TestCheckHonorsPasswordAuth:
    def test_check_refused_when_password_sign_in_is_off(
        self, client, session, family, monkeypatch
    ):
        me, bob = family
        link = PasswordResetService(session).create_member_link(
            TEST_ACCOUNT_ID, me.id, bob.id, OLD_PASSWORD
        )
        monkeypatch.setattr(settings, "password_auth_enabled", False)
        resp = client.post(
            "/auth/password-reset/check",
            json={"token": _token_from(link.url)},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 403


def test_a_confirmation_token_cannot_reset_a_password(session):
    from app.repositories.account_token import AccountTokenRepository

    alice = _user(session, "alice@example.com")
    raw, _ = AccountTokenRepository(session).create(
        alice.id, TokenPurpose.EMAIL_CONFIRMATION, timedelta(hours=1)
    )
    session.commit()
    svc = PasswordResetService(session)
    with pytest.raises(InvalidResetTokenError):
        svc.check_token(raw)
    with pytest.raises(InvalidResetTokenError):
        svc.complete_reset(raw, NEW_PASSWORD)
