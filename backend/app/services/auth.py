import hashlib
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.config import settings
from app.models.user import (
    EmailAlreadyRegisteredError,
    InvalidAuthCodeError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    OAuthProvider,
    User,
    UserNotFoundError,
    UserResponse,
)
from app.password import hash_password, verify_password
from app.repositories.account import AccountRepository
from app.repositories.provider_account import ProviderAccountRepository
from app.repositories.user import UserRepository
from app.utils.email import normalize_email

logger = logging.getLogger(__name__)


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

    # --- Internal helpers (no commit) ---

    def _link_user_to_account(self, user_id: uuid.UUID, email: str) -> None:
        """Link a newly created user to an account.

        If a pending invitation exists, fulfill it.
        Otherwise, create a solo household account.
        Does NOT commit — caller owns the transaction.
        """
        invitation = self._account_repo.get_pending_invitation_by_email(email)
        if invitation:
            self._account_repo.create_membership(invitation.account_id, user_id)
            self._account_repo.fulfill_invitation(invitation)
        else:
            account = self._account_repo.create_account(
                f"{email.split('@')[0]}'s Household"
            )
            self._account_repo.create_membership(account.id, user_id)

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

    def _register(self, email: str, password: str, name: str) -> User:
        """Register a new user with email/password."""
        email = normalize_email(email)
        logger.info("Registration attempt for %r", email)
        existing = self.repo.get_by_email(email)
        if existing:
            logger.warning(
                "Registration blocked: email %r already exists (id=%s)",
                email,
                existing.id,
            )
            raise EmailAlreadyRegisteredError()
        pw_hash = hash_password(password)
        try:
            user = self.repo.create_with_password(email, name, pw_hash)
        except IntegrityError as exc:
            logger.warning(
                "Registration IntegrityError for %r: %s",
                email,
                exc,
            )
            raise EmailAlreadyRegisteredError() from exc
        self._link_user_to_account(user.id, email)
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
    ) -> tuple[User, str]:
        """OAuth authenticate + create auth code. Returns (user, auth_code)."""
        user = self._authenticate(
            provider, provider_account_id, email, name, avatar_url
        )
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
        )
