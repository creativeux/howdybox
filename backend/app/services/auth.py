import hashlib
import logging
import uuid
from datetime import UTC, datetime

from pydantic import ConfigDict
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.config import settings
from app.models.account import HouseholdNotFoundError
from app.models.user import (
    EmailAlreadyRegisteredError,
    InvalidAuthCodeError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    OAuthProvider,
    PasswordAuthDisabledError,
    RegisterRequest,
    RegistrationClosedError,
    RegistrationPolicy,
    User,
    UserNotFoundError,
    UserResponse,
)
from app.models.wizard import PhoneStatus
from app.password import hash_password, verify_password
from app.repositories.account import AccountRepository
from app.repositories.phone import PhoneRepository
from app.repositories.provider_account import ProviderAccountRepository
from app.repositories.user import UserRepository
from app.services.account_service import HOUSEHOLD_NAME_MAX_LENGTH, AccountService
from app.utils.email import normalize_email

logger = logging.getLogger(__name__)

_HOUSEHOLD_SUFFIX = "'s Household"


class _MemberRegistration(RegisterRequest):
    """``register_member``'s input check: ``RegisterRequest``'s rules, but a
    ``ValidationError`` never echoes the submitted email or password."""

    model_config = ConfigDict(hide_input_in_errors=True)


def _default_household_name(email: str) -> str:
    """``"<local part>'s Household"``, the local part truncated so the name
    fits ``HOUSEHOLD_NAME_MAX_LENGTH``: a valid email never fails."""
    local = email.split("@")[0]
    return local[: HOUSEHOLD_NAME_MAX_LENGTH - len(_HOUSEHOLD_SUFFIX)] + (
        _HOUSEHOLD_SUFFIX
    )


