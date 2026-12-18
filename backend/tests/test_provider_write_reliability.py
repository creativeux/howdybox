"""WS7 — provider write reliability.

The provider can answer a write that applied with something that is not a
success payload (timeout, empty body, edge 5xx) and can fail a write that never
applied. These tests pin: the transport's classification of indeterminate
outcomes; confirm-by-read-back for creates and number orders (never a blind
retry of an order); and the cross-household guard on adopting a number that a
read-back found. Provider traffic goes to the provider mock, in-process: no
live calls.
"""

import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, time, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine

from app.clients.voipms import (
    IndeterminateReason,
    VoipMsClient,
    VoipMsError,
    VoipMsIndeterminateError,
)
from app.devtools.provider_mocks import faults as F
from app.devtools.provider_mocks.voipms.testing import voipms_client
from app.devtools.provider_mocks.voipms.world import Did, SubAccount, VoipMsWorld
from app.main import app
from app.models.provider import Provider
from app.models.wizard import (
    BillingType,
    CallerIdUnconfirmedError,
    DIDNotAvailableError,
    E911ConfigResponse,
    InvalidCredentialsError,
    NoActiveSessionError,
    NumberOrderState,
    PhoneStatus,
    PurchaseNumberResponse,
    SubAccountUsernameTakenError,
    WizardPath,
    WizardStatusResponse,
    WizardStep,
)
from app.repositories.protocols import (
    NumberOrderUnconfirmedError,
    ProviderLookupError,
    ProviderWriteUnconfirmedError,
)
from app.repositories.voipms.adapter import VoipMsAdapter
from app.repositories.voipms.credentials import VoipMsCredentials
from app.repositories.voipms.errors import classify_provider_error
from app.repositories.voipms.models.diagnostics import (
    VoipMsCallerIDFilter,
    VoipMsCallerIDFilteringResponse,
    VoipMsServersInfoResponse,
    VoipMsSubAccount,
    VoipMsSubAccountsResponse,
    VoipMsTimeCondition,
    VoipMsTimeConditionsResponse,
)
from app.repositories.voipms.models.parental_controls import (
    VoipMsSetFilteringResponse,
    VoipMsSetSubAccountResponse,
    VoipMsSetTimeConditionResponse,
)
from app.repositories.voipms.models.wizard import (
    VoipMsCreateSubAccountResponse,
)
from app.repositories.voipms.parental_controls import (
    VoipMsParentalControlsRepository,
)
from app.repositories.voipms.reference_clock import Weekday, WeeklyRange
from app.repositories.voipms.scope import VoipMsAccess, VoipMsScope
from app.repositories.voipms.wizard import VoipMsWizardProviderRepository
from app.repositories.wizard import (
    PENDING_CALLER_ID_KEY,
    PENDING_DID_ORDER_KEY,
    PENDING_SUB_ACCOUNT_KEY,
    WizardRepository,
)
from app.routers.wizard import _save_caller_id_detached
from app.services.wizard import WizardService
from tests.conftest import CSRF_HEADERS

USER_ID = uuid.UUID("00000000-0000-0000-0000-0000000000a1")
ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-0000000000a2")
OTHER_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-0000000000b2")
DID = "3035551234"
SUB_ACCOUNT = "100000_kitchen"


def _indeterminate(
    reason: IndeterminateReason = IndeterminateReason.EMPTY_BODY,
) -> VoipMsIndeterminateError:
    return VoipMsIndeterminateError(reason, status="invalid_response", message="")


# --- Transport ----------------------------------------------------------------

_URL = "https://voip.ms/api/v1/rest.php?api_username=u@example.com&api_password=pw"


@pytest.fixture
def client() -> VoipMsClient:
    return VoipMsClient(username="u@example.com", password="pw")


def _respond(client: VoipMsClient, monkeypatch, response: httpx.Response) -> None:
    async def fake_get(*args, **kwargs):
        return response

    monkeypatch.setattr(client._http, "get", fake_get)


def _raise(client: VoipMsClient, monkeypatch, exc: Exception) -> None:
    async def fake_get(*args, **kwargs):
        raise exc

    monkeypatch.setattr(client._http, "get", fake_get)


def _assert_no_credentials(exc: BaseException) -> None:
    assert "api_password" not in str(exc)
    assert "u@example.com" not in str(exc)
    assert exc.__cause__ is None


class TestTransportClassification:
    @pytest.mark.asyncio
    async def test_empty_body_is_indeterminate(self, client, monkeypatch):
        _respond(
            client,
            monkeypatch,
            httpx.Response(200, content=b"", request=httpx.Request("GET", _URL)),
        )
        with pytest.raises(VoipMsIndeterminateError) as info:
            await client.order_did(DID, "account:x", "atl", 60, 0, 1)
        assert info.value.reason == IndeterminateReason.EMPTY_BODY
        _assert_no_credentials(info.value)

    @pytest.mark.asyncio
    async def test_non_json_body_is_indeterminate(self, client, monkeypatch):
        _respond(
            client,
            monkeypatch,
            httpx.Response(
                200, content=b"<html>oops</html>", request=httpx.Request("GET", _URL)
            ),
        )
        with pytest.raises(VoipMsIndeterminateError) as info:
            await client.get_balance()
        assert info.value.reason == IndeterminateReason.INVALID_BODY
        _assert_no_credentials(info.value)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("code", [500, 502, 522, 525])
    async def test_5xx_is_indeterminate(self, client, monkeypatch, code):
        _respond(
            client,
            monkeypatch,
            httpx.Response(code, text="edge", request=httpx.Request("GET", _URL)),
        )
        with pytest.raises(VoipMsIndeterminateError) as info:
            await client.set_caller_id_filtering("5551112222", DID, "account:x")
        assert info.value.reason == IndeterminateReason.SERVER_ERROR
        assert info.value.status == "http_error"
        assert str(code) in info.value.message
        _assert_no_credentials(info.value)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "exc",
        [httpx.ReadTimeout("slow"), httpx.WriteTimeout("slow")],
    )
    async def test_post_send_timeout_is_indeterminate(self, client, monkeypatch, exc):
        _raise(client, monkeypatch, exc)
        with pytest.raises(VoipMsIndeterminateError) as info:
            await client.order_did(DID, "account:x", "atl", 60, 0, 1)
        assert info.value.reason == IndeterminateReason.TIMEOUT
        _assert_no_credentials(info.value)

    @pytest.mark.asyncio
    async def test_connection_lost_after_send_is_indeterminate(
        self, client, monkeypatch
    ):
        _raise(client, monkeypatch, httpx.RemoteProtocolError("peer closed"))
        with pytest.raises(VoipMsIndeterminateError) as info:
            await client.get_balance()
        assert info.value.reason == IndeterminateReason.CONNECTION_LOST

    @pytest.mark.asyncio
    async def test_4xx_is_definite(self, client, monkeypatch):
        _respond(
            client,
            monkeypatch,
            httpx.Response(403, text="no", request=httpx.Request("GET", _URL)),
        )
        with pytest.raises(VoipMsError) as info:
            await client.get_balance()
        assert not isinstance(info.value, VoipMsIndeterminateError)
        assert info.value.status == "http_error"

    @pytest.mark.asyncio
    async def test_non_success_json_is_definite(self, client, monkeypatch):
        _respond(
            client,
            monkeypatch,
            httpx.Response(
                200,
                json={"status": "did_not_available"},
                request=httpx.Request("GET", _URL),
            ),
        )
        with pytest.raises(VoipMsError) as info:
            await client.order_did(DID, "account:x", "atl", 60, 0, 1)
        assert not isinstance(info.value, VoipMsIndeterminateError)
        assert info.value.status == "did_not_available"

    @pytest.mark.asyncio
    async def test_pre_send_connect_timeout_unchanged(self, client, monkeypatch):
        # Never sent: still the raw httpx timeout (classified "timeout").
        _raise(client, monkeypatch, httpx.ConnectTimeout("no route"))
        with pytest.raises(httpx.ConnectTimeout):
            await client.get_balance()

    def test_indeterminate_timeout_still_classified_as_timeout(self):
        timeout = VoipMsIndeterminateError(
            IndeterminateReason.TIMEOUT, status="timeout", message=""
        )
        assert classify_provider_error(timeout) == "timeout"
        assert classify_provider_error(_indeterminate()) == "upstream"


# --- Wizard number order --------------------------------------------------------


_LOST = {
    IndeterminateReason.EMPTY_BODY: F.empty(),
    IndeterminateReason.SERVER_ERROR: F.http(500),
    IndeterminateReason.TIMEOUT: F.hang(),
}


