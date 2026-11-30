"""Provider adapter contracts (WS8a) — provider-neutral.

A provider is one ``ProviderAdapter`` registered under a string slug (the value
stored in ``provider_account.provider``). ``bind`` turns one stored
``provider_account`` row into a ``BoundProvider``: one request's access to that
account, handing out the repository ABCs from ``app/repositories/protocols.py``.

**Provisional.** ``ProviderAdapter`` and ``BoundProvider`` are not a promised
extension contract until WS8b settles the two accessors that will change
(``parental_controls()`` and ``provisioning()``).

This module imports no provider package (enforced by
``tests/test_architecture.py``).
"""

import uuid
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field

from sqlmodel import Session

from app.models.provider import ProviderAccount
from app.models.snapshot import SnapshotProgress, SnapshotReport
from app.repositories.protocols import (
    BalanceRepository,
    CdrRepository,
    DiagnosticsRepository,
    LineDirectoryRepository,
    ParentalControlsProviderRepository,
    RemediationRepository,
    WizardProviderRepository,
)

# --- Errors -------------------------------------------------------------------


class ProviderAccessUnavailableError(Exception):
    """No adapter is registered for a provider slug (→ 503).

    Raised for a stored ``provider_account`` row whose slug no adapter handles;
    the row is left intact and no default adapter is substituted. The slug is
    deliberately not part of the HTTP response.
    """

    def __init__(self, slug: str) -> None:
        self.slug = slug
        super().__init__(f"no provider adapter registered for {slug!r}")


class CapabilityUnavailableError(Exception):
    """The bound provider does not offer the requested capability (→ 409).

    Raised before any provider call is made.
    """

    def __init__(self, capability: str) -> None:
        self.capability = capability
        super().__init__(f"provider capability unavailable: {capability}")


class SnapshotCaptureError(Exception):
    """A diagnostic snapshot capture failed at the provider.

    ``message`` is the user-facing text the snapshot stream reports; the
    adapter chooses it from its own exception types so the router never sees a
    provider exception.
    """

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


# --- Value types ----------------------------------------------------------------


@dataclass(frozen=True)
class ProviderCapabilities:
    """What a provider adapter can do beyond the repository contracts."""

    # Whole-account raw capture (the diagnostic snapshot) is available.
    account_snapshot: bool
    # Correct under a shared provider account (ProviderTenancy.SHARED, WS6).
    shared_tenancy: bool


@dataclass(frozen=True)
class VerifiedConnection:
    """Result of verifying credentials a user typed, before any row exists.

    ``credential_payload`` is the provider-defined plaintext the caller
    encrypts into ``provider_account.encrypted_credentials``; the caller never
    reads it. ``balance`` and ``server_ip`` are display facts.
    """

    credential_payload: str = field(repr=False)
    provider_native_id: str
    balance: str
    server_ip: str


@dataclass(frozen=True)
class ConnectionSummary:
    """How a stored provider connection is shown (no secret)."""

    label: str


# --- Contracts ------------------------------------------------------------------


class AccountSnapshotSource(ABC):
    """Whole-account raw capture for the diagnostic snapshot.

    The snapshot is a documented exemption from the translating repositories:
    it records the provider's verbatim state. Provider failures surface as
    ``SnapshotCaptureError``; anything else propagates unchanged.
    """

    @abstractmethod
    def capture(
        self,
        *,
        account: str | None,
        did: str | None,
        user_id: uuid.UUID | None,
        account_id: uuid.UUID | None,
    ) -> AsyncIterator[SnapshotProgress | SnapshotReport]: ...


class BoundProvider(ABC):
    """One request's access to one provider account.

    Creates one provider client for the request; ``close()`` closes it once.
    Repositories obtained here share that client and their own ``close()`` is a
    no-op, so services keep calling it unchanged.
    """

    capabilities: ProviderCapabilities
    # The ``provider_account`` row this access was bound from.
    provider_account_id: uuid.UUID

    @abstractmethod
    def cdr(self) -> CdrRepository: ...

    @abstractmethod
    def balance(self) -> BalanceRepository: ...

    @abstractmethod
    def line_directory(self) -> LineDirectoryRepository: ...

    @abstractmethod
    def diagnostics(self) -> DiagnosticsRepository: ...

    @abstractmethod
    def remediation(self) -> RemediationRepository: ...

    @abstractmethod
    def parental_controls(self) -> ParentalControlsProviderRepository: ...

    @abstractmethod
    def provisioning(self) -> WizardProviderRepository: ...

    def account_snapshot(self) -> AccountSnapshotSource:
        """The raw-capture source, or ``CapabilityUnavailableError`` (no
        provider call is made) when the adapter does not offer it."""
        if not self.capabilities.account_snapshot:
            raise CapabilityUnavailableError("account_snapshot")
        return self._account_snapshot_source()

    @abstractmethod
    def _account_snapshot_source(self) -> AccountSnapshotSource:
        """Build the source; only called when the capability is available."""
        ...

    @abstractmethod
    async def close(self) -> None:
        """Close the request's provider client. Safe to call more than once."""
        ...


class ProviderAdapter(ABC):
    """One provider, registered under ``slug`` in ``app/providers/registry.py``."""

    slug: str
    capabilities: ProviderCapabilities

    @abstractmethod
    def bind(self, session: Session, account: ProviderAccount) -> BoundProvider:
        """Access to one stored provider account for one request."""
        ...

    @abstractmethod
    async def verify_connection(self, raw: Mapping[str, str]) -> VerifiedConnection:
        """Verify credentials as the user typed them (no row exists yet).

        Raises the wizard's domain errors (``InvalidCredentialsError``,
        ``IpNotWhitelistedError``) or ``ProviderLookupError``.
        """
        ...

    @abstractmethod
    async def check_connection(
        self, session: Session, account: ProviderAccount
    ) -> None:
        """Check that a stored row gives working provider access.

        Returns nothing; raises the same domain errors as
        ``verify_connection``. How the row's credentials are resolved (direct
        or delegated) stays inside the adapter.
        """
        ...

    @abstractmethod
    def describe_connection(self, account: ProviderAccount) -> ConnectionSummary:
        """The label shown for a stored connection (never a secret)."""
        ...

    @abstractmethod
    async def ping(self) -> bool:
        """Unauthenticated reachability of the provider, for ``/health``."""
        ...