class AuthService:
    def __init__(
        self,
        session: Session,
        *,
        user_repo: UserRepository | None = None,
        provider_account_repo: ProviderAccountRepository | None = None,
        account_repo: AccountRepository | None = None,
    ):
        self._session = session
        self.repo = user_repo or UserRepository(session)
        self.provider_account_repo = provider_account_repo or ProviderAccountRepository(
            session
        )
        self._account_repo = account_repo or AccountRepository(session)
        self._phone_repo = PhoneRepository(session)
        self._account_service = AccountService(session)

    # --- Registration policy ---

    def _registration_allowed(self, email: str) -> bool:
        """True when the policy is OPEN, or no user exists yet (bootstrap), or
        a pending invitation exists for the normalized email. Runs before the
        new user is inserted; the choke point in ``_link_user_to_account``
        applies the after-insert form (``has_any_user(excluding=user_id)``)."""
        if settings.registration_policy == RegistrationPolicy.OPEN:
            return True
        if not self.repo.has_any_user():
            return True
        invitation = self._account_repo.get_pending_invitation_by_email(
            normalize_email(email)
        )
        return invitation is not None

    def registration_open(self) -> bool:
        """What ``GET /auth/config`` reports: anyone may sign up (policy OPEN,
        or no user exists yet)."""
        if settings.registration_policy == RegistrationPolicy.OPEN:
            return True
        return not self.repo.has_any_user()

    # --- Internal helpers (no commit) ---

    def _link_user_to_account(self, user_id: uuid.UUID, email: str) -> None:
        """Link a newly created user to an account.

        If a pending invitation exists, fulfill it.
        Otherwise, create a solo household account — the only place core
        creates a household for a new user, so it is the registration
        policy's choke point: under ``INVITATION_ONLY`` (not bootstrap) it
        raises ``RegistrationClosedError``. The user row flushed just before
        is never committed (the composite methods commit only after this).
        Does NOT commit — caller owns the transaction.
        """
        invitation = self._account_repo.get_pending_invitation_by_email(email)
        if invitation:
            self._account_repo.create_membership(invitation.account_id, user_id)
            self._account_repo.fulfill_invitation(invitation)
        else:
            # No invitation on this branch, so only bootstrap can allow it.
            if (
                settings.registration_policy == RegistrationPolicy.INVITATION_ONLY
                and self.repo.has_any_user(excluding=user_id)
            ):
                raise RegistrationClosedError()
            self._account_service.create_account_for_user(
                user_id, _default_household_name(email)
            )

    def _authenticate(
        self,
        provider: OAuthProvider,
        provider_account_id: str,
        email: str,
        name: str,
        avatar_url: str,
    ) -> User:
        """Find or create user from OAuth profile."""
        email = normalize_email(email)

        # 1. Check OAuthAccount by (provider, provider_account_id)
        oauth_account = self.repo.get_oauth_account(provider, provider_account_id)
        if oauth_account:
            user = self.repo.get_by_id(oauth_account.user_id)
            if user is None:
                msg = f"Orphaned OAuth account: {oauth_account.id}"
                raise RuntimeError(msg)
            return user

        # 2. Check User by email — only auto-link to OAuth-created accounts.
        #    If the user registered with email/password, creating an OAuth
        #    link by email alone would be an account takeover vector.
        user = self.repo.get_by_email(email)
        if user and user.password_hash:
            raise EmailAlreadyRegisteredError()
        if not user:
            try:
                user = self.repo.create(email, name, avatar_url)
            except IntegrityError as exc:
                raise EmailAlreadyRegisteredError() from exc
            self._link_user_to_account(user.id, email)

        # 3. Link OAuth account to user
        try:
            self.repo.create_oauth_account(
                user.id, provider, provider_account_id, email
            )
        except IntegrityError as exc:
            raise EmailAlreadyRegisteredError() from exc
        return user

    def _create_password_user(self, email: str, password: str, name: str) -> User:
        """Shared by _register and register_member: normalize the email, reject an
        existing one, hash, insert inside session.begin_nested(), and map an
        IntegrityError to EmailAlreadyRegisteredError.

        Only the savepoint rolls back on a lost race, so the caller's earlier
        writes in the same session survive. Logs no email address (and not the
        IntegrityError text, which can echo it). Does NOT commit.
        """
        email = normalize_email(email)
        existing = self.repo.get_by_email(email)
        if existing:
            logger.warning(
                "Registration blocked: email already registered (user id=%s)",
                existing.id,
            )
            raise EmailAlreadyRegisteredError()
        pw_hash = hash_password(password)
        try:
            with self._session.begin_nested():
                user = self.repo.create_with_password(email, name, pw_hash)
        except IntegrityError as exc:
            logger.warning("Registration blocked: email registered concurrently")
            raise EmailAlreadyRegisteredError() from exc
        return user

    def _register(self, email: str, password: str, name: str) -> User:
        """Register a new user with email/password.

        Under ``INVITATION_ONLY`` the policy is checked first, before the
        existing-email check and any write, so an uninvited caller gets the
        same refusal whether or not the address is registered.
        """
        if (
            settings.registration_policy == RegistrationPolicy.INVITATION_ONLY
            and not self._registration_allowed(email)
        ):
            raise RegistrationClosedError()
        user = self._create_password_user(email, password, name)
        self._link_user_to_account(user.id, user.email)
        return user

    def _authenticate_password(self, email: str, password: str) -> User:
        """Validate email/password credentials."""
        email = normalize_email(email)
        user = self.repo.get_by_email(email)
        if not user or not user.password_hash:
            raise InvalidCredentialsError()
        try:
            if not verify_password(password, user.password_hash):
                raise InvalidCredentialsError()
        except ValueError:
            logger.error("Corrupt password hash for user %s", user.id)
            raise InvalidCredentialsError() from None
        return user

    def _create_auth_code(self, user_id: uuid.UUID) -> str:
        """Generate a short-lived auth code for token exchange."""
        auth_code = self.repo.create_auth_code(user_id)
        return auth_code.code

    def _exchange_auth_code(self, code: str) -> User:
        """Validate and consume auth code, return user."""
        auth_code = self.repo.consume_auth_code(code)
        if not auth_code:
            raise InvalidAuthCodeError()
        user = self.repo.get_by_id(auth_code.user_id)
        if user is None:
            raise InvalidAuthCodeError()
        return user

    def _cleanup_expired_codes(self) -> int:
        """Cleanup expired/used auth codes."""
        return self.repo.cleanup_expired_codes()

    def _create_refresh_token(self, user_id: uuid.UUID) -> str:
        """Create a refresh token. Returns the raw token."""
        return self.repo.create_refresh_token(user_id)

    # --- Extension seams (flush only; the caller owns the transaction) ---

    def register_member(
        self, account_id: uuid.UUID, email: str, password: str, name: str
    ) -> tuple[User, str]:
        """Create a password user as a member of an existing household, plus a
        refresh token. Flushes; does NOT commit. Not subject to the registration
        policy. Returns (user, raw_refresh_token).

        Take ``account_id`` from your own authorised context (the household
        you just created, or one your extension already authorised the
        person for), never from request input.

        Raises, in order and before any write: ``PasswordAuthDisabledError``
        when ``PASSWORD_AUTH_ENABLED`` is false (a password user could never
        sign in); pydantic ``ValidationError`` (a ``ValueError``) for an
        invalid email or a password ``RegisterRequest`` refuses;
        ``HouseholdNotFoundError``; ``EmailAlreadyRegisteredError``. Reads,
        fulfils and cancels no invitation. Issue the session with
        ``app.auth_session.session_response(user.id, raw_refresh_token)``
        after committing.
        """
        if not settings.password_auth_enabled:
            raise PasswordAuthDisabledError()
        request = _MemberRegistration(email=email, password=password, name=name)
        if self._account_repo.get_account(account_id) is None:
            raise HouseholdNotFoundError(account_id)
        user = self._create_password_user(
            str(request.email), request.password, request.name
        )
        self._account_repo.create_membership(account_id, user.id)
        raw_refresh = self._create_refresh_token(user.id)
        return user, raw_refresh

    # --- Composite methods (own the commit) ---

    def register_with_refresh(
        self, email: str, password: str, name: str
    ) -> tuple[User, str]:
        """Register user and create refresh token. Returns (user, raw_refresh)."""
        user = self._register(email, password, name)
        raw_refresh = self._create_refresh_token(user.id)
        self._session.commit()
        return user, raw_refresh

    def login_with_refresh(self, email: str, password: str) -> tuple[User, str]:
        """Authenticate password and create refresh token."""
        user = self._authenticate_password(email, password)
        raw_refresh = self._create_refresh_token(user.id)
        self._session.commit()
        return user, raw_refresh

    def exchange_code_with_refresh(self, code: str) -> tuple[User, str]:
        """Exchange auth code for user + refresh token."""
        user = self._exchange_auth_code(code)
        raw_refresh = self._create_refresh_token(user.id)
        self._cleanup_expired_codes()
        self._session.commit()
        return user, raw_refresh

    def oauth_login(
        self,
        provider: OAuthProvider,
        provider_account_id: str,
        email: str,
        name: str,
        avatar_url: str,
        *,
        email_verified: bool = False,
    ) -> tuple[User, str]:
        """OAuth authenticate + create auth code. Returns (user, auth_code).

        ``email_verified``: the provider asserted the person controls
        ``email`` (Google's ``email_verified``). When it matches the user's
        own address, that address counts as confirmed from now on.
        """
        user = self._authenticate(
            provider, provider_account_id, email, name, avatar_url
        )
        if (
            email_verified
            and user.email_verified_at is None
            and user.email == normalize_email(email)
        ):
            self.repo.mark_email_verified(user, datetime.now(UTC))
        code = self._create_auth_code(user.id)
        self._session.commit()
        return user, code

    def rotate_refresh_token(self, raw_token: str) -> tuple[User, str]:
        """Validate refresh token, revoke old, issue new.

        Returns (user, new_raw_token).
        """
        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        rt = self.repo.get_refresh_token_by_hash(token_hash)
        if not rt or rt.revoked:
            raise InvalidRefreshTokenError()
        if rt.expires_at.replace(tzinfo=None) < datetime.now(UTC).replace(tzinfo=None):
            raise InvalidRefreshTokenError()
        self.repo.revoke_refresh_token(rt)
        user = self.repo.get_by_id(rt.user_id)
        if user is None:
            raise InvalidRefreshTokenError()
        new_raw = self.repo.create_refresh_token(rt.user_id)
        self._session.commit()
        return user, new_raw

    def revoke_user_refresh_tokens(self, user_id: uuid.UUID) -> int:
        """Revoke all refresh tokens for a user (on logout)."""
        count = self.repo.revoke_user_refresh_tokens(user_id)
        self._session.commit()
        return count

    def get_user_profile(self, user_id: uuid.UUID) -> UserResponse:
        """Return user profile with account and VoIP.ms credential status."""
        user = self.repo.get_by_id(user_id)
        if not user:
            raise UserNotFoundError()

        # Resolve account membership
        membership = self._account_repo.get_membership_by_user(user_id)
        account_id = ""
        account_name = ""
        if membership:
            account = self._account_repo.get_account(membership.account_id)
            if account:
                account_id = str(account.id)
                account_name = account.name

        has_creds = False
        if membership:
            has_creds = (
                self.provider_account_repo.get(membership.account_id, settings.provider)
                is not None
            )

        # A phone counts once its setup here finished, or if it was never set
        # up here at all (a line adopted from the provider account, which has
        # no recorded billing type and is already in service).
        setup_complete = membership is not None and any(
            phone.status == PhoneStatus.ACTIVE or phone.billing_type is None
            for phone in self._phone_repo.get_by_account(membership.account_id)
        )
        sign_in_methods = self.repo.sign_in_methods(user)

        return UserResponse(
            id=str(user.id),
            email=user.email,
            name=user.name,
            avatar_url=user.avatar_url,
            has_provider_connection=has_creds,
            has_voipms_credentials=has_creds,
            account_id=account_id,
            account_name=account_name,
            created_at=user.created_at.isoformat(),
            email_verified=user.email_verified_at is not None,
            sign_in_methods=sign_in_methods,
            setup_complete=setup_complete,
        )

    def update_profile(self, user_id: uuid.UUID, name: str) -> UserResponse:
        user = self.repo.get_by_id(user_id)
        if not user:
            raise UserNotFoundError()
        self.repo.update_name(user, name)
        self._session.commit()
        return self.get_user_profile(user_id)
