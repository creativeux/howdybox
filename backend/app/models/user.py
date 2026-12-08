import secrets
import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from pydantic import BaseModel, EmailStr, field_validator, model_validator
from pydantic import Field as PydanticField
from sqlalchemy import Column, DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel
from sqlmodel.sql.sqltypes import AutoString

# --- Enums ---

AUTH_CODE_TTL_SECONDS = 60
REFRESH_TOKEN_EXPIRE_DAYS = 7


class OAuthProvider(StrEnum):
    GOOGLE = "google"
    FACEBOOK = "facebook"


class SignInMethod(StrEnum):
    """A way a user can sign in: a password, or a linked provider."""

    PASSWORD = "password"
    GOOGLE = "google"
    FACEBOOK = "facebook"


class RegistrationPolicy(StrEnum):
    """Who may sign up (env ``REGISTRATION_POLICY``).

    ``invitation_only``: only an address with a pending invitation, except
    that the first user of an empty install can always register (bootstrap).
    """

    OPEN = "open"
    INVITATION_ONLY = "invitation_only"


# --- Database Models ---


class User(SQLModel, table=True):
    __tablename__ = "user"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    email: str = Field(unique=True, index=True)
    name: str = Field(default="")
    avatar_url: str = Field(default="")
    password_hash: str | None = Field(default=None)
    # When the person proved they receive mail at ``email`` (a confirmation
    # link, or Google asserting the address is verified). Null: unconfirmed.
    # Only a confirmed address is ever emailed a password-reset link.
    email_verified_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(
            DateTime,
            default=lambda: datetime.now(UTC),
            onupdate=lambda: datetime.now(UTC),
            nullable=False,
        ),
    )


class OAuthAccount(SQLModel, table=True):
    __tablename__ = "oauth_account"
    __table_args__ = (UniqueConstraint("provider", "provider_account_id"),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    provider: OAuthProvider = Field(sa_type=AutoString())
    provider_account_id: str
    email: str = Field(default="")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AuthCode(SQLModel, table=True):
    __tablename__ = "auth_code"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    code: str = Field(
        default_factory=lambda: secrets.token_urlsafe(32),
        unique=True,
        index=True,
    )
    expires_at: datetime = Field(
        default_factory=lambda: (
            datetime.now(UTC) + timedelta(seconds=AUTH_CODE_TTL_SECONDS)
        ),
    )
    used: bool = Field(default=False)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RefreshToken(SQLModel, table=True):
    __tablename__ = "refresh_token"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    token_hash: str = Field(unique=True, index=True)
    expires_at: datetime = Field(
        default_factory=lambda: (
            datetime.now(UTC) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
        ),
    )
    revoked: bool = Field(default=False)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# --- Request/Response Models ---


class TokenExchangeRequest(BaseModel):
    code: str


class TokenResponse(BaseModel):
    expires_in: int


class UserResponse(BaseModel):
    id: str
    email: str
    name: str
    avatar_url: str
    # The household has a stored provider connection (Settings.provider).
    has_provider_connection: bool
    # Deprecated alias of ``has_provider_connection`` (always equal). Kept
    # through the contract-anchoring release; removed in the next minor.
    has_voipms_credentials: bool = PydanticField(json_schema_extra={"deprecated": True})

    @model_validator(mode="after")
    def _deprecated_alias_agrees(self) -> "UserResponse":
        if self.has_voipms_credentials != self.has_provider_connection:
            msg = "has_voipms_credentials must equal has_provider_connection"
            raise ValueError(msg)
        return self

    account_id: str
    account_name: str
    created_at: str
    # How this person can sign in: "password" and/or a sign-in provider.
    sign_in_methods: list[SignInMethod] = PydanticField(default_factory=list)
    # The person confirmed they receive mail at ``email``.
    email_verified: bool = False
    # The household has at least one phone in service: one whose setup
    # finished, or a line that was already in service when it was found.
    setup_complete: bool = False


class UpdateProfileRequest(BaseModel):
    """The parts of a profile its owner may change. Email is not one: changing
    it needs a verification step this app does not have."""

    name: str = PydanticField(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def _trim(cls, value: str) -> str:
        trimmed = " ".join(value.split())
        if not trimmed:
            msg = "Name cannot be blank"
            raise ValueError(msg)
        return trimmed


def check_password_rules(password: str) -> str:
    """The rule a new password must meet beyond its length (8-72, enforced by
    each request model's field): at least 3 distinct characters. Shared by
    registration and password reset."""
    if len(set(password)) < 3:
        msg = "Password must contain at least 3 distinct characters"
        raise ValueError(msg)
    return password


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    name: str = ""

    @field_validator("password")
    @classmethod
    def password_not_all_same(cls, v: str) -> str:
        return check_password_rules(v)


class AuthConfigResponse(BaseModel):
    password_auth_enabled: bool
    oauth_providers: list[str]
    # True when the policy is open, or no user exists yet (bootstrap).
    # Reported independently of password_auth_enabled.
    registration_open: bool
    # "Forgot password?" can email a reset link: password sign-in is on and
    # this deployment can send email. When false, a reset link comes from
    # another member of the household (Settings > Family).
    password_reset_email: bool = False


# --- Exceptions ---


class RegistrationClosedError(Exception):
    """Sign-up refused: the deployment registers by invitation only."""

    def __init__(self) -> None:
        super().__init__("Sign-up is by invitation only")


class PasswordAuthDisabledError(Exception):
    """A password user was requested while ``PASSWORD_AUTH_ENABLED`` is
    false."""

    def __init__(self) -> None:
        super().__init__("Password authentication is disabled")


class InvalidAuthCodeError(Exception):
    def __init__(self) -> None:
        super().__init__("Invalid or expired authorization code")


class UserNotFoundError(Exception):
    def __init__(self) -> None:
        super().__init__("User not found")


class EmailAlreadyRegisteredError(Exception):
    def __init__(self) -> None:
        super().__init__("Email already registered")


class InvalidRefreshTokenError(Exception):
    def __init__(self) -> None:
        super().__init__("Invalid or expired refresh token")


class InvalidCredentialsError(Exception):
    def __init__(self) -> None:
        super().__init__("Invalid email or password")
