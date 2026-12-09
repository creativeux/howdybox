"""WS6 — provider scope: credential kinds, resolvers, the tenancy invariant,
scoped repository behaviour, the time-condition filter, mailbox allocation and
the extracted transport. The end-to-end shared-tenancy isolation suite is
``test_shared_tenancy_isolation.py``. No live provider calls.
"""

import json
import logging
import uuid
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from unittest.mock import patch

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.clients.voipms import (
    IndeterminateReason,
    VoipMsClient,
    VoipMsError,
    VoipMsIndeterminateError,
)
from app.clients.voipms_transport import VoipMsTransport
from app.config import settings
from app.db import get_session
from app.dependencies import get_current_account_id, get_provider
from app.encryption import encrypt
from app.main import app
from app.models.provider import Provider, ProviderAccount
from app.models.provisioning import ProviderTenancy, PurchaseRequest
from app.models.wizard import (
    BillingType,
    DIDNotAvailableError,
    ProvisionedDID,
    WizardPath,
    WizardStep,
)
from app.providers.base import ProviderAccessUnavailableError
from app.providers.credentials import (
    CREDENTIAL_RESOLVERS,
    CredentialResolverRegistrationError,
    register_credential_resolver,
    resolve_credentials,
)
from app.repositories.parental_controls import ParentalControlsRepository
from app.repositories.protocols import (
    BalanceRepository,
    ProviderLookupError,
    ProviderWriteUnconfirmedError,
)
from app.repositories.voipms.adapter import VoipMsAdapter, VoipMsBoundProvider
from app.repositories.voipms.balance import VoipMsBalanceRepository
from app.repositories.voipms.cdr import VoipMsCdrRepository
from app.repositories.voipms.credentials import (
    VoipMsCredentials,
    VoipMsDelegatedCredentials,
    VoipMsDirectCredentials,
    delegated_credentials_payload,
    load_stored_credentials,
    parse_stored_credentials,
)
from app.repositories.voipms.diagnostics import VoipMsDiagnosticsRepository
from app.repositories.voipms.line_directory import VoipMsLineDirectoryRepository
from app.repositories.voipms.parental_controls import (
    VoipMsParentalControlsRepository,
)
from app.repositories.voipms.remediation import VoipMsRemediationRepository
from app.repositories.voipms.routing import resolve_did_to_sub_account
from app.repositories.voipms.scope import (
    DidFees,
    OwnedProviderRefs,
    VoipMsAccess,
    VoipMsScope,
    provider_today,
    refresh_billing_date,
    usable_billing_date,
)
from app.repositories.voipms.wizard import VoipMsWizardProviderRepository
from app.services.provisioning import register_strategy
from app.services.wizard import WizardService
from tests.conftest import CSRF_HEADERS
from tests.voipms_world import Cdr, Did, FakeVoipMs, Mailbox, SubAccount, VoipMsWorld

ACCOUNT = uuid.UUID("cccccccc-0000-0000-0000-000000000003")
USER = uuid.UUID("cccccccc-0000-0000-0000-0000000000aa")
CLIENT_A = "300001"
CLIENT_B = "300002"
SUB_A = "100000_alpha"
SUB_B = "100000_bravo"
DID_A = "3035550001"
DID_B = "3035550002"
RESOLVER = "test_operator"
OPERATOR = {"api_username": "operator@example.com", "api_password": "op-s3cret"}

http = TestClient(app)


# --- fixtures -------------------------------------------------------------------


