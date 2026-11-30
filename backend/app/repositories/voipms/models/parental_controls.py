"""Raw VoIP.ms response shapes for parental-controls writes (client layer)."""

from pydantic import BaseModel, field_validator


class VoipMsSetFilteringResponse(BaseModel):
    """Response from setCallerIDFiltering."""

    status: str
    filtering: str

    @field_validator("filtering", mode="before")
    @classmethod
    def _coerce_filtering(cls, v: object) -> str:
        return str(v)


class VoipMsSetTimeConditionResponse(BaseModel):
    """Response from setTimeCondition."""

    status: str
    timecondition: str

    @field_validator("timecondition", mode="before")
    @classmethod
    def _coerce_timecondition(cls, v: object) -> str:
        return str(v)


class VoipMsSetSubAccountResponse(BaseModel):
    """Response from setSubAccount."""

    status: str


class VoipMsCreateVoicemailResponse(BaseModel):
    """Response from createVoicemail."""

    status: str