class _Provider:
    """The provider mock for one test: a world served by the real client.
    How an order or a read-back misbehaves is declared as a fault."""

    def __init__(self) -> None:
        self.world = VoipMsWorld(operator_balance="50.00")

    @property
    def calls(self) -> list[str]:
        return self.world.methods()

    def clear_calls(self) -> None:
        self.world.clear_calls()

    def client(self) -> VoipMsClient:
        return voipms_client(self.world)

    def hold(self, did: str, routing: str) -> None:
        """The number is in the provider account, routed as given."""
        self.world.dids.append(Did(did, routing))

    def lose_orders(
        self,
        reason: IndeterminateReason = IndeterminateReason.EMPTY_BODY,
        *,
        bought: bool,
    ) -> None:
        """Every order's answer is lost; ``bought``: the order applied."""
        self.world.faults.add(
            F.on("orderDID", effect=_LOST[reason], apply=bought, times=None)
        )

    def refuse_orders(self, status: str) -> None:
        self.world.faults.add(F.on("orderDID", effect=F.status(status), times=None))

    def fail_read_backs(self, reason: IndeterminateReason) -> None:
        self.world.faults.add(F.on("getDIDsInfo", effect=_LOST[reason], times=None))

    def heal(self) -> None:
        self.world.faults.clear()


@pytest.fixture(autouse=True)
def _encryption_key(monkeypatch):
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())
    from app.config import Settings

    monkeypatch.setattr("app.encryption.settings", Settings())


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


async def _service_at_did_purchase(
    session: Session, fake: _Provider, *, line_name: str | None = None
) -> WizardService:
    from app.encryption import encrypt

    service = WizardService(
        session,
        provider_factory=lambda aid: VoipMsWizardProviderRepository(
            VoipMsAccess(fake.client())
        ),
        adapter=VoipMsAdapter(),
    )
    await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)
    service._provider_account_repo.create(
        ACCOUNT_ID,
        Provider.VOIPMS,
        encrypted_credentials=VoipMsCredentials("u", "p").to_encrypted(),
    )
    ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
    service._wizard_repo.advance_step(
        ws.id,
        WizardStep.SUB_ACCOUNT,
        step_data={
            "sub_account_name": SUB_ACCOUNT,
            "sub_account_id": "555",
            "encrypted_sub_account_password": encrypt("subpass"),
            "pop_server": "atlanta1.voip.ms",
            "server_pop": "atlanta1",
            # The phone's name, given when its line was created (absent in a
            # session started before the line step asked for it).
            **({} if line_name is None else {"friendly_name": line_name}),
        },
    )
    service._wizard_repo.set_current_step(ws.id, WizardStep.DID_PURCHASE)
    session.commit()
    return service


async def _purchase(service: WizardService, did: str = DID):
    return await service.purchase_number(
        USER_ID, ACCOUNT_ID, did, BillingType.PER_MINUTE, "Kitchen"
    )


def _age_order(service: WizardService, minutes: int = 11) -> None:
    """Make the waiting order one placed ``minutes`` ago."""
    ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
    data = dict(ws.step_data)
    placed = datetime.now(UTC) - timedelta(minutes=minutes)
    data[PENDING_DID_ORDER_KEY] = {
        **data[PENDING_DID_ORDER_KEY],
        "ordered_at": placed.isoformat(),
    }
    ws.step_data = data
    service._session.add(ws)
    service._session.commit()


class TestOrderDIDReadBack:
    @pytest.mark.asyncio
    async def test_indeterminate_and_present_advances_and_persists(self, session):
        fake = _Provider()
        fake.lose_orders(bought=True)  # empty body on a real purchase
        service = await _service_at_did_purchase(session, fake)

        result = await _purchase(service)

        assert result.did == DID
        assert fake.calls.count("orderDID") == 1
        assert fake.calls.index("orderDID") < fake.calls.index("getDIDsInfo")
        phones = service._phone_repo.get_by_account(ACCOUNT_ID)
        assert [p.did for p in phones] == [DID]
        assert phones[0].sub_account_name == SUB_ACCOUNT
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        assert ws.current_step == WizardStep.ATA_CONFIG
        assert PENDING_DID_ORDER_KEY not in ws.step_data

    @pytest.mark.asyncio
    async def test_indeterminate_and_absent_is_unconfirmed(self, session):
        fake = _Provider()
        fake.lose_orders(IndeterminateReason.SERVER_ERROR, bought=False)
        service = await _service_at_did_purchase(session, fake)

        with pytest.raises(ProviderWriteUnconfirmedError):
            await _purchase(service)

        assert fake.calls.count("orderDID") == 1
        assert service._phone_repo.get_by_account(ACCOUNT_ID) == []
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        assert ws.current_step == WizardStep.DID_PURCHASE
        assert ws.phone_id is None
        pending = dict(ws.step_data[PENDING_DID_ORDER_KEY])
        assert datetime.fromisoformat(pending.pop("ordered_at")).tzinfo is not None
        assert pending == {
            "did": DID,
            "billing_type": "per_minute",
            "friendly_name": "Kitchen",
        }

    @pytest.mark.asyncio
    async def test_read_back_failure_is_unconfirmed_and_persists_nothing(self, session):
        fake = _Provider()
        fake.lose_orders(IndeterminateReason.TIMEOUT, bought=True)
        fake.fail_read_backs(IndeterminateReason.SERVER_ERROR)
        service = await _service_at_did_purchase(session, fake)

        with pytest.raises(ProviderWriteUnconfirmedError):
            await _purchase(service)

        assert fake.calls.count("orderDID") == 1
        assert service._phone_repo.get_by_account(ACCOUNT_ID) == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize("absent", [None, "no_did"])
    async def test_resubmission_reads_back_before_ordering(self, session, absent):
        """VoIP.ms says a number is absent with ``invalid_did`` (the mock's
        answer) or ``no_did``; both mean "not there", so the order goes on."""
        fake = _Provider()
        fake.lose_orders(bought=False)
        service = await _service_at_did_purchase(session, fake)
        with pytest.raises(ProviderWriteUnconfirmedError):
            await _purchase(service)

        # The provider was healthy again and the first order never applied.
        _age_order(service)
        fake.clear_calls()
        fake.heal()
        if absent is not None:
            fake.world.faults.add(F.on("getDIDsInfo", effect=F.status(absent)))
        result = await _purchase(service)

        assert result.did == DID
        assert fake.calls.index("getDIDsInfo") < fake.calls.index("orderDID")
        assert fake.calls.count("orderDID") == 1
        assert len(service._phone_repo.get_by_account(ACCOUNT_ID)) == 1

    @pytest.mark.asyncio
    async def test_resubmission_adopts_late_purchase_without_reordering(self, session):
        fake = _Provider()
        fake.lose_orders(bought=False)
        service = await _service_at_did_purchase(session, fake)
        with pytest.raises(ProviderWriteUnconfirmedError):
            await _purchase(service)

        # The order did apply; the provider's state just lagged.
        fake.hold(DID, f"account:{SUB_ACCOUNT}")
        result = await _purchase(service)

        assert result.did == DID
        assert fake.calls.count("orderDID") == 1  # across both submissions
        assert "getBalance" in fake.calls  # first submission only
        assert [p.did for p in service._phone_repo.get_by_account(ACCOUNT_ID)] == [DID]

    @pytest.mark.asyncio
    async def test_resubmission_read_back_failure_never_orders(self, session):
        fake = _Provider()
        fake.lose_orders(bought=False)
        service = await _service_at_did_purchase(session, fake)
        with pytest.raises(ProviderWriteUnconfirmedError):
            await _purchase(service)

        fake.clear_calls()
        fake.fail_read_backs(IndeterminateReason.TIMEOUT)
        with pytest.raises(ProviderWriteUnconfirmedError):
            await _purchase(service)
        assert "orderDID" not in fake.calls

    @pytest.mark.asyncio
    async def test_did_held_by_another_household_is_not_adopted(self, session):
        fake = _Provider()
        # The fake provider shows the number assigned to another household's
        # sub-account; the order's answer was lost and it did not buy it.
        fake.hold(DID, "account:100000_otherhouse")
        fake.lose_orders(bought=False)
        service = await _service_at_did_purchase(session, fake)
        other = service._phone_repo.create(
            OTHER_ACCOUNT_ID, DID, BillingType.FLAT, "Theirs"
        )
        other_id, other_updated = other.id, other.updated_at
        session.commit()

        with pytest.raises(DIDNotAvailableError):
            await _purchase(service)

        # ``phone.did`` is unique: a number another household holds a row for
        # is refused before anything is ordered (no money spent).
        assert "orderDID" not in fake.calls
        assert service._phone_repo.get_by_account(ACCOUNT_ID) == []
        session.expire_all()
        theirs = service._phone_repo.get_by_id(other_id)
        assert (theirs.account_id, theirs.did, theirs.friendly_name) == (
            OTHER_ACCOUNT_ID,
            DID,
            "Theirs",
        )
        assert theirs.updated_at.replace(tzinfo=None) == other_updated.replace(
            tzinfo=None
        )
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        assert ws.current_step == WizardStep.DID_PURCHASE
        assert PENDING_DID_ORDER_KEY not in ws.step_data

    @pytest.mark.asyncio
    async def test_record_race_with_own_adoption_completes_that_row(
        self, session, monkeypatch
    ):
        """The line listing adopted the number between the wizard's lookup and
        its insert: the unique ``phone.did`` sends the wizard to that row."""
        fake = _Provider()
        service = await _service_at_did_purchase(session, fake)
        adopted = service._phone_repo.create_adopted(ACCOUNT_ID, DID, None)
        session.commit()
        real_get = service._phone_repo.get_by_did
        calls = {"n": 0}

        def stale_first(did, account_id):
            calls["n"] += 1
            return None if calls["n"] == 1 else real_get(did, account_id)

        monkeypatch.setattr(service._phone_repo, "get_by_did", stale_first)

        result = await _purchase(service)

        assert result.did == DID
        phones = service._phone_repo.get_by_account(ACCOUNT_ID)
        assert [p.id for p in phones] == [adopted.id]
        assert phones[0].billing_type == BillingType.PER_MINUTE
        assert phones[0].sub_account_name == SUB_ACCOUNT

    @pytest.mark.asyncio
    async def test_definite_order_failure_unchanged(self, session):
        fake = _Provider()
        fake.refuse_orders("did_not_available")
        service = await _service_at_did_purchase(session, fake)

        with pytest.raises(DIDNotAvailableError):
            await _purchase(service)
        assert "getDIDsInfo" not in fake.calls


