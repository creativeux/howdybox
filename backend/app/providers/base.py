"""Provider adapter contracts (WS8a) — provider-neutral.

A provider is one ``ProviderAdapter`` registered under a string slug (the value
stored in ``provider_account.provider``). ``bind`` turns one stored
``provider_account`` row into a ``BoundProvider``: one request's access to that
account, handing out the repository ABCs from ``app/repositories/protocols.py``.

**Provisional.** ``ProviderAdapter`` and ``BoundProvider`` are not a promised
extension contract until a second real adapter exists (WS8b decision Q6);
``provisioning()`` still changes in WS8b-2.

This module imports no provider package (enforced by
``tests/test_architecture.py``).
"""

import uuid
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field

from sqlmodel import Session

from app.models.line_provisioning import LineProfile
from app.models.provider import ProviderAccount
from app.models.provisioning import ProviderTenancy
from app.models.snapshot import SnapshotProgress, SnapshotReport
from app.repositories.protocols import (
    BalanceRepository,
    CallPolicyRepository,
    CdrRepository,
    DiagnosticsRepository,
    LineDirectoryRepository,
    RemediationRepository,
    WizardProviderRepository,
)

# --- Errors -------------------------------------------------------------------


class ProviderConfigurationError(RuntimeError):
    """The deployment's provider configuration is unusable (start-up check)."""


class ProviderAccessUnavailableError(Exception):
    """Provider access cannot be established for a stored row (→ 503).

    Raised for a stored ``provider_account`` row whose slug no adapter handles
    (the default ``reason``), and by an adapter whose row cannot give access
    (WS6: an unregistered credential resolver, a credential kind that
    contradicts the deployment's tenancy, a scope the provider rejects). The
    row is left intact and nothing is substituted — no default adapter, no
    other credential, no unscoped access. Neither the slug nor the reason is
    part of the HTTP response; the reason never carries a credential value.
    """

    def __init__(
        self, slug: str, reason: str = "no provider adapter registered"
    ) -> None:
        self.slug = slug
        self.reason = reason
        super().__init__(f"{reason} ({slug!r})")


class CapabilityUnavailableError(Exception):
    """The bound provider, or this deployment, does not offer the requested
    capability (→ 409).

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
    # The provider holds the call rules (filters, time conditions) and the
    # adapter returns handles for them (WS8b §3.9). False: the adapter
    # decides each call as it arrives and returns "" for every handle.
    stores_rules: bool = True
    # ``BoundProvider.remediation()`` (registration-interval tuning) is
    # available.
    registration_tuning: bool = True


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
    # The adapter's ``line_profile``, set by ``bind()``.
    line_profile: LineProfile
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

    def remediation(self) -> RemediationRepository:
        """Registration tuning, or ``CapabilityUnavailableError`` (no provider
        call is made) when the adapter does not offer it."""
        if not self.capabilities.registration_tuning:
            raise CapabilityUnavailableError("registration_tuning")
        return self._remediation_repository()

    @abstractmethod
    def _remediation_repository(self) -> RemediationRepository:
        """Build the repository; only called when the capability is
        available."""
        ...

    @abstractmethod
    def call_policy(self) -> CallPolicyRepository: ...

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
    # What the household enters in its adapter (STUN, NAT, ports). Read with
    # no account and no bind; ``bind()`` copies it to the ``BoundProvider``.
    line_profile: LineProfile

    @abstractmethod
    def bind(
        self,
        session: Session,
        account: ProviderAccount,
        *,
        tenancy: ProviderTenancy,
    ) -> BoundProvider:
        """Access to one stored provider account for one request.

        ``tenancy`` is the deployment's (the active provisioning strategy's).
        Under ``SHARED`` tenancy the adapter must confine every call to the
        household's slice of the provider account, and must raise
        ``ProviderAccessUnavailableError`` rather than bind a row that would
        give access to the whole account (WS6). How a row's credentials and
        scope are resolved stays inside the adapter.
        """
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
        self,
        session: Session,
        account: ProviderAccount,
        *,
        tenancy: ProviderTenancy,
    ) -> None:
        """Check that a stored row gives working provider access.

        Returns nothing; raises the same domain errors as
        ``verify_connection`` for a row holding the household's own
        credentials. A row whose access is resolved for the household (WS6
        delegated rows) raises ``ProviderAccessUnavailableError`` (→ 503) when
        that resolution or the household's scope fails — never a credential
        error the household could act on. How the row's credentials are
        resolved stays inside the adapter.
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

    def use_local_mock(self, origin: str) -> None:
        """Send this provider's API calls to a mock at ``origin`` (local
        development, ``PROVIDER_MOCK``). ``origin`` has already passed
        ``is_local_mock_origin``; an adapter must check it again where it
        sends. The default: this provider has no mock."""
        raise ProviderConfigurationError(f"{self.slug} has no local mock")

    def stop_local_mock(self) -> None:
        """Send this provider's API calls to the real provider again. The
        default (no mock): nothing to undo."""
        return None
