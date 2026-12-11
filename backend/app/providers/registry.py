"""Provider adapter registry — the composition root (WS8a).

The only core module that names a provider package: it registers the in-tree
adapters. Everything else looks adapters up by slug through ``get_adapter``
(or receives a ``BoundProvider`` from ``app.dependencies.get_provider``).

The registry is keyed by string, so an extension *can* call
``register_provider`` from its ``register(app)``; that is possible but not a
promised contract until WS8b (see ``app/providers/base.py``).
"""

import logging

from app.local_origin import host_of, is_local_mock_origin, resolves_locally
from app.models.provisioning import ProviderTenancy
from app.providers.base import (
    ProviderAccessUnavailableError,
    ProviderAdapter,
    ProviderConfigurationError,
)
from app.repositories.voipms.adapter import VoipMsAdapter

logger = logging.getLogger(__name__)

PROVIDERS: dict[str, ProviderAdapter] = {}


class ProviderRegistrationError(ValueError):
    """An adapter could not be registered (duplicate slug)."""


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


DEFAULT_PROVIDER_MOCK_URL = "http://localhost:8100"


def configure_provider_mock(slug: str | None, url: str | None) -> None:
    """Point ``slug``'s adapter at a local mock (``PROVIDER_MOCK``).

    Nothing happens when ``slug`` is unset. Otherwise ``slug`` must name a
    registered adapter that has a mock, and the URL must be a local address
    (``app.local_origin``) whose host resolves only to loopback or private
    addresses, or start-up fails. Not skipped under ``TESTING``. Unset, any
    mock an earlier ``create_app`` in this process set is cleared.
    """
    if not slug:
        # A previous create_app in this process may have set one.
        for registered in PROVIDERS.values():
            registered.stop_local_mock()
        return
    adapter = PROVIDERS.get(slug)
    if adapter is None:
        known = ", ".join(sorted(PROVIDERS)) or "none"
        msg = (
            f"PROVIDER_MOCK={slug!r} names no registered provider adapter "
            f"(registered: {known})"
        )
        raise ProviderConfigurationError(msg)
    origin = url or DEFAULT_PROVIDER_MOCK_URL
    if not is_local_mock_origin(origin):
        msg = (
            "PROVIDER_MOCK_URL must be a local address: http(s) to localhost, "
            "127.0.0.1, ::1, a *.localhost name or a single-label service "
            "name, with no credentials, path, query or fragment"
        )
        raise ProviderConfigurationError(msg)
    if not resolves_locally(origin):
        msg = (
            f"PROVIDER_MOCK_URL's host {host_of(origin)!r} does not resolve to "
            "a loopback or private address (is the mock running, and is the "
            "name spelled as in docker-compose.mock.yml?)"
        )
        raise ProviderConfigurationError(msg)
    adapter.use_local_mock(origin)
    logger.warning(
        "Provider API mocked for local development (provider=%s host=%s)",
        slug,
        host_of(origin),
    )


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
