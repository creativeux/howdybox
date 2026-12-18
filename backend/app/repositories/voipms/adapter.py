"""The VoIP.ms provider adapter (WS8a).

Composes the VoIP.ms client, credential value object and provider-scoped
repositories behind the provider-neutral ``ProviderAdapter`` /
``BoundProvider`` contracts in ``app/providers/base.py``. Registered under the
slug ``voipms`` by ``app/providers/registry.py``.

WS6: ``bind`` turns a row into a ``VoipMsAccess`` — the client, the household's
``VoipMsScope`` (``None`` = the whole provider account is the household's) and
its recorded provider references — and every repository is built from it.
Invariant: ``scope is None`` **iff** the deployment's tenancy is
``DEDICATED``. A ``direct`` row on a ``SHARED`` deployment, or a ``delegated``
row on a ``DEDICATED`` one, raises ``ProviderAccessUnavailableError`` rather
than operate on the whole account; mixed deployments are not supported.
"""

import dataclasses
import logging
from collections.abc import Mapping
from typing import NoReturn

import httpx
from sqlmodel import Session

from app.clients import voipms_transport
from app.models.line_provisioning import LineProfile
from app.models.provider import Provider, ProviderAccount
from app.models.provisioning import ProviderTenancy
from app.models.wizard import InvalidCredentialsError, IpNotWhitelistedError
from app.providers.base import (
    AccountSnapshotSource,
    BoundProvider,
    ConnectionSummary,
    ProviderAccessUnavailableError,
    ProviderAdapter,
    ProviderCapabilities,
    VerifiedConnection,
)
from app.providers.credentials import resolve_credentials
from app.repositories.parental_controls import ParentalControlsRepository
from app.repositories.protocols import (
    BalanceRepository,
    CallPolicyRepository,
    CdrRepository,
    DiagnosticsRepository,
    LineDirectoryRepository,
    RemediationRepository,
    WizardProviderRepository,
)
from app.repositories.voipms.balance import VoipMsBalanceRepository
from app.repositories.voipms.call_policy import VoipMsCallPolicyRepository
from app.repositories.voipms.cdr import VoipMsCdrRepository
from app.repositories.voipms.client_factory import make_client
from app.repositories.voipms.credentials import (
    VoipMsCredentials,
    VoipMsDelegatedCredentials,
    load_stored_credentials,
)
from app.repositories.voipms.diagnostics import VoipMsDiagnosticsRepository
from app.repositories.voipms.line_directory import VoipMsLineDirectoryRepository
from app.repositories.voipms.remediation import VoipMsRemediationRepository
from app.repositories.voipms.scope import (
    OwnedProviderRefs,
    VoipMsAccess,
    VoipMsScope,
)
from app.repositories.voipms.snapshot_source import VoipMsSnapshotSource
from app.repositories.voipms.wizard import VoipMsWizardProviderRepository

logger = logging.getLogger(__name__)

_PING_TIMEOUT_SECONDS = 5.0

VOIPMS_CAPABILITIES = ProviderCapabilities(
    account_snapshot=True,
    # WS6: scoped access confines every call to the household's reseller
    # client, so VoIP.ms is correct under a shared provider account.
    shared_tenancy=True,
)

# A scoped binding never captures the whole provider account: under shared
# tenancy that is every household's configuration (→ 409, no provider call).
_SCOPED_CAPABILITIES = dataclasses.replace(VOIPMS_CAPABILITIES, account_snapshot=False)

VOIPMS_LINE_PROFILE = LineProfile(
    stun_server="stun.voip.ms", nat_traversal="Keep-Alive", random_ports=True
)

# Label for a stored connection whose credential is the deployment's.
_DELEGATED_LABEL = "Managed phone service"


def owned_refs(session: Session, account: ProviderAccount) -> OwnedProviderRefs:
    """The household's recorded provider references, read lazily from its own
    account-scoped rows."""

    def repo() -> ParentalControlsRepository:
        return ParentalControlsRepository(session, account.account_id)

    return OwnedProviderRefs(
        time_conditions=lambda: repo().stored_time_condition_ids(),
        voicemails=lambda: repo().recorded_voicemail_ids(),
    )


def _mismatch(account: ProviderAccount, tenancy: ProviderTenancy) -> NoReturn:
    raise ProviderAccessUnavailableError(
        account.provider,
        reason=f"credential kind contradicts the deployment tenancy ({tenancy})",
    )


def _resolve(
    account: ProviderAccount, tenancy: ProviderTenancy
) -> tuple[VoipMsCredentials, VoipMsScope | None]:
    """The credential to call with and the household's scope, enforcing
    scope-is-None iff ``DEDICATED`` (no provider call is made)."""
    stored = load_stored_credentials(account)
    if isinstance(stored, VoipMsDelegatedCredentials):
        if tenancy != ProviderTenancy.SHARED:
            _mismatch(account, tenancy)
        raw = resolve_credentials(account.provider, stored.resolver)
        return VoipMsCredentials.from_mapping(raw), stored.scope
    if tenancy != ProviderTenancy.DEDICATED:
        _mismatch(account, tenancy)
    return (
        VoipMsCredentials(
            api_username=stored.api_username, api_password=stored.api_password
        ),
        None,
    )


