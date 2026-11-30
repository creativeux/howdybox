from pydantic import BaseModel, Field, model_validator


class HealthResponse(BaseModel):
    status: str
    database: str
    # Provider reachability ("reachable" / "unavailable").
    provider: str
    # Deprecated alias of ``provider`` (always equal); self-hosters' monitoring
    # may read it. Kept through the contract-anchoring release; removed in the
    # next minor.
    voipms: str = Field(json_schema_extra={"deprecated": True})

    @model_validator(mode="after")
    def _deprecated_alias_agrees(self) -> "HealthResponse":
        if self.voipms != self.provider:
            msg = "voipms must equal provider"
            raise ValueError(msg)
        return self
