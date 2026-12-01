import hashlib
import logging
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from sqlmodel import Session, create_engine, select

from app.models.account import (
    Account,
    AccountInvitation,
    AccountMembership,
    HouseholdNotFoundError,
    InvitationStatus,
)
from app.models.provider import ProviderAccount  # noqa: F401 — registers table
from app.models.user import (
    AuthCode,
    EmailAlreadyRegisteredError,
    InvalidAuthCodeError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    OAuthAccount,
    OAuthProvider,
    RefreshToken,
    RegistrationClosedError,
    RegistrationPolicy,
    SQLModel,
    User,
    UserNotFoundError,
)
from app.repositories.user import UserRepository
from app.services.account_service import AccountService
from app.services.auth import AuthService
from tests.onboarding_db import fk_engine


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


# --- S2 via sign-up: the default household name always fits ---


class TestDefaultHouseholdName:
    def test_very_long_local_part_still_registers(self, auth_service, session):
        local = "a" * 64
        user = auth_service._register(f"{local}@example.com", "pass1234", "")
        session.flush()
        membership = session.exec(
            select(AccountMembership).where(AccountMembership.user_id == user.id)
        ).one()
        account = session.get(Account, membership.account_id)
        assert account.name == f"{local}'s Household"

    def test_name_is_truncated_to_one_hundred_characters(self):
        from app.services.auth import _default_household_name

        name = _default_household_name("b" * 150 + "@example.com")
        assert len(name) == 100
        assert name.endswith("'s Household")


# --- S3: register_member ---

MEMBER_EMAIL = "member@example.com"


@pytest.fixture
def fk_session():
    with Session(fk_engine()) as s:
        yield s


@pytest.fixture
def household(fk_session) -> Account:
    account = AccountService(fk_session).create_household("Seam House")
    fk_session.flush()
    return account


def _count(session: Session, model) -> int:
    return len(session.exec(select(model)).all())


class TestRegisterMember:
    def test_flushes_user_membership_and_token_without_commit(
        self, fk_session, household
    ):
        svc = AuthService(fk_session)
        with patch.object(fk_session, "commit", wraps=fk_session.commit) as spy:
            user, raw = svc.register_member(
                household.id, "Member@Example.com", "pass1234", "Member"
            )
        spy.assert_not_called()
        assert user.email == MEMBER_EMAIL
        assert user.password_hash and user.password_hash != "pass1234"
        membership = fk_session.exec(
            select(AccountMembership).where(AccountMembership.user_id == user.id)
        ).one()
        assert membership.account_id == household.id
        token_hash = hashlib.sha256(raw.encode()).hexdigest()
        rt = fk_session.exec(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        ).one()
        assert rt.user_id == user.id
        # Only the given household exists: no other was created.
        assert _count(fk_session, Account) == 1

    def test_unknown_household_raises(self, fk_session):
        with pytest.raises(HouseholdNotFoundError):
            AuthService(fk_session).register_member(
                uuid.uuid4(), MEMBER_EMAIL, "pass1234", ""
            )
        assert _count(fk_session, User) == 0

    def test_unknown_household_checked_before_existing_email(self, fk_session):
        _create_user(fk_session, MEMBER_EMAIL)
        with pytest.raises(HouseholdNotFoundError):
            AuthService(fk_session).register_member(
                uuid.uuid4(), MEMBER_EMAIL, "pass1234", ""
            )

    def test_existing_email_raises(self, fk_session, household):
        _create_user(fk_session, MEMBER_EMAIL)
        with pytest.raises(EmailAlreadyRegisteredError):
            AuthService(fk_session).register_member(
                household.id, MEMBER_EMAIL, "pass1234", ""
            )
        assert _count(fk_session, AccountMembership) == 0

    @pytest.mark.parametrize(
        ("email", "password"),
        [
            (MEMBER_EMAIL, "aaaaaaaa"),  # fewer than three distinct characters
            (MEMBER_EMAIL, "short1"),  # under 8
            (MEMBER_EMAIL, "ab1" * 24 + "x"),  # 73 characters
            ("not-an-email", "pass1234"),
        ],
    )
    def test_invalid_input_raises_validation_error_before_any_check(
        self, fk_session, email, password
    ):
        # Unknown household too: input is checked first.
        with pytest.raises(ValidationError) as info:
            AuthService(fk_session).register_member(uuid.uuid4(), email, password, "")
        assert isinstance(info.value, ValueError)
        assert password not in str(info.value)
        assert _count(fk_session, User) == 0

    def test_lost_race_rolls_back_only_its_savepoint(self, fk_session):
        """A concurrent sign-up wins between the email check and the insert:
        the unique index fires, only the savepoint rolls back, and the
        caller's household created earlier in the session survives."""
        household = AccountService(fk_session).create_household("Earlier Write")
        _create_user(fk_session, MEMBER_EMAIL)
        with (
            patch.object(UserRepository, "get_by_email", return_value=None),
            pytest.raises(EmailAlreadyRegisteredError),
        ):
            AuthService(fk_session).register_member(
                household.id, MEMBER_EMAIL, "pass1234", ""
            )
        assert fk_session.get(Account, household.id) is not None
        assert _count(fk_session, User) == 1
        assert _count(fk_session, AccountMembership) == 0

    def test_invitation_rows_untouched(self, fk_session, household):
        other = AccountService(fk_session).create_household("Inviting House")
        inviter = _create_user(fk_session, "inviter@example.com")
        invitation = AccountInvitation(
            account_id=other.id, invited_by_user_id=inviter.id, email=MEMBER_EMAIL
        )
        fk_session.add(invitation)
        fk_session.flush()
        AuthService(fk_session).register_member(
            household.id, MEMBER_EMAIL, "pass1234", ""
        )
        fk_session.refresh(invitation)
        assert invitation.status == InvitationStatus.PENDING
        assert invitation.fulfilled_at is None
        assert invitation.cancelled_at is None