class TestAddressCheck:
    @pytest.mark.asyncio
    async def test_is_asked_again_after_a_timeout(self):
        fake = _Provider()
        fake.world.faults.add(
            F.on("e911Validate", effect=_LOST[IndeterminateReason.TIMEOUT])
        )
        repo = VoipMsWizardProviderRepository(VoipMsAccess(fake.client()))

        await repo.validate_e911(did=DID, city="Denver")

        assert fake.calls == ["e911Validate", "e911Validate"]


class TestConfirmingANumberOrder:
    """A number can show up well after its order timed out (2026-12-17)."""

    @staticmethod
    async def _confirm(service: WizardService) -> NumberOrderState:
        return await service.confirm_number_order(USER_ID, ACCOUNT_ID)

    @staticmethod
    def _session_row(service: WizardService):
        return service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)

    async def _unconfirmed(self, session) -> tuple[_Provider, WizardService]:
        fake = _Provider()
        fake.lose_orders(IndeterminateReason.TIMEOUT, bought=False)
        service = await _service_at_did_purchase(session, fake, line_name="Den")
        with pytest.raises(NumberOrderUnconfirmedError):
            await _purchase(service)
        return fake, service

    @pytest.mark.asyncio
    async def test_the_number_is_recorded_once_it_shows_up(self, session):
        fake, service = await self._unconfirmed(session)
        assert await self._confirm(service) == NumberOrderState.CONFIRMING
        assert self._session_row(service).current_step == WizardStep.DID_PURCHASE

        fake.hold(DID, f"account:{SUB_ACCOUNT}")
        assert await self._confirm(service) == NumberOrderState.BOUGHT

        ws = self._session_row(service)
        assert ws.current_step == WizardStep.ATA_CONFIG
        assert PENDING_DID_ORDER_KEY not in ws.step_data
        [phone] = service._phone_repo.get_by_account(ACCOUNT_ID)
        assert (phone.did, phone.friendly_name) == (DID, "Kitchen")
        assert fake.calls.count("orderDID") == 1
        # Nothing is left to confirm.
        assert await self._confirm(service) == NumberOrderState.NONE

    @pytest.mark.asyncio
    @pytest.mark.parametrize("did", [DID, "3035559999"], ids=["same", "another"])
    async def test_nothing_else_is_ordered_meanwhile(self, session, did):
        fake, service = await self._unconfirmed(session)
        fake.heal()

        with pytest.raises(NumberOrderUnconfirmedError):
            await _purchase(service, did)

        assert fake.calls.count("orderDID") == 1

    @pytest.mark.asyncio
    async def test_an_order_that_never_shows_up_is_given_up(self, session):
        fake, service = await self._unconfirmed(session)
        _age_order(service)

        assert await self._confirm(service) == NumberOrderState.NONE

        assert PENDING_DID_ORDER_KEY not in self._session_row(service).step_data

    @pytest.mark.asyncio
    async def test_not_given_up_while_the_provider_cannot_be_read(self, session):
        fake, service = await self._unconfirmed(session)
        _age_order(service)
        fake.fail_read_backs(IndeterminateReason.TIMEOUT)

        assert await self._confirm(service) == NumberOrderState.CONFIRMING

    @pytest.mark.asyncio
    async def test_the_order_is_recorded_before_it_is_sent(self, session):
        """So a page reloaded meanwhile finds it."""
        fake = _Provider()
        service = await _service_at_did_purchase(session, fake)
        seen: list[bool] = []
        real = VoipMsWizardProviderRepository.order_did

        async def order(repo, **params):
            data = self._session_row(service).step_data
            seen.append(PENDING_DID_ORDER_KEY in data)
            return await real(repo, **params)

        with patch.object(VoipMsWizardProviderRepository, "order_did", order):
            await _purchase(service)

        assert seen == [True]
        assert PENDING_DID_ORDER_KEY not in self._session_row(service).step_data

    @pytest.mark.asyncio
    async def test_a_refused_order_is_not_waited_for(self, session):
        fake = _Provider()
        fake.refuse_orders("did_not_available")
        service = await _service_at_did_purchase(session, fake)

        with pytest.raises(DIDNotAvailableError):
            await _purchase(service)

        assert PENDING_DID_ORDER_KEY not in self._session_row(service).step_data

    @pytest.mark.asyncio
    async def test_confirmed_while_the_order_is_still_running(self, session):
        """Both finish the same purchase: one phone, one step forward."""
        fake = _Provider()
        service = await _service_at_did_purchase(session, fake)
        real = VoipMsWizardProviderRepository.order_did

        async def order(repo, **params):
            result = await real(repo, **params)
            assert await self._confirm(service) == NumberOrderState.BOUGHT
            return result

        with patch.object(VoipMsWizardProviderRepository, "order_did", order):
            result = await _purchase(service)

        [phone] = service._phone_repo.get_by_account(ACCOUNT_ID)
        assert (result.did, result.phone_id) == (DID, str(phone.id))
        assert self._session_row(service).current_step == WizardStep.ATA_CONFIG

    @patch("app.dependencies.WizardService")
    def test_over_http(self, mock_cls):
        svc = AsyncMock()
        svc.confirm_number_order.return_value = NumberOrderState.CONFIRMING
        mock_cls.return_value = svc
        resp = TestClient(app).post(
            "/api/v1/wizard/confirm-number-order", headers=CSRF_HEADERS
        )
        assert (resp.status_code, resp.json()) == (200, {"state": "confirming"})


class TestUnconfirmedHttpMapping:
    def _post_purchase(self, mock_cls, exc: Exception):
        svc = AsyncMock()
        svc.purchase_number = AsyncMock(side_effect=exc)
        mock_cls.return_value = svc
        return TestClient(app).post(
            "/api/v1/wizard/purchase-number",
            json={"did": DID, "billing_type": "per_minute"},
            headers=CSRF_HEADERS,
        )

    @patch("app.dependencies.WizardService")
    def test_number_order_unconfirmed_is_503_purchase_specific(self, mock_cls):
        resp = self._post_purchase(mock_cls, NumberOrderUnconfirmedError())

        assert resp.status_code == 503
        assert resp.json() == {
            "detail": (
                "We're still confirming your number with the phone company. "
                "We won't buy another one until we know."
            )
        }
        assert DID not in resp.text

    @patch("app.dependencies.WizardService")
    def test_other_write_unconfirmed_is_503_generic(self, mock_cls):
        resp = self._post_purchase(mock_cls, ProviderWriteUnconfirmedError())

        assert resp.status_code == 503
        assert resp.json() == {
            "detail": "The phone service did not confirm the change. Please try again."
        }


# --- Creates: read-back adoption -----------------------------------------------


def _subs(*pairs: tuple[str, str]) -> VoipMsSubAccountsResponse:
    return VoipMsSubAccountsResponse(
        status="success",
        accounts=[VoipMsSubAccount(id=i, account=a) for i, a in pairs],
    )


