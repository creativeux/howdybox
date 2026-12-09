import uuid
from unittest.mock import AsyncMock, patch

import pytest
from cryptography.fernet import Fernet
from sqlmodel import Session, SQLModel, create_engine

from app.clients.voipms import (
    IndeterminateReason,
    VoipMsError,
    VoipMsIndeterminateError,
)
from app.models.provider import Provider
from app.models.wizard import (
    BillingType,
    ConfigureE911Request,
    E911ProvisioningError,
    NoActiveSessionError,
    PhoneStatus,
    SubAccountUsernameTakenError,
    WizardNotCancellableError,
    WizardPath,
    WizardStep,
)
from app.repositories.voipms.adapter import VoipMsAdapter
from app.repositories.voipms.credentials import VoipMsCredentials
from app.repositories.voipms.models.balance import VoipMsBalanceResponse
from app.repositories.voipms.models.diagnostics import (
    VoipMsServerInfo,
    VoipMsServersInfoResponse,
    VoipMsSubAccount,
    VoipMsSubAccountsResponse,
)
from app.repositories.voipms.models.wizard import (
    VoipMsCreateSubAccountResponse,
    VoipMsE911Info,
    VoipMsE911InfoResponse,
    VoipMsIPResponse,
    VoipMsOrderDIDResponse,
)
from app.repositories.voipms.scope import VoipMsAccess
from app.repositories.voipms.wizard import VoipMsWizardProviderRepository
from app.services.wizard import WizardService

USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000002")


def _connect(service, email="test@example.com", password="pass"):
    """Seed a connected VoIP.ms provider account for the household."""
    service._provider_account_repo.create(
        ACCOUNT_ID,
        Provider.VOIPMS,
        encrypted_credentials=VoipMsCredentials(email, password).to_encrypted(),
    )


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
    # Inject a factory that wraps the real (thin) provider repository over a
    # mock client, and expose the client as `service._client` so tests configure
    # and assert the underlying VoIP.ms calls (the thin commands pass through).
    client = AsyncMock()
    service = WizardService(
        session,
        provider_factory=lambda aid: VoipMsWizardProviderRepository(
            VoipMsAccess(client)
        ),
        adapter=VoipMsAdapter(),
    )
    service._client = client  # type: ignore[attr-defined]  # test handle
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
        result = await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        assert result.path == WizardPath.FULL
        # start_wizard auto-advances past welcome
        assert result.current_step == WizardStep.ACCOUNT_CONNECTION

    @pytest.mark.asyncio
    async def test_returns_existing_session(self, session):
        service = _make_service(session)
        first = await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        second = await service.start_wizard(
            USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE
        )
        # Returns existing, ignores new path
        assert first.session_id == second.session_id
        assert second.path == WizardPath.FULL

    @pytest.mark.asyncio
    async def test_stays_on_account_when_connected(self, session):
        service = _make_service(session)
        # Pre-connect account

        _connect(service)
        session.commit()

        # start_wizard advances past welcome but stays on account_connection
        result = await service.start_wizard(
            USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE
        )
        assert result.current_step == WizardStep.ACCOUNT_CONNECTION
        assert result.account_connected is True


class TestConnectAccount:
    @pytest.mark.asyncio
    async def test_connects_and_stores_credentials(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)

        # Mock VoIP.ms calls (via the from-credentials provider repo)
        mock_client = AsyncMock()
        mock_client.get_balance.return_value = _mock_balance("50.00")
        mock_client.get_ip.return_value = _mock_ip()
        mock_client.close = AsyncMock()

        with patch.object(
            VoipMsWizardProviderRepository,
            "from_credentials",
            return_value=VoipMsWizardProviderRepository(VoipMsAccess(mock_client)),
        ):
            result = await service.connect_account(
                USER_ID, ACCOUNT_ID, "test@example.com", "api_pass"
            )

        assert result.connected is True
        assert result.balance == "50.00"
        assert result.low_balance_warning is False
        assert result.server_ip == "174.132.203.114"

        # Verify stored (credentials round-trip through the encrypted blob)
        account = service._provider_account_repo.get(ACCOUNT_ID, Provider.VOIPMS)
        assert account is not None
        creds = VoipMsCredentials.from_provider_account(account)
        assert creds.api_username == "test@example.com"
        assert creds.api_password == "api_pass"

    @pytest.mark.asyncio
    async def test_low_balance_warning(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)

        mock_client = AsyncMock()
        mock_client.get_balance.return_value = _mock_balance("2.00")
        mock_client.get_ip.return_value = _mock_ip()
        mock_client.close = AsyncMock()

        with patch.object(
            VoipMsWizardProviderRepository,
            "from_credentials",
            return_value=VoipMsWizardProviderRepository(VoipMsAccess(mock_client)),
        ):
            result = await service.connect_account(
                USER_ID, ACCOUNT_ID, "test@example.com", "api_pass"
            )

        assert result.low_balance_warning is True


