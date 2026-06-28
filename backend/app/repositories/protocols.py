"""HowdyBox-owned repository contracts (provider-agnostic).

Services depend on these protocols, never on a concrete provider repository or
client. Each provider supplies an implementation that translates its own source
content into HowdyBox domain models.
"""

from typing import Literal, Protocol

from app.models.cdr import CallRecord

# Why a call lookup failed, in HowdyBox terms — so the router can map to the
# right HTTP status/message without importing provider exception types.
CallLookupErrorKind = Literal["timeout", "unreachable", "upstream"]


class CallLookupError(Exception):
    """Raised by a CDR repository when calls can't be retrieved from its source.

    Wraps provider-specific failures so they never cross into the service or
    router as provider types.
    """

    def __init__(self, kind: CallLookupErrorKind) -> None:
        self.kind = kind
        super().__init__(f"call lookup failed: {kind}")


class CdrRepository(Protocol):
    """Fetches call records for a line, already translated to HowdyBox UTC
    domain models. Implementations are provider-scoped and own their client."""

    async def fetch_calls(
        self, *, date_from: str, date_to: str, did: str | None
    ) -> list[CallRecord]:
        """Return all calls for ``did`` (or the whole account if ``None``) in
        ``[date_from, date_to]``, merged and normalized to UTC. Unsorted and
        unfiltered by disposition — those are HowdyBox concerns. Raises
        ``CallLookupError`` on source failure."""
        ...

    async def close(self) -> None: ...
