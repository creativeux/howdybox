"""Pluggable provisioning strategy (WS3) — the wizard seam.

A ``ProvisioningStrategy`` says how a household's ``provider_account`` row
comes to exist, what kind of provider account is behind it
(``ProviderTenancy``) and whether a number purchase may go ahead.

Exactly **one** strategy is active per deployment
(``Settings.provisioning_strategy``, env ``PROVISIONING_STRATEGY``, default
``byo_credentials``), so a deployment has exactly one provider tenancy. Core
registers ``ByoCredentialsStrategy`` here; an extension registers its own from
``register(app)`` with ``register_strategy``. Registration happens only at
import/start-up, never per request; ``create_app`` checks the configured slug
after every extension has registered.

Strategies are services-layer code: they never import a provider package and
never touch a client. What they need from the provider is passed in as a
repository protocol (``BalanceRepository``).
"""

import logging
import uuid
from decimal import Decimal, InvalidOperation
from typing import Protocol

from app.config import settings
from app.models.provisioning import ProviderTenancy, PurchaseRequest
from app.models.wizard import InsufficientBalanceError
from app.repositories.protocols import BalanceRepository

logger = logging.getLogger(__name__)

BYO_CREDENTIALS_SLUG = "byo_credentials"

# The balance a BYO account needs before a number is ordered (unchanged).
MIN_PURCHASE_BALANCE = "1.00"


class ProvisioningStrategy(Protocol):
    """How households are provisioned on this deployment."""

    # Unique registry key, e.g. "byo_credentials" | "managed_reseller".
    slug: str
    display_name: str
    provider_tenancy: ProviderTenancy

    async def authorize_purchase(
        self,
        account_id: uuid.UUID,
        purchase: PurchaseRequest,
        balance: BalanceRepository,
    ) -> None:
        """Veto a number purchase by raising ``PurchaseNotAuthorizedError``
        (or ``InsufficientBalanceError``). Called by ``WizardService`` before
        ordering; returning means the purchase may proceed.

        ``balance`` reads the balance the purchase is charged to, through the
        household's provider access: under ``DEDICATED`` tenancy the
        household's own provider account; under ``SHARED`` tenancy the
        household's scoped ledger (WS6; VoIP.ms: its reseller client's
        balance), never the operator's funds.
        """
        ...


class ProvisioningRegistrationError(ValueError):
    """A strategy could not be registered (duplicate slug)."""


class ProvisioningConfigurationError(RuntimeError):
    """The configured provisioning strategy is unusable (start-up check)."""


PROVISIONING_REGISTRY: dict[str, ProvisioningStrategy] = {}


def register_strategy(strategy: ProvisioningStrategy) -> None:
    """Register ``strategy`` under its ``slug``. A duplicate slug raises."""
    if strategy.slug in PROVISIONING_REGISTRY:
        msg = f"A provisioning strategy is already registered for {strategy.slug!r}"
        raise ProvisioningRegistrationError(msg)
    PROVISIONING_REGISTRY[strategy.slug] = strategy


def get_strategy(slug: str) -> ProvisioningStrategy:
    """The strategy registered as ``slug``; unknown → configuration error."""
    strategy = PROVISIONING_REGISTRY.get(slug)
    if strategy is None:
        known = ", ".join(sorted(PROVISIONING_REGISTRY)) or "none"
        msg = (
            f"PROVISIONING_STRATEGY={slug!r} names no registered provisioning "
            f"strategy (registered: {known})"
        )
        raise ProvisioningConfigurationError(msg)
    return strategy


def active_strategy() -> ProvisioningStrategy:
    """The deployment's one strategy (``Settings.provisioning_strategy``)."""
    return get_strategy(settings.provisioning_strategy)


def check_provisioning_configuration(slug: str) -> ProvisioningStrategy:
    """Start-up check, run after extensions have registered: ``slug`` must name
    a registered strategy. Returns it so the caller can check its tenancy."""
    return get_strategy(slug)


class ByoCredentialsStrategy:
    """Self-host: each household brings its own provider credentials.

    Its surface is the wizard's ``connect-account`` endpoints. Purchase
    authorization is the wizard's historical balance precheck, unchanged: the
    household's own balance must be at least ``MIN_PURCHASE_BALANCE``.
    """

    slug = BYO_CREDENTIALS_SLUG
    display_name = "Bring your own credentials"
    provider_tenancy = ProviderTenancy.DEDICATED

    async def authorize_purchase(
        self,
        account_id: uuid.UUID,
        purchase: PurchaseRequest,
        balance: BalanceRepository,
    ) -> None:
        current = (await balance.fetch_balance()).current_balance
        try:
            current_dec = Decimal(current)
        except InvalidOperation as exc:
            logger.warning("Could not parse balance %r", current)
            raise InsufficientBalanceError(current, MIN_PURCHASE_BALANCE) from exc
        if current_dec < Decimal(MIN_PURCHASE_BALANCE):
            raise InsufficientBalanceError(current, MIN_PURCHASE_BALANCE)


def register_builtin_strategies() -> None:
    """Register the in-tree strategies (idempotent)."""
    for strategy in (ByoCredentialsStrategy(),):
        if strategy.slug not in PROVISIONING_REGISTRY:
            register_strategy(strategy)


def reset_strategies() -> None:
    """Restore the registry to the built-in strategies only (tests)."""
    PROVISIONING_REGISTRY.clear()
    register_builtin_strategies()


register_builtin_strategies()