class TestPurchaseNumber:
    @pytest.mark.asyncio
    async def test_purchases_and_creates_phone(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)

        # Connect account first
        from app.encryption import encrypt

        _connect(service)
        session.commit()

        # Simulate sub-account step completion (now comes before DID purchase)
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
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
            "_provider_factory",
            return_value=VoipMsWizardProviderRepository(VoipMsAccess(mock_client)),
        ):
            result = await service.purchase_number(
                USER_ID,
                ACCOUNT_ID,
                "3035551234",
                BillingType.PER_MINUTE,
                "Kitchen Phone",
            )

        assert result.did == "3035551234"
        assert result.display_number == "(303) 555-1234"
        assert result.phone_id

        # Verify DID was ordered with sub-account routing
        mock_client.order_did.assert_called_once()
        call_kwargs = mock_client.order_did.call_args.kwargs
        assert call_kwargs["routing"] == "account:kitchen_100000"

        # Check phone record has both DID and sub-account info
        phones = service._phone_repo.get_by_account(ACCOUNT_ID)
        assert len(phones) == 1
        assert phones[0].did == "3035551234"
        assert phones[0].sub_account_name == "kitchen_100000"
        assert phones[0].pop_server == "atlanta1.voip.ms"
        assert phones[0].status == PhoneStatus.PROVISIONING

    @pytest.mark.asyncio
    async def test_callerid_status_failure_does_not_fail_purchase(self, session):
        """The post-purchase CallerID set is best-effort: a status-specific
        provider failure there must NOT fail the purchase (the DID is already
        persisted) — it is swallowed and logged."""
        from app.encryption import encrypt

        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)
        _connect(service)
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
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

        service._client.get_balance = AsyncMock(return_value=_mock_balance("50.00"))
        service._client.order_did = AsyncMock(
            return_value=VoipMsOrderDIDResponse(
                status="success", did="3035551234", order_id="99"
            )
        )
        # CallerID set fails with a status-specific error → must be swallowed
        service._client.set_sub_account = AsyncMock(
            side_effect=VoipMsError(status="invalid_credentials")
        )

        result = await service.purchase_number(
            USER_ID, ACCOUNT_ID, "3035551234", BillingType.PER_MINUTE, "Kitchen"
        )

        assert result.did == "3035551234"  # purchase succeeded despite CallerID fail
        assert len(service._phone_repo.get_by_account(ACCOUNT_ID)) == 1


class TestCompleteWizard:
    @pytest.mark.asyncio
    async def test_transitions_phone_to_active(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)

        # Create phone
        phone = service._phone_repo.create(
            ACCOUNT_ID, "3035551234", BillingType.PER_MINUTE
        )
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        service._wizard_repo.update_phone_id(ws.id, phone.id)
        service._wizard_repo.set_current_step(ws.id, WizardStep.TEST_CALL)
        session.commit()

        result = await service.complete_wizard(USER_ID, ACCOUNT_ID)
        assert result.status == PhoneStatus.ACTIVE
        assert result.did == "3035551234"
        # The moment setup finished is recorded on the phone.
        assert service._phone_repo.get_by_id(phone.id).activated_at is not None

    @pytest.mark.asyncio
    async def test_no_session_raises(self, session):
        service = _make_service(session)
        with pytest.raises(NoActiveSessionError):
            await service.complete_wizard(USER_ID, ACCOUNT_ID)


class TestGetStatus:
    @pytest.mark.asyncio
    async def test_no_session_raises(self, session):
        service = _make_service(session)
        with pytest.raises(NoActiveSessionError):
            await service.get_status(USER_ID, ACCOUNT_ID)

    @pytest.mark.asyncio
    async def test_returns_status(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)

        result = await service.get_status(USER_ID, ACCOUNT_ID)
        # start_wizard auto-advances past welcome
        assert result.current_step == WizardStep.ACCOUNT_CONNECTION
        assert result.account_connected is False


