import hashlib
import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, update
from sqlmodel import Session, select

from app.models.user import (
    AuthCode,
    OAuthAccount,
    OAuthProvider,
    RefreshToken,
    SignInMethod,
    User,
)
from app.utils.email import normalize_email


class UserRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return self._session.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == normalize_email(email))
        return self._session.exec(stmt).first()

    def update_name(self, user: User, name: str) -> User:
        user.name = name
        self._session.add(user)
        self._session.flush()
        return user

    def mark_email_verified(self, user: User, when: datetime) -> User:
        # Stored naive UTC, like every other timestamp column.
        user.email_verified_at = when.astimezone(UTC).replace(tzinfo=None)
        self._session.add(user)
        self._session.flush()
        return user

    def set_password_hash(self, user: User, password_hash: str) -> User:
        user.password_hash = password_hash
        self._session.add(user)
        self._session.flush()
        return user

    def oauth_providers(self, user_id: uuid.UUID) -> list[OAuthProvider]:
        """The sign-in providers linked to a user, in a stable order."""
        stmt = select(OAuthAccount.provider).where(OAuthAccount.user_id == user_id)
        return sorted(set(self._session.exec(stmt).all()))

    def sign_in_methods(self, user: User) -> list[SignInMethod]:
        """How a user can sign in: "password" first (if set), then providers."""
        methods = [SignInMethod.PASSWORD] if user.password_hash else []
        return methods + [
            SignInMethod(provider) for provider in self.oauth_providers(user.id)
        ]

    def has_any_user(self, excluding: uuid.UUID | None = None) -> bool:
        """Whether any user exists other than ``excluding``."""
        stmt = select(User.id)
        if excluding is not None:
            stmt = stmt.where(User.id != excluding)
        return self._session.exec(stmt.limit(1)).first() is not None

    def create(self, email: str, name: str, avatar_url: str) -> User:
        user = User(email=normalize_email(email), name=name, avatar_url=avatar_url)
        self._session.add(user)
        self._session.flush()
        return user

    def create_with_password(self, email: str, name: str, password_hash: str) -> User:
        user = User(
            email=normalize_email(email),
            name=name,
            password_hash=password_hash,
        )
        self._session.add(user)
        self._session.flush()
        return user

    def get_oauth_account(
        self,
        provider: OAuthProvider,
        provider_account_id: str,
    ) -> OAuthAccount | None:
        stmt = select(OAuthAccount).where(
            OAuthAccount.provider == provider,
            OAuthAccount.provider_account_id == provider_account_id,
        )
        return self._session.exec(stmt).first()

    def create_oauth_account(
        self,
        user_id: uuid.UUID,
        provider: OAuthProvider,
        provider_account_id: str,
        email: str,
    ) -> OAuthAccount:
        account = OAuthAccount(
            user_id=user_id,
            provider=provider,
            provider_account_id=provider_account_id,
            email=normalize_email(email),
        )
        self._session.add(account)
        self._session.flush()
        return account

    def create_auth_code(self, user_id: uuid.UUID) -> AuthCode:
        auth_code = AuthCode(user_id=user_id)
        self._session.add(auth_code)
        self._session.flush()
        return auth_code

    def consume_auth_code(self, code: str) -> AuthCode | None:
        """Atomically consume an auth code (TOCTOU-safe).

        Returns the auth code if valid and successfully consumed,
        None otherwise.
        """
        now = datetime.now(UTC).replace(tzinfo=None)
        stmt = (
            update(AuthCode)
            .where(
                AuthCode.code == code,
                AuthCode.used.is_(False),  # type: ignore[union-attr]
                AuthCode.expires_at > now,
            )
            .values(used=True)
            .returning(AuthCode)  # type: ignore[arg-type]
        )
        result = self._session.execute(stmt)
        row = result.first()
        if row is None:
            return None
        return row[0] if hasattr(row, "__getitem__") else row  # type: ignore[return-value]

    def cleanup_expired_codes(self) -> int:
        """Delete expired/used auth codes in bulk."""
        now = datetime.now(UTC).replace(tzinfo=None)
        stmt = delete(AuthCode).where(
            (AuthCode.expires_at < now) | (AuthCode.used.is_(True))  # type: ignore[union-attr]
        )
        result = self._session.execute(stmt)
        self._session.flush()
        return result.rowcount  # type: ignore[return-value]

    # --- Refresh Tokens ---

    def create_refresh_token(self, user_id: uuid.UUID) -> str:
        """Create a refresh token, store its hash.

        Returns the raw token.
        """
        raw_token = secrets.token_urlsafe(64)
        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        rt = RefreshToken(user_id=user_id, token_hash=token_hash)
        self._session.add(rt)
        self._session.flush()
        return raw_token

    def get_refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None:
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        return self._session.exec(stmt).first()

    def revoke_refresh_token(self, rt: RefreshToken) -> None:
        rt.revoked = True
        self._session.add(rt)
        self._session.flush()

    def revoke_user_refresh_tokens(self, user_id: uuid.UUID) -> int:
        """Revoke all refresh tokens for a user. Returns count."""
        stmt = (
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked.is_(False),  # type: ignore[union-attr]
            )
            .values(revoked=True)
        )
        result = self._session.execute(stmt)
        self._session.flush()
        return result.rowcount  # type: ignore[return-value]
