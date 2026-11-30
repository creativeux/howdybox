"""Provider adapter registry — the composition root (WS8a).

The only core module that names a provider package: it registers the in-tree
adapters. Everything else looks adapters up by slug through ``get_adapter``
(or receives a ``BoundProvider`` from ``app.dependencies.get_provider``).

The registry is keyed by string, so an extension *can* call
``register_provider`` from its ``register(app)``; that is possible but not a
promised contract until WS8b (see ``app/providers/base.py``).
"""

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


def check_provider_configuration(provider: str) -> None:
    """Start-up check, run after extensions have registered.

    ``provider`` (``Settings.provider``) must name a registered adapter. The
    tenancy check (a ``SHARED`` strategy needs ``shared_tenancy``) lands with
    WS3's provisioning strategy.
    """
    if provider not in PROVIDERS:
        known = ", ".join(sorted(PROVIDERS)) or "none"
        msg = (
            f"PROVIDER={provider!r} names no registered provider adapter "
            f"(registered: {known})"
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
