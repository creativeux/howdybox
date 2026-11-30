"""WS3 — pluggable provisioning strategy (the wizard seam).

Covers the registry and start-up check, the BYO strategy's balance precheck
(characterised against the pre-WS3 inline check), a vetoing SHARED strategy,
the ``connect-account`` 409 under a non-BYO strategy, and the
strategy-agnostic ``WizardService.complete_account_connection``.
"""

import uuid
from collections.abc import Iterator
from typing import Annotated
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.clients.voipms import VoipMsError
from app.config import settings
from app.db import get_session
from app.dependencies import (
    get_current_account_id,
    get_current_user_id,
    open_wizard_service,
)
from app.encryption import encrypt
from app.main import app, create_app
from app.models.balance import AccountBalance
from app.models.provider import Provider, ProviderAccount
from app.models.provisioning import (
    ProviderAccountNotOwnedError,
    ProviderTenancy,
    PurchaseNotAuthorizedError,
    PurchaseRequest,
)
from app.models.wizard import (
    BillingType,
    InsufficientBalanceError,
    InvalidCredentialsError,
    NoActiveSessionError,
    WizardPath,
    WizardStatusResponse,
    WizardStep,
)
from app.providers.base import ProviderAccessUnavailableError, VerifiedConnection
from app.repositories.protocols import BalanceRepository
from app.repositories.provider_account import ProviderAccountRepository
from app.repositories.voipms.adapter import VoipMsAdapter
from app.repositories.voipms.credentials import VoipMsCredentials
from app.repositories.voipms.models.balance import VoipMsBalanceResponse
from app.repositories.voipms.models.wizard import VoipMsOrderDIDResponse
from app.repositories.voipms.scope import VoipMsAccess
from app.repositories.voipms.wizard import VoipMsWizardProviderRepository
from app.services.provisioning import (
    BYO_CREDENTIALS_SLUG,
    PROVISIONING_REGISTRY,
    ByoCredentialsStrategy,
    ProvisioningConfigurationError,
    ProvisioningRegistrationError,
    ProvisioningStrategy,
    active_strategy,
    register_strategy,
    reset_strategies,
)
from app.services.wizard import WizardService
from tests.conftest import CSRF_HEADERS, TEST_ACCOUNT_ID, TEST_USER_ID

USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000002")
OTHER_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000003")
DID = "3035551234"


# --- fakes -----------------------------------------------------------------------


class RecordingStrategy:
    """A strategy that records what it was asked and optionally vetoes."""

    display_name = "Recording (test)"

    def __init__(
        self,
        slug: str = "recording",
        tenancy: ProviderTenancy = ProviderTenancy.SHARED,
        *,
        veto: bool = False,
    ) -> None:
        self.slug = slug
        self.provider_tenancy = tenancy
        self.veto = veto
        self.calls: list[tuple[uuid.UUID, PurchaseRequest]] = []

    async def authorize_purchase(
        self,
        account_id: uuid.UUID,
        purchase: PurchaseRequest,
        balance: BalanceRepository,
    ) -> None:
        # A SHARED strategy keeps its own policy; it never reads `balance`.
        self.calls.append((account_id, purchase))
        if self.veto:
            raise PurchaseNotAuthorizedError("household quota reached")


class FixedBalance(BalanceRepository):
    def __init__(self, current: str) -> None:
        self.current = current

    async def fetch_balance(self) -> AccountBalance:
        return AccountBalance(
            current_balance=self.current,
            calls_in_progress=0,
            calls_total=0,
            time_played="00:00:00",
        )

    async def close(self) -> None:
        return None


# --- fixtures ----------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _set_encryption_key(monkeypatch: pytest.MonkeyPatch) -> None:
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("ENCRYPTION_KEY", key)
    from app.config import Settings

    monkeypatch.setattr("app.encryption.settings", Settings())


@pytest.fixture
def engine() -> Iterator[Engine]:
    eng = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine) as s:
        yield s


