import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, field_validator
from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel

from app.repositories.voipms.models.cdr import VoipMsCDREntry
from app.repositories.voipms.models.diagnostics import (
    VoipMsBalanceDetail,
    VoipMsCallerIDFilter,
    VoipMsCallHunting,
    VoipMsDIDInfo,
    VoipMsDISA,
    VoipMsForwarding,
    VoipMsIVR,
    VoipMsQueue,
    VoipMsRegistrationEntry,
    VoipMsRingGroup,
    VoipMsServerInfo,
    VoipMsSIPURI,
    VoipMsSubAccount,
    VoipMsTimeCondition,
    VoipMsVoicemail,
)

# --- Enums ---


class SnapshotStatus(StrEnum):
    PENDING = "pending"
    COLLECTING = "collecting"
    COMPLETE = "complete"
    FAILED = "failed"


class SnapshotPhase(StrEnum):
    DID_CONFIG = "did_config"
    CALL_RECORDS = "call_records"
    ACCOUNT_HEALTH = "account_health"
    ROUTING_CONFIG = "routing_config"


class AnomalySeverity(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


# --- Database Table ---


class DiagnosticSnapshot(SQLModel, table=True):
    """Persistent snapshot record."""

    __tablename__ = "diagnostic_snapshots"

    id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        primary_key=True,
    )
    account_id: uuid.UUID | None = Field(default=None, foreign_key="account.id")
    user_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status: str = Field(default=SnapshotStatus.PENDING)
    did: str = ""
    sub_account: str = ""

    snapshot_data: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    raw_data: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    anomaly_flags: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON)
    )
    collection_errors: dict[str, str] = Field(
        default_factory=dict, sa_column=Column(JSON)
    )
    error: str | None = None


# --- Typed snapshot data ---


class SnapshotRegistration(BaseModel):
    """Registration section within snapshot data."""

    registered: str = ""
    registrations: list[VoipMsRegistrationEntry] = []


class SnapshotData(BaseModel):
    """Typed representation of processed snapshot data.

    All fields are optional with defaults since any section can fail
    during collection.
    """

    did_config: VoipMsDIDInfo | None = None
    dids: list[VoipMsDIDInfo] = []
    sub_account_config: VoipMsSubAccount | None = None
    sub_accounts: list[VoipMsSubAccount] = []
    registration: SnapshotRegistration | None = None
    registrations: list[VoipMsRegistrationEntry] = []
    server_info: list[VoipMsServerInfo] = []
    cdr_inbound: list[VoipMsCDREntry] = []
    cdr_all: list[VoipMsCDREntry] = []
    balance: VoipMsBalanceDetail | None = None
    caller_id_filters: list[VoipMsCallerIDFilter] = []
    time_conditions: list[VoipMsTimeCondition] = []
    ring_groups: list[VoipMsRingGroup] = []
    ivrs: list[VoipMsIVR] = []
    forwardings: list[VoipMsForwarding] = []
    voicemails: list[VoipMsVoicemail] = []
    call_huntings: list[VoipMsCallHunting] = []
    queues: list[VoipMsQueue] = []
    disas: list[VoipMsDISA] = []
    sip_uris: list[VoipMsSIPURI] = []


# --- API Response Models ---


class SnapshotProgress(BaseModel):
    """SSE progress event during snapshot capture."""

    phase: SnapshotPhase
    message: str
    phase_number: int
    total_phases: int


class AnomalyFlag(BaseModel):
    """A single anomaly detected in the snapshot."""

    id: str
    section: str
    severity: AnomalySeverity
    title: str
    detail: str
    actionable: bool = False


class SnapshotSummary(BaseModel):
    """Lightweight model for listing past snapshots."""

    id: str
    created_at: datetime
    status: SnapshotStatus
    did: str
    sub_account: str
    anomaly_count: int
    collection_error_count: int

    @field_validator("created_at", mode="before")
    @classmethod
    def _ensure_utc(cls, v: datetime) -> datetime:
        if isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=UTC)
        return v


class SnapshotReport(BaseModel):
    """Full snapshot data + anomaly flags."""

    id: str
    created_at: datetime
    status: SnapshotStatus
    did: str
    sub_account: str
    snapshot_data: SnapshotData
    raw_data: dict[str, Any]
    anomalies: list[AnomalyFlag]
    collection_errors: dict[str, str]
    error: str | None = None

    @field_validator("created_at", mode="before")
    @classmethod
    def _ensure_utc(cls, v: datetime) -> datetime:
        if isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=UTC)
        return v
