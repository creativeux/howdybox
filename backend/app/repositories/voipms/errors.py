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
from app.repositories.protocols import ProviderErrorKind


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