class TestSubAccountCreate:
    @pytest.mark.asyncio
    async def test_indeterminate_create_adopts_new_sub_account(self):
        client = AsyncMock()
        client.create_sub_account = AsyncMock(side_effect=_indeterminate())
        client.get_sub_accounts = AsyncMock(
            side_effect=[
                _subs(("7", "100000_other")),  # before the create
                _subs(("7", "100000_other"), ("42", "100000_kitchen")),
            ]
        )
        repo = VoipMsWizardProviderRepository(VoipMsAccess(client))

        result = await repo.create_sub_account(username="kitchen", password="x")

        assert (result.id, result.account) == ("42", "100000_kitchen")
        client.create_sub_account.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_same_named_pre_existing_sub_account_is_never_adopted(self):
        # The create was really rejected as used_username (the name belongs to
        # another live line) but that answer was lost. Adopting it would let
        # the wizard reset that line's SIP password.
        client = AsyncMock()
        client.create_sub_account = AsyncMock(
            side_effect=[_indeterminate(), VoipMsError(status="used_username")]
        )
        client.get_sub_accounts = AsyncMock(
            return_value=_subs(("42", "100000_kitchen"))
        )
        client.set_sub_account = AsyncMock()
        repo = VoipMsWizardProviderRepository(VoipMsAccess(client))

        with pytest.raises(SubAccountUsernameTakenError):
            await repo.create_sub_account(username="kitchen", password="x")
        client.set_sub_account.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_same_named_pre_existing_only_is_unconfirmed(self):
        client = AsyncMock()
        client.create_sub_account = AsyncMock(side_effect=_indeterminate())
        client.get_sub_accounts = AsyncMock(
            return_value=_subs(("42", "100000_kitchen"))
        )
        repo = VoipMsWizardProviderRepository(VoipMsAccess(client))

        with pytest.raises(ProviderWriteUnconfirmedError):
            await repo.create_sub_account(username="kitchen", password="x")

    @pytest.mark.asyncio
    async def test_failed_pre_create_listing_never_adopts(self):
        client = AsyncMock()
        client.create_sub_account = AsyncMock(side_effect=_indeterminate())
        client.get_sub_accounts = AsyncMock(
            side_effect=[
                httpx.ConnectError("down"),  # before the create
                _subs(("42", "100000_kitchen")),
            ]
        )
        repo = VoipMsWizardProviderRepository(VoipMsAccess(client))

        with pytest.raises(ProviderWriteUnconfirmedError):
            await repo.create_sub_account(username="kitchen", password="x")
        client.create_sub_account.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_definite_4xx_does_not_read_back(self):
        client = AsyncMock()
        client.create_sub_account = AsyncMock(
            side_effect=VoipMsError(status="http_error", message="HTTP 403")
        )
        client.get_sub_accounts = AsyncMock(return_value=_subs())
        repo = VoipMsWizardProviderRepository(VoipMsAccess(client))

        with pytest.raises(ProviderLookupError):
            await repo.create_sub_account(username="kitchen", password="x")
        client.create_sub_account.assert_awaited_once()
        assert client.get_sub_accounts.await_count == 1  # pre-create snapshot only

    @pytest.mark.asyncio
    @pytest.mark.parametrize("empty", ["no_account", "no_subaccount"])
    async def test_absent_retries_once_then_succeeds(self, empty):
        client = AsyncMock()
        client.create_sub_account = AsyncMock(
            side_effect=[
                _indeterminate(),
                VoipMsCreateSubAccountResponse(
                    status="success", id="42", account="100000_kitchen"
                ),
            ]
        )
        client.get_sub_accounts = AsyncMock(side_effect=VoipMsError(status=empty))
        repo = VoipMsWizardProviderRepository(VoipMsAccess(client))

        result = await repo.create_sub_account(username="kitchen", password="x")

        assert result.id == "42"
        assert client.create_sub_account.await_count == 2

    @pytest.mark.asyncio
    async def test_first_line_of_a_reseller_client_is_adopted_after_timeout(self):
        """A reseller client with no sub-accounts yet lists as
        ``no_subaccount``. That is an empty snapshot, so a create that times
        out but did happen is found on read-back and adopted (not re-created
        under another name)."""
        client = AsyncMock()
        client.create_sub_account = AsyncMock(side_effect=_indeterminate())
        client.get_sub_accounts = AsyncMock(
            side_effect=[
                VoipMsError(status="no_subaccount"),
                _subs(("42", "100000_kitchen")),
            ]
        )
        scope = VoipMsScope(client_id="555")
        repo = VoipMsWizardProviderRepository(VoipMsAccess(client, scope=scope))

        result = await repo.create_sub_account(username="kitchen", password="x")

        assert (result.id, result.account) == ("42", "100000_kitchen")
        client.create_sub_account.assert_awaited_once()
        for call in client.get_sub_accounts.await_args_list:
            assert call.kwargs == {"account": "555"}

    @pytest.mark.asyncio
    async def test_absent_twice_is_unconfirmed(self):
        client = AsyncMock()
        client.create_sub_account = AsyncMock(side_effect=_indeterminate())
        client.get_sub_accounts = AsyncMock(return_value=_subs())
        repo = VoipMsWizardProviderRepository(VoipMsAccess(client))

        with pytest.raises(ProviderWriteUnconfirmedError):
            await repo.create_sub_account(username="kitchen", password="x")
        assert client.create_sub_account.await_count == 2

    @pytest.mark.asyncio
    async def test_wizard_step_advances_on_adopted_sub_account(self, session):
        client = AsyncMock()
        client.get_servers_info = AsyncMock(
            return_value=VoipMsServersInfoResponse(status="success", servers=[])
        )
        client.create_sub_account = AsyncMock(side_effect=_indeterminate())
        client.get_sub_accounts = AsyncMock(
            side_effect=[_subs(), _subs(("42", "100000_kitchen"))]
        )
        client.set_sub_account = AsyncMock(
            return_value=VoipMsSetSubAccountResponse(status="success")
        )
        service = WizardService(
            session,
            provider_factory=lambda aid: VoipMsWizardProviderRepository(
                VoipMsAccess(client)
            ),
            adapter=VoipMsAdapter(),
        )
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)

        resp = await service.create_sub_account(USER_ID, ACCOUNT_ID, "kitchen")

        assert resp.sub_account_name == "100000_kitchen"
        client.create_sub_account.assert_awaited_once()
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        assert ws.step_data["sub_account"]["sub_account_id"] == "42"


class TestLineSettings:
    """What the line is set up with decides whether it rings, and
    ``setSubAccount`` puts back the default for anything left out."""

    @staticmethod
    def _assert_rings(sent: dict[str, str]) -> None:
        assert sent["protocol"] == "1"  # SIP; 3 is IAX2
        assert sent["max_expiry"] == "120"

    @pytest.mark.asyncio
    async def test_new_line(self, session):
        client = AsyncMock()
        client.get_servers_info = AsyncMock(
            return_value=VoipMsServersInfoResponse(status="success", servers=[])
        )
        client.get_sub_accounts = AsyncMock(return_value=_subs())
        client.create_sub_account = AsyncMock(
            return_value=VoipMsCreateSubAccountResponse(
                status="success", id="42", account="100000_kitchen"
            )
        )
        service = WizardService(
            session,
            provider_factory=lambda aid: VoipMsWizardProviderRepository(
                VoipMsAccess(client)
            ),
            adapter=VoipMsAdapter(),
        )
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)

        await service.create_sub_account(USER_ID, ACCOUNT_ID, "kitchen")

        # The protocol can't be changed later, so it counts at the create.
        assert client.create_sub_account.await_args.kwargs["protocol"] == "1"
        self._assert_rings(client.set_sub_account.await_args.kwargs)

    @pytest.mark.asyncio
    async def test_setting_the_caller_id_keeps_them(self, session):
        client = _Provider().client()
        client.set_sub_account = AsyncMock(
            return_value=VoipMsSetSubAccountResponse(status="success")
        )
        fake = MagicMock(client=lambda: client)
        service = await _service_at_did_purchase(session, fake)

        await _purchase(service)
        client.set_sub_account.assert_not_awaited()  # nobody waits for it
        await service.save_caller_id(USER_ID, ACCOUNT_ID, check_first=False)

        sent = client.set_sub_account.await_args.kwargs
        assert sent["callerid_number"] == DID
        self._assert_rings(sent)


