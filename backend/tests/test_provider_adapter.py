"""WS8a — provider adapter composition: registry, ``get_provider``, connection
lifecycle, client ownership, snapshot capability, start-up checks."""

import json
import uuid
from collections.abc import Iterator, Mapping
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.clients.voipms import VoipMsClient, VoipMsError
from app.config import settings
from app.db import get_session
from app.dependencies import get_current_account_id, get_provider
from app.main import app, create_app
from app.models.provider import Provider, ProviderAccount
from app.models.provisioning import ProviderTenancy, PurchaseRequest
from app.models.wizard import (
    AccountNotConnectedError,
    BillingType,
    InvalidCredentialsError,
    PhoneNotOwnedError,
    WizardPath,
)
from app.providers.base import (
    AccountSnapshotSource,
    BoundProvider,
    CapabilityUnavailableError,
    ConnectionSummary,
    ProviderAccessUnavailableError,
    ProviderAdapter,
    ProviderCapabilities,
    VerifiedConnection,
)
from app.providers.registry import (
    PROVIDERS,
    ProviderConfigurationError,
    ProviderRegistrationError,
    check_provider_configuration,
    get_adapter,
    register_provider,
    reset_registry,
)
from app.repositories.phone import PhoneRepository
from app.repositories.protocols import (
    BalanceRepository,
    CallPolicyRepository,
    CdrRepository,
    DiagnosticsRepository,
    LineDirectoryRepository,
    ParentalControlsProviderRepository,
    RemediationRepository,
    WizardProviderRepository,
)
from app.repositories.provider_account import ProviderAccountRepository
from app.repositories.voipms.adapter import (
    VOIPMS_CAPABILITIES,
    VoipMsAdapter,
    VoipMsBoundProvider,
)
from app.repositories.voipms.client_factory import set_client_factory
from app.repositories.voipms.credentials import VoipMsCredentials
from app.repositories.voipms.models.balance import VoipMsBalanceResponse
from app.repositories.voipms.models.wizard import VoipMsIPResponse
from app.repositories.voipms.scope import VoipMsAccess
from app.repositories.voipms.wizard import VoipMsWizardProviderRepository
from app.services.provisioning import register_strategy
from app.services.wizard import WizardService
from tests.conftest import CSRF_HEADERS
from tests.provider_fakes import bound_provider, fake_provider_account

ACCOUNT = uuid.UUID("cccccccc-0000-0000-0000-000000000001")
OTHER = uuid.UUID("dddddddd-0000-0000-0000-000000000002")
USER = uuid.UUID("cccccccc-0000-0000-0000-0000000000ff")
DID = "3035550101"

http = TestClient(app)


# --- fixtures -----------------------------------------------------------------


@pytest.fixture
def _key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.config import Settings

    monkeypatch.setattr(
        "app.encryption.settings",
        Settings(encryption_key=Fernet.generate_key().decode(), testing=True),
    )
    import app.encryption as enc

    enc._get_fernet.cache_clear()
    yield
    enc._get_fernet.cache_clear()


@pytest.fixture
def engine(_key: None) -> Iterator[Engine]:
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)

    def _session() -> Iterator[Session]:
        with Session(eng) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_current_account_id] = lambda: ACCOUNT
    yield eng
    eng.dispose()


@pytest.fixture
def client_cls() -> Iterator[MagicMock]:
    """Stands in for VoipMsClient inside the adapter; records construction."""
    cls = MagicMock(name="VoipMsClient")
    cls.return_value = AsyncMock(spec=VoipMsClient)
    # The factory every VoIP.ms client is made through (reset by conftest).
    set_client_factory(cls)
    yield cls


def _seed_row(
    session: Session,
    account_id: uuid.UUID = ACCOUNT,
    *,
    provider: str = Provider.VOIPMS,
    username: str = "home@example.com",
) -> ProviderAccount:
    return ProviderAccountRepository(session).create(
        account_id,
        provider,
        encrypted_credentials=VoipMsCredentials(username, "pw").to_encrypted(),
    )


def _seed_phone(
    session: Session,
    did: str = DID,
    account_id: uuid.UUID = ACCOUNT,
    provider_account_id: uuid.UUID | None = None,
) -> None:
    PhoneRepository(session).create(
        account_id, did, BillingType.PER_MINUTE, provider_account_id=provider_account_id
    )


