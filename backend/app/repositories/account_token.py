import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, update
from sqlmodel import Session, select

from app.models.account_token import AccountToken, TokenPurpose

# 32 random bytes (256 bits), URL-safe.
_TOKEN_BYTES = 32


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


def _now() -> datetime:
    # Stored naive UTC, like every other timestamp column here.
    return datetime.now(UTC).replace(tzinfo=None)


class AccountTokenRepository:
    """One-time account tokens. Stores only the SHA-256 hash of each token,
    and every lookup is by purpose too. Flushes; never commits."""

    def __init__(self, session: Session):
        self._session = session

    def create(
        self,
        user_id: uuid.UUID,
        purpose: TokenPurpose,
        ttl: timedelta,
        *,
        source: str = "",
        issued_by_user_id: uuid.UUID | None = None,
    ) -> tuple[str, AccountToken]:
        """Store a new token. Returns (raw_token, row)."""
        raw_token = secrets.token_urlsafe(_TOKEN_BYTES)
        row = AccountToken(
            user_id=user_id,
            token_hash=hash_token(raw_token),
            purpose=purpose,
            source=source,
            issued_by_user_id=issued_by_user_id,
            expires_at=_now() + ttl,
        )
        self._session.add(row)
        self._session.flush()
        return raw_token, row

    def get_valid(self, raw_token: str, purpose: TokenPurpose) -> AccountToken | None:
        """The unused, unexpired token of ``purpose`` for ``raw_token``."""
        stmt = select(AccountToken).where(
            AccountToken.token_hash == hash_token(raw_token),
            AccountToken.purpose == purpose,
            AccountToken.used_at.is_(None),  # type: ignore[union-attr]
            AccountToken.expires_at > _now(),
        )
        return self._session.exec(stmt).first()

    def find(self, raw_token: str, purpose: TokenPurpose) -> AccountToken | None:
        """The token of ``purpose`` for ``raw_token``, used or expired too.
        Never grants anything: callers use it only to explain a refusal."""
        stmt = select(AccountToken).where(
            AccountToken.token_hash == hash_token(raw_token),
            AccountToken.purpose == purpose,
        )
        return self._session.exec(stmt).first()

    def consume(self, raw_token: str, purpose: TokenPurpose) -> AccountToken | None:
        """Atomically mark the token used (TOCTOU-safe, like auth codes).

        Returns the token if it was valid for ``purpose`` and is now consumed,
        else None.
        """
        now = _now()
        stmt = (
            update(AccountToken)
            .where(
                AccountToken.token_hash == hash_token(raw_token),
                AccountToken.purpose == purpose,
                AccountToken.used_at.is_(None),  # type: ignore[union-attr]
                AccountToken.expires_at > now,
            )
            .values(used_at=now)
            .returning(AccountToken)  # type: ignore[arg-type]
        )
        row = self._session.execute(stmt).first()
        self._session.flush()
        if row is None:
            return None
        return row[0]  # type: ignore[no-any-return]

    def invalidate_for_user(self, user_id: uuid.UUID, purpose: TokenPurpose) -> int:
        """End every outstanding token of ``purpose`` for a user."""
        stmt = (
            update(AccountToken)
            .where(
                AccountToken.user_id == user_id,
                AccountToken.purpose == purpose,
                AccountToken.used_at.is_(None),  # type: ignore[union-attr]
            )
            .values(used_at=_now())
        )
        result = self._session.execute(stmt)
        self._session.flush()
        return result.rowcount  # type: ignore[attr-defined, no-any-return]

    def invalidate_household_links(self, user_id: uuid.UUID) -> int:
        """End the reset links that came from a household tie the user is
        leaving: those made *for* them, and member links made *by* them."""
        stmt = (
            update(AccountToken)
            .where(
                AccountToken.purpose == TokenPurpose.PASSWORD_RESET,
                AccountToken.used_at.is_(None),  # type: ignore[union-attr]
                (AccountToken.user_id == user_id)
                | (AccountToken.issued_by_user_id == user_id),
            )
            .values(used_at=_now())
        )
        result = self._session.execute(stmt)
        self._session.flush()
        return result.rowcount  # type: ignore[attr-defined, no-any-return]

    def delete_finished(self) -> int:
        """Delete used and expired tokens (keep nothing we no longer need)."""
        stmt = delete(AccountToken).where(
            (AccountToken.used_at.is_not(None))  # type: ignore[union-attr]
            | (AccountToken.expires_at < _now())
        )
        result = self._session.execute(stmt)
        self._session.flush()
        return result.rowcount  # type: ignore[attr-defined, no-any-return]