class TestCallerId:
    """Saved after the purchase is answered, and confirmed before the phone
    is called ready."""

    @staticmethod
    async def _bought(session) -> tuple[_Provider, WizardService]:
        fake = _Provider()
        service = await _service_at_did_purchase(session, fake)
        fake.world.sub_accounts.append(SubAccount("555", SUB_ACCOUNT, ""))
        await _purchase(service)
        service._wizard_repo.set_current_step(
            service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID).id,
            WizardStep.TEST_CALL,
        )
        session.commit()
        fake.clear_calls()
        return fake, service

    @staticmethod
    def _lose(fake: _Provider, *, applied: bool) -> None:
        lost = _LOST[IndeterminateReason.TIMEOUT]
        fake.world.faults.add(
            F.on("setSubAccount", effect=lost, apply=applied, times=None)
        )

    @staticmethod
    def _pending(service: WizardService) -> bool:
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        return PENDING_CALLER_ID_KEY in ws.step_data

    @pytest.mark.asyncio
    async def test_once_saved_finishing_asks_nothing(self, session):
        fake, service = await self._bought(session)
        assert self._pending(service)
        status = await service.get_status(USER_ID, ACCOUNT_ID)
        assert PENDING_CALLER_ID_KEY not in status.step_data

        await service.save_caller_id(USER_ID, ACCOUNT_ID, check_first=False)
        assert fake.world.sub_accounts[0].callerid_number == DID
        assert not self._pending(service)
        fake.clear_calls()

        await service.complete_wizard(USER_ID, ACCOUNT_ID)
        assert fake.calls == []

    @pytest.mark.asyncio
    async def test_finishing_saves_it_when_that_never_ran(self, session):
        fake, service = await self._bought(session)

        result = await service.complete_wizard(USER_ID, ACCOUNT_ID)

        assert result.status == PhoneStatus.ACTIVE
        assert fake.world.sub_accounts[0].callerid_number == DID

    @pytest.mark.asyncio
    async def test_saved_without_an_answer_is_not_sent_again(self, session):
        fake, service = await self._bought(session)
        (line,) = fake.world.sub_accounts
        self._lose(fake, applied=True)
        await service.save_caller_id(USER_ID, ACCOUNT_ID, check_first=False)
        # As if the process had stopped before recording that.
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        service._wizard_repo.set_pending_caller_id(ws.id, DID)
        session.commit()
        fake.clear_calls()

        await service.complete_wizard(USER_ID, ACCOUNT_ID)

        assert line.callerid_number == DID
        assert fake.calls == ["getSubAccounts"]

    @pytest.mark.asyncio
    async def test_not_ready_until_it_is_saved(self, session):
        fake, service = await self._bought(session)
        self._lose(fake, applied=False)

        with pytest.raises(CallerIdUnconfirmedError):
            await service.complete_wizard(USER_ID, ACCOUNT_ID)
        [phone] = service._phone_repo.get_by_account(ACCOUNT_ID)
        assert phone.status == PhoneStatus.PROVISIONING
        assert self._pending(service)

        fake.heal()
        result = await service.complete_wizard(USER_ID, ACCOUNT_ID)
        assert result.status == PhoneStatus.ACTIVE

    @pytest.mark.asyncio
    async def test_steps_finished_meanwhile_are_kept(self, session):
        _, service = await self._bought(session)
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        _ = ws.step_data  # loaded before the other request writes
        with Session(session.get_bind()) as other:
            WizardRepository(other).advance_step(
                ws.id, WizardStep.E911_SETUP, step_data={"completed_at": "now"}
            )
            other.commit()

        service._wizard_repo.set_pending_caller_id(ws.id, None)
        session.commit()

        assert WizardStep.E911_SETUP.value in ws.step_data
        assert not self._pending(service)

    @pytest.mark.asyncio
    async def test_a_step_does_not_bring_the_mark_back(self, session):
        _, service = await self._bought(session)
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        _ = ws.step_data  # loaded before the caller ID is saved elsewhere
        with Session(session.get_bind()) as other:
            WizardRepository(other).set_pending_caller_id(ws.id, None)
            other.commit()

        service._wizard_repo.advance_step(
            ws.id, WizardStep.E911_SETUP, step_data={"completed_at": "now"}
        )
        session.commit()

        assert not self._pending(service)

    @pytest.mark.asyncio
    async def test_a_newer_number_wins_over_a_late_save(self, session):
        fake, service = await self._bought(session)
        real = VoipMsWizardProviderRepository.configure_sub_account
        newer = "3035559999"

        async def slow(repo, **params):
            with patch.object(
                VoipMsWizardProviderRepository, "configure_sub_account", real
            ):
                await _purchase(service, newer)
                await service.save_caller_id(USER_ID, ACCOUNT_ID, check_first=False)
            await real(repo, **params)  # the older number lands last

        with patch.object(
            VoipMsWizardProviderRepository, "configure_sub_account", slow
        ):
            await service.save_caller_id(USER_ID, ACCOUNT_ID, check_first=False)
        (line,) = fake.world.sub_accounts
        assert line.callerid_number == DID
        assert self._pending(service)

        await service.complete_wizard(USER_ID, ACCOUNT_ID)
        assert line.callerid_number == newer

    @pytest.mark.asyncio
    async def test_finishing_again_gives_the_same_answer(self, session):
        """The first answer may be lost: a proxy gave up waiting for it."""
        _, service = await self._bought(session)
        first = await service.complete_wizard(USER_ID, ACCOUNT_ID)

        assert await service.complete_wizard(USER_ID, ACCOUNT_ID) == first

        ws = service._wizard_repo.get_last_session(USER_ID, ACCOUNT_ID)
        ws.updated_at = datetime.now(UTC) - timedelta(hours=2)
        session.add(ws)
        session.commit()
        with pytest.raises(NoActiveSessionError):
            await service.complete_wizard(USER_ID, ACCOUNT_ID)

    @pytest.mark.asyncio
    async def test_a_problem_trying_again_cannot_fix_is_named(self, session):
        fake, service = await self._bought(session)
        fake.world.faults.add(
            F.on("setSubAccount", effect=F.status("invalid_credentials"), times=None)
        )
        with pytest.raises(InvalidCredentialsError):
            await service.complete_wizard(USER_ID, ACCOUNT_ID)

    @pytest.mark.asyncio
    async def test_the_background_save_uses_its_own_session(self, session):
        fake, service = await self._bought(session)

        @asynccontextmanager
        async def opened(own: Session):
            assert own is not session
            yield WizardService(
                own,
                provider_factory=service._provider_factory,
                adapter=VoipMsAdapter(),
            )

        with patch("app.routers.wizard.open_wizard_service", opened):
            await _save_caller_id_detached(
                session.get_bind(), USER_ID, ACCOUNT_ID, False
            )

        assert fake.world.sub_accounts[0].callerid_number == DID
        session.expire_all()
        assert not self._pending(service)

    @pytest.mark.asyncio
    async def test_the_answer_does_not_wait_for_it(self):
        """Read off the ASGI messages: a test client returns only once the
        background work has ended too."""
        sent: list[str] = []
        answered_first: list[bool] = []

        async def save(*args: object, **kwargs: object) -> None:
            await asyncio.sleep(0.05)
            answered_first.append("http.response.body" in sent)

        body = b'{"did": "3035551234", "billing_type": "per_minute"}'
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/wizard/purchase-number",
            "raw_path": b"/api/v1/wizard/purchase-number",
            "query_string": b"",
            "root_path": "",
            "headers": [
                (b"host", b"testserver"),
                (b"content-type", b"application/json"),
                (b"x-requested-with", b"XMLHttpRequest"),
            ],
            "client": ("testclient", 1),
            "server": ("testserver", 80),
        }
        asked = iter([{"type": "http.request", "body": body, "more_body": False}])

        async def receive() -> dict:
            for message in asked:
                return message
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

        async def send(message: dict) -> None:
            sent.append(message["type"])

        with (
            patch("app.dependencies.WizardService") as mock_cls,
            patch("app.routers.wizard.Session"),
        ):
            svc = mock_cls.return_value = AsyncMock()
            svc.purchase_number.return_value = self._answer()
            svc.save_caller_id.side_effect = save
            await asyncio.wait_for(app(scope, receive, send), 5)

        assert answered_first == [True]

    @staticmethod
    def _answer() -> PurchaseNumberResponse:
        return PurchaseNumberResponse(
            did=DID,
            display_number=DID,
            monthly_cost="0.85",
            billing_type=BillingType.PER_MINUTE,
            phone_id="p",
        )

    @pytest.mark.parametrize(
        ("path", "body"),
        [
            ("purchase-number", {"did": DID, "billing_type": "per_minute"}),
            ("confirm-number-order", None),
            ("ata-complete", None),
            ("skip-e911", {"acknowledged": True}),
            (
                "configure-e911",
                {
                    "full_name": "Sam Sample",
                    "street_number": "12",
                    "street_name": "Sample Street",
                    "city": "Denver",
                    "state": "CO",
                    "zip_code": "80202",
                    "email": "sam@example.com",
                },
            ),
        ],
    )
    def test_started_by_each_step(self, path, body):
        with (
            patch("app.dependencies.WizardService") as mock_cls,
            patch("app.routers.wizard.Session"),
        ):
            svc = mock_cls.return_value = AsyncMock()
            svc.purchase_number.return_value = self._answer()
            status = WizardStatusResponse(
                session_id="s",
                path=WizardPath.FULL,
                current_step=WizardStep.TEST_CALL,
                step_data={},
                account_connected=True,
                existing_phones=[],
            )
            svc.mark_step_complete.return_value = status
            svc.skip_e911.return_value = status
            svc.configure_e911.return_value = E911ConfigResponse(
                configured=True, did=DID, address_summary=""
            )
            svc.confirm_number_order.return_value = NumberOrderState.BOUGHT
            svc.save_caller_id.side_effect = ProviderLookupError("timeout", "")
            resp = TestClient(app).post(
                f"/api/v1/wizard/{path}",
                json=body,
                headers=CSRF_HEADERS,
            )
        assert resp.status_code == 200, resp.text
        svc.save_caller_id.assert_awaited_once()

    @patch("app.dependencies.WizardService")
    def test_finishing_unconfirmed_over_http(self, mock_cls):
        svc = mock_cls.return_value = AsyncMock()
        svc.complete_wizard.side_effect = CallerIdUnconfirmedError()
        resp = TestClient(app).post("/api/v1/wizard/complete", headers=CSRF_HEADERS)
        assert resp.status_code == 502
        assert "try again" in resp.json()["detail"]


