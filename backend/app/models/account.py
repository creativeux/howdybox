import uuid
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, EmailStr
from pydantic import Field as PydanticField
from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel
from sqlmodel.sql.sqltypes import AutoString

from app.models.user import SignInMethod

# --- Enums ---


class InvitationStatus(StrEnum):
    PENDING = "pending"
    FULFILLED = "fulfilled"
    CANCELLED = "cancelled"


# --- Database Models ---


class Account(SQLModel, table=True):
    __tablename__ = "account"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    name: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AccountMembership(SQLModel, table=True):
    __tablename__ = "account_membership"
    __table_args__ = (UniqueConstraint("account_id", "user_id"),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(foreign_key="account.id", index=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", unique=True, index=True)
    joined_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AccountInvitation(SQLModel, table=True):
    __tablename__ = "account_invitation"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(foreign_key="account.id", index=True)
    invited_by_user_id: uuid.UUID = Field(foreign_key="user.id")
    email: str = Field(index=True)
    status: InvitationStatus = Field(
        default=InvitationStatus.PENDING, sa_type=AutoString()
    )
    fulfilled_at: datetime | None = Field(default=None)
    cancelled_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# --- Request/Response Models ---


class InviteRequest(BaseModel):
    email: EmailStr


class InviteResponse(BaseModel):
    id: str
    email: str
    status: InvitationStatus
    created_at: str


class InvitedByUser(BaseModel):
    id: str
    name: str


class InvitationListItem(BaseModel):
    id: str
    email: str
    status: InvitationStatus
    invited_by: InvitedByUser
    created_at: str


class MemberResponse(BaseModel):
    id: str
    email: str
    name: str
    avatar_url: str
    joined_at: str
    # How this member signs in: "password" and/or a sign-in provider. Only a
    # member with a password can be given a reset link.
    sign_in_methods: list[SignInMethod] = PydanticField(default_factory=list)


class IncomingInvitationItem(BaseModel):
    id: str
    account_name: str
    invited_by: InvitedByUser
    created_at: str
    your_phone_count: int
    your_account_name: str


class IncomingInvitationDetail(BaseModel):
    """Service-layer model for incoming invitation with context."""

    model_config = {"arbitrary_types_allowed": True}

    invitation: AccountInvitation
    account: Account | None
    inviter_id: str
    inviter_name: str
    your_phone_count: int
    your_account_name: str


# --- Exceptions ---


class AlreadyMemberError(Exception):
    def __init__(self) -> None:
        super().__init__("User is already a member of this account")


class InvitationAlreadyPendingError(Exception):
    def __init__(self) -> None:
        super().__init__("An invitation is already pending for this email")


class TooManyInvitationsError(Exception):
    def __init__(self) -> None:
        super().__init__("Maximum pending invitations reached")


class LastMemberError(Exception):
    def __init__(self) -> None:
        super().__init__("Cannot remove the last member of an account")


class InvitationNotFoundError(Exception):
    def __init__(self) -> None:
        super().__init__("Invitation not found")


class MemberNotFoundError(Exception):
    def __init__(self) -> None:
        super().__init__("User is not a member of this account")


class SelfInviteError(Exception):
    def __init__(self) -> None:
        super().__init__("You cannot invite yourself")


class SelfRemoveError(Exception):
    def __init__(self) -> None:
        super().__init__("You cannot remove yourself from the account")


class HouseholdNotFoundError(Exception):
    """No household with the given id."""

    def __init__(self, account_id: object = None) -> None:
        self.account_id = account_id
        super().__init__("Household not found")


class HouseholdTransferNotSupportedError(Exception):
    """Under shared tenancy a sole member cannot leave their household by
    accepting an invitation."""

    def __init__(self) -> None:
        super().__init__(
            "The sole member of a household cannot leave it to join another "
            "under shared provider tenancy"
        )
