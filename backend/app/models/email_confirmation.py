"""Email confirmation: proving a person receives mail at their address.

Only a confirmed address is ever sent a password-reset link. Tokens are
``app.models.account_token.AccountToken`` rows with purpose
``email_confirmation``.
"""

from datetime import timedelta

from pydantic import BaseModel, ConfigDict
from pydantic import Field as PydanticField

CONFIRMATION_TTL = timedelta(hours=24)


class ConfirmEmailRequest(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    token: str = PydanticField(min_length=1, max_length=256)


class InvalidConfirmationTokenError(Exception):
    """The link is unknown, used or expired (never says which)."""

    def __init__(self) -> None:
        super().__init__("Invalid or expired confirmation link")


class EmailAlreadyConfirmedError(Exception):
    def __init__(self) -> None:
        super().__init__("Email address already confirmed")


class EmailConfirmationUnavailableError(Exception):
    """No email sender is available on this deployment."""

    def __init__(self) -> None:
        super().__init__("Email confirmation is not available")


class ConfirmationRateLimitedError(Exception):
    def __init__(self) -> None:
        super().__init__("Too many confirmation emails")