class TestRestartWizard:
    @pytest.mark.asyncio
    async def test_deactivates_old_creates_new(self, session):
        service = _make_service(session)
        first = await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        second = await service.restart_wizard(
            USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE
        )
        assert first.session_id != second.session_id
        assert second.path == WizardPath.HAS_HARDWARE


class TestCancelWizard:
    @pytest.mark.asyncio
    async def test_cancel_early_step_deactivates(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)

        await service.cancel_wizard(USER_ID, ACCOUNT_ID)
        with pytest.raises(NoActiveSessionError):
            await service.get_status(USER_ID, ACCOUNT_ID)

    @pytest.mark.asyncio
    async def test_cancel_with_sub_account_deletes_it(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)

        from app.encryption import encrypt

        _connect(service)

        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        service._wizard_repo.advance_step(
            ws.id,
            WizardStep.SUB_ACCOUNT,
            step_data={
                "sub_account_name": "phone1234",
                "sub_account_id": "999",
                "encrypted_sub_account_password": encrypt("subpass"),
                "pop_server": "atlanta1.voip.ms",
                "server_pop": "atlanta1",
            },
        )
        service._wizard_repo.set_current_step(ws.id, WizardStep.SUB_ACCOUNT)
        session.commit()

        mock_client = AsyncMock()
        mock_client.del_sub_account = AsyncMock()
        mock_client.close = AsyncMock()

        with patch.object(
            service,
            "_provider_factory",
            return_value=VoipMsWizardProviderRepository(VoipMsAccess(mock_client)),
        ):
            await service.cancel_wizard(USER_ID, ACCOUNT_ID)

        mock_client.del_sub_account.assert_awaited_once_with(id="999")
        with pytest.raises(NoActiveSessionError):
            await service.get_status(USER_ID, ACCOUNT_ID)

    @pytest.mark.asyncio
    async def test_cancel_on_did_purchase_step_allowed(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)

        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        service._wizard_repo.set_current_step(ws.id, WizardStep.DID_PURCHASE)
        session.commit()

        await service.cancel_wizard(USER_ID, ACCOUNT_ID)
        with pytest.raises(NoActiveSessionError):
            await service.get_status(USER_ID, ACCOUNT_ID)

    @pytest.mark.asyncio
    async def test_cancel_after_purchase_complete_raises(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)

        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        service._wizard_repo.set_current_step(ws.id, WizardStep.ATA_CONFIG)
        session.commit()

        with pytest.raises(WizardNotCancellableError):
            await service.cancel_wizard(USER_ID, ACCOUNT_ID)

    @pytest.mark.asyncio
    async def test_cancel_no_session_raises(self, session):
        service = _make_service(session)
        with pytest.raises(NoActiveSessionError):
            await service.cancel_wizard(USER_ID, ACCOUNT_ID)

    @pytest.mark.asyncio
    async def test_cancel_still_deactivates_if_delete_fails(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)

        from app.encryption import encrypt

        _connect(service)

        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        service._wizard_repo.advance_step(
            ws.id,
            WizardStep.SUB_ACCOUNT,
            step_data={
                "sub_account_name": "phone1234",
                "sub_account_id": "999",
                "encrypted_sub_account_password": encrypt("subpass"),
                "pop_server": "atlanta1.voip.ms",
                "server_pop": "atlanta1",
            },
        )
        service._wizard_repo.set_current_step(ws.id, WizardStep.SUB_ACCOUNT)
        session.commit()

        mock_client = AsyncMock()
        mock_client.del_sub_account = AsyncMock(
            side_effect=VoipMsError("error", "VoIP.ms error")
        )
        mock_client.close = AsyncMock()

        with patch.object(
            service,
            "_provider_factory",
            return_value=VoipMsWizardProviderRepository(VoipMsAccess(mock_client)),
        ):
            await service.cancel_wizard(USER_ID, ACCOUNT_ID)

        # Session should still be deactivated
        with pytest.raises(NoActiveSessionError):
            await service.get_status(USER_ID, ACCOUNT_ID)

    @pytest.mark.asyncio
    async def test_cancel_swallows_status_specific_delete_error(self, session):
        """A status-specific provider failure on delete (e.g. invalid_credentials
        → InvalidCredentialsError) must still be swallowed so cancel completes —
        not escape and leave the session active."""

        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)
        _connect(service)
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        service._wizard_repo.advance_step(
            ws.id,
            WizardStep.SUB_ACCOUNT,
            step_data={"sub_account_id": "999"},
        )
        service._wizard_repo.set_current_step(ws.id, WizardStep.SUB_ACCOUNT)
        session.commit()

        service._client.del_sub_account = AsyncMock(
            side_effect=VoipMsError(status="invalid_credentials")
        )

        await service.cancel_wizard(USER_ID, ACCOUNT_ID)

        with pytest.raises(NoActiveSessionError):
            await service.get_status(USER_ID, ACCOUNT_ID)


