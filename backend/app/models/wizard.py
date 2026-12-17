import uuid
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, EmailStr, field_validator
from pydantic import Field as PydanticField
from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel
from sqlmodel.sql.sqltypes import AutoString

# --- Enums ---


class WizardPath(StrEnum):
    FULL = "full"
    HAS_HARDWARE = "has_hardware"


class WizardStep(StrEnum):
    WELCOME = "welcome"
    ACCOUNT_CONNECTION = "account_connection"
    HARDWARE_GUIDE = "hardware_guide"
    DID_PURCHASE = "did_purchase"
    SUB_ACCOUNT = "sub_account"
    ATA_CONFIG = "ata_config"
    E911_SETUP = "e911_setup"
    TEST_CALL = "test_call"
    COMPLETE = "complete"


class PhoneStatus(StrEnum):
    PROVISIONING = "provisioning"
    ACTIVE = "active"
    ERROR = "error"


class BillingType(StrEnum):
    PER_MINUTE = "per_minute"
    FLAT = "flat"


# --- Database Models (SQLModel — Source of Truth) ---


class Phone(SQLModel, table=True):
    """A configured phone line — one DID + one sub-account.

    Account -> Phone is 1:many. Each wizard run creates one Phone record.
    All queries filter by account_id (multi-tenant ready).
    """

    __tablename__ = "phone"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(index=True)
    provider_account_id: uuid.UUID | None = Field(
        default=None, foreign_key="provider_account.id", index=True
    )
    # One row per DID across all accounts (a number has one owner).
    did: str = Field(index=True, unique=True)
    friendly_name: str = Field(default="")
    sub_account_id: str = Field(default="")
    sub_account_name: str = Field(default="")
    encrypted_sub_account_password: str = Field(default="")
    pop_server: str = Field(default="")
    # NULL only on rows backfilled by the WS1 tenancy migration for legacy
    # (pre-wizard) DIDs, whose billing type was never recorded. Every phone the
    # wizard creates sets it.
    billing_type: BillingType | None = Field(default=None, sa_type=AutoString())
    status: PhoneStatus = Field(default=PhoneStatus.PROVISIONING, sa_type=AutoString())
    e911_configured: bool = Field(default=False)
    # When setup finished for this phone. NULL for a phone still in setup and
    # for lines that predate the column or were adopted, not set up here.
    activated_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WizardSession(SQLModel, table=True):
    """Tracks wizard progress. One active session per user per household.

    Belongs to the household (``account_id``) as well as the user: a session
    is only ever read for the caller's current account (WS6 review), so a
    user who joins another household never reaches the first one's session.
    """

    __tablename__ = "wizard_session"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(index=True)
    account_id: uuid.UUID = Field(index=True)
    path: WizardPath = Field(sa_type=AutoString())
    current_step: WizardStep = Field(default=WizardStep.WELCOME, sa_type=AutoString())
    phone_id: uuid.UUID | None = Field(default=None)
    step_data: dict = Field(default_factory=dict, sa_column=Column(JSON))
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# --- Step ordering ---

FULL_STEPS = [
    WizardStep.WELCOME,
    WizardStep.ACCOUNT_CONNECTION,
    WizardStep.HARDWARE_GUIDE,
    WizardStep.SUB_ACCOUNT,
    WizardStep.DID_PURCHASE,
    WizardStep.ATA_CONFIG,
    WizardStep.E911_SETUP,
    WizardStep.TEST_CALL,
    WizardStep.COMPLETE,
]

HAS_HARDWARE_STEPS = [
    WizardStep.WELCOME,
    WizardStep.ACCOUNT_CONNECTION,
    WizardStep.SUB_ACCOUNT,
    WizardStep.DID_PURCHASE,
    WizardStep.ATA_CONFIG,
    WizardStep.E911_SETUP,
    WizardStep.TEST_CALL,
    WizardStep.COMPLETE,
]


def get_steps(path: WizardPath) -> list[WizardStep]:
    if path == WizardPath.FULL:
        return FULL_STEPS
    return HAS_HARDWARE_STEPS


# --- Request Models ---


class StartWizardRequest(BaseModel):
    path: WizardPath


class ConnectAccountRequest(BaseModel):
    api_username: str
    api_password: str


class PurchaseNumberRequest(BaseModel):
    did: str
    billing_type: BillingType
    friendly_name: str = ""


class CreateSubAccountRequest(BaseModel):
    # The phone's name, as the family will see it. Display-only (never the
    # line's username); it becomes the phone's name when its number is
    # bought.
    friendly_name: str = PydanticField(default="", max_length=60)
    username: str | None = None
    pop_server: str | None = None

    @field_validator("friendly_name")
    @classmethod
    def _trim(cls, value: str) -> str:
        return " ".join(value.split())


