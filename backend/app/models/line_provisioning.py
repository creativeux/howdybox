"""Provider-neutral setup values (WS8b-2).

Only ``LineProfile`` so far (P2); the rest of the line provisioning domain
model arrives with the contract in P3.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class LineProfile:
    """The provider's settings for the household's adapter. Per provider,
    not per line (owner, Q7)."""

    stun_server: str | None
    nat_traversal: str
    random_ports: bool