@pytest.fixture(autouse=True)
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
def engine(tmp_path) -> Iterator[Engine]:
    eng = create_engine(
        f"sqlite:///{tmp_path / 'scope.db'}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(eng)

    def _session() -> Iterator[Session]:
        with Session(eng) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    yield eng
    eng.dispose()


class StaticResolver:
    def __init__(self, slug: str = RESOLVER, value: Mapping[str, str] = OPERATOR):
        self.slug = slug
        self._value = value
        self.calls = 0

    def resolve(self) -> Mapping[str, str]:
        self.calls += 1
        return dict(self._value)


class SharedStrategy:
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


@pytest.fixture
def shared(monkeypatch: pytest.MonkeyPatch) -> None:
    register_strategy(SharedStrategy())
    monkeypatch.setattr(settings, "provisioning_strategy", "shared_test")


def _world() -> VoipMsWorld:
    return VoipMsWorld(
        known_clients={CLIENT_A, CLIENT_B},
        dids=[
            Did(DID_A, f"account:{SUB_A}", CLIENT_A),
            Did(DID_B, f"account:{SUB_B}", CLIENT_B),
        ],
        sub_accounts=[
            SubAccount("1", SUB_A, CLIENT_A, callerid_number=DID_A),
            SubAccount("2", SUB_B, CLIENT_B, callerid_number=DID_B),
        ],
        mailboxes=[Mailbox("7171"), Mailbox("8282")],
        balances={CLIENT_A: "12.34", CLIENT_B: "56.78"},
    )


def _scope(client_id: str = CLIENT_A, **kw: object) -> VoipMsScope:
    return VoipMsScope(client_id=client_id, **kw)  # type: ignore[arg-type]


def _access(
    world: VoipMsWorld,
    scope: VoipMsScope | None = None,
    *,
    tcs: frozenset[str] = frozenset(),
    boxes: frozenset[str] = frozenset(),
) -> VoipMsAccess:
    return VoipMsAccess(
        FakeVoipMs(world),  # type: ignore[arg-type]
        scope=scope,
        owned=OwnedProviderRefs(time_conditions=lambda: tcs, voicemails=lambda: boxes),
    )


def _delegated_row(
    account_id: uuid.UUID = ACCOUNT,
    *,
    resolver: str = RESOLVER,
    scope: VoipMsScope | None = None,
) -> ProviderAccount:
    return ProviderAccount(
        account_id=account_id,
        provider=Provider.VOIPMS,
        encrypted_credentials=encrypt(
            delegated_credentials_payload(resolver, scope or _scope())
        ),
    )


def _direct_row(account_id: uuid.UUID = ACCOUNT) -> ProviderAccount:
    return ProviderAccount(
        account_id=account_id,
        provider=Provider.VOIPMS,
        encrypted_credentials=VoipMsCredentials("me@example.com", "pw").to_encrypted(),
    )


# --- credential kinds -----------------------------------------------------------


def test_legacy_blob_without_kind_parses_as_direct() -> None:
    blob = json.dumps({"api_username": "me@example.com", "api_password": "pw"})
    parsed = parse_stored_credentials(blob)
    assert isinstance(parsed, VoipMsDirectCredentials)
    assert (parsed.kind, parsed.api_username) == ("direct", "me@example.com")


def test_direct_blob_is_written_kind_less_and_byte_identical() -> None:
    payload = VoipMsCredentials("me@example.com", "pw").to_payload()
    assert payload == '{"api_username": "me@example.com", "api_password": "pw"}'


def test_round_trip_both_kinds() -> None:
    direct = parse_stored_credentials(
        json.dumps({"kind": "direct", "api_username": "u", "api_password": "p"})
    )
    assert isinstance(direct, VoipMsDirectCredentials)

    scope = _scope(
        package_id="77",
        did_fees=DidFees(monthly="1.50", setup="0.00", minute="0.01"),
    )
    row = _delegated_row(scope=scope)
    loaded = load_stored_credentials(row)
    assert isinstance(loaded, VoipMsDelegatedCredentials)
    assert (loaded.resolver, loaded.scope) == (RESOLVER, scope)
    # A delegated row holds no secret.
    assert "api_password" not in delegated_credentials_payload(RESOLVER, scope)


def test_malformed_blob_is_access_unavailable_without_content() -> None:
    with pytest.raises(ProviderAccessUnavailableError) as ei:
        parse_stored_credentials('{"kind": "delegated", "secret": "zzz"}')
    assert "zzz" not in str(ei.value)


def test_direct_value_object_refuses_a_delegated_row() -> None:
    with pytest.raises(ProviderAccessUnavailableError):
        VoipMsCredentials.from_provider_account(_delegated_row())


def test_direct_credentials_repr_hides_the_password() -> None:
    assert "pw" not in repr(VoipMsCredentials("me@example.com", "pw"))
    assert "op-s3cret" not in repr(VoipMsDirectCredentials(**OPERATOR))


# --- resolver registry ----------------------------------------------------------


def test_resolver_registry_duplicate_and_lookup() -> None:
    register_credential_resolver(StaticResolver())
    with pytest.raises(CredentialResolverRegistrationError):
        register_credential_resolver(StaticResolver())
    assert resolve_credentials("voipms", RESOLVER) == OPERATOR


def test_unregistered_resolver_is_access_unavailable() -> None:
    assert CREDENTIAL_RESOLVERS == {}  # OSS registers none
    with pytest.raises(ProviderAccessUnavailableError):
        resolve_credentials("voipms", "nope")


def test_failing_resolver_never_echoes_its_message() -> None:
    class Broken:
        slug = "broken"

        def resolve(self) -> Mapping[str, str]:
            raise RuntimeError("vault token abc123 expired")

    register_credential_resolver(Broken())
    with pytest.raises(ProviderAccessUnavailableError) as ei:
        resolve_credentials("voipms", "broken")
    assert "abc123" not in str(ei.value)


# --- tenancy invariant (bind) ---------------------------------------------------


@pytest.fixture
def client_cls() -> Iterator[list[FakeVoipMs]]:
    world = _world()
    built: list[FakeVoipMs] = []

    def _make(username: str, password: str) -> FakeVoipMs:
        assert (username, password) == (
            OPERATOR["api_username"],
            OPERATOR["api_password"],
        )
        fake = FakeVoipMs(world, username, password)
        built.append(fake)
        return fake

    with patch("app.repositories.voipms.adapter.VoipMsClient", side_effect=_make):
        yield built


def test_delegated_row_binds_scoped_under_shared(client_cls) -> None:
    register_credential_resolver(StaticResolver())
    bound = VoipMsAdapter().bind(
        None,  # type: ignore[arg-type]  # owned refs are read lazily
        _delegated_row(),
        tenancy=ProviderTenancy.SHARED,
    )
    assert isinstance(bound, VoipMsBoundProvider)
    assert bound._access.scope == _scope()
    assert bound.capabilities.account_snapshot is False
    assert len(client_cls) == 1


def test_direct_row_binds_unscoped_under_dedicated() -> None:
    with patch("app.repositories.voipms.adapter.VoipMsClient") as cls:
        bound = VoipMsAdapter().bind(
            None,  # type: ignore[arg-type]
            _direct_row(),
            tenancy=ProviderTenancy.DEDICATED,
        )
    cls.assert_called_once_with("me@example.com", "pw")
    assert isinstance(bound, VoipMsBoundProvider)
    assert bound._access.scope is None
    assert bound.capabilities.account_snapshot is True


@pytest.mark.parametrize(
    ("row", "tenancy"),
    [
        (_direct_row, ProviderTenancy.SHARED),
        (_delegated_row, ProviderTenancy.DEDICATED),
    ],
    ids=["direct-under-shared", "delegated-under-dedicated"],
)
def test_kind_tenancy_mismatch_builds_no_client(row, tenancy) -> None:
    register_credential_resolver(StaticResolver())
    with (
        patch("app.repositories.voipms.adapter.VoipMsClient") as cls,
        pytest.raises(ProviderAccessUnavailableError),
    ):
        VoipMsAdapter().bind(None, row(), tenancy=tenancy)  # type: ignore[arg-type]
    cls.assert_not_called()


def test_unregistered_resolver_builds_no_client() -> None:
    with (
        patch("app.repositories.voipms.adapter.VoipMsClient") as cls,
        pytest.raises(ProviderAccessUnavailableError),
    ):
        VoipMsAdapter().bind(
            None,  # type: ignore[arg-type]
            _delegated_row(),
            tenancy=ProviderTenancy.SHARED,
        )
    cls.assert_not_called()


def test_resolver_mapping_of_the_wrong_shape_is_access_unavailable() -> None:
    register_credential_resolver(StaticResolver(value={"token": "t"}))
    with pytest.raises(ProviderAccessUnavailableError):
        VoipMsAdapter().bind(
            None,  # type: ignore[arg-type]
            _delegated_row(),
            tenancy=ProviderTenancy.SHARED,
        )


# --- over HTTP: 503 for every access failure ------------------------------------


def _seed(engine: Engine, row: ProviderAccount) -> None:
    with Session(engine) as s:
        s.add(row)
        s.commit()


@pytest.mark.parametrize(
    ("row", "is_shared", "register"),
    [
        (_delegated_row, True, False),  # unregistered resolver
        (_direct_row, True, True),  # kind contradicts SHARED
        (_delegated_row, False, True),  # kind contradicts DEDICATED
    ],
    ids=["unregistered-resolver", "direct-under-shared", "delegated-under-dedicated"],
)
def test_access_failures_are_503_never_401(
    engine, monkeypatch, row, is_shared, register
) -> None:
    if is_shared:
        register_strategy(SharedStrategy())
        monkeypatch.setattr(settings, "provisioning_strategy", "shared_test")
    if register:
        register_credential_resolver(StaticResolver())
    _seed(engine, row())
    app.dependency_overrides[get_current_account_id] = lambda: ACCOUNT
    with patch("app.repositories.voipms.adapter.VoipMsClient") as cls:
        resp = http.get("/api/balance", headers=CSRF_HEADERS)
    assert resp.status_code == 503
    assert resp.json() == {
        "detail": "Phone service is not available. Please try again later."
    }
    cls.assert_not_called()


def test_provider_rejecting_the_scope_is_503_not_retried(
    engine, shared, client_cls
) -> None:
    register_credential_resolver(StaticResolver())
    _seed(engine, _delegated_row(scope=_scope("999999")))  # unknown to provider
    app.dependency_overrides[get_current_account_id] = lambda: ACCOUNT
    resp = http.get("/api/balance", headers=CSRF_HEADERS)
    assert resp.status_code == 503
    world = client_cls[0].world
    assert world.methods() == ["getResellerBalance"]  # once, never unscoped


# --- check_connection / complete_account_connection on a delegated row ----------


async def test_check_connection_delegated_makes_one_scoped_read(client_cls) -> None:
    register_credential_resolver(StaticResolver())
    row = _delegated_row()
    await VoipMsAdapter().check_connection(
        None,  # type: ignore[arg-type]
        row,
        tenancy=ProviderTenancy.SHARED,
    )
    assert client_cls[0].world.calls == [("getResellerBalance", {"client": CLIENT_A})]
    assert client_cls[0].closed == 1


async def test_check_connection_rejected_scope_is_access_unavailable(
    client_cls,
) -> None:
    register_credential_resolver(StaticResolver())
    with pytest.raises(ProviderAccessUnavailableError):
        await VoipMsAdapter().check_connection(
            None,  # type: ignore[arg-type]
            _delegated_row(scope=_scope("999999")),
            tenancy=ProviderTenancy.SHARED,
        )


async def test_check_connection_bad_deployment_credential_is_never_401() -> None:
    register_credential_resolver(StaticResolver())

    class Rejecting(FakeVoipMs):
        async def get_reseller_balance(self, client: str):  # type: ignore[override]
            raise VoipMsError("invalid_credentials")

    with (
        patch(
            "app.repositories.voipms.adapter.VoipMsClient",
            side_effect=lambda u, p: Rejecting(_world()),
        ),
        pytest.raises(ProviderAccessUnavailableError),
    ):
        await VoipMsAdapter().check_connection(
            None,  # type: ignore[arg-type]
            _delegated_row(),
            tenancy=ProviderTenancy.SHARED,
        )


async def test_complete_account_connection_unregistered_resolver_is_503(
    engine, shared
) -> None:
    with Session(engine) as s:
        row = _delegated_row()
        s.add(row)
        s.commit()
        service = WizardService(
            s,
            provider_factory=lambda aid: get_provider(s, aid).provisioning(),
            adapter=VoipMsAdapter(),
        )
        await service.start_wizard(USER, ACCOUNT, WizardPath.FULL)
        with (
            patch("app.repositories.voipms.adapter.VoipMsClient") as cls,
            pytest.raises(ProviderAccessUnavailableError),
        ):
            await service.complete_account_connection(USER, ACCOUNT, row.id)
        cls.assert_not_called()
        ws = service._wizard_repo.get_active_session(USER, ACCOUNT)
        assert ws.current_step == WizardStep.ACCOUNT_CONNECTION


async def test_complete_account_connection_delegated_row_advances(
    engine, shared, client_cls
) -> None:
    register_credential_resolver(StaticResolver())
    with Session(engine) as s:
        row = _delegated_row()
        s.add(row)
        s.commit()
        service = WizardService(
            s,
            provider_factory=lambda aid: get_provider(s, aid).provisioning(),
            adapter=VoipMsAdapter(),
        )
        await service.start_wizard(USER, ACCOUNT, WizardPath.FULL)
        status = await service.complete_account_connection(USER, ACCOUNT, row.id)
    assert status.current_step == WizardStep.HARDWARE_GUIDE
    assert status.account_username == "Managed phone service"
    assert client_cls[0].world.methods() == ["getResellerBalance"]


# --- scoped repositories ---------------------------------------------------------


async def test_line_directory_lists_only_the_households_numbers() -> None:
    world = _world()
    repo = VoipMsLineDirectoryRepository(_access(world, _scope()))
    assert [d.did for d in await repo.list_dids()] == [DID_A]
    assert world.calls == [("getDIDsInfo", {"client": CLIENT_A})]


async def test_line_directory_unscoped_is_todays_call() -> None:
    world = _world()
    repo = VoipMsLineDirectoryRepository(_access(world))
    assert [d.did for d in await repo.list_dids()] == [DID_A, DID_B]
    assert world.calls == [("getDIDsInfo", {})]


async def test_scoped_voicemails_are_the_households_own_only() -> None:
    world = _world()
    world.dids[0].routing = "vm:7171"  # A's own DID routes to its mailbox
    repo = VoipMsLineDirectoryRepository(_access(world, _scope()))
    assert [v.mailbox for v in await repo.list_voicemails()] == ["7171"]

    # A recorded mailbox counts too, even when no DID routes to it.
    world.dids[0].routing = f"account:{SUB_A}"
    recorded = VoipMsParentalControlsRepository(
        _access(world, _scope(), boxes=frozenset({"7171"}))
    )
    assert [v.mailbox for v in await recorded.list_voicemails()] == ["7171"]

    # Nothing owned → nothing listed, never the unfiltered list.
    none = VoipMsParentalControlsRepository(_access(world, _scope()))
    assert await none.list_voicemails() == []


async def test_scoped_balance_is_the_clients_ledger() -> None:
    world = _world()
    balance = await VoipMsBalanceRepository(_access(world, _scope())).fetch_balance()
    assert balance.current_balance == "12.34"
    assert world.methods() == ["getResellerBalance"]

    wizard = VoipMsWizardProviderRepository(_access(world, _scope(CLIENT_B)))
    assert await wizard.get_balance() == "56.78"


async def test_scoped_call_history_uses_reseller_cdr_normalized_to_utc() -> None:
    """Same normalization as getCDR across a DST boundary (unverified live for
    getResellerCDR — see the README's open live check)."""
    world = _world()
    world.cdrs = [
        # Summer (EDT): timezone=0 reads UTC+1 → 13:00Z.
        Cdr("s", CLIENT_A, "incoming", DID_A, "5551110000", date="2026-07-15 14:00:00"),
        # Winter (EST): timezone=0 is UTC.
        Cdr("w", CLIENT_A, "incoming", DID_A, "5551110000", date="2026-01-15 14:00:00"),
        Cdr("foreign", CLIENT_B, "incoming", DID_B, "5552220000"),
    ]
    repo = VoipMsCdrRepository(_access(world, _scope()))
    calls = await repo.fetch_calls(date_from="d", date_to="d", did=None)
    assert {c.id: c.date for c in calls} == {
        "s": "2026-07-15T13:00:00Z",
        "w": "2026-01-15T14:00:00Z",
    }
    assert {m for m in world.methods()} == {"getResellerCDR"}
    assert all(p["client"] == CLIENT_A for _, p in world.calls)
    assert all(p["timezone"] == "0" for _, p in world.calls)


async def test_scoped_call_history_with_no_calls_is_empty() -> None:
    world = _world()
    repo = VoipMsCdrRepository(_access(world, _scope()))
    assert await repo.fetch_calls(date_from="d", date_to="d", did=None) == []


async def test_scoped_diagnostics_never_lists_every_sub_account() -> None:
    world = _world()
    repo = VoipMsDiagnosticsRepository(_access(world, _scope()))
    await repo.fetch_line_diagnostics(account=None, did=None)
    assert ("getSubAccounts", {"account": CLIENT_A}) in world.calls


async def test_scoped_sub_account_fallback_scan() -> None:
    world = _world()
    world.dids[0].routing = "sys:hangup"  # forces the callerid fallback
    repo = VoipMsParentalControlsRepository(_access(world, _scope()))
    account, _ = await repo.resolve_sub_account(DID_A)
    assert account == SUB_A
    assert ("getSubAccounts", {"account": CLIENT_A}) in world.calls
    assert ("getSubAccounts", {}) not in world.calls


async def test_scoped_line_creation_carries_client_and_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.repositories.voipms.wizard.provider_today", lambda: "2026-12-09"
    )
    world = _world()
    repo = VoipMsWizardProviderRepository(_access(world, _scope(package_id="77")))
    result = await repo.create_sub_account(username="kid", password="x")
    assert result.account == "100000_kid"
    create = next(p for m, p in world.calls if m == "createSubAccount")
    assert (create["reseller_client"], create["reseller_package"]) == (CLIENT_A, "77")
    # A packaged line is refused without a billing date (not in the past).
    assert create["reseller_nextbilling"] == "2026-12-09"
    # The pre-create snapshot lists only the household's sub-accounts.
    assert ("getSubAccounts", {"account": CLIENT_A}) in world.calls