class TestCarryingOnWithALine:
    """VoIP.ms can apply a write and not answer in time. One attempt gets
    through that, and a later one continues with the line already made."""

    @staticmethod
    async def _at_line_step(session, fake: _Provider) -> WizardService:
        service = WizardService(
            session,
            provider_factory=lambda aid: VoipMsWizardProviderRepository(
                VoipMsAccess(fake.client())
            ),
            adapter=VoipMsAdapter(),
        )
        await service.start_wizard(USER_ID, ACCOUNT_ID, WizardPath.HAS_HARDWARE)
        return service

    @staticmethod
    def _lose(fake: _Provider, method: str, *, applied: bool) -> None:
        lost = _LOST[IndeterminateReason.TIMEOUT]
        fake.world.faults.add(F.on(method, effect=lost, apply=applied, times=None))

    @staticmethod
    def _step_data(service: WizardService) -> dict:
        return service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID).step_data

    @staticmethod
    async def _create(service: WizardService):
        return await service.create_sub_account(USER_ID, ACCOUNT_ID)

    @pytest.mark.asyncio
    async def test_settings_saved_without_an_answer_are_enough(self, session):
        fake = _Provider()
        service = await self._at_line_step(session, fake)
        self._lose(fake, "setSubAccount", applied=True)

        made = await self._create(service)

        (line,) = fake.world.sub_accounts
        assert (line.account, line.password) == (
            made.sub_account_name,
            made.sip_password,
        )
        assert line.max_expiry == "120"
        assert fake.calls.count("setSubAccount") == 1  # not sent again
        assert PENDING_SUB_ACCOUNT_KEY not in self._step_data(service)

    @pytest.mark.asyncio
    async def test_settings_that_did_not_take_are_sent_once_more(self, session):
        fake = _Provider()
        service = await self._at_line_step(session, fake)
        self._lose(fake, "setSubAccount", applied=False)

        with pytest.raises(ProviderLookupError):
            await self._create(service)

        assert fake.calls.count("setSubAccount") == 2

    @pytest.mark.asyncio
    async def test_the_next_attempt_uses_the_same_line(self, session):
        fake = _Provider()
        service = await self._at_line_step(session, fake)
        self._lose(fake, "setSubAccount", applied=False)
        with pytest.raises(ProviderLookupError):
            await self._create(service)
        fake.heal()

        made = await self._create(service)

        (line,) = fake.world.sub_accounts
        assert (line.account, line.password) == (
            made.sub_account_name,
            made.sip_password,
        )
        assert line.max_expiry == "120"
        assert self._step_data(service)["sub_account"]["sub_account_id"] == line.id
        assert PENDING_SUB_ACCOUNT_KEY not in self._step_data(service)

    @pytest.mark.asyncio
    async def test_a_create_that_could_not_be_confirmed_is_found(self, session):
        fake = _Provider()
        service = await self._at_line_step(session, fake)
        self._lose(fake, "createSubAccount", applied=True)
        self._lose(fake, "getSubAccounts", applied=False)
        with pytest.raises(ProviderWriteUnconfirmedError):
            await self._create(service)
        fake.heal()

        made = await self._create(service)

        (line,) = fake.world.sub_accounts
        assert line.account == made.sub_account_name

    @pytest.mark.asyncio
    async def test_nothing_is_created_while_the_earlier_one_is_unknown(self, session):
        fake = _Provider()
        service = await self._at_line_step(session, fake)
        self._lose(fake, "setSubAccount", applied=False)
        with pytest.raises(ProviderLookupError):
            await self._create(service)
        self._lose(fake, "getSubAccounts", applied=False)

        with pytest.raises(ProviderLookupError):
            await self._create(service)

        assert fake.calls.count("createSubAccount") == 1

    @pytest.mark.asyncio
    async def test_a_line_deleted_meanwhile_is_made_anew(self, session):
        fake = _Provider()
        service = await self._at_line_step(session, fake)
        self._lose(fake, "setSubAccount", applied=False)
        with pytest.raises(ProviderLookupError):
            await self._create(service)
        fake.heal()
        fake.world.sub_accounts.clear()

        made = await self._create(service)

        (line,) = fake.world.sub_accounts
        assert line.account == made.sub_account_name

    @pytest.mark.asyncio
    async def test_only_a_line_with_its_own_password_is_taken_up(self, session):
        fake = _Provider()
        service = await self._at_line_step(session, fake)
        self._lose(fake, "setSubAccount", applied=False)
        with pytest.raises(ProviderLookupError):
            await self._create(service)
        fake.heal()
        (other,) = fake.world.sub_accounts
        other.password = "someone-elses"

        made = await self._create(service)

        assert made.sub_account_name != other.account
        assert other.password == "someone-elses"

    @pytest.mark.asyncio
    async def test_the_unfinished_line_is_never_shown(self, session):
        fake = _Provider()
        service = await self._at_line_step(session, fake)
        self._lose(fake, "setSubAccount", applied=False)
        with pytest.raises(ProviderLookupError):
            await self._create(service)
        assert PENDING_SUB_ACCOUNT_KEY in self._step_data(service)

        shown = service._sanitize_step_data(self._step_data(service))

        assert PENDING_SUB_ACCOUNT_KEY not in shown


def _filters(*pairs: tuple[str, str]) -> VoipMsCallerIDFilteringResponse:
    """A ``getCallerIDFiltering`` listing of ``(filtering id, callerid)`` on DID."""
    return VoipMsCallerIDFilteringResponse(
        status="success",
        filtering=[
            VoipMsCallerIDFilter(filtering=fid, callerid=cid, did=DID)
            for fid, cid in pairs
        ],
    )


class TestCallerIdFilterCreate:
    @pytest.mark.asyncio
    async def test_indeterminate_create_adopts_late_applied_filter(self):
        client = AsyncMock()
        client.set_caller_id_filtering = AsyncMock(
            side_effect=_indeterminate(IndeterminateReason.SERVER_ERROR)
        )
        client.get_caller_id_filtering = AsyncMock(
            side_effect=[
                # Pre-create snapshot: another caller's filter only.
                _filters(("800", "15559990000")),
                # Read-back: the create landed after all.
                _filters(("800", "15559990000"), ("901", "15551112222")),
            ]
        )
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        filtering_id = await repo.set_caller_id_filter(
            callerid="5551112222", did=DID, routing="account:x", note=""
        )

        assert filtering_id == "901"
        client.set_caller_id_filtering.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_indeterminate_never_adopts_a_pre_existing_match(self):
        """A matching filter present before the create is not ours: the create
        is retried, and two indeterminate outcomes stay unconfirmed."""
        client = AsyncMock()
        client.set_caller_id_filtering = AsyncMock(side_effect=_indeterminate())
        client.get_caller_id_filtering = AsyncMock(
            return_value=_filters(("777", "15551112222"))
        )
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        with pytest.raises(ProviderWriteUnconfirmedError):
            await repo.set_caller_id_filter(
                callerid="5551112222", did=DID, routing="account:x", note=""
            )
        assert client.set_caller_id_filtering.await_count == 2

    @pytest.mark.asyncio
    async def test_pre_existing_match_then_used_filter_takes_reuse_path(self):
        """Indeterminate, then the retried create gets the provider's definite
        ``used_filter``: the existing filter is reused, exactly as when the
        first create had answered ``used_filter``."""
        client = AsyncMock()
        client.set_caller_id_filtering = AsyncMock(
            side_effect=[_indeterminate(), VoipMsError(status="used_filter")]
        )
        client.get_caller_id_filtering = AsyncMock(
            return_value=_filters(("777", "15551112222"))
        )
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        filtering_id = await repo.set_caller_id_filter(
            callerid="5551112222", did=DID, routing="account:x", note=""
        )

        assert filtering_id == "777"
        assert client.set_caller_id_filtering.await_count == 2

    @pytest.mark.asyncio
    async def test_failed_snapshot_leaves_indeterminate_unconfirmed(self):
        client = AsyncMock()
        client.set_caller_id_filtering = AsyncMock(side_effect=_indeterminate())
        client.get_caller_id_filtering = AsyncMock(
            side_effect=[
                httpx.ConnectError("down"),
                _filters(("901", "15551112222")),
            ]
        )
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        with pytest.raises(ProviderWriteUnconfirmedError):
            await repo.set_caller_id_filter(
                callerid="5551112222", did=DID, routing="account:x", note=""
            )
        client.set_caller_id_filtering.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_absent_retries_once(self):
        client = AsyncMock()
        client.set_caller_id_filtering = AsyncMock(
            side_effect=[
                _indeterminate(),
                VoipMsSetFilteringResponse(status="success", filtering="902"),
            ]
        )
        client.get_caller_id_filtering = AsyncMock(
            return_value=VoipMsCallerIDFilteringResponse(status="no_filter")
        )
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        filtering_id = await repo.set_caller_id_filter(
            callerid="5551112222", did=DID, routing="account:x", note=""
        )

        assert filtering_id == "902"
        assert client.set_caller_id_filtering.await_count == 2

    @pytest.mark.asyncio
    async def test_read_back_failure_is_unconfirmed(self):
        client = AsyncMock()
        client.set_caller_id_filtering = AsyncMock(side_effect=_indeterminate())
        client.get_caller_id_filtering = AsyncMock(
            side_effect=httpx.ConnectError("down")
        )
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        with pytest.raises(ProviderWriteUnconfirmedError):
            await repo.set_caller_id_filter(
                callerid="5551112222", did=DID, routing="account:x", note=""
            )
        client.set_caller_id_filtering.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_definite_4xx_does_not_read_back(self):
        client = AsyncMock()
        client.set_caller_id_filtering = AsyncMock(
            side_effect=VoipMsError(status="http_error", message="HTTP 403")
        )
        client.get_caller_id_filtering = AsyncMock()
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        with pytest.raises(ProviderLookupError):
            await repo.set_caller_id_filter(
                callerid="5551112222", did=DID, routing="account:x", note=""
            )
        client.set_caller_id_filtering.assert_awaited_once()
        # Pre-create snapshot only; no read-back.
        client.get_caller_id_filtering.assert_awaited_once()