def get_voipms_access(
    session: Session, account: ProviderAccount, tenancy: ProviderTenancy
) -> VoipMsAccess:
    """Provider access for one stored row (adapter-private; called by
    ``bind``). The WS1 ownership hard-fail for a DID has already run in
    ``app.dependencies.get_provider``, which picked this row."""
    creds, scope = _resolve(account, tenancy)
    client = make_client(creds.api_username, creds.api_password)
    return VoipMsAccess(client=client, scope=scope, owned=owned_refs(session, account))


class VoipMsBoundProvider(BoundProvider):
    """One request's access to one VoIP.ms account, over one client."""

    def __init__(
        self,
        session: Session,
        account: ProviderAccount,
        access: VoipMsAccess,
        capabilities: ProviderCapabilities | None = None,
        line_profile: LineProfile = VOIPMS_LINE_PROFILE,
    ) -> None:
        self.line_profile = line_profile
        if capabilities is None:
            capabilities = (
                VOIPMS_CAPABILITIES if access.scope is None else _SCOPED_CAPABILITIES
            )
        elif access.scope is not None and capabilities.account_snapshot:
            capabilities = dataclasses.replace(capabilities, account_snapshot=False)
        self.capabilities = capabilities
        self.provider_account_id = account.id
        self._session = session
        self._access = access
        self._client = access.client
        self._closed = False

    def cdr(self) -> CdrRepository:
        return VoipMsCdrRepository(self._access, owns_client=False)

    def balance(self) -> BalanceRepository:
        return VoipMsBalanceRepository(self._access, owns_client=False)

    def line_directory(self) -> LineDirectoryRepository:
        return VoipMsLineDirectoryRepository(self._access, owns_client=False)

    def diagnostics(self) -> DiagnosticsRepository:
        return VoipMsDiagnosticsRepository(self._access, owns_client=False)

    def _remediation_repository(self) -> RemediationRepository:
        return VoipMsRemediationRepository(self._access, owns_client=False)

    def call_policy(self) -> CallPolicyRepository:
        return VoipMsCallPolicyRepository(self._access)

    def provisioning(self) -> WizardProviderRepository:
        return VoipMsWizardProviderRepository(self._access, owns_client=False)

    def _account_snapshot_source(self) -> AccountSnapshotSource:
        # Only reachable unscoped (the capability is off for a scoped binding).
        return VoipMsSnapshotSource(self._session, self._client)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        await self._client.close()


class VoipMsAdapter(ProviderAdapter):
    slug = Provider.VOIPMS.value
    capabilities = VOIPMS_CAPABILITIES
    line_profile = VOIPMS_LINE_PROFILE

    def bind(
        self,
        session: Session,
        account: ProviderAccount,
        *,
        tenancy: ProviderTenancy,
    ) -> BoundProvider:
        access = get_voipms_access(session, account, tenancy)
        return VoipMsBoundProvider(
            session, account, access, line_profile=self.line_profile
        )

    async def verify_connection(self, raw: Mapping[str, str]) -> VerifiedConnection:
        try:
            creds = VoipMsCredentials(
                api_username=raw["api_username"], api_password=raw["api_password"]
            )
        except KeyError:
            raise InvalidCredentialsError() from None
        balance, server_ip = await self._validate(creds)
        return VerifiedConnection(
            credential_payload=creds.to_payload(),
            # VoIP.ms's own account id is not read at connect time (unchanged).
            provider_native_id="",
            balance=balance,
            server_ip=server_ip,
        )

    async def check_connection(
        self,
        session: Session,
        account: ProviderAccount,
        *,
        tenancy: ProviderTenancy,
    ) -> None:
        creds, scope = _resolve(account, tenancy)
        if scope is None:
            # The household's own credentials: the connect step's checks.
            await self._validate(creds)
            return
        # Delegated: one scoped read. The credential is the deployment's, so a
        # credential failure is not the household's to fix (→ 503, never 401).
        provider = VoipMsWizardProviderRepository(
            VoipMsAccess(
                make_client(creds.api_username, creds.api_password), scope=scope
            )
        )
        try:
            await provider.check_scope()
        except (InvalidCredentialsError, IpNotWhitelistedError) as exc:
            raise ProviderAccessUnavailableError(
                account.provider,
                reason=f"deployment credential rejected ({type(exc).__name__})",
            ) from exc
        finally:
            await provider.close()

    def describe_connection(self, account: ProviderAccount) -> ConnectionSummary:
        stored = load_stored_credentials(account)
        if isinstance(stored, VoipMsDelegatedCredentials):
            return ConnectionSummary(label=_DELEGATED_LABEL)
        return ConnectionSummary(label=stored.api_username)

    def use_local_mock(self, origin: str) -> None:
        voipms_transport.set_api_origin(origin)

    def stop_local_mock(self) -> None:
        voipms_transport.reset_api_origin()

    async def ping(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=_PING_TIMEOUT_SECONDS) as http:
                resp = await http.head(voipms_transport.api_url())
                resp.raise_for_status()
        except (httpx.HTTPError, httpx.TimeoutException) as exc:
            # One line, no traceback: a slow first connection after start-up
            # is routine and the health check reports it anyway.
            logger.warning("VoIP.ms reachability check failed (%s)", type(exc).__name__)
            return False
        return True

    @staticmethod
    async def _validate(creds: VoipMsCredentials) -> tuple[str, str]:
        """``(balance, server_ip)`` over a transient client (getBalance + getIP)."""
        provider = VoipMsWizardProviderRepository.from_credentials(
            creds.api_username, creds.api_password
        )
        try:
            return await provider.validate_credentials()
        finally:
            await provider.close()