class TestContinueAccountStep:
    @pytest.mark.asyncio
    async def test_advances_past_account_when_connected(self, session):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)

        _connect(service)
        session.commit()

        result = await service.continue_account_step(USER_ID, ACCOUNT_ID)
        assert result.current_step == WizardStep.HARDWARE_GUIDE

    @pytest.mark.asyncio
    async def test_raises_when_not_connected(self, session):
        from app.models.wizard import AccountNotConnectedError

        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)

        with pytest.raises(AccountNotConnectedError):
            await service.continue_account_step(USER_ID, ACCOUNT_ID)


_E911_ADDRESS = ConfigureE911Request(
    full_name="A B",
    street_number="1",
    street_name="Main St",
    city="Denver",
    state="CO",
    zip_code="80202",
    email="a@example.com",
    address_type="residential",
)


async def _at_e911_step(session):
    """A service whose household is on the 911 step with a number bought."""
    service = _make_service(session)
    await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
    _connect(service, "u@example.com", "p")
    phone = service._phone_repo.create(ACCOUNT_ID, "3035551234", BillingType.PER_MINUTE)
    ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
    service._wizard_repo.update_phone_id(ws.id, phone.id)
    service._wizard_repo.set_current_step(ws.id, WizardStep.E911_SETUP)
    session.commit()
    client = service._client
    client.e911_validate = AsyncMock()  # validation passes
    client.e911_provision = AsyncMock()
    client.e911_update = AsyncMock()
    # No 911 service on the number yet: the provider's own answer for that.
    client.e911_info = AsyncMock(side_effect=VoipMsError("e911_disable"))
    return service, phone


def _on_file():
    return VoipMsE911InfoResponse(
        status="success",
        info=[
            VoipMsE911Info(
                did="3035551234",
                full_name="A B",
                street_number="1",
                street_name="Main St",
                city="Denver",
                state="CO",
                zip_code="80202",
                country="US",
                language="EN",
            )
        ],
    )


class TestConfigureE911:
    @pytest.mark.asyncio
    async def test_first_address_starts_911_service_once(self, session):
        service, phone = await _at_e911_step(session)
        result = await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        assert result.configured is True
        service._client.e911_provision.assert_awaited_once()
        service._client.e911_update.assert_not_awaited()
        assert service._phone_repo.get_by_did("3035551234", ACCOUNT_ID).e911_configured
        status = await service.get_status(USER_ID, ACCOUNT_ID)
        assert status.current_step == WizardStep.TEST_CALL

    @pytest.mark.asyncio
    async def test_a_retry_after_911_was_started_never_starts_it_again(self, session):
        # The earlier attempt started (and was billed for) 911 service, then
        # its answer was lost. Trying again replaces the address instead.
        service, _phone = await _at_e911_step(session)
        service._client.e911_info = AsyncMock(return_value=_on_file())
        result = await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        assert result.configured is True
        service._client.e911_provision.assert_not_awaited()
        service._client.e911_update.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_when_what_is_on_file_cannot_be_read_nothing_is_written(
        self, session
    ):
        from app.repositories.protocols import ProviderLookupError

        service, phone = await _at_e911_step(session)
        service._client.e911_info = AsyncMock(
            side_effect=VoipMsIndeterminateError(
                IndeterminateReason.TIMEOUT, "timeout", ""
            )
        )
        with pytest.raises(ProviderLookupError):
            await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        service._client.e911_provision.assert_not_awaited()
        service._client.e911_update.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_refused_start_is_a_provisioning_error(self, session):
        service, _phone = await _at_e911_step(session)
        service._client.e911_provision = AsyncMock(
            side_effect=VoipMsError(status="no_provision")
        )
        with pytest.raises(E911ProvisioningError):
            await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)

    @pytest.mark.asyncio
    async def test_an_unknown_outcome_says_so_and_leaves_the_step(self, session):
        from app.models.wizard import E911SaveUnconfirmedError

        service, _phone = await _at_e911_step(session)
        service._client.e911_provision = AsyncMock(
            side_effect=VoipMsIndeterminateError(
                IndeterminateReason.TIMEOUT, "indeterminate", ""
            )
        )
        with pytest.raises(E911SaveUnconfirmedError):
            await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        status = await service.get_status(USER_ID, ACCOUNT_ID)
        assert status.current_step == WizardStep.E911_SETUP