_TC_ARGS = {
    "name": "HBwd_3035551234",
    "routing_match": "account:100000_kitchen",
    "routing_nomatch": "vm:1001",
    "ranges": [WeeklyRange(time(8, 0), time(20, 30), Weekday.MON, Weekday.FRI)],
}
# The condition as the provider holds it once created.
_TC = {
    "name": "HBwd_3035551234",
    "routing_match": "account:100000_kitchen",
    "routing_nomatch": "vm:1001",
    "starthour": "08",
    "startminute": "00",
    "endhour": "20",
    "endminute": "30",
    "weekdaystart": "mon",
    "weekdayend": "fri",
}

# An overnight window: an evening and a morning range in one condition.
_OVERNIGHT_ARGS = {
    **_TC_ARGS,
    "ranges": [
        WeeklyRange(time(19, 0), time(23, 59), Weekday.MON, Weekday.FRI),
        WeeklyRange(time(0, 0), time(7, 0), Weekday.TUE, Weekday.SAT),
    ],
}
_OVERNIGHT_TC = {
    **_TC,
    "starthour": "19;00",
    "startminute": "00;00",
    "endhour": "23;07",
    "endminute": "59;00",
    "weekdaystart": "mon;tue",
    "weekdayend": "fri;sat",
}


def _tcs(*conditions: VoipMsTimeCondition) -> VoipMsTimeConditionsResponse:
    return VoipMsTimeConditionsResponse(
        status="success", timeconditions=list(conditions)
    )


class TestTimeConditionCreate:
    @pytest.mark.asyncio
    async def test_indeterminate_create_adopts_new_match(self):
        # Same name, different window: a stale condition, ignored.
        stale = VoipMsTimeCondition(timecondition="1", **{**_TC, "endhour": "9"})
        # The provider echoes numerals unpadded.
        ours = VoipMsTimeCondition(timecondition="77", **{**_TC, "starthour": "8"})
        client = AsyncMock()
        client.set_time_condition = AsyncMock(
            side_effect=_indeterminate(IndeterminateReason.TIMEOUT)
        )
        client.get_time_conditions = AsyncMock(
            side_effect=[_tcs(stale), _tcs(stale, ours)]
        )
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        tc_id = await repo.create_time_condition(**_TC_ARGS)

        assert tc_id == "77"
        client.set_time_condition.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_identical_pre_existing_condition_is_never_adopted(self):
        # E.g. left by another environment sharing the account, which may
        # delete it later.
        theirs = VoipMsTimeCondition(timecondition="5", **_TC)
        client = AsyncMock()
        client.set_time_condition = AsyncMock(
            side_effect=[
                _indeterminate(),
                VoipMsSetTimeConditionResponse(status="success", timecondition="88"),
            ]
        )
        client.get_time_conditions = AsyncMock(return_value=_tcs(theirs))
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        tc_id = await repo.create_time_condition(**_TC_ARGS)

        assert tc_id == "88"
        assert client.set_time_condition.await_count == 2

    @pytest.mark.asyncio
    async def test_absent_retries_once_then_unconfirmed(self):
        client = AsyncMock()
        client.set_time_condition = AsyncMock(side_effect=_indeterminate())
        client.get_time_conditions = AsyncMock(
            return_value=VoipMsTimeConditionsResponse(status="no_timecondition")
        )
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        with pytest.raises(ProviderWriteUnconfirmedError):
            await repo.create_time_condition(**_TC_ARGS)
        assert client.set_time_condition.await_count == 2

    @pytest.mark.asyncio
    async def test_definite_4xx_does_not_read_back(self):
        client = AsyncMock()
        client.set_time_condition = AsyncMock(
            side_effect=VoipMsError(status="http_error", message="HTTP 403")
        )
        client.get_time_conditions = AsyncMock(return_value=_tcs())
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        with pytest.raises(ProviderLookupError):
            await repo.create_time_condition(**_TC_ARGS)
        client.set_time_condition.assert_awaited_once()
        assert client.get_time_conditions.await_count == 1  # snapshot only

    @pytest.mark.asyncio
    async def test_overnight_create_sends_semicolon_lists(self):
        client = AsyncMock()
        client.set_time_condition = AsyncMock(
            return_value=VoipMsSetTimeConditionResponse(
                status="success", timecondition="90"
            )
        )
        client.get_time_conditions = AsyncMock(return_value=_tcs())
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        assert await repo.create_time_condition(**_OVERNIGHT_ARGS) == "90"
        client.set_time_condition.assert_awaited_once_with(**_OVERNIGHT_TC)

    @pytest.mark.asyncio
    async def test_indeterminate_overnight_create_adopts_multi_range_match(self):
        # The provider echoes the lists unpadded ("19;0"); a new condition
        # with only the evening range (one element) is not ours.
        evening_only = VoipMsTimeCondition(
            timecondition="3",
            **{
                **_TC,
                "starthour": "19",
                "endhour": "23",
                "endminute": "59",
            },
        )
        ours = VoipMsTimeCondition(
            timecondition="78",
            **{
                **_OVERNIGHT_TC,
                "starthour": "19;0",
                "startminute": "0;0",
                "endhour": "23;7",
                "endminute": "59;0",
            },
        )
        client = AsyncMock()
        client.set_time_condition = AsyncMock(
            side_effect=_indeterminate(IndeterminateReason.TIMEOUT)
        )
        client.get_time_conditions = AsyncMock(
            side_effect=[_tcs(), _tcs(evening_only, ours)]
        )
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        assert await repo.create_time_condition(**_OVERNIGHT_ARGS) == "78"
        client.set_time_condition.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_ranges_in_another_order_are_not_adopted(self):
        swapped = VoipMsTimeCondition(
            timecondition="79",
            **{
                **_OVERNIGHT_TC,
                "starthour": "00;19",
                "startminute": "00;00",
                "endhour": "07;23",
                "endminute": "00;59",
                "weekdaystart": "tue;mon",
                "weekdayend": "sat;fri",
            },
        )
        client = AsyncMock()
        client.set_time_condition = AsyncMock(side_effect=_indeterminate())
        client.get_time_conditions = AsyncMock(
            side_effect=[_tcs(), _tcs(swapped), _tcs(swapped), _tcs(swapped)]
        )
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        with pytest.raises(ProviderWriteUnconfirmedError):
            await repo.create_time_condition(**_OVERNIGHT_ARGS)


# --- Idempotent writes: retried once -------------------------------------------


