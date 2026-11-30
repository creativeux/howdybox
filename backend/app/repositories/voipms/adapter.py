"""The VoIP.ms provider adapter (WS8a).

Composes the VoIP.ms client, credential value object and provider-scoped
repositories behind the provider-neutral ``ProviderAdapter`` /
``BoundProvider`` contracts in ``app/providers/base.py``. Registered under the
slug ``voipms`` by ``app/providers/registry.py``.
"""

import logging
from collections.abc import Mapping

import httpx
from sqlmodel import Session

from app.clients.voipms import BASE_URL, VoipMsClient
from app.models.provider import Provider, ProviderAccount
from app.models.wizard import InvalidCredentialsError
from app.providers.base import (
    AccountSnapshotSource,
    BoundProvider,
    ConnectionSummary,
    ProviderAdapter,
    ProviderCapabilities,
    VerifiedConnection,
)
from app.repositories.protocols import (
    BalanceRepository,
    CdrRepository,
    DiagnosticsRepository,
    LineDirectoryRepository,
    ParentalControlsProviderRepository,
    RemediationRepository,
    WizardProviderRepository,
)
from app.repositories.voipms.balance import VoipMsBalanceRepository
from app.repositories.voipms.cdr import VoipMsCdrRepository
from app.repositories.voipms.credentials import VoipMsCredentials
from app.repositories.voipms.diagnostics import VoipMsDiagnosticsRepository
from app.repositories.voipms.line_directory import VoipMsLineDirectoryRepository
from app.repositories.voipms.parental_controls import (
    VoipMsParentalControlsRepository,
)
from app.repositories.voipms.remediation import VoipMsRemediationRepository
from app.repositories.voipms.snapshot_source import VoipMsSnapshotSource
from app.repositories.voipms.wizard import VoipMsWizardProviderRepository

logger = logging.getLogger(__name__)

_PING_TIMEOUT_SECONDS = 5.0

VOIPMS_CAPABILITIES = ProviderCapabilities(
    account_snapshot=True,
    # Flipped by WS6 once scoped access makes VoIP.ms correct under a shared
    # provider account.
    shared_tenancy=False,
)


class VoipMsBoundProvider(BoundProvider):
    """One request's access to one VoIP.ms account, over one client."""

    def __init__(
        self,
        session: Session,
        account: ProviderAccount,
        client: VoipMsClient,
        capabilities: ProviderCapabilities = VOIPMS_CAPABILITIES,
    ) -> None:
        self.capabilities = capabilities
        self.provider_account_id = account.id
        self._session = session
        self._client = client
        self._closed = False

    def cdr(self) -> CdrRepository:
        return VoipMsCdrRepository(self._client, owns_client=False)

    def balance(self) -> BalanceRepository:
        return VoipMsBalanceRepository(self._client, owns_client=False)

    def line_directory(self) -> LineDirectoryRepository:
        return VoipMsLineDirectoryRepository(self._client, owns_client=False)

    def diagnostics(self) -> DiagnosticsRepository:
        return VoipMsDiagnosticsRepository(self._client, owns_client=False)

    def remediation(self) -> RemediationRepository:
        return VoipMsRemediationRepository(self._client, owns_client=False)

    def parental_controls(self) -> ParentalControlsProviderRepository:
        return VoipMsParentalControlsRepository(self._client, owns_client=False)

    def provisioning(self) -> WizardProviderRepository:
        return VoipMsWizardProviderRepository(self._client, owns_client=False)

    def _account_snapshot_source(self) -> AccountSnapshotSource:
        return VoipMsSnapshotSource(self._session, self._client)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        await self._client.close()


class VoipMsAdapter(ProviderAdapter):
    slug = Provider.VOIPMS.value
    capabilities = VOIPMS_CAPABILITIES

    def bind(self, session: Session, account: ProviderAccount) -> BoundProvider:
        creds = VoipMsCredentials.from_provider_account(account)
        client = VoipMsClient(creds.api_username, creds.api_password)
        return VoipMsBoundProvider(session, account, client, self.capabilities)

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
        self, session: Session, account: ProviderAccount
    ) -> None:
        # Direct credentials only today; delegated rows arrive with WS6.
        await self._validate(VoipMsCredentials.from_provider_account(account))

    def describe_connection(self, account: ProviderAccount) -> ConnectionSummary:
        creds = VoipMsCredentials.from_provider_account(account)
        return ConnectionSummary(label=creds.api_username)

    async def ping(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=_PING_TIMEOUT_SECONDS) as http:
                resp = await http.head(BASE_URL)
                resp.raise_for_status()
        except (httpx.HTTPError, httpx.TimeoutException):
            logger.warning("VoIP.ms reachability check failed", exc_info=True)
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