class FakeBound(BoundProvider):
    def __init__(self, account: ProviderAccount, caps: ProviderCapabilities) -> None:
        self.capabilities = caps
        self.provider_account_id = account.id
        self.closed = 0

    def cdr(self) -> CdrRepository:
        raise NotImplementedError

    def balance(self) -> BalanceRepository:
        raise NotImplementedError

    def line_directory(self) -> LineDirectoryRepository:
        raise NotImplementedError

    def diagnostics(self) -> DiagnosticsRepository:
        raise NotImplementedError

    def _remediation_repository(self) -> RemediationRepository:
        raise NotImplementedError

    def parental_controls(self) -> ParentalControlsProviderRepository:
        raise NotImplementedError

    def call_policy(self) -> CallPolicyRepository:
        raise NotImplementedError

    def provisioning(self) -> WizardProviderRepository:
        raise NotImplementedError

    def _account_snapshot_source(self) -> AccountSnapshotSource:
        raise NotImplementedError

    async def close(self) -> None:
        self.closed += 1


class FakeAdapter(ProviderAdapter):
    """A second, in-memory provider: proves the registry is keyed by string."""

    capabilities = ProviderCapabilities(account_snapshot=False, shared_tenancy=False)

    def __init__(self, slug: str = "fakeprov") -> None:
        self.slug = slug

    def bind(
        self,
        session: Session,
        account: ProviderAccount,
        *,
        tenancy: ProviderTenancy,
    ) -> BoundProvider:
        # The ABC's rule: an adapter that cannot confine access to one
        # household refuses to bind under SHARED tenancy.
        self._refuse_shared(tenancy)
        return FakeBound(account, self.capabilities)

    def _refuse_shared(self, tenancy: ProviderTenancy) -> None:
        if tenancy is ProviderTenancy.SHARED and not self.capabilities.shared_tenancy:
            raise ProviderAccessUnavailableError(self.slug, "shared tenancy")

    async def verify_connection(self, raw: Mapping[str, str]) -> VerifiedConnection:
        return VerifiedConnection(
            credential_payload="{}", provider_native_id="x", balance="1", server_ip=""
        )

    async def check_connection(
        self,
        session: Session,
        account: ProviderAccount,
        *,
        tenancy: ProviderTenancy,
    ) -> None:
        self._refuse_shared(tenancy)

    def describe_connection(self, account: ProviderAccount) -> ConnectionSummary:
        return ConnectionSummary(label="fake")

    async def ping(self) -> bool:
        return True


# --- registry -----------------------------------------------------------------


def test_builtin_voipms_adapter_is_registered() -> None:
    adapter = get_adapter("voipms")
    assert isinstance(adapter, VoipMsAdapter)
    # WS6 flipped shared_tenancy: scoped access makes VoIP.ms shared-capable.
    assert adapter.capabilities == ProviderCapabilities(
        account_snapshot=True, shared_tenancy=True
    )


def test_duplicate_slug_raises() -> None:
    with pytest.raises(ProviderRegistrationError, match="voipms"):
        register_provider(VoipMsAdapter())
    register_provider(FakeAdapter())
    with pytest.raises(ProviderRegistrationError):
        register_provider(FakeAdapter())


def test_unknown_slug_raises_access_unavailable() -> None:
    with pytest.raises(ProviderAccessUnavailableError):
        get_adapter("nope")


def test_reset_fixture_restores_builtins() -> None:
    register_provider(FakeAdapter())
    reset_registry()
    assert set(PROVIDERS) == {"voipms"}


# --- start-up checks ------------------------------------------------------------


def test_unknown_settings_provider_fails_startup(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "provider", "nope")
    with pytest.raises(ProviderConfigurationError, match="PROVIDER='nope'"):
        create_app()


