"""VoIP.ms failure classification (adapter-private).

Each provider adapter classifies its own exceptions into the provider-agnostic
``ProviderErrorKind`` so that ``app/repositories/protocols.py`` never imports a
provider module (WS8a).
"""

import httpx

from app.clients.voipms import (
    VoipMsError,
    is_provider_connection_lost,
    is_provider_timeout,
)
from app.providers.base import ProviderAccessUnavailableError
from app.repositories.protocols import ProviderErrorKind


def describe_provider_error(exc: BaseException) -> str:
    """``"<method>: <status>"`` for the VoIP.ms error behind ``exc``, for logs.

    Walks the cause chain. Only the API method name and VoIP.ms's status code
    are used: never parameters, messages or credentials. Empty when no VoIP.ms
    error is found.
    """
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, VoipMsError):
            method = current.method or "unknown method"
            return f"{method}: {current.status}"
        current = current.__cause__ or current.__context__
    return ""


def classify_provider_error(exc: BaseException) -> ProviderErrorKind | None:
    """Map a VoIP.ms failure to a HowdyBox ``ProviderErrorKind``.

    Returns ``None`` for non-provider errors, which should propagate unchanged
    (and surface as a generic 500 at the router).
    """
    if is_provider_timeout(exc):
        return "timeout"
    if is_provider_connection_lost(exc):
        return "unreachable"
    if isinstance(exc, VoipMsError):
        return "upstream"
    if isinstance(exc, httpx.HTTPError):
        return "unreachable"
    return None


# The provider's answer when a request names a reseller client it does not
# know (verified read-only: a bogus ``client`` → ``invalid_client``). Only a
# scoped request sends a client, so an unscoped request never meets it.
_SCOPE_REJECTED_STATUSES = frozenset({"invalid_client"})


def raise_if_scope_rejected(exc: BaseException) -> None:
    """A provider rejection of the scope's client id is not a lookup failure:
    the household's provider access is unusable (→ 503). Never retried, never
    degraded to an unscoped read."""
    if isinstance(exc, VoipMsError) and exc.status in _SCOPE_REJECTED_STATUSES:
        raise ProviderAccessUnavailableError(
            "voipms", reason="provider rejected the household scope"
        ) from exc


def classify_scoped_error(exc: BaseException) -> ProviderErrorKind | None:
    """``classify_provider_error`` after ``raise_if_scope_rejected``."""
    raise_if_scope_rejected(exc)
    return classify_provider_error(exc)