async def test_scoped_line_creation_without_package() -> None:
    world = _world()
    repo = VoipMsWizardProviderRepository(_access(world, _scope()))
    await repo.create_sub_account(username="kid", password="x")
    create = next(p for m, p in world.calls if m == "createSubAccount")
    assert create["reseller_client"] == CLIENT_A
    assert "reseller_package" not in create
    assert "reseller_nextbilling" not in create


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # EST (UTC-5): 03:30 UTC on 9 Dec is still 8 Dec in New York.
        (datetime(2026, 12, 9, 3, 30, tzinfo=UTC), "2026-12-08"),
        (datetime(2026, 12, 9, 5, 0, tzinfo=UTC), "2026-12-09"),
        # EDT (UTC-4): 03:30 UTC on 9 Jul is 8 Jul; 04:00 UTC is 9 Jul.
        (datetime(2026, 7, 9, 3, 30, tzinfo=UTC), "2026-07-08"),
        (datetime(2026, 7, 9, 4, 0, tzinfo=UTC), "2026-07-09"),
    ],
)
def test_provider_today_is_the_eastern_date(now: datetime, expected: str) -> None:
    assert provider_today(now) == expected


_NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        ("2027-01-15", "2027-01-15"),  # future: kept
        ("2026-12-09", "2026-12-09"),  # today: kept
        ("2026-11-30", "2026-12-09"),  # past: today
        ("", "2026-12-09"),  # none: today
        ("0000-00-00", "2026-12-09"),  # not a date: today
    ],
)
def test_usable_billing_date(stored: str, expected: str) -> None:
    assert usable_billing_date(stored, _NOW) == expected


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        (
            {"reseller_package": "77", "reseller_nextbilling": "2026-11-30"},
            "2026-12-09",
        ),
        (
            {"reseller_package": "77", "reseller_nextbilling": "2027-01-15"},
            "2027-01-15",
        ),
        ({"reseller_package": "77"}, "2026-12-09"),  # none on record: today
        # A line on no package goes back exactly as the provider reported it.
        ({"reseller_package": "0", "reseller_nextbilling": "2020-01-01"}, "2020-01-01"),
        ({"reseller_nextbilling": "0000-00-00"}, "0000-00-00"),
        ({}, None),
    ],
)
def test_refresh_billing_date(params: dict[str, str], expected: str | None) -> None:
    refreshed = refresh_billing_date({"id": "1", **params}, _NOW)
    assert refreshed.get("reseller_nextbilling") == expected
    assert refreshed["id"] == "1"


