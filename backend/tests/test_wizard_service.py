import uuid
from unittest.mock import AsyncMock, patch

import pytest
from cryptography.fernet import Fernet
from sqlmodel import Session, SQLModel, create_engine

from app.models.balance import VoipMsBalanceResponse
from app.models.voipms_wizard import (
    VoipMsIPResponse,
    VoipMsOrderDIDResponse,
)
from app.models.wizard import (
    BillingType,
    NoActiveSessionError,
    PhoneStatus,
    WizardPath,
    WizardStep,
)
from app.repositories.phone import PhoneRepository
from app.repositories.voipms_account import VoipmsAccountRepository
from app.repositories.voipms_provisioning import (
    VoipmsProvisioningRepository,
)
from app.repositories.wizard import WizardRepository
from app.services.wizard import WizardService

USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@pytest.fixture(autouse=True)
def _set_encryption_key(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("ENCRYPTION_KEY", key)
    from app.config import Settings

    monkeypatch.setattr("app.encryption.settings", Settings())


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def _make_service(session: Session) -> WizardService:
    with patch.object(WizardService, "__init__", lambda self, s: None):
        service = WizardService(session)
        service._account_repo = VoipmsAccountRepository(session)
        service._phone_repo = PhoneRepository(session)
        service._wizard_repo = WizardRepository(session)
        service._provisioning_repo = VoipmsProvisioningRepository()
        service._session = session
        service._client = None
        return service


def _mock_balance(balance: str = "50.00"):
    return VoipMsBalanceResponse(
        status="success",
        balance={"current_balance": balance},
    )


def _mock_ip():
    return VoipMsIPResponse(status="success", ip="174.132.203.114")


class TestStartWizard:
    @pytest.mark.asyncio
    async def test_creates_new_session(self, session):
        service = _make_service(session)
        result = await service.start_wizard(USER_ID, WizardPath.FULL)
        assert result.path == WizardPath.FULL
        assert result.current_step == WizardStep.WELCOME

    @pytest.mark.asyncio
    async def test_returns_existing_session(self, session):
        service = _make_service(session)
        first = await service.start_wizard(USER_ID, WizardPath.FULL)
        second = await service.start_wizard(USER_ID, WizardPath.HAS_HARDWARE)
        # Returns existing, ignores new path
        assert first.session_id == second.session_id
        assert second.path == WizardPath.FULL

    @pytest.mark.asyncio
    async def test_auto_advances_past_account_when_connected(self, session):
        service = _make_service(session)
        # Pre-connect account
        from app.encryption import encrypt

        service._account_repo.create(USER_ID, "test@example.com", encrypt("pass"))
        session.commit()

        await service.start_wizard(USER_ID, WizardPath.HAS_HARDWARE)

        # Complete welcome step — should auto-advance past account_connection
        result = await service.mark_step_complete(USER_ID, WizardStep.WELCOME)
        assert result.current_step == WizardStep.DID_PURCHASE
        assert result.account_connected is True


class TestConnectAccount:
    @pytest.mark.asyncio
    async def test_connects_and_stores_credentials(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, WizardPath.FULL)

        # Mock VoIP.ms calls
        mock_client = AsyncMock()
        mock_client.get_balance.return_value = _mock_balance("50.00")
        mock_client.get_ip.return_value = _mock_ip()
        mock_client.close = AsyncMock()

        with patch(
            "app.services.wizard.VoipMsClient",
            return_value=mock_client,
        ):
            result = await service.connect_account(
                USER_ID, "test@example.com", "api_pass"
            )

        assert result.connected is True
        assert result.balance == "50.00"
        assert result.low_balance_warning is False
        assert result.server_ip == "174.132.203.114"

        # Verify stored
        account = service._account_repo.get_by_user(USER_ID)
        assert account is not None
        assert account.api_username == "test@example.com"

    @pytest.mark.asyncio
    async def test_low_balance_warning(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, WizardPath.FULL)

        mock_client = AsyncMock()
        mock_client.get_balance.return_value = _mock_balance("2.00")
        mock_client.get_ip.return_value = _mock_ip()
        mock_client.close = AsyncMock()

        with patch(
            "app.services.wizard.VoipMsClient",
            return_value=mock_client,
        ):
            result = await service.connect_account(
                USER_ID, "test@example.com", "api_pass"
            )

        assert result.low_balance_warning is True


class TestPurchaseNumber:
    @pytest.mark.asyncio
    async def test_purchases_and_creates_phone(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, WizardPath.HAS_HARDWARE)

        # Connect account first
        from app.encryption import encrypt

        service._account_repo.create(USER_ID, "test@example.com", encrypt("pass"))
        session.commit()

        # Advance to DID_PURCHASE step
        ws = service._wizard_repo.get_active_session(USER_ID)
        service._wizard_repo.set_current_step(ws.id, WizardStep.DID_PURCHASE)
        session.commit()

        mock_client = AsyncMock()
        mock_client.get_balance.return_value = _mock_balance("50.00")
        mock_client.order_did.return_value = VoipMsOrderDIDResponse(
            status="success",
            did="3035551234",
            order_id="99",
        )
        mock_client.close = AsyncMock()

        with patch.object(
            service,
            "_get_client",
            return_value=mock_client,
        ):
            result = await service.purchase_number(
                USER_ID,
                "3035551234",
                BillingType.PER_MINUTE,
                "Kitchen Phone",
            )

        assert result.did == "3035551234"
        assert result.display_number == "+1 (303) 555-1234"
        assert result.phone_id

        # Check phone record
        phones = service._phone_repo.get_by_user(USER_ID)
        assert len(phones) == 1
        assert phones[0].did == "3035551234"
        assert phones[0].status == PhoneStatus.PROVISIONING


class TestCompleteWizard:
    @pytest.mark.asyncio
    async def test_transitions_phone_to_active(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, WizardPath.HAS_HARDWARE)

        # Create phone
        phone = service._phone_repo.create(
            USER_ID, "3035551234", BillingType.PER_MINUTE
        )
        ws = service._wizard_repo.get_active_session(USER_ID)
        service._wizard_repo.update_phone_id(ws.id, phone.id)
        service._wizard_repo.set_current_step(ws.id, WizardStep.TEST_CALL)
        session.commit()

        result = await service.complete_wizard(USER_ID)
        assert result.status == PhoneStatus.ACTIVE
        assert result.did == "3035551234"

    @pytest.mark.asyncio
    async def test_no_session_raises(self, session):
        service = _make_service(session)
        with pytest.raises(NoActiveSessionError):
            await service.complete_wizard(USER_ID)


class TestGetStatus:
    @pytest.mark.asyncio
    async def test_no_session_raises(self, session):
        service = _make_service(session)
        with pytest.raises(NoActiveSessionError):
            await service.get_status(USER_ID)

    @pytest.mark.asyncio
    async def test_returns_status(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, WizardPath.FULL)

        result = await service.get_status(USER_ID)
        assert result.current_step == WizardStep.WELCOME
        assert result.account_connected is False


class TestRestartWizard:
    @pytest.mark.asyncio
    async def test_deactivates_old_creates_new(self, session):
        service = _make_service(session)
        first = await service.start_wizard(USER_ID, WizardPath.FULL)
        second = await service.restart_wizard(USER_ID, WizardPath.HAS_HARDWARE)
        assert first.session_id != second.session_id
        assert second.path == WizardPath.HAS_HARDWARE
