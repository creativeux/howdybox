"""Provisioning-strategy domain types (WS3) — provider-neutral.

The strategy contract itself lives in ``app/services/provisioning.py``; these
are the value types and errors it and its callers share.
"""

from enum import StrEnum

from pydantic import BaseModel

from app.models.wizard import BillingType


class ProviderTenancy(StrEnum):
    """What kind of provider account sits behind a deployment's households.

    Declared once per deployment, by the active provisioning strategy.
    """

    # One provider account per HowdyBox account: the provider isolates
    # households (self-host, BYO credentials).
    DEDICATED = "dedicated"
    # One provider account for the whole deployment: HowdyBox is the isolation
    # boundary (a reseller deployment, WS6).
    SHARED = "shared"


class PurchaseRequest(BaseModel):
    """A number purchase the wizard is about to make, put to the strategy.

    Money is carried as decimal strings, never floats.

    **The fee fields are provisional placeholders.** Core does not know a
    number's real fees until WS6 (``DidFees``), so today it sends ``None``
    (unknown) for both. A strategy must not base a money decision (charging,
    quota by cost, margin) on them; key policy on ``did`` / ``billing_type``
    and the strategy's own records instead.
    """

    did: str
    billing_type: BillingType
    # Provisional: ``None`` = unknown (always, until WS6 DidFees).
    monthly_cost: str | None = None
    setup_cost: str | None = None


class PurchaseNotAuthorizedError(Exception):
    """The active provisioning strategy vetoed a number purchase (→ 402).

    ``reason`` is for server-side logs only; the HTTP response is generic.
    """

    def __init__(self, reason: str = "") -> None:
        self.reason = reason
        super().__init__("Number purchase not authorized")


class ProviderAccountNotOwnedError(Exception):
    """A ``provider_account`` id does not exist or belongs to another account.

    Mapped to 404 by the app-level handler (never 403: a 403 would confirm the
    row exists in another tenant). The id is never echoed.
    """

    def __init__(self) -> None:
        super().__init__("Provider account not found")