def _service(
    session: Session,
    client: AsyncMock | None = None,
    strategy: ProvisioningStrategy | None = None,
) -> WizardService:
    provider_client = client if client is not None else AsyncMock()
    return WizardService(
        session,
        provider_factory=lambda aid: VoipMsWizardProviderRepository(
            VoipMsAccess(provider_client)
        ),
        adapter=VoipMsAdapter(),
        strategy=strategy,
    )


def _seed_row(
    session: Session, account_id: uuid.UUID, provider: str = Provider.VOIPMS
) -> ProviderAccount:
    row = ProviderAccountRepository(session).create(
        account_id,
        provider,
        encrypted_credentials=VoipMsCredentials(
            "household@example.com", "api_pass"
        ).to_encrypted(),
    )
    session.commit()
    return row


async def _at_did_purchase(service: WizardService, session: Session) -> None:
    """Start a wizard, connect the account and stop at the purchase step."""
    await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)
    _seed_row(session, ACCOUNT_ID)
    ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
    assert ws is not None
    service._wizard_repo.advance_step(
        ws.id,
        WizardStep.SUB_ACCOUNT,
        step_data={
            "sub_account_name": "kitchen_100000",
            "sub_account_id": "555",
            "encrypted_sub_account_password": encrypt("subpass"),
            "pop_server": "atlanta1.voip.ms",
            "server_pop": "atlanta1",
        },
    )
    service._wizard_repo.set_current_step(ws.id, WizardStep.DID_PURCHASE)
    session.commit()


def _balance(current: str) -> VoipMsBalanceResponse:
    return VoipMsBalanceResponse(status="success", balance={"current_balance": current})


# --- registry ------------------------------------------------------------------------


def test_default_deployment_resolves_byo_with_dedicated_tenancy() -> None:
    assert settings.provisioning_strategy == BYO_CREDENTIALS_SLUG
    strategy = active_strategy()
    assert isinstance(strategy, ByoCredentialsStrategy)
    assert strategy.provider_tenancy == ProviderTenancy.DEDICATED
    assert app.state.extensions == ()


def test_duplicate_slug_registration_raises() -> None:
    with pytest.raises(ProvisioningRegistrationError):
        register_strategy(ByoCredentialsStrategy())
    register_strategy(RecordingStrategy("other"))
    with pytest.raises(ProvisioningRegistrationError):
        register_strategy(RecordingStrategy("other"))


def test_reset_restores_builtin_strategy_only() -> None:
    register_strategy(RecordingStrategy("other"))
    reset_strategies()
    assert set(PROVISIONING_REGISTRY) == {BYO_CREDENTIALS_SLUG}


def test_unknown_active_slug_fails_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "provisioning_strategy", "nope")
    with pytest.raises(
        ProvisioningConfigurationError, match="PROVISIONING_STRATEGY='nope'"
    ):
        create_app()


