"""Is an address a provider mock on this machine or its compose network?

Used where a backend may be pointed at a provider mock instead of the real
provider (``PROVIDER_MOCK``, and the transport's check before every call).
Imports nothing from the app, so the lowest layer (a client's transport) can
use it, and a second provider reuses it unchanged.

What this guards against is an accident: a deployment that inherits a
developer's variables, or a typo. A name's spelling is not enough for that:
the resolver may add a search domain to ``voipms-mock`` (or to
``x.localhost``, which glibc sends to DNS), and a wildcard record there
would receive the provider's credentials. So start-up also resolves the host
(``resolves_locally``) and accepts only loopback and private addresses. It is
not a defence against someone who controls a deployment's settings and
network.
"""

import ipaddress
import re
import socket
from collections.abc import Callable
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


def _system_resolve(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return [str(info[4][0]) for info in infos]


# Replaced in tests, which must not depend on this machine's DNS.
resolve_host: Callable[[str], list[str]] = _system_resolve


# Loopback and the ranges a container network uses. Not ``is_private``:
# Python counts documentation and reserved ranges as private too.
_LOCAL_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)


def _is_local_address(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])  # drop an IPv6 zone
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return any(ip in network for network in _LOCAL_NETWORKS)


def resolves_locally(url: str) -> bool:
    """Whether every address ``url``'s host resolves to is loopback or
    private (a compose network). ``False`` when it does not resolve.

    Checked once at start-up: a name that resolves to a public address (a
    search domain's wildcard, a dotless top-level domain) is refused.
    """
    host = urlsplit(url).hostname
    if not host:
        return False
    try:
        addresses = resolve_host(host)
    except (OSError, UnicodeError):
        return False
    return bool(addresses) and all(_is_local_address(a) for a in addresses)