async def _configure(world: VoipMsWorld, scope: VoipMsScope | None) -> dict:
    repo = VoipMsWizardProviderRepository(_access(world, scope))
    await repo.configure_sub_account(id="1", password="x", max_expiry="120")
    return next(p for m, p in world.calls if m == "setSubAccount")


@pytest.mark.parametrize(
    ("stored", "expected"),
    [("2999-01-01", "2999-01-01"), ("2020-01-01", None), ("", None)],
)
async def test_scoped_configure_keeps_the_line_on_its_package(
    stored: str, expected: str | None
) -> None:
    """setSubAccount replaces every setting, so the wizard's configure names
    the household's client and package again and keeps a usable billing
    date (the line's own, or today when it has none or it is past)."""
    world = _world()
    world.sub_accounts[0].nextbilling = stored
    sent = await _configure(world, _scope(package_id="77"))
    assert (sent["reseller_client"], sent["reseller_package"]) == (CLIENT_A, "77")
    assert sent["reseller_nextbilling"] == (expected or provider_today())
    assert sent["max_expiry"] == "120"
    # Read through the household's listing only.
    assert ("getSubAccounts", {"account": CLIENT_A}) in world.calls


async def test_scoped_configure_without_package_names_only_the_client() -> None:
    world = _world()
    sent = await _configure(world, _scope())
    assert sent["reseller_client"] == CLIENT_A
    assert "reseller_package" not in sent
    assert "reseller_nextbilling" not in sent
    assert world.methods().count("getSubAccounts") == 0