class TestNoEmailInLogs:
    """Neither password path logs an email address (S3)."""

    def _register_member(self, session, household, email):
        AuthService(session).register_member(household.id, email, "pass1234", "")

    def _register(self, session, _household, email):
        AuthService(session)._register(email, "pass1234", "")

    @pytest.mark.parametrize("path", ["_register_member", "_register"])
    def test_success(self, fk_session, household, caplog, path):
        caplog.set_level(logging.DEBUG)
        getattr(self, path)(fk_session, household, MEMBER_EMAIL)
        assert "member@" not in caplog.text

    @pytest.mark.parametrize("path", ["_register_member", "_register"])
    def test_existing_email(self, fk_session, household, caplog, path):
        _create_user(fk_session, MEMBER_EMAIL)
        caplog.set_level(logging.DEBUG)
        with pytest.raises(EmailAlreadyRegisteredError):
            getattr(self, path)(fk_session, household, MEMBER_EMAIL)
        assert "member@" not in caplog.text

    @pytest.mark.parametrize("path", ["_register_member", "_register"])
    def test_race(self, fk_session, household, caplog, path):
        _create_user(fk_session, MEMBER_EMAIL)
        caplog.set_level(logging.DEBUG)
        with (
            patch.object(UserRepository, "get_by_email", return_value=None),
            pytest.raises(EmailAlreadyRegisteredError),
        ):
            getattr(self, path)(fk_session, household, MEMBER_EMAIL)
        assert "member@" not in caplog.text


# --- S1: registration policy ---


@pytest.fixture
def invitation_only(monkeypatch):
    from app.config import settings
    from app.models.user import RegistrationPolicy

    monkeypatch.setattr(
        settings, "registration_policy", RegistrationPolicy.INVITATION_ONLY
    )


def _seed_household_with_invite(session, invited: str | None) -> Account:
    """An existing user + household (so bootstrap no longer applies), and
    optionally a pending invitation for ``invited``."""
    owner = _create_user(session, "owner@example.com")
    account = AccountService(session).create_account_for_user(owner.id, "Owners")
    if invited:
        session.add(
            AccountInvitation(
                account_id=account.id, invited_by_user_id=owner.id, email=invited
            )
        )
    session.commit()
    return account


def _membership(session, user_id) -> AccountMembership:
    return session.exec(
        select(AccountMembership).where(AccountMembership.user_id == user_id)
    ).one()


def _oauth(svc: AuthService, email: str, sub: str = "g-1"):
    return svc.oauth_login(OAuthProvider.GOOGLE, sub, email, "N", "")