def test_startup_check_runs_after_extensions_register(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An adapter registered by an extension's register() satisfies the check."""

    class ProviderExtension:
        name = "fakeprov"

        def register(self, target: FastAPI) -> None:
            register_provider(FakeAdapter())

    monkeypatch.setattr(settings, "provider", "fakeprov")
    built = create_app(extensions=[ProviderExtension()])
    assert built.state.extensions == ("fakeprov",)


class _SharedStrategy:
    slug = "shared_test"
    display_name = "Shared (test)"
    provider_tenancy = ProviderTenancy.SHARED

    async def authorize_purchase(
        self,
        account_id: uuid.UUID,
        purchase: PurchaseRequest,
        balance: BalanceRepository,
    ) -> None:
        return None


class _SharedCapableAdapter(FakeAdapter):
    capabilities = ProviderCapabilities(account_snapshot=False, shared_tenancy=True)


def test_shared_tenancy_strategy_needs_a_shared_capable_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A SHARED strategy over an adapter without ``shared_tenancy`` fails
    start-up, even when the strategy registers from an extension. (VoIP.ms is
    shared-capable since WS6, so a non-capable fake adapter stands in.)"""

    class SharedExtension:
        name = "sharedext"

        def register(self, target: FastAPI) -> None:
            register_provider(FakeAdapter())
            register_strategy(_SharedStrategy())

    monkeypatch.setattr(settings, "provider", "fakeprov")
    monkeypatch.setattr(settings, "provisioning_strategy", "shared_test")
    with pytest.raises(ProviderConfigurationError, match="shared provider tenancy"):
        create_app(extensions=[SharedExtension()])


def test_shared_tenancy_strategy_with_shared_capable_adapter_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class SharedExtension:
        name = "sharedext"

        def register(self, target: FastAPI) -> None:
            register_provider(_SharedCapableAdapter("sharedprov"))
            register_strategy(_SharedStrategy())

    monkeypatch.setattr(settings, "provider", "sharedprov")
    monkeypatch.setattr(settings, "provisioning_strategy", "shared_test")
    built = create_app(extensions=[SharedExtension()])
    assert built.state.extensions == ("sharedext",)


def test_dedicated_tenancy_does_not_need_shared_capability() -> None:
    # The default deployment: BYO (DEDICATED) over VoIP.ms.
    check_provider_configuration("voipms", ProviderTenancy.DEDICATED)
    # VoIP.ms is shared-capable since WS6; a non-capable adapter is refused.
    check_provider_configuration("voipms", ProviderTenancy.SHARED)
    register_provider(FakeAdapter())
    check_provider_configuration("fakeprov", ProviderTenancy.DEDICATED)
    with pytest.raises(ProviderConfigurationError):
        check_provider_configuration("fakeprov", ProviderTenancy.SHARED)


# --- get_provider ---------------------------------------------------------------


def test_foreign_did_is_not_owned_and_builds_no_client(
    engine: Engine, client_cls: MagicMock
) -> None:
    with Session(engine) as s:
        pa = _seed_row(s, OTHER)
        _seed_phone(s, DID, OTHER, pa.id)
        _seed_row(s, ACCOUNT)
        s.commit()
        with pytest.raises(PhoneNotOwnedError):
            get_provider(s, ACCOUNT, DID)
    client_cls.assert_not_called()


def test_foreign_did_is_404_over_http_with_zero_provider_calls(
    engine: Engine, client_cls: MagicMock
) -> None:
    with Session(engine) as s:
        pa = _seed_row(s, OTHER)
        _seed_phone(s, DID, OTHER, pa.id)
        s.commit()
    for path in (f"/api/calls?did={DID}", f"/api/v1/phones/{DID}/controls"):
        resp = http.get(path)
        assert resp.status_code == 404
        assert resp.json() == {"detail": "Phone not found"}
    client_cls.assert_not_called()


def test_did_uses_the_phones_own_provider_account(
    engine: Engine, client_cls: MagicMock
) -> None:
    with Session(engine) as s:
        _seed_row(s, ACCOUNT, username="account-level@example.com")
        own = _seed_row(s, ACCOUNT, username="per-phone@example.com")
        _seed_phone(s, DID, ACCOUNT, own.id)
        s.commit()
        provider = get_provider(s, ACCOUNT, DID)
    assert provider.provider_account_id == own.id
    client_cls.assert_called_once_with("per-phone@example.com", "pw")


def test_legacy_phone_without_link_uses_account_level_row(
    engine: Engine, client_cls: MagicMock
) -> None:
    with Session(engine) as s:
        row = _seed_row(s, ACCOUNT)
        _seed_phone(s, DID, ACCOUNT, None)
        s.commit()
        assert get_provider(s, ACCOUNT, DID).provider_account_id == row.id
        assert get_provider(s, ACCOUNT).provider_account_id == row.id


def test_no_row_is_account_not_connected(engine: Engine) -> None:
    with Session(engine) as s, pytest.raises(AccountNotConnectedError):
        get_provider(s, ACCOUNT)


def test_account_level_access_uses_settings_provider_row(
    engine: Engine, client_cls: MagicMock
) -> None:
    """With rows for two providers, account-level access is Settings.provider's."""
    register_provider(FakeAdapter())
    with Session(engine) as s:
        _seed_row(s, ACCOUNT, provider="fakeprov")
        voipms_row = _seed_row(s, ACCOUNT)
        s.commit()
        provider = get_provider(s, ACCOUNT)
    assert isinstance(provider, VoipMsBoundProvider)
    assert provider.provider_account_id == voipms_row.id


def test_phone_on_second_provider_resolves_per_phone(engine: Engine) -> None:
    register_provider(FakeAdapter())
    with Session(engine) as s:
        _seed_row(s, ACCOUNT)
        fake_row = _seed_row(s, ACCOUNT, provider="fakeprov")
        _seed_phone(s, DID, ACCOUNT, fake_row.id)
        s.commit()
        provider = get_provider(s, ACCOUNT, DID)
    assert isinstance(provider, FakeBound)


def test_unknown_stored_slug_is_503_and_row_kept(
    engine: Engine, client_cls: MagicMock
) -> None:
    with Session(engine) as s:
        pa = _seed_row(s, ACCOUNT, provider="retired")
        _seed_phone(s, DID, ACCOUNT, pa.id)
        s.commit()
    resp = http.get(f"/api/v1/phones/{DID}/controls")
    assert resp.status_code == 503
    assert "retired" not in resp.text
    client_cls.assert_not_called()
    with engine.connect() as conn:
        assert conn.execute(
            text("SELECT provider FROM provider_account")
        ).scalars().all() == ["retired"]


def test_one_client_per_request_closed_exactly_once(
    engine: Engine, client_cls: MagicMock
) -> None:
    with Session(engine) as s:
        pa = _seed_row(s, ACCOUNT)
        _seed_phone(s, DID, ACCOUNT, pa.id)
        s.commit()
    instance = client_cls.return_value
    instance.get_dids_info.return_value = MagicMock(dids=[])
    resp = http.get(f"/api/v1/phones/{DID}/controls")
    # Not configured is fine: the point is the client lifecycle.
    assert resp.status_code in {200, 404}
    client_cls.assert_called_once()
    assert instance.close.await_count == 1


def test_bound_repositories_do_not_close_the_shared_client() -> None:
    client = AsyncMock()
    provider = bound_provider(client)
    repos = [
        provider.cdr(),
        provider.balance(),
        provider.line_directory(),
        provider.diagnostics(),
        provider.remediation(),
        provider.parental_controls(),
        provider.provisioning(),
    ]

    async def _run() -> None:
        for repo in repos:
            await repo.close()
        client.close.assert_not_awaited()
        await provider.close()
        await provider.close()

    import asyncio

    asyncio.run(_run())
    assert client.close.await_count == 1


# --- connection lifecycle ---------------------------------------------------------


def _wizard_repo(balance: str = "12.50", ip: str = "203.0.113.9") -> MagicMock:
    client = AsyncMock()
    client.get_balance.return_value = VoipMsBalanceResponse(
        status="success", balance={"current_balance": balance}
    )
    client.get_ip.return_value = VoipMsIPResponse(status="success", ip=ip)
    return client


async def test_verify_connection_returns_payload_and_display_facts() -> None:
    client = _wizard_repo()
    with patch.object(
        VoipMsWizardProviderRepository,
        "from_credentials",
        return_value=VoipMsWizardProviderRepository(VoipMsAccess(client)),
    ) as factory:
        verified = await VoipMsAdapter().verify_connection(
            {"api_username": "me@example.com", "api_password": "s3cret"}
        )
    factory.assert_called_once_with("me@example.com", "s3cret")
    assert json.loads(verified.credential_payload) == {
        "api_username": "me@example.com",
        "api_password": "s3cret",
    }
    assert verified.provider_native_id == ""
    assert (verified.balance, verified.server_ip) == ("12.50", "203.0.113.9")
    assert "s3cret" not in repr(verified)
    client.close.assert_awaited_once()


async def test_verify_connection_rejects_missing_fields() -> None:
    with pytest.raises(InvalidCredentialsError):
        await VoipMsAdapter().verify_connection({"api_username": "me@example.com"})


async def test_check_connection_direct_row(engine: Engine) -> None:
    with Session(engine) as s:
        row = _seed_row(s)
        client = _wizard_repo()
        with patch.object(
            VoipMsWizardProviderRepository,
            "from_credentials",
            return_value=VoipMsWizardProviderRepository(VoipMsAccess(client)),
        ) as factory:
            assert (
                await VoipMsAdapter().check_connection(
                    s, row, tenancy=ProviderTenancy.DEDICATED
                )
                is None
            )
        factory.assert_called_once_with("home@example.com", "pw")

        client.get_balance.side_effect = VoipMsError("invalid_credentials")
        with (
            patch.object(
                VoipMsWizardProviderRepository,
                "from_credentials",
                return_value=VoipMsWizardProviderRepository(VoipMsAccess(client)),
            ),
            pytest.raises(InvalidCredentialsError),
        ):
            await VoipMsAdapter().check_connection(
                s, row, tenancy=ProviderTenancy.DEDICATED
            )


def test_describe_connection_is_todays_label(engine: Engine) -> None:
    with Session(engine) as s:
        row = _seed_row(s, username="parent@example.com")
        assert VoipMsAdapter().describe_connection(row) == ConnectionSummary(
            label="parent@example.com"
        )


async def test_wizard_connect_and_status_through_the_adapter(engine: Engine) -> None:
    """Same stored row and the same status label as before WS8a."""
    with Session(engine) as s:
        service = WizardService(
            s,
            provider_factory=lambda aid: VoipMsWizardProviderRepository(
                VoipMsAccess(AsyncMock())
            ),
            adapter=VoipMsAdapter(),
        )
        await service.start_wizard(USER, ACCOUNT, WizardPath.FULL)
        with patch.object(
            VoipMsWizardProviderRepository,
            "from_credentials",
            return_value=VoipMsWizardProviderRepository(
                VoipMsAccess(_wizard_repo("40.00"))
            ),
        ):
            result = await service.connect_account(
                USER, ACCOUNT, "parent@example.com", "api_pw"
            )
        assert (result.balance, result.server_ip) == ("40.00", "203.0.113.9")
        rows = ProviderAccountRepository(s).list_by_account(ACCOUNT)
        assert [(r.provider, r.provider_native_id) for r in rows] == [("voipms", "")]
        creds = VoipMsCredentials.from_provider_account(rows[0])
        assert (creds.api_username, creds.api_password) == (
            "parent@example.com",
            "api_pw",
        )
        status = await service.get_status(USER, ACCOUNT)
        assert status.account_connected is True
        assert status.account_username == "parent@example.com"


# --- snapshot capability ----------------------------------------------------------


def test_snapshot_409_with_zero_provider_calls_when_capability_false(
    engine: Engine,
) -> None:
    client = AsyncMock()
    caps = replace(VOIPMS_CAPABILITIES, account_snapshot=False)

    def _bind(
        session: Session, account_id: uuid.UUID, did: str | None = None
    ) -> BoundProvider:
        return VoipMsBoundProvider(
            session, fake_provider_account(), VoipMsAccess(client), caps
        )

    with patch("app.routers.diagnostics.get_provider", side_effect=_bind):
        resp = http.get("/api/diagnostics/snapshot", headers=CSRF_HEADERS)
    assert resp.status_code == 409
    assert resp.json() == {"detail": "Not available on this deployment"}
    assert [c[0] for c in client.mock_calls] == ["close"]


def test_base_bound_provider_refuses_snapshot_without_capability() -> None:
    fake = FakeBound(fake_provider_account(), FakeAdapter.capabilities)
    with pytest.raises(CapabilityUnavailableError):
        fake.account_snapshot()


# --- /health ------------------------------------------------------------------


@pytest.mark.parametrize("reachable", [True, False])
def test_health_uses_adapter_ping_and_fields_agree(reachable: bool) -> None:
    with patch.object(VoipMsAdapter, "ping", AsyncMock(return_value=reachable)):
        data = http.get("/api/health").json()
    expected = "reachable" if reachable else "unavailable"
    assert data["provider"] == expected
    assert data["voipms"] == data["provider"]