class TestConfigureE911Retries:
    """Starting 911 service is billed: no retry may start it twice, even
    while the provider's read still says nothing is on file."""

    @staticmethod
    def _provider_lags(service):
        # The provider's read never catches up during these tests.
        service._client.e911_info = AsyncMock(side_effect=VoipMsError("e911_disable"))

    @pytest.mark.asyncio
    async def test_a_second_save_right_after_the_first_replaces_it(self, session):
        service, _phone = await _at_e911_step(session)
        self._provider_lags(service)
        await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        # The answer was lost; the person saves again from the same step.
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        service._wizard_repo.set_current_step(ws.id, WizardStep.E911_SETUP)
        await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        service._client.e911_provision.assert_awaited_once()
        service._client.e911_update.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_after_an_unknown_outcome_trying_again_never_starts_it_again(
        self, session
    ):
        from app.models.wizard import E911SaveUnconfirmedError

        service, phone = await _at_e911_step(session)
        self._provider_lags(service)
        service._client.e911_provision = AsyncMock(
            side_effect=VoipMsIndeterminateError(
                IndeterminateReason.TIMEOUT, "indeterminate", ""
            )
        )
        with pytest.raises(E911SaveUnconfirmedError):
            await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        # The service may have started, so it is recorded as started.
        assert service._phone_repo.get_by_did("3035551234", ACCOUNT_ID).e911_configured
        await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        service._client.e911_provision.assert_awaited_once()
        service._client.e911_update.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_when_the_start_never_happened_it_asks_for_another_try_later(
        self, session
    ):
        from app.models.wizard import E911SaveUnconfirmedError

        service, _phone = await _at_e911_step(session)
        self._provider_lags(service)
        service._client.e911_provision = AsyncMock(
            side_effect=VoipMsIndeterminateError(
                IndeterminateReason.TIMEOUT, "indeterminate", ""
            )
        )
        with pytest.raises(E911SaveUnconfirmedError):
            await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        # Replacing fails: there is no service to replace after all.
        service._client.e911_update = AsyncMock(
            side_effect=VoipMsError(status="no_e911")
        )
        with pytest.raises(E911SaveUnconfirmedError):
            await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        service._client.e911_provision.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_an_old_record_gives_way_to_the_provider(self, session):
        # Recorded long ago, and the provider now says nothing is on file
        # (removed elsewhere): starting the service again is right.
        from datetime import UTC, datetime, timedelta

        service, phone = await _at_e911_step(session)
        self._provider_lags(service)
        phone.e911_configured = True
        phone.updated_at = datetime.now(UTC) - timedelta(hours=1)
        session.add(phone)
        session.commit()
        await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        service._client.e911_provision.assert_awaited_once()
        service._client.e911_update.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_checking_right_after_a_start_keeps_the_record(self, session):
        from app.services.e911 import E911Service

        service, phone = await _at_e911_step(session)
        self._provider_lags(service)
        await service.configure_e911(USER_ID, ACCOUNT_ID, _E911_ADDRESS)
        provider = service._provider_for(ACCOUNT_ID)
        status = await E911Service(session, ACCOUNT_ID, provider).get("3035551234")
        assert status.configured is False  # what the provider says, shown as is
        # ...but the record that 911 service was started stays.
        assert service._phone_repo.get_by_did("3035551234", ACCOUNT_ID).e911_configured


class TestCreateSubAccountRetry:
    @pytest.mark.asyncio
    async def test_retry_exhausted_raises_username_taken(self, session):
        """When all attempts collide on a taken username, the error propagates
        (the router maps it to 502)."""

        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        _connect(service, "u@example.com", "p")
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        service._wizard_repo.set_current_step(ws.id, WizardStep.SUB_ACCOUNT)
        session.commit()

        service._client.get_servers_info = AsyncMock(
            return_value=VoipMsServersInfoResponse(
                status="success",
                servers=[
                    VoipMsServerInfo(
                        server_hostname="atlanta1.voip.ms",
                        server_name="Atlanta",
                        server_pop="3",
                        server_recommended="yes",
                    )
                ],
            )
        )
        service._client.create_sub_account = AsyncMock(
            side_effect=VoipMsError(status="used_username")
        )

        with pytest.raises(SubAccountUsernameTakenError):
            await service.create_sub_account(USER_ID, ACCOUNT_ID)
        # All 3 attempts were made
        assert service._client.create_sub_account.await_count == 3