class TestRegistrationPolicyMatrix:
    @pytest.mark.parametrize("policy", ["open", "invitation_only"])
    def test_password_register_with_invitation_joins_household(
        self, fk_session, monkeypatch, policy
    ):
        from app.config import settings

        monkeypatch.setattr(settings, "registration_policy", RegistrationPolicy(policy))
        account = _seed_household_with_invite(fk_session, "new@example.com")
        user, _ = AuthService(fk_session).register_with_refresh(
            "New@Example.com", "pass1234", ""
        )
        assert _membership(fk_session, user.id).account_id == account.id

    def test_password_register_without_invitation_open(self, fk_session):
        account = _seed_household_with_invite(fk_session, None)
        user, _ = AuthService(fk_session).register_with_refresh(
            "new@example.com", "pass1234", ""
        )
        assert _membership(fk_session, user.id).account_id != account.id

    def test_password_register_without_invitation_refused(
        self, invitation_only, fk_session
    ):
        _seed_household_with_invite(fk_session, "someone-else@example.com")
        with pytest.raises(RegistrationClosedError):
            AuthService(fk_session).register_with_refresh(
                "new@example.com", "pass1234", ""
            )
        fk_session.rollback()
        assert _count(fk_session, User) == 1

    def test_policy_checked_before_existing_email(self, invitation_only, fk_session):
        _seed_household_with_invite(fk_session, None)
        with pytest.raises(RegistrationClosedError):
            AuthService(fk_session).register_with_refresh(
                "owner@example.com", "pass1234", ""
            )

    def test_invited_and_registered_gets_email_conflict(
        self, invitation_only, fk_session
    ):
        _seed_household_with_invite(fk_session, "owner2@example.com")
        _create_user(fk_session, "owner2@example.com")
        fk_session.commit()
        with pytest.raises(EmailAlreadyRegisteredError):
            AuthService(fk_session).register_with_refresh(
                "owner2@example.com", "pass1234", ""
            )

    @pytest.mark.parametrize("policy", ["open", "invitation_only"])
    def test_oauth_new_email_with_invitation_joins(
        self, fk_session, monkeypatch, policy
    ):
        from app.config import settings

        monkeypatch.setattr(settings, "registration_policy", RegistrationPolicy(policy))
        account = _seed_household_with_invite(fk_session, "new@example.com")
        user, _ = _oauth(AuthService(fk_session), "new@example.com")
        assert _membership(fk_session, user.id).account_id == account.id

    def test_oauth_new_email_without_invitation_open(self, fk_session):
        account = _seed_household_with_invite(fk_session, None)
        user, _ = _oauth(AuthService(fk_session), "new@example.com")
        assert _membership(fk_session, user.id).account_id != account.id

    def test_oauth_new_email_without_invitation_refused_nothing_committed(
        self, invitation_only, fk_session
    ):
        _seed_household_with_invite(fk_session, None)
        with pytest.raises(RegistrationClosedError):
            _oauth(AuthService(fk_session), "new@example.com")
        fk_session.rollback()
        assert _count(fk_session, User) == 1
        assert _count(fk_session, OAuthAccount) == 0
        assert _count(fk_session, AuthCode) == 0
        assert _count(fk_session, Account) == 1

    def test_oauth_known_user_unaffected(self, fk_session, monkeypatch):
        from app.config import settings
        from app.models.user import RegistrationPolicy

        _seed_household_with_invite(fk_session, None)
        first, _ = _oauth(AuthService(fk_session), "oauth@example.com", "g-9")
        monkeypatch.setattr(
            settings, "registration_policy", RegistrationPolicy.INVITATION_ONLY
        )
        again, _ = _oauth(AuthService(fk_session), "oauth@example.com", "g-9")
        assert again.id == first.id

    def test_password_login_unaffected(self, invitation_only, fk_session):
        svc = AuthService(fk_session)
        user, _ = svc.register_with_refresh("first@example.com", "pass1234", "")
        logged_in, _ = svc.login_with_refresh("first@example.com", "pass1234")
        assert logged_in.id == user.id

    def test_register_member_not_subject_to_policy(self, invitation_only, fk_session):
        account = _seed_household_with_invite(fk_session, None)
        user, _ = AuthService(fk_session).register_member(
            account.id, "member@example.com", "pass1234", ""
        )
        assert _membership(fk_session, user.id).account_id == account.id