async def test_unscoped_configure_sends_no_reseller_fields() -> None:
    world = _world()
    sent = await _configure(world, None)
    assert not any(k.startswith("reseller_") for k in sent)
    assert world.methods().count("getSubAccounts") == 0


async def test_lock_international_moves_a_past_billing_date_to_today() -> None:
    world = _world()
    repo = VoipMsParentalControlsRepository(_access(world, _scope()))
    config = {
        "id": "1",
        "account": SUB_A,
        "reseller_package": "77",
        "reseller_nextbilling": "2020-01-01",
    }
    await repo.set_lock_international(config, True)
    sent = next(p for m, p in world.calls if m == "setSubAccount")
    assert sent["reseller_nextbilling"] == provider_today()
    assert sent["lock_international"] == "1"


async def test_registration_fix_moves_a_past_billing_date_to_today() -> None:
    world = _world()
    world.sub_accounts[0].package = "77"
    world.sub_accounts[0].nextbilling = "2020-01-01"
    repo = VoipMsRemediationRepository(_access(world, _scope()))
    await repo.ensure_max_expiry(SUB_A, "120")
    sent = next(p for m, p in world.calls if m == "setSubAccount")
    assert sent["reseller_nextbilling"] == provider_today()
    assert sent["max_expiry"] == "120"


async def test_scoped_sub_account_read_back_never_adopts_another_households() -> None:
    """An indeterminate create whose read-back would find a same-named
    sub-account of another household adopts nothing (WS7 + WS6)."""
    world = _world()

    class Lossy(FakeVoipMs):
        async def create_sub_account(self, **params: str):  # type: ignore[override]
            self._record("createSubAccount", **params)
            # Meanwhile another household's same-named line exists.
            self.world.sub_accounts.append(
                SubAccount("9", f"100000_{params['username']}", CLIENT_B)
            )
            raise VoipMsIndeterminateError(
                IndeterminateReason.EMPTY_BODY, "invalid_response", "empty"
            )

    repo = VoipMsWizardProviderRepository(
        VoipMsAccess(Lossy(world), scope=_scope())  # type: ignore[arg-type]
    )
    with pytest.raises(ProviderWriteUnconfirmedError):
        await repo.create_sub_account(username="kid", password="x")
    listings = [p for m, p in world.calls if m == "getSubAccounts"]
    assert listings and all(p == {"account": CLIENT_A} for p in listings)


