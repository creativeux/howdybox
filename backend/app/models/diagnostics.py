from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field

from app.models.parental_controls import AfterHoursAction, ScheduleType


def _coerce_str(v: object) -> str:
    """Accept floats/ints from VoIP.ms and coerce to str."""
    return str(v)


# --- Raw API response models (Client layer) ---


class VoipMsRegistrationEntry(BaseModel):
    """Single registration entry from getRegistrationStatus."""

    server_name: str = ""
    server_ip: str = ""
    server_pop: str = ""
    register_ip: str = ""
    register_port: str = ""
    register_next: str = ""
    register_expiry: str = ""
    register_transport: str = ""
    register_useragent: str = ""


class VoipMsRegistrationStatusResponse(BaseModel):
    """Raw VoIP.ms API response for getRegistrationStatus."""

    status: str
    registered: str  # "yes" or "no"
    registrations: list[VoipMsRegistrationEntry] = []


class VoipMsServerInfo(BaseModel):
    """Single server entry from getServersInfo."""

    server_name: str = ""
    server_shortname: str = ""
    server_hostname: str = ""
    server_ip: str = ""
    server_country: str = ""
    server_pop: str = ""
    server_recommended: str = ""


class VoipMsServersInfoResponse(BaseModel):
    """Raw VoIP.ms API response for getServersInfo."""

    status: str
    servers: list[VoipMsServerInfo] = []


class VoipMsSubAccount(BaseModel):
    """Single sub-account from getSubAccounts."""

    model_config = {"extra": "allow"}

    id: str = ""
    account: str = ""
    username: str = ""
    description: str = ""
    protocol: str = ""
    device_type: str = ""
    pop_restriction: str = ""
    enable_pop_restriction: str = ""
    nat: str = ""
    allowed_codecs: str = ""
    max_expiry: str = ""
    internal_dialtime: str = ""
    callerid_number: str = ""


class VoipMsSubAccountsResponse(BaseModel):
    """Raw VoIP.ms API response for getSubAccounts."""

    status: str
    accounts: list[VoipMsSubAccount] = []


class VoipMsDIDInfo(BaseModel):
    """Single DID from getDIDsInfo."""

    did: str = ""
    routing: str = ""
    pop: str = ""
    description: str = ""
    failover_busy: str = ""
    failover_unreachable: str = ""
    failover_noanswer: str = ""
    dialtime: str = ""


class VoipMsDIDsInfoResponse(BaseModel):
    """Raw VoIP.ms API response for getDIDsInfo."""

    status: str
    dids: list[VoipMsDIDInfo] = []


# --- Additional raw API response models for snapshot ---


CoercedStr = Annotated[str, BeforeValidator(_coerce_str)]


class VoipMsBalanceDetail(BaseModel):
    """Balance detail from getBalance with advanced=true."""

    current_balance: CoercedStr
    spent_total: CoercedStr
    calls_total: int
    time_total: CoercedStr
    spent_today: CoercedStr
    calls_today: int
    time_today: CoercedStr


class VoipMsBalanceAdvancedResponse(BaseModel):
    """Raw VoIP.ms API response for getBalance(advanced=true)."""

    status: str
    balance: VoipMsBalanceDetail


class VoipMsCallerIDFilter(BaseModel):
    """Single caller ID filter entry."""

    filtering: str = ""
    callerid: str = ""
    did: str = ""
    routing: str = ""
    failover_unreachable: str = ""
    failover_busy: str = ""
    failover_noanswer: str = ""
    note: str = ""


class VoipMsCallerIDFilteringResponse(BaseModel):
    """Raw VoIP.ms API response for getCallerIDFiltering."""

    status: str
    filtering: list[VoipMsCallerIDFilter] = []


class VoipMsTimeCondition(BaseModel):
    """Single time condition entry."""

    timecondition: str = ""
    name: str = ""
    routing_match: str = ""
    routing_nomatch: str = ""
    starthour: str = ""
    startminute: str = ""
    endhour: str = ""
    endminute: str = ""
    weekdaystart: str = ""
    weekdayend: str = ""


