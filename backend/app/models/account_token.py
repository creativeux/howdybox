"""One-time account tokens: password-reset and email-confirmation links.

A link carries a random token; only its SHA-256 hash is stored. Each token has
one ``purpose`` and is looked up by purpose too, so a reset token can never
confirm an email address and a confirmation token can never reset a password.
Tokens are single-use and short-lived.
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlmodel import Field, SQLModel
from sqlmodel.sql.sqltypes import AutoString


class TokenPurpose(StrEnum):
    PASSWORD_RESET = "password_reset"
    EMAIL_CONFIRMATION = "email_confirmation"


class AccountToken(SQLModel, table=True):
    __tablename__ = "account_token"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    token_hash: str = Field(unique=True, index=True)
    purpose: TokenPurpose = Field(sa_type=AutoString())
    # Who asked for it (``PasswordResetSource`` values for a reset link).
    source: str = Field(default="")
    # The member who made the link (member reset links only); null otherwise.
    issued_by_user_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    expires_at: datetime
    used_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