class TestPhoneNamedOnce:
    """The phone is named once, when its line is created: the line's username
    is made from the name, and the name is the phone's when its number is
    bought."""

    async def _create_line(self, session, **kwargs):
        service = _make_service(session)
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        _connect(service, "u@example.com", "p")
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        service._wizard_repo.set_current_step(ws.id, WizardStep.SUB_ACCOUNT)
        session.commit()
        service._client.get_servers_info = AsyncMock(
            return_value=VoipMsServersInfoResponse(
                status="success",
                servers=[
                    VoipMsServerInfo(
                        server_hostname="atlanta1.voip.ms",
                        server_name="Atlanta",
                        server_pop="3",
                        server_recommended="yes",
                    )
                ],
            )
        )
        service._client.get_sub_accounts = AsyncMock(
            return_value=VoipMsSubAccountsResponse(
                status="success", accounts=[VoipMsSubAccount(id="1", account="x")]
            )
        )

        async def create(**params):
            return VoipMsCreateSubAccountResponse(
                status="success", id="2", account=f"100000_{params['username']}"
            )

        service._client.create_sub_account = AsyncMock(side_effect=create)
        service._client.set_sub_account = AsyncMock()
        await service.create_sub_account(USER_ID, ACCOUNT_ID, **kwargs)
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        return service, ws

    @pytest.mark.asyncio
    async def test_the_name_makes_the_username_and_is_kept(self, session):
        service, ws = await self._create_line(session, friendly_name="Kids' Phone")
        sent = service._client.create_sub_account.call_args.kwargs
        assert sent["username"] == "kidsphone"
        assert ws.step_data["sub_account"]["friendly_name"] == "Kids' Phone"

    @pytest.mark.asyncio
    async def test_a_given_username_still_wins(self, session):
        service, _ = await self._create_line(
            session, username="kitchen", friendly_name="Kids' Phone"
        )
        assert service._client.create_sub_account.call_args.kwargs["username"] == (
            "kitchen"
        )

    @pytest.mark.asyncio
    async def test_no_name_makes_one_up(self, session):
        service, ws = await self._create_line(session)
        username = service._client.create_sub_account.call_args.kwargs["username"]
        assert username.startswith("phone")
        assert ws.step_data["sub_account"]["friendly_name"] == ""

    @pytest.mark.asyncio
    async def test_the_number_takes_the_lines_name(self, session):
        service, ws = await self._create_line(session, friendly_name="Kids' Phone")
        service._wizard_repo.set_current_step(ws.id, WizardStep.DID_PURCHASE)
        session.commit()
        service._client.get_balance.return_value = _mock_balance("50.00")
        service._client.order_did.return_value = VoipMsOrderDIDResponse(
            status="success", did="3035551234", order_id="99"
        )
        await service.purchase_number(
            USER_ID, ACCOUNT_ID, "3035551234", BillingType.PER_MINUTE
        )
        phone = service._phone_repo.get_by_did("3035551234", ACCOUNT_ID)
        assert phone.friendly_name == "Kids' Phone"


@pytest.mark.parametrize(
    ("name", "username"),
    [
        ("Kids' Phone", "kidsphone"),
        ("  Grandma's  Rotary #2 ", "grandmasrotary2"),
        ("Téléphone", "telephone"),
        ("!!!", ""),  # nothing usable: the caller makes one up
        ("A very long phone name indeed", "averylongphonenamein"),
    ],
)
def test_username_from_name(name: str, username: str) -> None:
    from app.services.wizard import _username_from_name

    assert _username_from_name(name) == username


class TestAutoAdvanceRemoved:
    @pytest.mark.asyncio
    async def test_account_step_not_auto_advanced(self, session):
        """Verify that start_wizard no longer auto-advances past account_connection."""
        service = _make_service(session)

        _connect(service)
        session.commit()

        result = await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        # Should stay on account_connection, NOT auto-advance
        assert result.current_step == WizardStep.ACCOUNT_CONNECTION
        assert result.account_connected is True
