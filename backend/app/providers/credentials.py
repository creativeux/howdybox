"""Credential resolvers for delegated provider rows (WS6) — provider-neutral.

A ``delegated`` ``provider_account`` row holds no secret: it names a resolver
(by slug) and the household's scope. The deployment credential lives wherever
the extension keeps it (environment, secret store) and is rotated in one
place. An extension registers its resolver from ``register(app)``:

    register_credential_resolver(MyResolver())

``resolve()`` returns an **opaque** mapping; the provider adapter that asked
for it validates the shape (VoIP.ms: ``api_username`` / ``api_password``).
This module names no provider type (WS8).

OSS registers no resolver. A delegated row whose resolver is not registered
raises ``ProviderAccessUnavailableError`` (→ 503, generic detail) — it never
falls back to any other credential.
"""

from collections.abc import Mapping
from typing import Protocol, runtime_checkable

from app.providers.base import ProviderAccessUnavailableError


@runtime_checkable
class CredentialResolver(Protocol):
    """Supplies a deployment credential to the adapter of a delegated row."""

    slug: str

    def resolve(self) -> Mapping[str, str]:
        """The credential as an opaque mapping (validated by the adapter).

        Never log or echo the returned values."""
        ...


CREDENTIAL_RESOLVERS: dict[str, CredentialResolver] = {}


class CredentialResolverRegistrationError(ValueError):
    """A resolver could not be registered (duplicate slug)."""


def register_credential_resolver(resolver: CredentialResolver) -> None:
    """Register ``resolver`` under its ``slug``. A duplicate slug raises."""
    if resolver.slug in CREDENTIAL_RESOLVERS:
        msg = f"A credential resolver is already registered for {resolver.slug!r}"
        raise CredentialResolverRegistrationError(msg)
    CREDENTIAL_RESOLVERS[resolver.slug] = resolver


def resolve_credentials(provider: str, resolver_slug: str) -> Mapping[str, str]:
    """The mapping from the resolver named by a delegated row of ``provider``.

    Unregistered resolver → ``ProviderAccessUnavailableError``. A resolver that
    fails is surfaced the same way (its exception type is kept as the cause
    for the server log; its text is never part of the error message).
    """
    resolver = CREDENTIAL_RESOLVERS.get(resolver_slug)
    if resolver is None:
        raise ProviderAccessUnavailableError(
            provider, reason="credential resolver not registered"
        )
    try:
        return resolver.resolve()
    except Exception as exc:
        raise ProviderAccessUnavailableError(
            provider, reason=f"credential resolver failed ({type(exc).__name__})"
        ) from exc


def reset_credential_resolvers() -> None:
    """Remove every registered resolver (tests; OSS registers none)."""
    CREDENTIAL_RESOLVERS.clear()
