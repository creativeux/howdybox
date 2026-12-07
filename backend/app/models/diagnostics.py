from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel

from app.models.parental_controls import AfterHoursAction, ScheduleType

# VoIP.ms wire-response models live in app/repositories/voipms/models/.


# --- Domain models (Service/API layer) ---


class RegistrationStatus(StrEnum):
    REGISTERED = "registered"
    NOT_REGISTERED = "not_registered"
    UNKNOWN = "unknown"


class RoutingMode(StrEnum):
    DIRECT = "direct"
    TIME_CONDITIONED = "time_conditioned"
    FILTERED_ONLY = "filtered_only"
    UNREACHABLE = "unreachable"


class ScheduleSummary(BaseModel):
    """Summary of a phone schedule for diagnostics display."""

    schedule_type: ScheduleType
    active_start: str
    active_end: str


class ParentalControlsSummary(BaseModel):
    """Summary of parental controls state for diagnostics display."""

    enabled: bool
    allow_all_callers: bool
    contact_count: int
    schedules: list[ScheduleSummary]
    after_hours_action: AfterHoursAction
    in_active_window: bool = True


class SipRegistration(BaseModel):
    """Domain model for SIP registration check."""

    status: RegistrationStatus
    server_name: str | None = None
    register_ip: str | None = None


class SubAccountStatus(BaseModel):
    """Domain model for sub-account check."""

    account: str
    description: str
    is_active: bool
    pop_servers: list[str] = []
    nat: str = ""
    allowed_codecs: str = ""
    internal_dialtime: str = ""
    callerid_number: str = ""


class DIDRoutingInfo(BaseModel):
    """Domain model for DID routing check."""

    did: str
    routing_target: str
    routing_mode: RoutingMode = RoutingMode.UNREACHABLE
    routes_to_sub_account: bool
    pop_server: str | None = None
    failover_busy: str = ""
    failover_unreachable: str = ""
    failover_noanswer: str = ""
    dialtime: str = ""


class RoutingTargetKind(StrEnum):
    """What a line's provider routing points at, in HowdyBox terms. Set by the
    diagnostics repository so the service never parses a routing string."""

    SUB_ACCOUNT = "sub_account"
    TIME_CONDITION = "time_condition"
    VOICEMAIL = "voicemail"
    BUSY = "busy"
    OTHER = "other"


class LineDiagnostics(BaseModel):
    """Provider-derived diagnostics for a line, already translated to HowdyBox
    domain models by a diagnostics repository.

    Holds everything in ``DiagnosticsResponse`` *except* the DB-sourced parental
    controls summary and the ``checked_at`` stamp, which the service adds.
    """

    sip_registrations: list[SipRegistration] = []
    sub_account: SubAccountStatus | None = None
    did_routing: DIDRoutingInfo | None = None
    # Kind of ``did_routing.routing_target`` (None without DID routing).
    routing_target_kind: RoutingTargetKind | None = None


class DiagnosticsResponse(BaseModel):
    """API response for GET /api/diagnostics."""

    sip_registrations: list[SipRegistration] = []
    sub_account: SubAccountStatus | None = None
    did_routing: DIDRoutingInfo | None = None
    parental_controls: ParentalControlsSummary | None = None
    checked_at: datetime
