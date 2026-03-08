import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.models.user import AuthCode, OAuthAccount, OAuthProvider, User


class UserRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return self._session.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        return self._session.exec(stmt).first()

    def create(self, email: str, name: str, avatar_url: str) -> User:
        user = User(email=email, name=name, avatar_url=avatar_url)
        self._session.add(user)
        self._session.flush()
        return user

    def create_with_password(self, email: str, name: str, password_hash: str) -> User:
        user = User(email=email, name=name, password_hash=password_hash)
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
            email=email,
        )
        self._session.add(account)
        self._session.flush()
        return account

    def create_auth_code(self, user_id: uuid.UUID) -> AuthCode:
        auth_code = AuthCode(user_id=user_id)
        self._session.add(auth_code)
        self._session.flush()
        return auth_code

    def get_auth_code(self, code: str) -> AuthCode | None:
        stmt = select(AuthCode).where(AuthCode.code == code)
        return self._session.exec(stmt).first()

    def mark_auth_code_used(self, auth_code: AuthCode) -> None:
        auth_code.used = True
        self._session.add(auth_code)
        self._session.flush()

    def cleanup_expired_codes(self) -> int:
        """Delete expired auth codes. Returns count of deleted rows."""
        now = datetime.now(UTC)
        stmt = select(AuthCode).where(
            (AuthCode.expires_at < now) | (AuthCode.used.is_(True))  # type: ignore[union-attr]
        )
        codes = self._session.exec(stmt).all()
        for code in codes:
            self._session.delete(code)
        self._session.flush()
        return len(codes)
