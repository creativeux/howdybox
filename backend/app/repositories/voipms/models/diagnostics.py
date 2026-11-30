"""Raw VoIP.ms response shapes for diagnostics reads (client layer)."""

from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field


def _coerce_str(v: object) -> str:
    """Accept floats/ints from VoIP.ms and coerce to str."""
    return str(v)


CoercedStr = Annotated[str, BeforeValidator(_coerce_str)]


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
    """Single sub-account from getSubAccounts.

    VoIP.ms returns some of these as numbers (``max_expiry`` came back as
    ``3600`` in 2026-11), so every field is coerced to ``str``."""

    model_config = {"extra": "allow"}

    id: CoercedStr = ""
    account: CoercedStr = ""
    username: CoercedStr = ""
    description: CoercedStr = ""
    protocol: CoercedStr = ""
    device_type: CoercedStr = ""
    pop_restriction: CoercedStr = ""
    enable_pop_restriction: CoercedStr = ""
    nat: CoercedStr = ""
    allowed_codecs: CoercedStr = ""
    max_expiry: CoercedStr = ""
    internal_dialtime: CoercedStr = ""
    callerid_number: CoercedStr = ""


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
    # The reseller sub-account the number is assigned to; "0" (or absent) when
    # the number is not assigned to a reseller client.
    reseller_account: CoercedStr = ""


class VoipMsDIDsInfoResponse(BaseModel):
    """Raw VoIP.ms API response for getDIDsInfo."""

    status: str
    dids: list[VoipMsDIDInfo] = []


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