class ConfigureE911Request(BaseModel):
    full_name: str = PydanticField(min_length=1, max_length=100)
    street_number: str = PydanticField(min_length=1, max_length=20)
    street_name: str = PydanticField(min_length=1, max_length=100)
    city: str = PydanticField(min_length=1, max_length=60)
    state: str = PydanticField(pattern=r"^[A-Za-z]{2}$")
    zip_code: str = PydanticField(pattern=r"^[0-9][0-9-]{2,9}$")
    email: EmailStr = PydanticField(max_length=254)
    # The kind of unit (apartment, suite, building...). The provider's types
    # are all unit types, so a house has none: empty unless there is a unit.
    address_type: str = PydanticField(default="", max_length=30)
    # Apartment, suite or unit number; empty when the address has none.
    address_number: str = PydanticField(default="", max_length=20)
    country: str = PydanticField(default="US", pattern=r"^[A-Za-z]{2}$")
    language: str = PydanticField(default="EN", pattern=r"^[A-Za-z]{2}$")

    def provider_params(self, *, replacing: bool = False) -> dict[str, str]:
        """The address as provider parameters.

        An address with no unit number has no unit type either: a house is
        not filed as an apartment. Both are left out when the address is the
        phone's first, and sent as empty strings when ``replacing`` an address
        already on file, so a unit on file is cleared rather than kept.

        Checked against the provider on 2026-12-06: validation and an update
        both accept an address with no unit type, and the update leaves the
        type on file blank. Clearing a unit *number* this way was accepted
        but not observed (the test address had none).
        """
        params: dict[str, str] = {k: str(v) for k, v in self.model_dump().items()}
        if not params["address_number"].strip():
            for field in ("address_number", "address_type"):
                if replacing:
                    params[field] = ""
                else:
                    del params[field]
        elif not params["address_type"].strip():
            del params["address_type"]
        return params


class SkipE911Request(BaseModel):
    acknowledged: bool


# --- Response Models ---


class WizardStatusResponse(BaseModel):
    session_id: str
    path: WizardPath
    current_step: WizardStep
    phone_id: str | None = None
    step_data: dict
    account_connected: bool
    account_username: str | None = None
    existing_phones: list[str]


class ServerIPResponse(BaseModel):
    ip: str


class AccountConnectionResponse(BaseModel):
    connected: bool
    balance: str
    low_balance_warning: bool
    server_ip: str


class LocationOption(BaseModel):
    value: str
    label: str


class LocationsResponse(BaseModel):
    country: str
    locations: list[LocationOption]


class RateCenterOption(BaseModel):
    value: str
    label: str


class RateCentersResponse(BaseModel):
    rate_centers: list[RateCenterOption]


class AvailableNumber(BaseModel):
    did: str
    display_number: str
    rate_center: str
    per_minute_monthly: str
    per_minute_rate: str
    flat_monthly: str
    flat_rate: str
    setup_fee: str
    sms_capable: bool


class AvailableNumbersResponse(BaseModel):
    numbers: list[AvailableNumber]
    total: int


class PurchaseNumberResponse(BaseModel):
    did: str
    display_number: str
    monthly_cost: str
    billing_type: BillingType
    phone_id: str
    # True when an earlier order in this wizard session, whose confirmation
    # was lost, turned out to have bought its number: that number was recorded
    # (and is the ``did`` above) instead of buying the one just requested.
    adopted_earlier_order: bool = False


class NumberOrderState(StrEnum):
    NONE = "none"  # no order is waiting: none was placed, or it did not go through
    CONFIRMING = "confirming"  # placed, and not seen at the provider yet
    BOUGHT = "bought"


class NumberOrderResponse(BaseModel):
    state: NumberOrderState


class ServerOption(BaseModel):
    hostname: str
    name: str
    pop: str
    country: str
    recommended: bool


class ServersResponse(BaseModel):
    servers: list[ServerOption]
    default_server: str


class SubAccountResponse(BaseModel):
    # All ``None`` where the deployment manages line credentials
    # (``app.line_credentials``).
    sub_account_name: str | None
    sip_username: str | None
    sip_password: str | None
    pop_server: str | None


class ATAConfigResponse(BaseModel):
    primary_sip_server: str
    sip_user_id: str
    authenticate_id: str
    authenticate_password: str
    nat_traversal: str
    stun_server: str
    use_random_sip_port: bool
    use_random_rtp_port: bool


class PhoneSettingsNotAvailableError(Exception):
    """The phone has no stored adapter settings (a line not set up here)."""


class RenamePhoneRequest(BaseModel):
    """A new name for a phone. Blank clears it."""

    friendly_name: str = PydanticField(max_length=60)

    @field_validator("friendly_name")
    @classmethod
    def _trim(cls, value: str) -> str:
        return " ".join(value.split())


