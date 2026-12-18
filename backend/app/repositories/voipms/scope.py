"""VoIP.ms provider scope and access (WS6).

Under ``SHARED`` provider tenancy one VoIP.ms credential reaches every
household's objects. A household's slice of that account is its reseller
*client*: ``VoipMsScope`` names it. ``VoipMsAccess`` is what every
``VoipMs*Repository`` is built from: the request's client, the scope (``None``
= the whole provider account is this household's, i.e. ``DEDICATED``), and the
household's own provider references recorded in HowdyBox.

``VoipMsScope`` and ``DidFees`` are stable extension contracts: an extension
builds them in its own provider repository to write a delegated row (see
``delegated_credentials_payload``). ``VoipMsAccess`` stays adapter-private. No
core service or router sees any of them: services and routers hold a
``BoundProvider`` and the repository ABCs it hands out.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from app.clients.voipms import VoipMsClient
from app.repositories.voipms.reference_clock import VOIPMS_REFERENCE_TZ

# A line on a reseller package must carry a next billing date the provider
# does not judge past (``invalid_resellernextbilling``), both when it is
# created and when ``setSubAccount`` replaces its settings. The provider
# judges dates in its own clock.
_PROVIDER_ZONE = ZoneInfo(VOIPMS_REFERENCE_TZ)


def provider_today(now: datetime | None = None) -> str:
    """Today's date in the provider's clock, as ``YYYY-MM-DD``."""
    return (now or datetime.now(UTC)).astimezone(_PROVIDER_ZONE).date().isoformat()


def usable_billing_date(stored: str, now: datetime | None = None) -> str:
    """A stored next billing date, or today when it is missing or past."""
    today = provider_today(now)
    try:
        kept = date.fromisoformat(stored.strip()).isoformat()
    except ValueError:
        return today
    return max(kept, today)


def refresh_billing_date(
    params: dict[str, str], now: datetime | None = None
) -> dict[str, str]:
    """Settings read back for a full ``setSubAccount`` replace, with a usable
    next billing date when the line is on a package (its own, or today when
    it has none or it is past). A line on no package is sent back unchanged."""
    if params.get("reseller_package", "").strip() in ("", "0"):
        return params
    stored = params.get("reseller_nextbilling", "")
    return {**params, "reseller_nextbilling": usable_billing_date(stored, now)}


class DidFees(BaseModel):
    """Per-number fees charged to the household's reseller client (money as
    strings, exactly as the provider takes them)."""

    monthly: str
    setup: str
    minute: str


class VoipMsScope(BaseModel):
    """This household's slice of a shared VoIP.ms account.

    Per-household data written by the extension at provisioning time; core
    holds no defaults for any of it.
    """

    client_id: str  # the provider's reseller client identifier
    package_id: str | None = None  # applied to lines created in this scope
    did_fees: DidFees | None = None  # applied to numbers ordered in this scope


# Fees sent when a scope has no ``did_fees``: the number is still ordered and
# assigned to the client, at no charge to it (a valid provider state).
ZERO_DID_FEES = DidFees(monthly="0.00", setup="0.00", minute="0.00")


def _no_refs() -> frozenset[str]:
    return frozenset()


@dataclass(frozen=True)
class OwnedProviderRefs:
    """Provider identifiers HowdyBox has recorded for one household.

    Read lazily (only the calls that need them touch the database) from the
    household's own, account-scoped rows (WS1).

    - ``time_conditions``: time-condition ids stored for the account. Under
      ``SHARED`` tenancy routing resolution discards every other time
      condition — a ``getTimeConditions`` listing cannot be scoped at the
      provider. Under ``DEDICATED`` tenancy the whole account is the
      household's and no filter is applied.
    - ``voicemails``: mailbox numbers recorded for the account (the scoped
      voicemail listing is limited to these plus the household's own DID
      routing).
    """

    time_conditions: Callable[[], frozenset[str]] = _no_refs
    voicemails: Callable[[], frozenset[str]] = _no_refs


@dataclass(frozen=True)
class VoipMsAccess:
    """One request's VoIP.ms access: client, scope, the household's refs.

    Invariant (enforced by the adapter at construction): ``scope is None``
    **iff** the deployment's provider tenancy is ``DEDICATED``.
    """

    client: VoipMsClient
    scope: VoipMsScope | None = None
    owned: OwnedProviderRefs = field(default_factory=OwnedProviderRefs)

    @property
    def client_id(self) -> str | None:
        """The scope's reseller client id, or ``None`` when unscoped."""
        return self.scope.client_id if self.scope is not None else None
