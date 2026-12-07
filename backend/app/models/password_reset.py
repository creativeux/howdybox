"""Password reset: one-time links that let a person choose a new password.

A link carries a random token; only its SHA-256 hash is stored. A token is
single-use and short-lived, and using one (or setting a password any other
way) ends every other outstanding token for that person.
"""

import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, EmailStr, field_validator
from pydantic import Field as PydanticField
from sqlmodel import Field, SQLModel
from sqlmodel.sql.sqltypes import AutoString

from app.models.user import SignInMethod, check_password_rules

# How long a link works.
EMAIL_RESET_TTL = timedelta(hours=1)
MEMBER_RESET_TTL = timedelta(hours=24)


class PasswordResetSource(StrEnum):
    """Who asked for the link."""

    # The person, from "Forgot password?" (the link is emailed to them).
    EMAIL = "email"
    # Another member of their household, from Settings > Family.
    MEMBER = "member"
    # An extension acting for the household (e.g. an operator console).
    EXTENSION = "extension"


# --- Database Models ---


class PasswordResetToken(SQLModel, table=True):
    __tablename__ = "password_reset_token"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    token_hash: str = Field(unique=True, index=True)
    source: PasswordResetSource = Field(sa_type=AutoString())
    # The member who made the link (MEMBER only); null otherwise.
    issued_by_user_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    expires_at: datetime
    used_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# --- Service-layer result ---


class IssuedResetLink(BaseModel):
    """A link just made. ``url`` holds the raw token: show it once, never log
    or store it."""

    url: str
    expires_at: datetime


# --- Request/Response Models ---


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    email: EmailStr


class ResetTokenRequest(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    token: str = PydanticField(min_length=1, max_length=256)


class ResetTokenResponse(BaseModel):
    """Whose password the link resets (for the form's username field)."""

    email: str


class CompletePasswordResetRequest(BaseModel):
    """The new password follows the rules registration uses."""

    model_config = ConfigDict(hide_input_in_errors=True)

    token: str = PydanticField(min_length=1, max_length=256)
    password: str = PydanticField(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def _password_rules(cls, value: str) -> str:
        return check_password_rules(value)


class ResetLinkResponse(BaseModel):
    """A one-time reset link made by a member, shown to them once."""

    url: str
    expires_at: str


# --- Exceptions ---


class InvalidResetTokenError(Exception):
    """The link is unknown, used or expired (never says which)."""

    def __init__(self) -> None:
        super().__init__("Invalid or expired reset link")


class SelfResetLinkError(Exception):
    """A member asked for a reset link for themselves."""

    def __init__(self) -> None:
        super().__init__("Cannot make a reset link for yourself")


class NoPasswordToResetError(Exception):
    """The person signs in only with a provider: there is no password."""

    def __init__(self, sign_in_methods: list[SignInMethod]) -> None:
        super().__init__("This person does not sign in with a password")
        self.sign_in_methods = sign_in_methods


class EmailResetUnavailableError(Exception):
    """No email sender is available on this deployment."""

    def __init__(self) -> None:
        super().__init__("Password reset by email is not available")
