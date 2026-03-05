import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel
from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel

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


class SnapshotReport(BaseModel):
    """Full snapshot data + anomaly flags."""

    id: str
    created_at: datetime
    status: SnapshotStatus
    did: str
    sub_account: str
    snapshot_data: dict[str, Any]
    raw_data: dict[str, Any]
    anomalies: list[AnomalyFlag]
    collection_errors: dict[str, str]
    error: str | None = None
