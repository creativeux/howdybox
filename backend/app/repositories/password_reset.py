import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, update
from sqlmodel import Session, select

from app.models.password_reset import PasswordResetSource, PasswordResetToken

# 32 random bytes (256 bits), URL-safe.
_TOKEN_BYTES = 32


def hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


def _now() -> datetime:
    # Stored naive UTC, like every other timestamp column here.
    return datetime.now(UTC).replace(tzinfo=None)


class PasswordResetRepository:
    """Password-reset tokens. Stores only the SHA-256 hash of each token.
    Flushes; never commits."""

    def __init__(self, session: Session):
        self._session = session

    def create(
        self,
        user_id: uuid.UUID,
        source: PasswordResetSource,
        ttl: timedelta,
        issued_by_user_id: uuid.UUID | None = None,
    ) -> tuple[str, PasswordResetToken]:
        """Store a new token. Returns (raw_token, row)."""
        raw_token = secrets.token_urlsafe(_TOKEN_BYTES)
        row = PasswordResetToken(
            user_id=user_id,
            token_hash=hash_reset_token(raw_token),
            source=source,
            issued_by_user_id=issued_by_user_id,
            expires_at=_now() + ttl,
        )
        self._session.add(row)
        self._session.flush()
        return raw_token, row

    def get_valid(self, raw_token: str) -> PasswordResetToken | None:
        """The unused, unexpired token for ``raw_token``, if any."""
        stmt = select(PasswordResetToken).where(
            PasswordResetToken.token_hash == hash_reset_token(raw_token),
            PasswordResetToken.used_at.is_(None),  # type: ignore[union-attr]
            PasswordResetToken.expires_at > _now(),
        )
        return self._session.exec(stmt).first()

    def consume(self, raw_token: str) -> PasswordResetToken | None:
        """Atomically mark the token used (TOCTOU-safe, like auth codes).

        Returns the token if it was valid and is now consumed, else None.
        """
        now = _now()
        stmt = (
            update(PasswordResetToken)
            .where(
                PasswordResetToken.token_hash == hash_reset_token(raw_token),
                PasswordResetToken.used_at.is_(None),  # type: ignore[union-attr]
                PasswordResetToken.expires_at > now,
            )
            .values(used_at=now)
            .returning(PasswordResetToken)  # type: ignore[arg-type]
        )
        row = self._session.execute(stmt).first()
        self._session.flush()
        if row is None:
            return None
        return row[0]  # type: ignore[no-any-return]

    def invalidate_for_user(self, user_id: uuid.UUID) -> int:
        """End every outstanding token for a user. Returns how many."""
        stmt = (
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user_id,
                PasswordResetToken.used_at.is_(None),  # type: ignore[union-attr]
            )
            .values(used_at=_now())
        )
        result = self._session.execute(stmt)
        self._session.flush()
        return result.rowcount  # type: ignore[attr-defined, no-any-return]

    def invalidate_household_links(self, user_id: uuid.UUID) -> int:
        """End the links that came from a household tie the user is leaving:
        those made *for* them, and member links made *by* them."""
        stmt = (
            update(PasswordResetToken)
            .where(
                PasswordResetToken.used_at.is_(None),  # type: ignore[union-attr]
                (PasswordResetToken.user_id == user_id)
                | (PasswordResetToken.issued_by_user_id == user_id),
            )
            .values(used_at=_now())
        )
        result = self._session.execute(stmt)
        self._session.flush()
        return result.rowcount  # type: ignore[attr-defined, no-any-return]

    def delete_finished(self) -> int:
        """Delete used and expired tokens (keep nothing we no longer need)."""
        stmt = delete(PasswordResetToken).where(
            (PasswordResetToken.used_at.is_not(None))  # type: ignore[union-attr]
            | (PasswordResetToken.expires_at < _now())
        )
        result = self._session.execute(stmt)
        self._session.flush()
        return result.rowcount  # type: ignore[attr-defined, no-any-return]