class TestRegistrationBootstrap:
    def test_first_password_signup_succeeds_second_refused(
        self, invitation_only, fk_session
    ):
        svc = AuthService(fk_session)
        first, _ = svc.register_with_refresh("first@example.com", "pass1234", "")
        assert _membership(fk_session, first.id) is not None
        assert svc.registration_open() is False
        with pytest.raises(RegistrationClosedError):
            svc.register_with_refresh("second@example.com", "pass1234", "")

    def test_first_oauth_signup_succeeds_second_refused(
        self, invitation_only, fk_session
    ):
        svc = AuthService(fk_session)
        assert svc.registration_open() is True
        first, _ = _oauth(svc, "first@example.com", "g-1")
        assert _membership(fk_session, first.id) is not None
        with pytest.raises(RegistrationClosedError):
            _oauth(svc, "second@example.com", "g-2")

    def test_has_any_user_ignores_the_excluded_id(self, fk_session):
        repo = UserRepository(fk_session)
        assert repo.has_any_user() is False
        user = _create_user(fk_session, "only@example.com")
        assert repo.has_any_user() is True
        assert repo.has_any_user(excluding=user.id) is False
        assert repo.has_any_user(excluding=uuid.uuid4()) is True

    def test_choke_point_raises_when_reached_directly(
        self, invitation_only, fk_session
    ):
        """Early check bypassed: the household-creation branch refuses."""
        _seed_household_with_invite(fk_session, None)
        user = _create_user(fk_session, "sneaky@example.com")
        with pytest.raises(RegistrationClosedError):
            AuthService(fk_session)._link_user_to_account(user.id, user.email)
        assert _count(fk_session, Account) == 1

    def test_choke_point_allows_bootstrap(self, invitation_only, fk_session):
        user = _create_user(fk_session, "first@example.com")
        AuthService(fk_session)._link_user_to_account(user.id, user.email)
        assert _membership(fk_session, user.id) is not None

    def test_registration_open_reports_policy(self, fk_session):
        _create_user(fk_session, "someone@example.com")
        assert AuthService(fk_session).registration_open() is True


class TestRegisterMemberPasswordAuthDisabled:
    def test_raises_before_any_write(self, fk_session, household, monkeypatch):
        from app.config import settings
        from app.models.user import PasswordAuthDisabledError

        monkeypatch.setattr(settings, "password_auth_enabled", False)
        with pytest.raises(PasswordAuthDisabledError):
            AuthService(fk_session).register_member(
                household.id, MEMBER_EMAIL, "pass1234", ""
            )
        assert _count(fk_session, User) == 0
        assert _count(fk_session, AccountMembership) == 0
        assert _count(fk_session, RefreshToken) == 0

    def test_checked_before_input_and_household(self, fk_session, monkeypatch):
        from app.config import settings
        from app.models.user import PasswordAuthDisabledError

        monkeypatch.setattr(settings, "password_auth_enabled", False)
        with pytest.raises(PasswordAuthDisabledError):
            AuthService(fk_session).register_member(
                uuid.uuid4(), "not-an-email", "x", ""
            )


@pytest.mark.parametrize(
    "status", [InvitationStatus.FULFILLED, InvitationStatus.CANCELLED]
)
class TestNonPendingInvitationsDoNotOpenRegistration:
    """Only PENDING invitations count. (There is no ``expired`` status:
    invitations do not expire in core.)"""

    def _seed(self, session, status) -> None:
        _seed_household_with_invite(session, "new@example.com")
        invitation = session.exec(select(AccountInvitation)).one()
        invitation.status = status
        session.add(invitation)
        session.commit()

    def test_password(self, invitation_only, fk_session, status):
        self._seed(fk_session, status)
        with pytest.raises(RegistrationClosedError):
            AuthService(fk_session).register_with_refresh(
                "new@example.com", "pass1234", ""
            )

    def test_oauth(self, invitation_only, fk_session, status):
        self._seed(fk_session, status)
        with pytest.raises(RegistrationClosedError):
            _oauth(AuthService(fk_session), "new@example.com")
        fk_session.rollback()
        assert _count(fk_session, User) == 1