@pytest.mark.parametrize(
    ("fees", "expected"),
    [
        (
            DidFees(monthly="1.50", setup="2.00", minute="0.02"),
            ("1.50", "2.00", "0.02"),
        ),
        (None, ("0.00", "0.00", "0.00")),  # absent → assigned at no charge
    ],
)
async def test_scoped_order_assigns_the_number_in_one_call(fees, expected) -> None:
    world = _world()
    repo = VoipMsWizardProviderRepository(_access(world, _scope(did_fees=fees)))
    await repo.order_did(
        did="7205550199",
        routing=f"account:{SUB_A}",
        pop="5",
        dialtime=60,
        cnam=0,
        billing_type=1,
    )
    orders = [p for m, p in world.calls if m == "orderDID"]
    assert len(orders) == 1
    order = orders[0]
    assert order["account"] == SUB_A
    assert (order["monthly"], order["setup"], order["minute"]) == expected
    assert world.dids[-1].client == CLIENT_A


async def test_unscoped_order_and_create_send_no_reseller_parameters() -> None:
    world = _world()
    repo = VoipMsWizardProviderRepository(_access(world))
    await repo.create_sub_account(username="kid", password="x")
    await repo.order_did(
        did="7205550199",
        routing="account:100000_kid",
        pop="5",
        dialtime=60,
        cnam=0,
        billing_type=1,
    )
    for method, params in world.calls:
        assert "client" not in params
        assert not any(k.startswith("reseller_") for k in params)
        if method == "orderDID":
            assert not {"account", "monthly", "setup", "minute"} & set(params)


async def test_repository_maps_rejected_scope_to_access_unavailable() -> None:
    world = _world()
    repo = VoipMsLineDirectoryRepository(_access(world, _scope("999999")))
    with pytest.raises(ProviderAccessUnavailableError):
        await repo.list_dids()


# --- time-condition filter (shared tenancy only) -------------------------------


def _tc_world() -> VoipMsWorld:
    from app.repositories.voipms.models.diagnostics import VoipMsTimeCondition

    world = _world()
    world.dids[0].routing = "tc:11"
    world.time_conditions = [
        VoipMsTimeCondition(
            timecondition="11", routing_match=f"account:{SUB_A}", routing_nomatch=""
        ),
        # Foreign under shared tenancy: another household's condition. Under
        # dedicated tenancy: one made in the provider portal (or a drifted id).
        VoipMsTimeCondition(
            timecondition="22", routing_match=f"account:{SUB_B}", routing_nomatch=""
        ),
    ]
    return world


async def test_shared_tenancy_resolves_only_stored_time_conditions() -> None:
    world = _tc_world()
    owned = _access(world, _scope(), tcs=frozenset({"11"}))
    assert await resolve_did_to_sub_account(owned, DID_A) == SUB_A

    # The routing names a condition not stored for the account: unknown.
    world.dids[0].routing = "tc:22"
    assert await resolve_did_to_sub_account(owned, DID_A) is None


async def test_dedicated_tenancy_resolves_an_unrecorded_time_condition() -> None:
    """The whole provider account is the household's: a condition HowdyBox did
    not record (portal-made, or a drifted stored id) still resolves."""
    world = _tc_world()
    world.dids[0].routing = "tc:22"
    access = _access(world, None, tcs=frozenset({"11"}))
    assert await resolve_did_to_sub_account(access, DID_A) == SUB_B


async def test_dedicated_call_log_scopes_outgoing_cdrs_via_unrecorded_tc() -> None:
    world = _tc_world()
    world.dids[0].routing = "tc:22"
    repo = VoipMsCdrRepository(_access(world, None, tcs=frozenset()))
    await repo.fetch_calls(date_from="d", date_to="d", did=DID_A)
    outgoing = [
        p for m, p in world.calls if m == "getCDR" and p["calltype"] == "outgoing"
    ]
    assert len(outgoing) == 1
    assert outgoing[0]["account"] == SUB_B


async def test_shared_diagnostics_ignore_a_foreign_time_condition() -> None:
    world = _tc_world()
    world.dids[0].routing = "tc:22"
    repo = VoipMsDiagnosticsRepository(_access(world, _scope(), tcs=frozenset({"11"})))
    line = await repo.fetch_line_diagnostics(account=SUB_B, did=DID_A)
    assert line.did_routing is not None
    assert line.did_routing.routes_to_sub_account is False


async def test_dedicated_diagnostics_follow_an_unrecorded_time_condition() -> None:
    world = _tc_world()
    world.dids[0].routing = "tc:22"
    repo = VoipMsDiagnosticsRepository(_access(world, None, tcs=frozenset({"11"})))
    line = await repo.fetch_line_diagnostics(account=SUB_B, did=DID_A)
    assert line.did_routing is not None
    assert line.did_routing.routes_to_sub_account is True


def test_owned_refs_read_the_accounts_own_rows(engine) -> None:
    from datetime import time

    from app.models.parental_controls import ScheduleType
    from app.repositories.voipms.adapter import owned_refs

    other = uuid.uuid4()
    with Session(engine) as s:
        for acct, did, box, tc in (
            (ACCOUNT, DID_A, "7171", "11"),
            (other, DID_B, "8282", "22"),
        ):
            repo = ParentalControlsRepository(s, acct)
            repo.create_controls(did, "sub", box)
            sched = repo.upsert_schedule(did, ScheduleType.WEEKDAY, time(7), time(20))
            repo.update_schedule_tc_id(sched.id, tc)
        s.commit()
        row = ProviderAccount(
            account_id=ACCOUNT, provider="voipms", encrypted_credentials=""
        )
        refs = owned_refs(s, row)
        assert refs.time_conditions() == frozenset({"11"})
        assert refs.voicemails() == frozenset({"7171"})


# --- fleet-wide mailbox namespace ------------------------------------------------


async def test_mailbox_allocation_picks_again_when_taken() -> None:
    world = _world()
    world.mailboxes.append(Mailbox("101"))  # another household's box
    repo = VoipMsParentalControlsRepository(_access(world, _scope()))
    created = await repo.create_voicemail(digits="101", name="HB", password="pw")
    assert created != "101"
    assert [m for m, _ in world.calls] == ["createVoicemail", "createVoicemail"]
    assert any(m.mailbox == created for m in world.mailboxes)


