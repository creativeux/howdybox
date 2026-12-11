"""Is an address a provider mock on this machine or its compose network?

Used where a backend may be pointed at a provider mock instead of the real
provider (``PROVIDER_MOCK``, and the transport's check before every call).
Imports nothing from the app, so the lowest layer (a client's transport) can
use it, and a second provider reuses it unchanged.

What this guards against is an accident: a deployment that inherits a
developer's variables, or a typo. It is not a defence against someone who
controls a deployment's settings and network: a single-label host resolves
to whatever that network's DNS says.
"""

import ipaddress
import re
from urllib.parse import urlsplit

_LOOPBACK_NAMES = frozenset({"localhost", "127.0.0.1", "::1"})
# A compose service name such as ``voipms-mock``: one DNS label with a
# letter in it. All-digit and ``0x`` labels are refused, because
# ``http://2130706433`` and ``http://0x7f000001`` are IPv4 addresses.
_SERVICE_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_NUMERIC_LABEL = re.compile(r"^(?:\d+|0x[0-9a-f]+)$")


def _is_local_host(host: str) -> bool:
    if host in _LOOPBACK_NAMES or host.endswith(".localhost"):
        return True
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return False  # an IP address that is not loopback above
    return bool(_SERVICE_LABEL.match(host)) and not _NUMERIC_LABEL.match(host)


def is_local_mock_origin(url: str) -> bool:
    """Whether ``url`` is an origin a provider mock may be served from.

    ``http`` or ``https``; no credentials, path, query or fragment; the host
    is ``localhost``, ``127.0.0.1``, ``::1``, a name ending in
    ``.localhost``, or a single-label name (a compose service).
    """
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # noqa: B018 (raises ValueError for a malformed port)
    except ValueError:
        return False
    return (
        parts.scheme in ("http", "https")
        and parts.username is None
        and parts.password is None
        and parts.path in ("", "/")
        and not parts.query
        and not parts.fragment
        and "#" not in url
        and "?" not in url
        and host is not None
        and _is_local_host(host.lower())
    )


def host_of(url: str) -> str:
    """The host of ``url``, for a log line (never the whole URL)."""
    return urlsplit(url).hostname or ""