def test_strategy_registered_by_an_extension_satisfies_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The check runs after the extension loop, so register() is in time."""

    class StrategyExtension:
        name = "managed"

        def register(self, target: FastAPI) -> None:
            register_strategy(RecordingStrategy("managed", ProviderTenancy.DEDICATED))

    monkeypatch.setattr(settings, "provisioning_strategy", "managed")
    built = create_app(extensions=[StrategyExtension()])
    assert built.state.extensions == ("managed",)
    assert active_strategy().slug == "managed"


# --- BYO strategy: today's balance precheck, moved --------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("current", ["1.00", "1.0001", "50.00", "1"])
async def test_byo_allows_balance_at_or_above_one_dollar(current: str) -> None:
    await ByoCredentialsStrategy().authorize_purchase(
        ACCOUNT_ID,
        PurchaseRequest(
            did=DID,
            billing_type=BillingType.PER_MINUTE,
            monthly_cost="0.85",
            setup_cost="0.00",
        ),
        FixedBalance(current),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("current", ["0.99", "0.4500", "0", "-3.00", "not-a-number"])
async def test_byo_vetoes_low_or_unparseable_balance(current: str) -> None:
    with pytest.raises(InsufficientBalanceError) as caught:
        await ByoCredentialsStrategy().authorize_purchase(
            ACCOUNT_ID,
            PurchaseRequest(
                did=DID,
                billing_type=BillingType.FLAT,
                monthly_cost="0.85",
                setup_cost="0.00",
            ),
            FixedBalance(current),
        )
    # The provider's string is reported verbatim, as before WS3.
    assert caught.value.balance == current
    assert caught.value.required == "1.00"


@pytest.mark.asyncio
async def test_wizard_low_balance_reports_raw_balance_and_orders_nothing(
    session: Session,
) -> None:
    client = AsyncMock()
    client.get_balance.return_value = _balance("0.4500")
    service = _service(session, client)
    await _at_did_purchase(service, session)

    with pytest.raises(InsufficientBalanceError) as caught:
        await service.purchase_number(
            USER_ID, ACCOUNT_ID, DID, BillingType.PER_MINUTE, "Kitchen"
        )

    # Unformatted, exactly as the pre-WS3 inline check reported it.
    assert caught.value.balance == "0.4500"
    assert caught.value.required == "1.00"
    client.get_balance.assert_awaited_once()
    client.order_did.assert_not_awaited()


@pytest.mark.asyncio
async def test_wizard_balance_read_keeps_the_wizard_error_translation(
    session: Session,
) -> None:
    """A provider credential failure on the balance read is still the
    wizard's ``InvalidCredentialsError`` (→ 401), not a generic lookup error."""
    client = AsyncMock()
    client.get_balance.side_effect = VoipMsError(status="invalid_credentials")
    service = _service(session, client)
    await _at_did_purchase(service, session)

    with pytest.raises(InvalidCredentialsError):
        await service.purchase_number(
            USER_ID, ACCOUNT_ID, DID, BillingType.PER_MINUTE, "Kitchen"
        )
    client.order_did.assert_not_awaited()


# --- strategy veto / request --------------------------------------------------------