class VoipMsTimeConditionsResponse(BaseModel):
    """Raw VoIP.ms API response for getTimeConditions.

    VoIP.ms returns the key as singular ``timecondition``; the alias
    lets Pydantic accept both spellings.
    """

    model_config = {"populate_by_name": True}

    status: str
    timeconditions: list[VoipMsTimeCondition] = Field(default=[], alias="timecondition")


class VoipMsVoicemail(BaseModel):
    """Single voicemail box."""

    mailbox: str = ""
    name: str = ""
    password: str = Field(default="", exclude=True)
    email: str = ""
    attach_message: str = ""
    say_time: str = ""
    timezone: str = ""
    play_instructions: str = ""


class VoipMsVoicemailsResponse(BaseModel):
    """Raw VoIP.ms API response for getVoicemails."""

    status: str
    voicemails: list[VoipMsVoicemail] = []


class VoipMsRingGroup(BaseModel):
    """Single ring group."""

    ringgroup: str = ""
    name: str = ""
    members: str = ""
    voicemail: str = ""


class VoipMsRingGroupsResponse(BaseModel):
    """Raw VoIP.ms API response for getRingGroups."""

    status: str
    ring_groups: list[VoipMsRingGroup] = []


class VoipMsIVR(BaseModel):
    """Single IVR."""

    ivr: str = ""
    name: str = ""
    recording: str = ""
    timeout: str = ""


class VoipMsIVRsResponse(BaseModel):
    """Raw VoIP.ms API response for getIVRs."""

    status: str
    ivrs: list[VoipMsIVR] = []


class VoipMsForwarding(BaseModel):
    """Single forwarding entry."""

    forwarding: str = ""
    phone_number: str = ""
    callerid_override: str = ""
    description: str = ""


class VoipMsForwardingsResponse(BaseModel):
    """Raw VoIP.ms API response for getForwardings."""

    status: str
    forwardings: list[VoipMsForwarding] = []


class VoipMsCallHunting(BaseModel):
    """Single call hunting entry."""

    callhunting: str = ""
    name: str = ""
    members: str = ""


class VoipMsCallHuntingsResponse(BaseModel):
    """Raw VoIP.ms API response for getCallHuntings."""

    status: str
    callhuntings: list[VoipMsCallHunting] = []


class VoipMsQueue(BaseModel):
    """Single queue entry."""

    queue: str = ""
    name: str = ""
    members: str = ""


class VoipMsQueuesResponse(BaseModel):
    """Raw VoIP.ms API response for getQueues."""

    status: str
    queues: list[VoipMsQueue] = []


class VoipMsDISA(BaseModel):
    """Single DISA entry."""

    disa: str = ""
    name: str = ""
    pin: str = Field(default="", exclude=True)


class VoipMsDISAsResponse(BaseModel):
    """Raw VoIP.ms API response for getDISAs."""

    status: str
    disas: list[VoipMsDISA] = []


class VoipMsSIPURI(BaseModel):
    """Single SIP URI entry."""

    sipuri: str = ""
    uri: str = ""


class VoipMsSIPURIsResponse(BaseModel):
    """Raw VoIP.ms API response for getSIPURIs."""

    status: str
    sipuris: list[VoipMsSIPURI] = []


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


class LineDiagnostics(BaseModel):
    """Provider-derived diagnostics for a line, already translated to HowdyBox
    domain models by a diagnostics repository.

    Holds everything in ``DiagnosticsResponse`` *except* the DB-sourced parental
    controls summary and the ``checked_at`` stamp, which the service adds.
    """

    sip_registrations: list[SipRegistration] = []
    sub_account: SubAccountStatus | None = None
    did_routing: DIDRoutingInfo | None = None


class DiagnosticsResponse(BaseModel):
    """API response for GET /api/diagnostics."""

    sip_registrations: list[SipRegistration] = []
    sub_account: SubAccountStatus | None = None
    did_routing: DIDRoutingInfo | None = None
    parental_controls: ParentalControlsSummary | None = None
    checked_at: datetime