async def test_mailbox_allocation_gives_up_after_three_attempts() -> None:
    class AlwaysTaken(FakeVoipMs):
        async def create_voicemail(self, digits, name, password, email=""):  # type: ignore[override]
            self._record("createVoicemail", digits=digits)
            raise VoipMsError("used_number")

    world = _world()
    repo = VoipMsParentalControlsRepository(
        VoipMsAccess(AlwaysTaken(world), scope=_scope())  # type: ignore[arg-type]
    )
    with pytest.raises(ProviderLookupError):
        await repo.create_voicemail(digits="101", name="HB", password="pw")
    assert world.methods().count("createVoicemail") == 3


async def test_mailbox_first_choice_is_kept_when_free() -> None:
    world = _world()
    repo = VoipMsParentalControlsRepository(_access(world))
    assert await repo.create_voicemail(digits="101", name="HB", password="pw") == "101"


# --- WS7 read-back under shared tenancy ------------------------------------------


async def _service_at_did_purchase(
    session: Session, repo: VoipMsWizardProviderRepository, strategy: object
) -> WizardService:
    service = WizardService(
        session,
        provider_factory=lambda aid: repo,
        adapter=VoipMsAdapter(),
        strategy=strategy,  # type: ignore[arg-type]
    )
    await service.start_wizard(USER, ACCOUNT, WizardPath.HAS_HARDWARE)
    ws = service._wizard_repo.get_active_session(USER, ACCOUNT)
    service._wizard_repo.advance_step(
        ws.id,
        WizardStep.SUB_ACCOUNT,
        step_data={
            "sub_account_name": SUB_A,
            "sub_account_id": "1",
            "encrypted_sub_account_password": encrypt("subpass"),
            "pop_server": "denver.voip.ms",
            "server_pop": "5",
        },
    )
    service._wizard_repo.set_current_step(ws.id, WizardStep.DID_PURCHASE)
    session.commit()
    return service


class _LostOrder(FakeVoipMs):
    """orderDID answers with an empty body and buys nothing."""

    async def order_did(self, did: str, routing: str, **kw: object):  # type: ignore[override]
        self._record("orderDID", did=did, routing=routing)
        raise VoipMsIndeterminateError(
            IndeterminateReason.EMPTY_BODY, "invalid_response", "empty"
        )


async def test_shared_read_back_of_another_households_number_is_not_adopted(
    engine,
) -> None:
    """The fake provider shows the number assigned to another household's
    sub-account: ``DIDNotAvailableError``, no ``phone`` row, the other
    household's row untouched."""
    world = _world()
    repo = VoipMsWizardProviderRepository(
        VoipMsAccess(_LostOrder(world), scope=_scope())  # type: ignore[arg-type]
    )
    with Session(engine) as s:
        service = await _service_at_did_purchase(s, repo, SharedStrategy())
        with pytest.raises(DIDNotAvailableError):
            await service.purchase_number(USER, ACCOUNT, DID_B, BillingType.PER_MINUTE)
        assert service._phone_repo.get_by_account(ACCOUNT) == []
        ws = service._wizard_repo.get_active_session(USER, ACCOUNT)
        assert ws.current_step == WizardStep.DID_PURCHASE
    assert world.methods().count("orderDID") == 1
    assert world.dids[1].routing == f"account:{SUB_B}"


async def test_shared_read_back_of_this_sessions_number_is_adopted(engine) -> None:
    world = _world()

    class BoughtButLost(_LostOrder):
        async def order_did(self, did: str, routing: str, **kw: object):  # type: ignore[override]
            self.world.dids.append(Did(did, routing, CLIENT_A))
            await super().order_did(did, routing, **kw)

    repo = VoipMsWizardProviderRepository(
        VoipMsAccess(BoughtButLost(world), scope=_scope())  # type: ignore[arg-type]
    )
    with Session(engine) as s:
        s.add(_delegated_row())
        service = await _service_at_did_purchase(s, repo, SharedStrategy())
        result = await service.purchase_number(
            USER, ACCOUNT, "7205550199", BillingType.PER_MINUTE
        )
        assert result.did == "7205550199"
        assert [p.did for p in service._phone_repo.get_by_account(ACCOUNT)] == [
            "7205550199"
        ]


def test_assert_adoptable_dedicated_ignores_assignment(engine) -> None:
    """Dedicated tenancy keeps WS7's rule only (no assignment check)."""
    with Session(engine) as s:
        service = WizardService(
            s,
            provider_factory=lambda aid: None,
            adapter=VoipMsAdapter(),  # type: ignore[arg-type,return-value]
        )
        service._assert_did_adoptable(
            ACCOUNT, ProvisionedDID(did="7205550199", routed_sub_account="x"), SUB_A
        )
        shared = WizardService(
            s,
            provider_factory=lambda aid: None,  # type: ignore[arg-type,return-value]
            adapter=VoipMsAdapter(),
            strategy=SharedStrategy(),  # type: ignore[arg-type]
        )
        with pytest.raises(DIDNotAvailableError):
            shared._assert_did_adoptable(
                ACCOUNT,
                ProvisionedDID(did="7205550199", routed_sub_account="x"),
                SUB_A,
            )


# --- transport ----------------------------------------------------------------------


async def test_transport_http_error_never_surfaces_url_or_password(
    monkeypatch, caplog
) -> None:
    transport = VoipMsTransport("me@example.com", "hunter2-secret")
    leaky = httpx.Request(
        "GET",
        "https://voip.ms/api/v1/rest.php?api_username=me%40example.com"
        "&api_password=hunter2-secret&method=getBalance",
    )

    async def _get(*args: object, **kwargs: object) -> httpx.Response:
        return httpx.Response(403, text="Forbidden", request=leaky)

    monkeypatch.setattr(transport._http, "get", _get)
    caplog.set_level(logging.DEBUG)
    with pytest.raises(VoipMsError) as ei:
        await transport.call("getBalance")
    assert "hunter2-secret" not in str(ei.value)
    assert "api_password" not in str(ei.value)
    assert ei.value.__cause__ is None
    assert "hunter2-secret" not in caplog.text
    assert "hunter2-secret" not in repr(transport)
    await transport.close()


