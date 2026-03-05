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
