from pydantic import BaseModel


class RemediationResult(BaseModel):
    action: str
    success: bool
    previous_value: str
    new_value: str
    detail: str


class RegistrationIntervalStatus(BaseModel):
    current_value: str
    needs_fix: bool


class MaxExpiryOutcome(BaseModel):
    """Result of a max_expiry write command — internal domain model the service
    maps to a ``RemediationResult``. Not an API response shape."""

    previous: str
    changed: bool
    verified: bool
    actual: str
