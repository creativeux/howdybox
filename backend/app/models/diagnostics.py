from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel

# --- Raw API response models (Client layer) ---


class VoipMsRegistrationEntry(BaseModel):
    """Single registration entry from getRegistrationStatus."""

    server_name: str = ""
    server_ip: str = ""
    register_ip: str = ""
    register_port: str = ""
    register_next: str = ""
    register_expiry: str = ""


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


class VoipMsServersInfoResponse(BaseModel):
    """Raw VoIP.ms API response for getServersInfo."""

    status: str
    servers: list[VoipMsServerInfo] = []


class VoipMsSubAccount(BaseModel):
    """Single sub-account from getSubAccounts."""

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


# --- Domain models (Service/API layer) ---


class RegistrationStatus(StrEnum):
    REGISTERED = "registered"
    NOT_REGISTERED = "not_registered"
    UNKNOWN = "unknown"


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
    routes_to_sub_account: bool
    pop_server: str | None = None
    failover_busy: str = ""
    failover_unreachable: str = ""
    failover_noanswer: str = ""
    dialtime: str = ""


class DiagnosticsResponse(BaseModel):
    """API response for GET /api/diagnostics."""

    sip_registrations: list[SipRegistration] = []
    sub_account: SubAccountStatus | None = None
    did_routing: DIDRoutingInfo | None = None
    checked_at: datetime