async def test_client_composes_the_transport() -> None:
    client = VoipMsClient("u", "p")
    assert isinstance(client._transport, VoipMsTransport)
    assert client._http is client._transport._http
    await client.close()
    assert client._http.is_closed


# --- client additions (raw parameters only) ----------------------------------------


@pytest.fixture
def captured(monkeypatch) -> Iterator[tuple[VoipMsClient, list[dict[str, str]]]]:
    client = VoipMsClient("u", "p")
    sent: list[dict[str, str]] = []
    body: dict[str, object] = {"status": "success", "cdr": []}

    async def _get(url: str, params: dict[str, str]) -> httpx.Response:
        sent.append({k: v for k, v in params.items() if not k.startswith("api_")})
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(client._http, "get", _get)
    yield client, sent


async def test_client_additions_send_the_documented_parameters(captured) -> None:
    client, sent = captured
    await client.get_dids_info(client=CLIENT_A)
    await client.get_reseller_cdr(
        client=CLIENT_A, date_from="a", date_to="b", timezone=0, calltype="incoming"
    )
    with pytest.raises(Exception):  # noqa: B017 — balance body absent
        await client.get_reseller_balance(CLIENT_A)
    await client.order_did(
        did="1",
        routing="account:x",
        pop="5",
        dialtime=60,
        cnam=0,
        billing_type=1,
        account="x",
        monthly="1.00",
        setup="0.00",
        minute="0.01",
    )
    with pytest.raises(Exception):  # noqa: B017 — id/account absent
        await client.create_sub_account(
            username="kid",
            protocol="3",
            auth_type="1",
            password="p",
            device_type="2",
            lock_international="1",
            international_route="1",
            music_on_hold="default",
            allowed_codecs="ulaw",
            dtmf_mode="auto",
            nat="yes",
            reseller_client=CLIENT_A,
            reseller_package="77",
            reseller_nextbilling="2026-12-31",
        )
    assert sent[0] == {"method": "getDIDsInfo", "client": CLIENT_A}
    assert sent[1]["method"] == "getResellerCDR"
    assert (sent[1]["client"], sent[1]["timezone"]) == (CLIENT_A, "0")
    assert sent[2] == {"method": "getResellerBalance", "client": CLIENT_A}
    assert {k: sent[3][k] for k in ("account", "monthly", "setup", "minute")} == {
        "account": "x",
        "monthly": "1.00",
        "setup": "0.00",
        "minute": "0.01",
    }
    assert (
        sent[4]["reseller_client"],
        sent[4]["reseller_package"],
        sent[4]["reseller_nextbilling"],
    ) == (CLIENT_A, "77", "2026-12-31")
    await client.close()


async def test_existing_calls_send_no_new_parameters(captured) -> None:
    client, sent = captured
    await client.get_dids_info()
    await client.get_dids_info(did="1")
    await client.order_did(
        did="1", routing="account:x", pop="5", dialtime=60, cnam=0, billing_type=1
    )
    assert sent[0] == {"method": "getDIDsInfo"}
    assert sent[1] == {"method": "getDIDsInfo", "did": "1"}
    assert not {"account", "monthly", "setup", "minute"} & set(sent[2])
    await client.close()


# --- sub-account lookups answer only for the exact line (WS6 review) ------------


async def test_sub_account_lookups_reject_a_different_line() -> None:
    """``getSubAccounts account=<numeric>`` is read by VoIP.ms as a reseller
    client; whatever comes back must be the line asked for."""

    world = _world()
    remediation = VoipMsRemediationRepository(_access(world, _scope()))
    controls = VoipMsParentalControlsRepository(_access(world, _scope()))
    # A client id as the key returns that client's (other) line.
    with pytest.raises(ValueError):
        await remediation.get_max_expiry(CLIENT_B)
    with pytest.raises(ValueError):
        await controls.get_sub_account_config(CLIENT_B)
    assert await remediation.get_max_expiry(SUB_A) == "3600"
    assert world.methods().count("setSubAccount") == 0


@pytest.mark.parametrize(
    "error", [httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout]
)
async def test_transport_pre_send_errors_carry_no_request_url(
    monkeypatch, error
) -> None:
    transport = VoipMsTransport("me@example.com", "hunter2-secret")
    leaky = httpx.Request(
        "GET", "https://voip.ms/api/v1/rest.php?api_password=hunter2-secret"
    )

    async def _get(*args: object, **kwargs: object) -> httpx.Response:
        raise error("connect failed for " + str(leaky.url), request=leaky)

    monkeypatch.setattr(transport._http, "get", _get)
    with pytest.raises(error) as ei:
        await transport.call("getBalance")
    assert "hunter2-secret" not in str(ei.value)
    assert ei.value.__cause__ is None and ei.value.__suppress_context__
    with pytest.raises(RuntimeError):
        _ = ei.value.request  # httpx: no request attached
    await transport.close()


async def test_resolve_sub_account_fast_path_rejects_a_different_line() -> None:
    """The DID routes to a key the provider answers with another line (e.g. a
    numeric client id): never adopt that line's config."""
    world = _world()
    world.dids[0].routing = f"account:{CLIENT_B}"  # read as a reseller client
    world.sub_accounts[0].callerid_number = ""  # no fallback match either
    controls = VoipMsParentalControlsRepository(_access(world, _scope()))
    with pytest.raises(ValueError):
        await controls.resolve_sub_account(DID_A)
