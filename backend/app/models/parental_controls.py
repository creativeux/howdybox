import re
import uuid
from datetime import UTC, datetime, time
from enum import StrEnum

from pydantic import BaseModel, field_validator, model_validator
from sqlalchemy import Column, UniqueConstraint, event
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapper
from sqlmodel import Field, SQLModel
from sqlmodel.sql.sqltypes import AutoString

# --- Enums ---


class AfterHoursAction(StrEnum):
    VOICEMAIL = "voicemail"
    BUSY = "busy"


class ScheduleType(StrEnum):
    WEEKDAY = "weekday"
    WEEKEND = "weekend"


# The days each schedule type covers, as day indexes (0=Mon .. 6=Sun). An
# overnight window starts on these days and ends on the morning after each.
SCHEDULE_DAYS: dict[ScheduleType, tuple[int, int]] = {
    ScheduleType.WEEKDAY: (0, 4),
    ScheduleType.WEEKEND: (5, 6),
}


# --- Database Models (SQLModel — Source of Truth) ---


class ParentalControls(SQLModel, table=True):
    """Per-DID parental controls state."""

    __tablename__ = "parental_controls"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    # Owning household. Indexed column, not an FK (mirrors ``phone`` and
    # ``provider_account``); every query filters on it (WS1 tenancy).
    account_id: uuid.UUID = Field(index=True)
    did: str = Field(unique=True, index=True)
    # The VoIP.ms sub-account *name* (``account`` field, e.g. "100000_kid"),
    # despite the column name.
    sub_account_id: str
    voicemail_id: str
    enabled: bool = Field(default=False)
    lock_international: bool = Field(default=True)
    after_hours_action: AfterHoursAction = Field(
        default=AfterHoursAction.VOICEMAIL, sa_type=AutoString()
    )
    allow_all_callers: bool = Field(default=False)
    # IANA timezone of the phone's physical location. Schedule windows are
    # stored as naive local times in this zone and converted to VoIP.ms's
    # reference clock (US Eastern) before pushing time conditions. See
    # app/repositories/voipms/reference_clock.py and CD-006.
    timezone: str = Field(default="America/New_York")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AllowedContact(SQLModel, table=True):
    """A phone number approved to reach this DID."""

    __tablename__ = "allowed_contact"
    __table_args__ = (
        UniqueConstraint("did", "phone_number", name="uq_contact_did_phone"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(index=True)
    did: str = Field(index=True)
    phone_number: str
    display_name: str
    # Emergency contacts ring any hour (bypass the schedule); regular allowed
    # contacts are subject to operating hours. See app/services/parental_controls.
    emergency: bool = Field(default=False)
    # Opaque provider handle for this contact's allow rule (VoIP.ms: the
    # CallerID-filter id). See "provider_ref columns" below for the storage.
    provider_ref: str = Field(
        default="",
        sa_column=Column("voipms_filtering_id", AutoString(), nullable=False),
    )
    provider_ref_copy: str = Field(
        default="",
        sa_column=Column(
            "provider_ref", AutoString(), nullable=False, server_default=""
        ),
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PhoneSchedule(SQLModel, table=True):
    """Active hours schedule for a DID."""

    __tablename__ = "phone_schedule"
    __table_args__ = (
        UniqueConstraint("did", "schedule_type", name="uq_schedule_did_type"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(index=True)
    did: str = Field(index=True)
    schedule_type: ScheduleType
    active_start: time
    active_end: time
    # Opaque provider handle for this window (VoIP.ms: the time-condition id).
    # See "provider_ref columns" below for the storage.
    provider_ref: str = Field(
        default="",
        sa_column=Column("voipms_tc_id", AutoString(), nullable=False),
    )
    provider_ref_copy: str = Field(
        default="",
        sa_column=Column(
            "provider_ref", AutoString(), nullable=False, server_default=""
        ),
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# --- provider_ref columns (WS8a expand/contract rename) ----------------------
#
# ``voipms_filtering_id`` / ``voipms_tc_id`` are being renamed ``provider_ref``.
# The hosted deployment migrates (Railway ``preDeployCommand``) while the
# previous release still serves, so the rename is split over three releases
# instead of one ``ALTER ... RENAME`` that the old code could not run against:
#
# 1. expand (this release, revision p6q7r8s9t0u1): add ``provider_ref``, copy.
#    Code reads and writes the attribute ``provider_ref``, still stored in the
#    legacy column (the one the previous release writes during the deploy
#    window), and mirrors every write into the new column below.
# 2. switch (next release): re-copy legacy → ``provider_ref`` in its migration;
#    the attribute maps to the ``provider_ref`` column, and a listener mirrors
#    every write back into the legacy column, because the expand release still
#    serves (and reads the legacy column) during the switch deploy window.
# 3. contract (the release after): stop mirroring; drop the legacy columns.
#
# The listener fires on ORM flushes only. Never write these tables with a Core
# ``update()``/bulk statement during the rename, or the copies diverge.
#
# ``provider_ref_copy`` is written only by the listener below; never read it.


def _mirror_provider_ref(
    mapper: Mapper[AllowedContact | PhoneSchedule],
    connection: Connection,
    target: AllowedContact | PhoneSchedule,
) -> None:
    target.provider_ref_copy = target.provider_ref


for _model in (AllowedContact, PhoneSchedule):
    event.listen(_model, "before_insert", _mirror_provider_ref)
    event.listen(_model, "before_update", _mirror_provider_ref)

# --- Account-Level Option Schemas ---


class DIDOption(BaseModel):
    """A phone number the household can manage."""

    did: str
    # The provider's own note for the number.
    description: str
    # The name the household gave the phone; empty until it gives one.
    friendly_name: str = ""
    # Whether a 911 address is on file. ``None`` when this app cannot tell
    # (a line that was not set up here).
    e911_configured: bool | None = None
    # When setup finished; ``None`` for a line that was not set up here.
    activated_at: datetime | None = None


class ProviderLine(BaseModel):
    """A DID listed by the account's own provider credentials (domain model,
    not an API response). ``sub_account`` is the routed sub-account name when
    the provider routing names one, else empty."""

    did: str
    description: str
    sub_account: str = ""


class VoicemailOption(BaseModel):
    """A voicemail box available in the VoIP.ms account."""

    mailbox: str
    name: str


# --- API Request Schemas ---


class EnableControlsRequest(BaseModel):
    """Request body for POST /controls/enable."""

    voicemail_id: str | None = None
    # Where the phone is, as the browser reports it. Used only when controls
    # are first set up, and only if it is a supported timezone; otherwise the
    # phone starts on the default (Eastern) and can be changed in settings.
    timezone: str | None = None


class AddContactRequest(BaseModel):
    """Request body for POST /contacts."""

    phone_number: str = Field(min_length=1)
    display_name: str = Field(min_length=1, max_length=100)
    emergency: bool = False

    @field_validator("phone_number", "display_name", mode="before")
    @classmethod
    def _strip_whitespace(cls, v: str) -> str:
        if isinstance(v, str):
            return v.strip()
        return v


class SetContactEmergencyRequest(BaseModel):
    """Request body for PUT /contacts/{id}/emergency."""

    emergency: bool


class SetTimezoneRequest(BaseModel):
    """Request body for PUT /timezone."""

    timezone: str = Field(min_length=1)


class ScheduleInput(BaseModel):
    """Single schedule entry in set-schedule request."""

    schedule_type: ScheduleType
    active_start: str  # HH:MM
    active_end: str  # HH:MM

    @field_validator("active_start", "active_end")
    @classmethod
    def _validate_time_format(cls, v: str) -> str:
        if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", v):
            msg = "Time must be in HH:MM format (00:00-23:59)"
            raise ValueError(msg)
        return v

    @model_validator(mode="after")
    def _validate_start_differs_from_end(self) -> "ScheduleInput":
        # An end at or before the start is an overnight window: it rings from
        # the start on each scheduled day until the end the next morning
        # (e.g. 19:00-07:00). Only an empty window is refused.
        if self.active_start == self.active_end:
            msg = "Active hours start and end must differ"
            raise ValueError(msg)
        return self


class SetSchedulesRequest(BaseModel):
    """Request body for PUT /schedule."""

    schedules: list[ScheduleInput]


class SetAfterHoursActionRequest(BaseModel):
    """Request body for PUT /controls/after-hours."""

    after_hours_action: AfterHoursAction


class SetAllowAllCallersRequest(BaseModel):
    """Request body for PUT /controls/allow-all."""

    allow_all_callers: bool


class SetLockInternationalRequest(BaseModel):
    """Request body for PUT /controls/lock-international."""

    lock_international: bool


# --- API Response Schemas ---


class ContactResponse(BaseModel):
    """Single allowed contact for API responses."""

    id: str
    phone_number: str
    display_name: str
    emergency: bool
    created_at: str


class ScheduleResponse(BaseModel):
    """Schedule for API responses."""

    schedule_type: ScheduleType
    active_start: str  # HH:MM
    active_end: str  # HH:MM


class ControlsStatusResponse(BaseModel):
    """Full parental controls status for a DID."""

    did: str
    enabled: bool
    lock_international: bool
    voicemail_id: str
    after_hours_action: AfterHoursAction
    allow_all_callers: bool
    timezone: str
    contacts: list[ContactResponse]
    schedules: list[ScheduleResponse]


class TimezoneOption(BaseModel):
    """A selectable phone-line timezone (IANA id + display label)."""

    id: str
    label: str


# Curated North-American timezones (VoIP.ms serves US/Canada). Each id is an
# IANA zone; conversion to VoIP.ms's US Eastern clock is handled at push time.
SUPPORTED_TIMEZONES: list[TimezoneOption] = [
    TimezoneOption(id="America/New_York", label="Eastern (New York)"),
    TimezoneOption(id="America/Chicago", label="Central (Chicago)"),
    TimezoneOption(id="America/Denver", label="Mountain (Denver)"),
    TimezoneOption(id="America/Phoenix", label="Mountain - no DST (Phoenix)"),
    TimezoneOption(id="America/Los_Angeles", label="Pacific (Los Angeles)"),
    TimezoneOption(id="America/Anchorage", label="Alaska (Anchorage)"),
    TimezoneOption(id="Pacific/Honolulu", label="Hawaii (Honolulu)"),
    TimezoneOption(id="America/Toronto", label="Eastern - Canada (Toronto)"),
    TimezoneOption(id="America/Winnipeg", label="Central - Canada (Winnipeg)"),
    TimezoneOption(id="America/Edmonton", label="Mountain - Canada (Edmonton)"),
    TimezoneOption(id="America/Vancouver", label="Pacific - Canada (Vancouver)"),
    TimezoneOption(id="America/Halifax", label="Atlantic (Halifax)"),
    TimezoneOption(id="America/St_Johns", label="Newfoundland (St. John's)"),
]

SUPPORTED_TIMEZONE_IDS: frozenset[str] = frozenset(tz.id for tz in SUPPORTED_TIMEZONES)


class ContactListResponse(BaseModel):
    """API response for GET /contacts."""

    contacts: list[ContactResponse]
    total: int


# --- Utilities ---


# A contact is matched against the caller id of incoming calls, which carries
# the area code and number (10 digits) and at most an E.164 number (15).
CONTACT_NUMBER_MIN_DIGITS = 10
CONTACT_NUMBER_MAX_DIGITS = 15


def normalize_phone_number(raw: str) -> str:
    """Strip all non-digit characters and check the length.

    Raises ValueError (its message is shown to the person) when there are no
    digits, fewer than 10 (no area code) or more than 15 (longer than any
    caller id, so the contact could never match a call).
    """
    digits = re.sub(r"\D", "", raw)
    if not digits:
        raise ValueError("Phone number must contain at least one digit")
    if len(digits) < CONTACT_NUMBER_MIN_DIGITS:
        raise ValueError("That number looks too short. Include the area code.")
    if len(digits) > CONTACT_NUMBER_MAX_DIGITS:
        raise ValueError("That number looks too long. Check it and try again.")
    return digits


# --- Service Exceptions ---


class NotConfiguredError(Exception):
    """Parental controls not configured for a DID."""

    def __init__(self, did: str):
        self.did = did
        super().__init__("Parental controls not configured for this phone")


class DuplicateContactError(Exception):
    """Contact phone number already in allowlist."""

    def __init__(self) -> None:
        super().__init__("This phone number is already in the allowlist")


class AlreadyEnabledError(Exception):
    """Controls are already enabled."""

    def __init__(self) -> None:
        super().__init__("Parental controls are already enabled for this phone")


class AlreadyDisabledError(Exception):
    """Controls are already disabled."""

    def __init__(self) -> None:
        super().__init__("Parental controls are already disabled for this phone")


class MultipleVoicemailsError(Exception):
    """Multiple voicemails exist, need to pick one."""

    def __init__(self, voicemails: list[VoicemailOption]) -> None:
        self.voicemails = voicemails
        super().__init__(
            "Multiple voicemail boxes found. Please specify a voicemail_id."
        )


class UnknownVoicemailError(Exception):
    """A requested voicemail box is not one of the household's own boxes.

    Raised identically for a box that does not exist and for one that belongs
    to someone else (no existence oracle under shared provider tenancy)."""

    def __init__(self) -> None:
        super().__init__("Voicemail box not found")