@pytest.mark.asyncio
async def test_vetoing_shared_strategy_attempts_no_purchase(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    vetoer = RecordingStrategy("vetoer", ProviderTenancy.SHARED, veto=True)
    register_strategy(vetoer)
    monkeypatch.setattr(settings, "provisioning_strategy", "vetoer")
    client = AsyncMock()
    service = _service(session, client)  # strategy from the active setting
    await _at_did_purchase(service, session)

    with pytest.raises(PurchaseNotAuthorizedError):
        await service.purchase_number(
            USER_ID, ACCOUNT_ID, DID, BillingType.PER_MINUTE, "Kitchen"
        )

    assert len(vetoer.calls) == 1
    client.order_did.assert_not_awaited()
    # Core never consults the (operator's) balance for a SHARED strategy.
    client.get_balance.assert_not_awaited()
    assert service._phone_repo.get_by_account(ACCOUNT_ID) == []
    ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
    assert ws is not None and ws.current_step == WizardStep.DID_PURCHASE


@pytest.mark.asyncio
async def test_strategy_receives_the_typed_purchase(session: Session) -> None:
    recorder = RecordingStrategy()
    client = AsyncMock()
    client.order_did.return_value = VoipMsOrderDIDResponse(
        status="success", did=DID, order_id="1"
    )
    service = _service(session, client, strategy=recorder)
    await _at_did_purchase(service, session)

    result = await service.purchase_number(
        USER_ID, ACCOUNT_ID, DID, BillingType.FLAT, "Kitchen"
    )

    assert result.did == DID
    # Fees are unknown (None) until WS6 DidFees: never the 0.85 placeholder.
    assert recorder.calls == [
        (ACCOUNT_ID, PurchaseRequest(did=DID, billing_type=BillingType.FLAT))
    ]
    assert recorder.calls[0][1].monthly_cost is None
    assert recorder.calls[0][1].setup_cost is None
    # The purchase response's display value is unchanged.
    assert result.monthly_cost == "0.85"
    client.order_did.assert_awaited_once()


# --- HTTP: 402 / 409 ------------------------------------------------------------------

http = TestClient(app)


@pytest.fixture
def _mock_session_override() -> Iterator[None]:
    app.dependency_overrides[get_session] = lambda: MagicMock()
    yield
    app.dependency_overrides.pop(get_session, None)


@patch("app.dependencies.WizardService")
def test_purchase_veto_is_402_with_generic_detail(
    mock_cls: MagicMock, _mock_session_override: None
) -> None:
    svc = AsyncMock()
    svc.purchase_number = AsyncMock(
        side_effect=PurchaseNotAuthorizedError("secret internal reason")
    )
    mock_cls.return_value = svc

    resp = http.post(
        "/api/v1/wizard/purchase-number",
        json={"did": DID, "billing_type": "per_minute"},
        headers=CSRF_HEADERS,
    )

    assert resp.status_code == 402
    assert resp.json() == {
        "detail": (
            "This number purchase isn't available on your account. "
            "Contact support if you think this is wrong."
        )
    }
    assert "secret internal reason" not in resp.text


@patch("app.dependencies.WizardService")
def test_insufficient_balance_keeps_its_402_shape(
    mock_cls: MagicMock, _mock_session_override: None
) -> None:
    svc = AsyncMock()
    svc.purchase_number = AsyncMock(
        side_effect=InsufficientBalanceError("0.45", "1.00")
    )
    mock_cls.return_value = svc

    resp = http.post(
        "/api/v1/wizard/purchase-number",
        json={"did": DID, "billing_type": "per_minute"},
        headers=CSRF_HEADERS,
    )

    assert resp.status_code == 402
    assert resp.json() == {
        "detail": {
            "message": (
                "Insufficient balance. Your balance is $0.45. You need at least $1.00."
            ),
            "balance": "0.45",
            "required": "1.00",
            "portal_url": "https://voip.ms/m/funds.php",
        }
    }


@pytest.mark.parametrize(
    ("path", "body"),
    [
        (
            "/api/v1/wizard/connect-account",
            {"api_username": "user@example.com", "api_password": "pass"},
        ),
        ("/api/v1/wizard/connect-account/continue", None),
    ],
)
@patch("app.dependencies.WizardService")
def test_connect_account_is_409_under_a_non_byo_strategy(
    mock_cls: MagicMock,
    path: str,
    body: dict[str, str] | None,
    monkeypatch: pytest.MonkeyPatch,
    _mock_session_override: None,
) -> None:
    register_strategy(RecordingStrategy("managed"))
    monkeypatch.setattr(settings, "provisioning_strategy", "managed")

    resp = http.post(path, json=body, headers=CSRF_HEADERS)

    assert resp.status_code == 409
    assert resp.json() == {"detail": "This deployment does not use manual credentials"}
    mock_cls.assert_not_called()  # no service, no provider call


# --- complete_account_connection ------------------------------------------------------


def _patch_check(
    monkeypatch: pytest.MonkeyPatch, side_effect: BaseException | None = None
) -> AsyncMock:
    check = AsyncMock(side_effect=side_effect)
    monkeypatch.setattr(VoipMsAdapter, "check_connection", check)
    return check


@pytest.mark.asyncio
async def test_complete_account_connection_advances_like_byo_connect(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    check = _patch_check(monkeypatch)

    # BYO flow: connect-account with typed credentials.
    with Session(engine) as s:
        byo = _service(s)
        await byo.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        verified = VerifiedConnection(
            credential_payload=VoipMsCredentials(
                "household@example.com", "api_pass"
            ).to_payload(),
            provider_native_id="",
            balance="50.00",
            server_ip="1.2.3.4",
        )
        with patch.object(
            VoipMsAdapter, "verify_connection", AsyncMock(return_value=verified)
        ):
            await byo.connect_account(
                USER_ID, ACCOUNT_ID, "household@example.com", "api_pass"
            )
        byo_status = await byo.get_status(USER_ID, ACCOUNT_ID)

    # Strategy-agnostic flow: the row is written externally, then completed.
    other_user = uuid.UUID("00000000-0000-0000-0000-0000000000aa")
    with Session(engine) as s:
        ext = _service(s)
        await ext.start_wizard(other_user, OTHER_ACCOUNT_ID, WizardPath.FULL)
        row = _seed_row(s, OTHER_ACCOUNT_ID)
        status = await ext.complete_account_connection(
            other_user, OTHER_ACCOUNT_ID, row.id
        )

    check.assert_awaited_once()
    assert isinstance(status, WizardStatusResponse)
    assert status.current_step == byo_status.current_step == WizardStep.HARDWARE_GUIDE
    assert status.account_connected is byo_status.account_connected is True
    assert status.account_username == byo_status.account_username
    assert status.path == byo_status.path
    assert set(status.step_data) == set(byo_status.step_data)
    assert "completed_at" in status.step_data[WizardStep.ACCOUNT_CONNECTION]
    # The (operator's) balance is not recorded for an external connection.
    assert "balance" not in status.step_data[WizardStep.ACCOUNT_CONNECTION]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "past_step"),
    [
        (WizardPath.FULL, WizardStep.HARDWARE_GUIDE),
        (WizardPath.HAS_HARDWARE, WizardStep.DID_PURCHASE),
    ],
)
async def test_complete_account_connection_retry_does_not_rewind(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    path: WizardPath,
    past_step: WizardStep,
) -> None:
    """A repeated completion after the household moved on returns the current
    status unchanged: no rewind (which would lead to a second sub-account),
    no provider call."""
    check = _patch_check(monkeypatch)
    client = AsyncMock()
    service = _service(session, client)
    await service.start_wizard(USER_ID, ACCOUNT_ID, path)
    row = _seed_row(session, ACCOUNT_ID)
    first = await service.complete_account_connection(USER_ID, ACCOUNT_ID, row.id)
    assert check.await_count == 1

    # The household moves on (the sub-account exists by DID purchase).
    ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
    assert ws is not None
    sub_account = {"sub_account_name": "kitchen_100000", "sub_account_id": "555"}
    if past_step == WizardStep.DID_PURCHASE:
        service._wizard_repo.advance_step(
            ws.id, WizardStep.SUB_ACCOUNT, step_data=sub_account
        )
    service._wizard_repo.set_current_step(ws.id, past_step)
    session.commit()

    retry = await service.complete_account_connection(USER_ID, ACCOUNT_ID, row.id)

    assert retry.current_step == past_step
    assert (
        retry.step_data[WizardStep.ACCOUNT_CONNECTION]
        == (first.step_data[WizardStep.ACCOUNT_CONNECTION])
    )
    if past_step == WizardStep.DID_PURCHASE:
        assert retry.step_data[WizardStep.SUB_ACCOUNT] == sub_account
    ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
    assert ws is not None and ws.current_step == past_step
    assert check.await_count == 1  # no second verification
    client.create_sub_account.assert_not_awaited()
    assert client.mock_calls == []  # no provider call at all


