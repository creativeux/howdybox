import hashlib
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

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
from app.repositories.user import UserRepository
from app.repositories.voipms_account import VoipmsAccountRepository
from app.utils.email import normalize_email

logger = logging.getLogger(__name__)


class AuthService:
    def __init__(self, session: Session):
        self.repo = UserRepository(session)
        self.voipms_repo = VoipmsAccountRepository(session)

    def authenticate(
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

        # 3. Link OAuth account to user
        try:
            self.repo.create_oauth_account(
                user.id, provider, provider_account_id, email
            )
        except IntegrityError as exc:
            raise EmailAlreadyRegisteredError() from exc
        return user

    def register(self, email: str, password: str, name: str) -> User:
        """Register a new user with email/password."""
        email = normalize_email(email)
        existing = self.repo.get_by_email(email)
        if existing:
            raise EmailAlreadyRegisteredError()
        pw_hash = hash_password(password)
        try:
            return self.repo.create_with_password(email, name, pw_hash)
        except IntegrityError as exc:
            raise EmailAlreadyRegisteredError() from exc

    def authenticate_password(self, email: str, password: str) -> User:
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

    def create_auth_code(self, user_id: uuid.UUID) -> str:
        """Generate a short-lived auth code for token exchange."""
        auth_code = self.repo.create_auth_code(user_id)
        return auth_code.code

    def exchange_auth_code(self, code: str) -> User:
        """Validate and consume auth code, return user."""
        auth_code = self.repo.consume_auth_code(code)
        if not auth_code:
            raise InvalidAuthCodeError()
        user = self.repo.get_by_id(auth_code.user_id)
        if user is None:
            raise InvalidAuthCodeError()
        return user

    def cleanup_expired_codes(self) -> int:
        """Cleanup expired/used auth codes. Call from background task."""
        return self.repo.cleanup_expired_codes()

    # --- Refresh Tokens ---

    def create_refresh_token(self, user_id: uuid.UUID) -> str:
        """Create a refresh token. Returns the raw token."""
        return self.repo.create_refresh_token(user_id)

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
        return user, new_raw

    def revoke_user_refresh_tokens(self, user_id: uuid.UUID) -> int:
        """Revoke all refresh tokens for a user (on logout)."""
        return self.repo.revoke_user_refresh_tokens(user_id)

    def get_user_profile(self, user_id: uuid.UUID) -> UserResponse:
        """Return user profile with VoIP.ms credential status."""
        user = self.repo.get_by_id(user_id)
        if not user:
            raise UserNotFoundError()
        has_creds = self.voipms_repo.get_by_user(user_id) is not None
        return UserResponse(
            id=str(user.id),
            email=user.email,
            name=user.name,
            avatar_url=user.avatar_url,
            role=user.role,
            has_voipms_credentials=has_creds,
            created_at=user.created_at.isoformat(),
        )
