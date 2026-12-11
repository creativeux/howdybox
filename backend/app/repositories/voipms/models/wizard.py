"""Raw VoIP.ms API response models for wizard-related endpoints."""

from pydantic import BaseModel, field_validator

# --- Account/Auth ---


class VoipMsIPResponse(BaseModel):
    status: str
    ip: str


# --- Locations ---


class VoipMsState(BaseModel):
    state: str  # e.g., "CO"
    description: str  # e.g., "COLORADO"


class VoipMsStatesResponse(BaseModel):
    status: str
    states: list[VoipMsState]


class VoipMsProvince(BaseModel):
    province: str  # e.g., "AB"
    description: str  # e.g., "ALBERTA"


class VoipMsProvincesResponse(BaseModel):
    status: str
    provinces: list[VoipMsProvince]


class VoipMsRateCenter(BaseModel):
    ratecenter: str  # e.g., "DENVER"
    available: str  # "yes"/"no"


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
    sms: str | int  # "yes"/"no" or 1/0


class VoipMsAvailableDIDsResponse(BaseModel):
    status: str
    # VoIP.ms leaves the key out when nothing is for sale (seen 2026-12-10).
    dids: list[VoipMsAvailableDID] = []


# --- DID Ordering ---


class VoipMsOrderDIDResponse(BaseModel):
    status: str
    did: str = ""
    order_id: str | None = None


# --- Sub-Account Creation ---


class VoipMsCreateSubAccountResponse(BaseModel):
    status: str
    id: str  # Sub-account numeric ID (API returns int, coerced to str)
    account: str  # e.g., "123456_kids-phone"

    @field_validator("id", mode="before")
    @classmethod
    def coerce_id_to_str(cls, v: object) -> str:
        return str(v)


# --- E911 ---


class VoipMsE911AddressType(BaseModel):
    value: str
    description: str


class VoipMsE911AddressTypesResponse(BaseModel):
    status: str
    types: list[VoipMsE911AddressType]


class VoipMsE911ValidateResponse(BaseModel):
    status: str


class VoipMsE911ProvisionResponse(BaseModel):
    status: str


class VoipMsE911Info(BaseModel):
    """One address record from e911Info (shape observed 2026-12-06)."""

    did: str = ""
    full_name: str = ""
    street_number: str = ""
    street_name: str = ""
    address_type: str = ""
    address_number: str = ""
    city: str = ""
    state: str = ""
    zip_code: str = ""
    country: str = ""
    language: str = ""
    email: str = ""
    other_info: str = ""


class VoipMsE911InfoResponse(BaseModel):
    status: str
    info: list[VoipMsE911Info] = []