@pytest.mark.asyncio
async def test_complete_account_connection_retry_still_own_checks(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_check(monkeypatch)
    service = _service(session)
    await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
    row = _seed_row(session, ACCOUNT_ID)
    await service.complete_account_connection(USER_ID, ACCOUNT_ID, row.id)
    foreign = _seed_row(session, OTHER_ACCOUNT_ID)

    with pytest.raises(ProviderAccountNotOwnedError):
        await service.complete_account_connection(USER_ID, ACCOUNT_ID, foreign.id)


@pytest.mark.asyncio
async def test_complete_account_connection_unowned_row_is_not_found(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    check = _patch_check(monkeypatch)
    service = _service(session)
    await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
    foreign = _seed_row(session, OTHER_ACCOUNT_ID)

    for row_id in (foreign.id, uuid.uuid4()):
        with pytest.raises(ProviderAccountNotOwnedError):
            await service.complete_account_connection(USER_ID, ACCOUNT_ID, row_id)

    check.assert_not_awaited()  # no provider call for a row we do not own
    ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
    assert ws is not None and ws.current_step == WizardStep.ACCOUNT_CONNECTION


@pytest.mark.asyncio
async def test_complete_account_connection_failed_verification_does_not_advance(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_check(monkeypatch, InvalidCredentialsError())
    service = _service(session)
    await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
    row = _seed_row(session, ACCOUNT_ID)

    with pytest.raises(InvalidCredentialsError):
        await service.complete_account_connection(USER_ID, ACCOUNT_ID, row.id)

    ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
    assert ws is not None and ws.current_step == WizardStep.ACCOUNT_CONNECTION


@pytest.mark.asyncio
async def test_complete_account_connection_unresolvable_row_is_unavailable(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A row no adapter of this deployment can serve (stand-in for WS6's
    unregistered resolver) → ProviderAccessUnavailableError (→ 503)."""
    check = _patch_check(monkeypatch)
    service = _service(session)
    await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
    row = _seed_row(session, ACCOUNT_ID, provider="ghostprov")

    with pytest.raises(ProviderAccessUnavailableError):
        await service.complete_account_connection(USER_ID, ACCOUNT_ID, row.id)
    check.assert_not_awaited()


@pytest.mark.asyncio
async def test_complete_account_connection_without_session(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_check(monkeypatch)
    row = _seed_row(session, ACCOUNT_ID)
    with pytest.raises(NoActiveSessionError):
        await _service(session).complete_account_connection(USER_ID, ACCOUNT_ID, row.id)


# --- complete_account_connection over HTTP, from an extension endpoint -------------


class ManagedExtension:
    """How a strategy's own endpoint consumes the core completion API."""

    name = "managed"

    def register(self, target: FastAPI) -> None:
        register_strategy(RecordingStrategy("managed", ProviderTenancy.DEDICATED))
        router = APIRouter()

        @router.post(
            "/api/managed/connect/{provider_account_id}",
            response_model=WizardStatusResponse,
        )
        async def connect(
            provider_account_id: uuid.UUID,
            session: Annotated[Session, Depends(get_session)],
            user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
            account_id: Annotated[uuid.UUID, Depends(get_current_account_id)],
        ) -> WizardStatusResponse:
            # The public, non-router composition; the endpoint maps the
            # provider-neutral domain errors it cares about.
            async with open_wizard_service(session) as service:
                try:
                    return await service.complete_account_connection(
                        user_id, account_id, provider_account_id
                    )
                except NoActiveSessionError as exc:
                    raise HTTPException(404, detail="No active setup wizard") from exc
                except InvalidCredentialsError as exc:
                    raise HTTPException(401, detail="Connection failed") from exc

        target.include_router(router)


@pytest.fixture
def managed_http(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "provisioning_strategy", "managed")
    built = create_app(extensions=[ManagedExtension()])

    def _session() -> Iterator[Session]:
        with Session(engine) as s:
            yield s

    built.dependency_overrides[get_session] = _session
    built.dependency_overrides[get_current_user_id] = lambda: TEST_USER_ID
    built.dependency_overrides[get_current_account_id] = lambda: TEST_ACCOUNT_ID
    yield TestClient(built)


def _start(engine: Engine) -> None:
    with Session(engine) as s:
        seeder = _service(s, strategy=ByoCredentialsStrategy())
        seeder._wizard_repo.create_session(
            TEST_USER_ID, TEST_ACCOUNT_ID, WizardPath.FULL
        )
        s.commit()


def test_http_completion_happy_path(
    engine: Engine, managed_http: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_check(monkeypatch)
    _start(engine)
    with Session(engine) as s:
        row_id = _seed_row(s, TEST_ACCOUNT_ID).id

    resp = managed_http.post(f"/api/managed/connect/{row_id}", headers=CSRF_HEADERS)

    assert resp.status_code == 200
    assert resp.json()["account_connected"] is True
    # Manual credentials are refused on this deployment.
    blocked = managed_http.post(
        "/api/v1/wizard/connect-account/continue", headers=CSRF_HEADERS
    )
    assert blocked.status_code == 409


def test_http_completion_unowned_row_is_404(
    engine: Engine, managed_http: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    check = _patch_check(monkeypatch)
    _start(engine)
    with Session(engine) as s:
        row_id = _seed_row(s, OTHER_ACCOUNT_ID).id

    resp = managed_http.post(f"/api/managed/connect/{row_id}", headers=CSRF_HEADERS)

    assert resp.status_code == 404
    assert resp.json() == {"detail": "Provider account not found"}
    assert str(row_id) not in resp.text
    check.assert_not_awaited()


def test_http_completion_unresolvable_row_is_503(
    engine: Engine, managed_http: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_check(monkeypatch)
    _start(engine)
    with Session(engine) as s:
        row_id = _seed_row(s, TEST_ACCOUNT_ID, provider="ghostprov").id

    resp = managed_http.post(f"/api/managed/connect/{row_id}", headers=CSRF_HEADERS)

    assert resp.status_code == 503
    assert "ghostprov" not in resp.text


def test_http_completion_failed_direct_verification_is_401(
    engine: Engine, managed_http: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_check(monkeypatch, InvalidCredentialsError())
    _start(engine)
    with Session(engine) as s:
        row_id = _seed_row(s, TEST_ACCOUNT_ID).id

    resp = managed_http.post(f"/api/managed/connect/{row_id}", headers=CSRF_HEADERS)

    assert resp.status_code == 401


def test_http_completion_without_session_is_404(
    engine: Engine, managed_http: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_check(monkeypatch)
    with Session(engine) as s:
        row_id = _seed_row(s, TEST_ACCOUNT_ID).id

    resp = managed_http.post(f"/api/managed/connect/{row_id}", headers=CSRF_HEADERS)

    assert resp.status_code == 404
    assert resp.json() == {"detail": "No active setup wizard"}


@pytest.mark.asyncio
async def test_open_wizard_service_builds_provider_lazily_and_closes_once(
    session: Session,
) -> None:
    bound = MagicMock()
    bound.close = AsyncMock()
    bound.provisioning.return_value = VoipMsWizardProviderRepository(
        VoipMsAccess(AsyncMock()), owns_client=False
    )
    with patch("app.dependencies.get_provider", return_value=bound) as get:
        async with open_wizard_service(session) as service:
            get.assert_not_called()  # nothing built until a provider step
            service._provider_for(ACCOUNT_ID)
            service._provider_for(ACCOUNT_ID)
        get.assert_called_once()
    bound.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_open_wizard_service_closes_on_error_and_does_not_map(
    session: Session,
) -> None:
    bound = MagicMock()
    bound.close = AsyncMock()
    bound.provisioning.return_value = VoipMsWizardProviderRepository(
        VoipMsAccess(AsyncMock()), owns_client=False
    )
    with (
        patch("app.dependencies.get_provider", return_value=bound),
        pytest.raises(InvalidCredentialsError),
    ):
        async with open_wizard_service(session) as service:
            service._provider_for(ACCOUNT_ID)
            raise InvalidCredentialsError()  # domain error, no HTTP mapping
    bound.close.assert_awaited_once()
