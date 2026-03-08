import uuid
from datetime import UTC, datetime

from sqlmodel import Session

from app.models.user import (
    EmailAlreadyRegisteredError,
    InvalidAuthCodeError,
    InvalidCredentialsError,
    OAuthProvider,
    User,
    UserNotFoundError,
    UserResponse,
)
from app.password import hash_password, verify_password
from app.repositories.user import UserRepository
from app.repositories.voipms_account import VoipmsAccountRepository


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
        # 1. Check OAuthAccount by (provider, provider_account_id)
        oauth_account = self.repo.get_oauth_account(provider, provider_account_id)
        if oauth_account:
            user = self.repo.get_by_id(oauth_account.user_id)
            if user is None:
                msg = f"Orphaned OAuth account: {oauth_account.id}"
                raise RuntimeError(msg)
            return user

        # 2. Check User by email — only auto-link to OAuth-created accounts.
        #    If the user registered with email/password, creating an OAuth link
        #    by email alone would be an account takeover vector.
        user = self.repo.get_by_email(email)
        if user and user.password_hash:
            # Password-protected account — do NOT auto-link. Create a new
            # OAuth-only account instead (will fail on unique email constraint,
            # so the user must link accounts explicitly after logging in).
            raise EmailAlreadyRegisteredError()
        if not user:
            user = self.repo.create(email, name, avatar_url)

        # 3. Link OAuth account to user
        self.repo.create_oauth_account(user.id, provider, provider_account_id, email)
        return user

    def register(self, email: str, password: str, name: str) -> User:
        """Register a new user with email/password."""
        existing = self.repo.get_by_email(email)
        if existing:
            raise EmailAlreadyRegisteredError()
        pw_hash = hash_password(password)
        return self.repo.create_with_password(email, name, pw_hash)

    def authenticate_password(self, email: str, password: str) -> User:
        """Validate email/password credentials."""
        user = self.repo.get_by_email(email)
        if not user or not user.password_hash:
            raise InvalidCredentialsError()
        if not verify_password(password, user.password_hash):
            raise InvalidCredentialsError()
        return user

    def create_auth_code(self, user_id: uuid.UUID) -> str:
        """Generate a short-lived auth code for token exchange."""
        auth_code = self.repo.create_auth_code(user_id)
        return auth_code.code

    def exchange_auth_code(self, code: str) -> User:
        """Validate and consume auth code, return user."""
        auth_code = self.repo.get_auth_code(code)
        now = datetime.now(UTC).replace(tzinfo=None)
        if not auth_code or auth_code.used or auth_code.expires_at < now:
            raise InvalidAuthCodeError()
        self.repo.mark_auth_code_used(auth_code)
        # Opportunistically clean up expired/used codes
        self.repo.cleanup_expired_codes()
        user = self.repo.get_by_id(auth_code.user_id)
        if user is None:
            raise InvalidAuthCodeError()
        return user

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
