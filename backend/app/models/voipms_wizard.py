"""Raw VoIP.ms API response models for wizard-related endpoints."""

from pydantic import BaseModel

# --- Account/Auth ---


class VoipMsIPResponse(BaseModel):
    status: str
    ip: str


# --- Locations ---


class VoipMsState(BaseModel):
    value: str  # e.g., "CO"
    description: str  # e.g., "Colorado"


class VoipMsStatesResponse(BaseModel):
    status: str
    states: list[VoipMsState]


class VoipMsProvince(BaseModel):
    value: str
    description: str


class VoipMsProvincesResponse(BaseModel):
    status: str
    provinces: list[VoipMsProvince]


class VoipMsRateCenter(BaseModel):
    value: str
    description: str


class VoipMsRateCentersResponse(BaseModel):
    status: str
    ratecenters: list[VoipMsRateCenter]


# --- Available DIDs ---


class VoipMsAvailableDID(BaseModel):
    did: str
    ratecenter: str
    province: str | None = None
    state: str | None = None
    perminute_monthly: str
    perminute_minute: str
    perminute_setup: str
    flat_monthly: str
    flat_minute: str
    flat_setup: str
    sms: str  # "yes"/"no"


class VoipMsAvailableDIDsResponse(BaseModel):
    status: str
    dids: list[VoipMsAvailableDID]


# --- DID Ordering ---


class VoipMsOrderDIDResponse(BaseModel):
    status: str
    did: str = ""
    order_id: str | None = None


# --- Sub-Account Creation ---


class VoipMsCreateSubAccountResponse(BaseModel):
    status: str
    id: str  # Sub-account numeric ID
    account: str  # e.g., "123456_kids-phone"


# --- E911 (parameters TBD) ---


class VoipMsE911ValidateResponse(BaseModel):
    status: str


class VoipMsE911ProvisionResponse(BaseModel):
    status: str


class VoipMsE911InfoResponse(BaseModel):
    status: str