class TestIdempotentRetry:
    @pytest.mark.asyncio
    async def test_did_routing_retried_once(self):
        client = AsyncMock()
        client.set_did_routing = AsyncMock(side_effect=[_indeterminate(), None])
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        await repo.apply_did_routing(DID, "tc:77")

        assert client.set_did_routing.await_count == 2

    @pytest.mark.asyncio
    async def test_second_indeterminate_surfaces_as_provider_failure(self):
        client = AsyncMock()
        client.del_time_condition = AsyncMock(side_effect=_indeterminate())
        repo = VoipMsParentalControlsRepository(VoipMsAccess(client))

        with pytest.raises(ProviderLookupError):
            await repo.delete_time_condition("77")
        assert client.del_time_condition.await_count == 2

    @pytest.mark.asyncio
    async def test_definite_failure_not_retried(self):
        client = AsyncMock()
        client.set_sub_account = AsyncMock(side_effect=VoipMsError("invalid_id"))
        repo = VoipMsWizardProviderRepository(VoipMsAccess(client))

        with pytest.raises(ProviderLookupError):
            await repo.configure_sub_account(id="1")
        client.set_sub_account.assert_awaited_once()


# --- Review fixes: read-side classification, purchase signalling ------------


def _connection_lost() -> VoipMsIndeterminateError:
    return VoipMsIndeterminateError(
        IndeterminateReason.CONNECTION_LOST, status="connection_lost", message=""
    )


class TestReadSideClassificationUnchanged:
    """A connection dropped after send is indeterminate for writes, but reads
    keep reporting it as a network failure, as before WS7."""

    def test_connection_lost_classified_unreachable(self):
        assert classify_provider_error(_connection_lost()) == "unreachable"

    def test_cdr_connection_lost_classified_unreachable(self):
        from app.repositories.voipms.cdr import _classify_error

        assert _classify_error(_connection_lost()).kind == "unreachable"

    @pytest.mark.parametrize(
        ("exc", "expected"),
        [
            (_connection_lost(), "Network error while contacting phone service"),
            (
                VoipMsIndeterminateError(
                    IndeterminateReason.SERVER_ERROR,
                    status="http_error",
                    message="VoIP.ms returned HTTP 525",
                ),
                "Phone service returned a server error",
            ),
            (_indeterminate(), "Phone service returned an unreadable response"),
            (
                VoipMsIndeterminateError(
                    IndeterminateReason.TIMEOUT, status="timeout", message=""
                ),
                "Request timed out while contacting phone service",
            ),
        ],
    )
    def test_snapshot_friendly_error_never_raw(self, exc, expected):
        from app.repositories.voipms.snapshot import friendly_collection_error

        assert friendly_collection_error(exc) == expected

    @pytest.mark.asyncio
    async def test_wizard_read_connection_lost_is_unreachable(self):
        client = AsyncMock()
        client.get_balance = AsyncMock(side_effect=_connection_lost())
        repo = VoipMsWizardProviderRepository(VoipMsAccess(client))

        with pytest.raises(ProviderLookupError) as info:
            await repo.get_balance()
        assert info.value.kind == "unreachable"


class TestPurchaseSignalling:
    @pytest.mark.asyncio
    async def test_unconfirmed_order_raises_number_specific_error(self, session):
        fake = _Provider()
        fake.lose_orders(bought=False)
        service = await _service_at_did_purchase(session, fake)

        with pytest.raises(NumberOrderUnconfirmedError):
            await _purchase(service)

        # A failed read-back on re-submission is number-specific too.
        fake.fail_read_backs(IndeterminateReason.TIMEOUT)
        with pytest.raises(NumberOrderUnconfirmedError):
            await _purchase(service)

    @pytest.mark.asyncio
    async def test_normal_purchase_is_not_flagged(self, session):
        fake = _Provider()
        service = await _service_at_did_purchase(session, fake)

        result = await _purchase(service)

        assert result.adopted_earlier_order is False
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        assert "adopted_earlier_order" not in ws.step_data["did_purchase"]

    @pytest.mark.asyncio
    async def test_adopting_earlier_order_is_visible(self, session):
        other_did = "3035559999"
        fake = _Provider()
        fake.lose_orders(bought=False)
        service = await _service_at_did_purchase(session, fake)
        with pytest.raises(NumberOrderUnconfirmedError):
            await _purchase(service)

        # The earlier order did buy DID; the user now picks another number.
        fake.hold(DID, f"account:{SUB_ACCOUNT}")
        fake.clear_calls()
        result = await _purchase(service, did=other_did)

        assert result.adopted_earlier_order is True
        assert result.did == DID
        assert result.display_number == "(303) 555-1234"
        assert "orderDID" not in fake.calls
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        assert ws.step_data["did_purchase"]["did"] == DID
        assert ws.step_data["did_purchase"]["adopted_earlier_order"] is True
        assert [p.did for p in service._phone_repo.get_by_account(ACCOUNT_ID)] == [DID]


class TestAdoptedOrderRecordsEarlierTerms:
    """An adopted earlier order is recorded with what *it* was placed with."""

    async def _unconfirmed_first_order(self, session):
        fake = _Provider()
        fake.lose_orders(bought=False)
        service = await _service_at_did_purchase(session, fake)
        with pytest.raises(NumberOrderUnconfirmedError):
            await _purchase(service)  # per_minute, "Kitchen"
        # The earlier order did buy DID after all.
        fake.hold(DID, f"account:{SUB_ACCOUNT}")
        fake.clear_calls()
        return fake, service

    @pytest.mark.asyncio
    async def test_other_number_adopts_earlier_billing_and_name(self, session):
        fake, service = await self._unconfirmed_first_order(session)

        result = await service.purchase_number(
            USER_ID, ACCOUNT_ID, "3035559999", BillingType.FLAT, "Bedroom"
        )

        assert result.adopted_earlier_order is True
        assert result.billing_type == BillingType.PER_MINUTE
        assert "orderDID" not in fake.calls
        [phone] = service._phone_repo.get_by_account(ACCOUNT_ID)
        assert (phone.did, phone.billing_type, phone.friendly_name) == (
            DID,
            BillingType.PER_MINUTE,
            "Kitchen",
        )
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        assert ws.step_data["did_purchase"]["billing_type"] == "per_minute"

    @pytest.mark.asyncio
    async def test_same_number_keeps_earlier_billing_and_new_name(self, session):
        _, service = await self._unconfirmed_first_order(session)

        result = await service.purchase_number(
            USER_ID, ACCOUNT_ID, DID, BillingType.FLAT, "Hallway"
        )

        assert result.adopted_earlier_order is False
        assert result.billing_type == BillingType.PER_MINUTE
        [phone] = service._phone_repo.get_by_account(ACCOUNT_ID)
        assert (phone.billing_type, phone.friendly_name) == (
            BillingType.PER_MINUTE,
            "Hallway",
        )

    @pytest.mark.asyncio
    async def test_same_number_without_new_name_keeps_earlier_name(self, session):
        _, service = await self._unconfirmed_first_order(session)

        await service.purchase_number(USER_ID, ACCOUNT_ID, DID, BillingType.FLAT, "")

        [phone] = service._phone_repo.get_by_account(ACCOUNT_ID)
        assert phone.friendly_name == "Kitchen"

    @pytest.mark.asyncio
    async def test_a_resubmission_keeps_the_lines_name(self, session):
        """The line step named the phone and the number step sends no name:
        an unconfirmed order and its re-submission both record the line's
        name."""
        fake = _Provider()
        fake.lose_orders(bought=False)
        service = await _service_at_did_purchase(session, fake, line_name="Den")
        with pytest.raises(NumberOrderUnconfirmedError):
            await service.purchase_number(
                USER_ID, ACCOUNT_ID, DID, BillingType.PER_MINUTE, ""
            )
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        assert ws.step_data[PENDING_DID_ORDER_KEY]["friendly_name"] == "Den"
        fake.hold(DID, f"account:{SUB_ACCOUNT}")  # it did buy the number
        await service.purchase_number(
            USER_ID, ACCOUNT_ID, DID, BillingType.PER_MINUTE, ""
        )
        [phone] = service._phone_repo.get_by_account(ACCOUNT_ID)
        assert phone.friendly_name == "Den"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "legacy_marker",
        [{"did": DID}, {"did": DID, "billing_type": "bogus"}],
        ids=["no_terms", "unknown_billing_type"],
    )
    async def test_legacy_marker_falls_back_to_request(self, session, legacy_marker):
        # A marker written before the order's terms were recorded.
        fake = _Provider()
        fake.hold(DID, f"account:{SUB_ACCOUNT}")
        service = await _service_at_did_purchase(session, fake)
        ws = service._wizard_repo.get_active_session(USER_ID, ACCOUNT_ID)
        data = dict(ws.step_data)
        data[PENDING_DID_ORDER_KEY] = legacy_marker
        ws.step_data = data
        session.add(ws)
        session.commit()

        result = await service.purchase_number(
            USER_ID, ACCOUNT_ID, "3035559999", BillingType.FLAT, "Bedroom"
        )

        assert result.adopted_earlier_order is True
        assert result.billing_type == BillingType.FLAT
        assert "orderDID" not in fake.calls
        [phone] = service._phone_repo.get_by_account(ACCOUNT_ID)
        assert (phone.did, phone.billing_type, phone.friendly_name) == (
            DID,
            BillingType.FLAT,
            "Bedroom",
        )
