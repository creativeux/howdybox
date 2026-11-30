"""Provider adapter registry — the composition root (WS8a).

The only core module that names a provider package: it registers the in-tree
adapters. Everything else looks adapters up by slug through ``get_adapter``
(or receives a ``BoundProvider`` from ``app.dependencies.get_provider``).

The registry is keyed by string, so an extension *can* call
``register_provider`` from its ``register(app)``; that is possible but not a
promised contract until WS8b (see ``app/providers/base.py``).
"""

from app.models.provisioning import ProviderTenancy
from app.providers.base import ProviderAccessUnavailableError, ProviderAdapter
from app.repositories.voipms.adapter import VoipMsAdapter

PROVIDERS: dict[str, ProviderAdapter] = {}


class ProviderRegistrationError(ValueError):
    """An adapter could not be registered (duplicate slug)."""


class ProviderConfigurationError(RuntimeError):
    """The deployment's provider configuration is unusable (start-up check)."""


def register_provider(adapter: ProviderAdapter) -> None:
    """Register ``adapter`` under its ``slug``. A duplicate slug raises."""
    if adapter.slug in PROVIDERS:
        msg = f"A provider adapter is already registered for {adapter.slug!r}"
        raise ProviderRegistrationError(msg)
    PROVIDERS[adapter.slug] = adapter


def get_adapter(slug: str) -> ProviderAdapter:
    """The adapter for ``slug``; unknown → ``ProviderAccessUnavailableError``."""
    adapter = PROVIDERS.get(slug)
    if adapter is None:
        raise ProviderAccessUnavailableError(slug)
    return adapter


def check_provider_configuration(
    provider: str, tenancy: ProviderTenancy = ProviderTenancy.DEDICATED
) -> None:
    """Start-up check, run after extensions have registered.

    ``provider`` (``Settings.provider``) must name a registered adapter, and
    when the deployment's tenancy (declared by the active provisioning
    strategy, WS3) is ``SHARED`` that adapter must be correct under a shared
    provider account (``capabilities.shared_tenancy``).
    """
    adapter = PROVIDERS.get(provider)
    if adapter is None:
        known = ", ".join(sorted(PROVIDERS)) or "none"
        msg = (
            f"PROVIDER={provider!r} names no registered provider adapter "
            f"(registered: {known})"
        )
        raise ProviderConfigurationError(msg)
    if tenancy == ProviderTenancy.SHARED and not adapter.capabilities.shared_tenancy:
        msg = (
            f"The active provisioning strategy uses shared provider tenancy, "
            f"but provider adapter {provider!r} does not support it"
        )
        raise ProviderConfigurationError(msg)


def register_builtin_providers() -> None:
    """Register the in-tree adapters (idempotent)."""
    for adapter in (VoipMsAdapter(),):
        if adapter.slug not in PROVIDERS:
            register_provider(adapter)


def reset_registry() -> None:
    """Restore the registry to the built-in adapters only (tests)."""
    PROVIDERS.clear()
    register_builtin_providers()


register_builtin_providers()