class E911AddressType(BaseModel):
    code: str
    label: str


class E911AddressTypesResponse(BaseModel):
    address_types: list[E911AddressType]


class E911Address(BaseModel):
    """The 911 address on file for a phone, as the provider holds it. It is
    read from the provider when asked for and never stored here."""

    full_name: str
    street_number: str
    street_name: str
    # Apartment, suite or unit; empty when the address has none.
    address_number: str = ""
    address_type: str = ""
    city: str
    state: str
    zip_code: str
    country: str = ""
    # The contact email the household gave with the address. Returned only to
    # the household that owns the phone, so a change does not replace it.
    email: str = ""


class E911StatusResponse(BaseModel):
    """Whether a phone has a 911 address, and the address when it does."""

    configured: bool
    address: E911Address | None = None


class E911ConfigResponse(BaseModel):
    configured: bool
    did: str
    address_summary: str


class RegistrationStatusResponse(BaseModel):
    registered: bool
    server: str | None = None
    register_ip: str | None = None


class WizardCompleteResponse(BaseModel):
    phone_id: str
    did: str
    display_number: str
    friendly_name: str
    # ``None`` where the deployment manages line credentials.
    pop_server: str | None
    e911_configured: bool
    status: PhoneStatus


# --- Service Exceptions ---


class AccountNotConnectedError(Exception):
    def __init__(self) -> None:
        super().__init__(
            "VoIP.ms account not connected. Complete the account connection step first."
        )


class PhoneNotOwnedError(Exception):
    """A provider identifier (DID or sub-account) is not owned by the account.

    Mapped to a 404 by the app-level handler — never 403, which would confirm
    the identifier exists in another tenant. The message deliberately omits the
    identifier so it cannot leak through logs or responses.
    """

    def __init__(self, identifier: str = "") -> None:
        super().__init__("Phone not found")
        self.identifier = identifier


class NoActiveSessionError(Exception):
    def __init__(self) -> None:
        super().__init__("No active setup wizard session.")


class InsufficientBalanceError(Exception):
    def __init__(self, balance: str, required: str) -> None:
        self.balance = balance
        self.required = required
        super().__init__(f"Insufficient balance: ${balance} (need ${required})")


class WizardNotCancellableError(Exception):
    def __init__(self) -> None:
        super().__init__(
            "Cannot cancel wizard after a phone number has been purchased."
        )


class DIDNotAvailableError(Exception):
    def __init__(self) -> None:
        super().__init__("That number is no longer available.")


class SubAccountUsernameTakenError(Exception):
    """The requested sub-account username is already in use on the provider.

    Raised by the provider repository so the service can retry with a fresh name.
    """


class InvalidCredentialsError(Exception):
    """The provider rejected the API credentials (maps to 401)."""


class IpNotWhitelistedError(Exception):
    """The server's IP is not whitelisted with the provider (maps to 502)."""


class E911NotActivatableError(Exception):
    """The provider could not activate E911 for the address (maps to 422)."""


class SubAccountCreateResult(BaseModel):
    """Provider-agnostic result of creating a sub-account."""

    id: str
    account: str


class ProvisionedDID(BaseModel):
    """A number found on the provider account by reading provider state.

    ``routed_sub_account`` is the sub-account the number routes to directly
    (``None`` when it routes elsewhere, e.g. a time condition) — the input the
    shared-tenancy scope check needs.
    """

    did: str
    routed_sub_account: str | None = None


class DIDOrderResult(BaseModel):
    """Outcome of a number order that did not fail.

    ``read_back`` is ``None`` when the provider acknowledged the order; it is
    set when the acknowledgement was lost and the purchase was confirmed by
    reading provider state, so the service must check it may adopt the number.
    """

    read_back: ProvisionedDID | None = None


class E911AddressRejectedError(E911NotActivatableError):
    """The provider looked at the address and did not accept it as a 911
    location (→ 422). Never raised for a provider that failed to answer."""


class CallerIdUnconfirmedError(Exception):
    """The phone's calls may not show its number yet, so setup can't finish.
    Trying again is safe."""

    def __init__(self) -> None:
        super().__init__(
            "We couldn't confirm that calls from this phone show its number. "
            "Please try again."
        )


class E911SaveUnconfirmedError(Exception):
    """A 911 address was sent to the provider but whether it was saved is not
    known (→ 504). The address on file may be the old one or the new one."""


class E911ProvisioningError(Exception):
    def __init__(self, message: str = "") -> None:
        self.message = message
        super().__init__(message or "E911 provisioning failed.")


class WizardStateError(Exception):
    """Raised when a wizard operation is attempted out of order."""
