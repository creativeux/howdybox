"""A phone's own settings (name, adapter settings), the phone list's state
fields, and the profile and setup-state additions that go with them."""

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.db import get_session
from app.encryption import encrypt
from app.main import app
from app.models.account import Account, AccountMembership
from app.models.balance import AccountBalance
from app.models.parental_controls import ProviderLine
from app.models.user import OAuthAccount, OAuthProvider, UpdateProfileRequest, User
from app.models.wizard import (
    BillingType,
    Phone,
    PhoneNotOwnedError,
    PhoneSettingsNotAvailableError,
    PhoneStatus,
    RenamePhoneRequest,
)
from app.services.auth import AuthService
from app.services.balance import BalanceService, is_low_balance
from app.services.line_directory import LineDirectoryService
from app.services.phones import PhoneSettingsService, e911_state
from tests.conftest import CSRF_HEADERS, TEST_ACCOUNT_ID, TEST_USER_ID
from tests.test_balance_service import FakeBalanceRepository
from tests.test_line_directory_service import FakeLinesRepository

OTHER_ACCOUNT = uuid.UUID("00000000-0000-0000-0000-0000000000ff")
DID = "3035550142"
OTHER_DID = "7205550164"


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def _wizard_phone(session: Session, **overrides) -> Phone:
    phone = Phone(
        account_id=TEST_ACCOUNT_ID,
        did=DID,
        friendly_name="Kitchen",
        sub_account_name="100000_kitchen",
        encrypted_sub_account_password=encrypt("s3cret-line-pass"),
        pop_server="denver1.example.net",
        billing_type=BillingType.PER_MINUTE,
        status=PhoneStatus.ACTIVE,
        **overrides,
    )
    session.add(phone)
    session.commit()
    return phone


def _adopted_phone(session: Session, did: str = DID, account=TEST_ACCOUNT_ID) -> Phone:
    phone = Phone(account_id=account, did=did, billing_type=None)
    session.add(phone)
    session.commit()
    return phone


# --- service ---


def test_rename_stores_the_name(session):
    _wizard_phone(session)
    PhoneSettingsService(session, TEST_ACCOUNT_ID).rename(DID, "Playroom")
    assert session.get(Phone, _only(session).id).friendly_name == "Playroom"


def _only(session: Session) -> Phone:
    from sqlmodel import select

    return session.exec(select(Phone)).one()


def test_rename_refuses_a_phone_of_another_household(session):
    _adopted_phone(session, did=OTHER_DID, account=OTHER_ACCOUNT)
    with pytest.raises(PhoneNotOwnedError):
        PhoneSettingsService(session, TEST_ACCOUNT_ID).rename(OTHER_DID, "Mine now")
    assert _only(session).friendly_name == ""


def test_rename_request_trims_and_limits_the_name():
    assert RenamePhoneRequest(friendly_name="  Kitchen   rotary ").friendly_name == (
        "Kitchen rotary"
    )
    assert RenamePhoneRequest(friendly_name="   ").friendly_name == ""
    with pytest.raises(ValidationError):
        RenamePhoneRequest(friendly_name="x" * 61)


def test_adapter_settings_return_the_stored_values(session):
    _wizard_phone(session)
    settings = PhoneSettingsService(session, TEST_ACCOUNT_ID).adapter_settings(DID)
    assert settings.primary_sip_server == "denver1.example.net"
    assert settings.sip_user_id == "100000_kitchen"
    assert settings.authenticate_id == "100000_kitchen"
    assert settings.authenticate_password == "s3cret-line-pass"


def test_adapter_settings_are_not_available_for_a_line_not_set_up_here(session):
    _adopted_phone(session)
    with pytest.raises(PhoneSettingsNotAvailableError):
        PhoneSettingsService(session, TEST_ACCOUNT_ID).adapter_settings(DID)


def test_adapter_settings_refuse_another_households_phone(session):
    phone = _wizard_phone(session)
    phone.account_id = OTHER_ACCOUNT
    session.add(phone)
    session.commit()
    with pytest.raises(PhoneNotOwnedError):
        PhoneSettingsService(session, TEST_ACCOUNT_ID).adapter_settings(DID)


def test_e911_state_is_unknown_only_for_lines_not_set_up_here():
    set_up = Phone(account_id=TEST_ACCOUNT_ID, did=DID, billing_type="per_minute")
    assert e911_state(set_up) is False
    set_up.e911_configured = True
    assert e911_state(set_up) is True
    adopted = Phone(account_id=TEST_ACCOUNT_ID, did=DID, billing_type=None)
    assert e911_state(adopted) is None
    adopted.e911_configured = True
    assert e911_state(adopted) is True


# --- phone list ---


@pytest.mark.asyncio
async def test_phone_list_carries_each_phones_name_and_state(session):
    activated = datetime(2026, 3, 4, 12, 0, tzinfo=UTC)
    _wizard_phone(session, e911_configured=True, activated_at=activated)
    lines = [
        ProviderLine(did=DID, description="DENVER, CO", sub_account=""),
        ProviderLine(did=OTHER_DID, description="Fax", sub_account=""),
    ]
    service = LineDirectoryService(
        FakeLinesRepository(lines),
        session=session,
        account_id=TEST_ACCOUNT_ID,
        provider_account_id=None,
    )
    kitchen, adopted = await service.list_dids()

    assert (kitchen.did, kitchen.description) == (DID, "DENVER, CO")
    assert kitchen.friendly_name == "Kitchen"
    assert kitchen.e911_configured is True
    # The time goes out with its offset: without one a browser would read
    # it as local time. (The database hands it back without.)
    assert kitchen.activated_at == activated
    assert kitchen.model_dump_json().count("2026-03-04T12:00:00Z") == 1
    # A line found on the account, not set up here: nothing is known of it.
    assert (adopted.friendly_name, adopted.e911_configured) == ("", None)
    assert adopted.activated_at is None


# --- router ---


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)


def test_patch_phone_renames_it(client, session):
    _wizard_phone(session)
    resp = client.patch(
        f"/api/v1/phones/{DID}",
        json={"friendly_name": "Playroom"},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 204
    assert _only(session).friendly_name == "Playroom"


def test_changing_a_phone_needs_the_csrf_header(client, session):
    _wizard_phone(session)
    resp = client.patch(f"/api/v1/phones/{DID}", json={"friendly_name": "Den"})
    assert resp.status_code == 403
    assert _only(session).friendly_name != "Den"


def test_adapter_settings_are_never_cached(client, session):
    _wizard_phone(session)
    resp = client.get(f"/api/v1/phones/{DID}/adapter-settings")
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"


def test_patch_phone_of_another_household_is_a_404(client, session):
    _adopted_phone(session, did=OTHER_DID, account=OTHER_ACCOUNT)
    resp = client.patch(
        f"/api/v1/phones/{OTHER_DID}",
        json={"friendly_name": "Mine now"},
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 404
    assert OTHER_DID not in resp.text


def test_get_adapter_settings(client, session):
    _wizard_phone(session)
    resp = client.get(f"/api/v1/phones/{DID}/adapter-settings")
    assert resp.status_code == 200
    assert resp.json()["authenticate_password"] == "s3cret-line-pass"


def test_get_adapter_settings_404s_without_stored_settings(client, session):
    _adopted_phone(session)
    resp = client.get(f"/api/v1/phones/{DID}/adapter-settings")
    assert resp.status_code == 404


def test_get_adapter_settings_of_another_household_is_a_404(client, session):
    _adopted_phone(session, did=OTHER_DID, account=OTHER_ACCOUNT)
    resp = client.get(f"/api/v1/phones/{OTHER_DID}/adapter-settings")
    assert resp.status_code == 404


# --- profile and setup state ---


def _user(session: Session, *, password: bool = True) -> User:
    user = User(
        id=TEST_USER_ID,
        email="sam@example.com",
        name="Sam",
        password_hash="hash" if password else None,
    )
    session.add(user)
    session.add(Account(id=TEST_ACCOUNT_ID, name="Home"))
    session.add(AccountMembership(account_id=TEST_ACCOUNT_ID, user_id=TEST_USER_ID))
    session.commit()
    return user


def test_profile_lists_how_the_user_signs_in(session):
    _user(session)
    session.add(
        OAuthAccount(
            user_id=TEST_USER_ID,
            provider=OAuthProvider.GOOGLE,
            provider_account_id="g-1",
        )
    )
    session.commit()
    profile = AuthService(session).get_user_profile(TEST_USER_ID)
    assert profile.sign_in_methods == ["password", "google"]


def test_profile_of_a_provider_only_user_has_no_password_method(session):
    _user(session, password=False)
    session.add(
        OAuthAccount(
            user_id=TEST_USER_ID,
            provider=OAuthProvider.FACEBOOK,
            provider_account_id="f-1",
        )
    )
    session.commit()
    profile = AuthService(session).get_user_profile(TEST_USER_ID)
    assert profile.sign_in_methods == ["facebook"]


def test_setup_is_complete_once_a_phone_is_active(session):
    _user(session)
    assert AuthService(session).get_user_profile(TEST_USER_ID).setup_complete is False

    phone = _wizard_phone(session)
    assert AuthService(session).get_user_profile(TEST_USER_ID).setup_complete is True

    phone.status = PhoneStatus.PROVISIONING
    session.add(phone)
    session.commit()
    assert AuthService(session).get_user_profile(TEST_USER_ID).setup_complete is False


def test_a_phone_whose_setup_failed_does_not_complete_setup(session):
    _user(session)
    phone = _wizard_phone(session)
    phone.status = PhoneStatus.ERROR
    session.add(phone)
    session.commit()
    assert AuthService(session).get_user_profile(TEST_USER_ID).setup_complete is False


def test_a_line_adopted_from_the_provider_counts_as_set_up(session):
    _user(session)
    _adopted_phone(session)
    assert AuthService(session).get_user_profile(TEST_USER_ID).setup_complete is True


def test_another_households_phone_does_not_complete_setup(session):
    _user(session)
    session.add(
        Phone(account_id=OTHER_ACCOUNT, did=OTHER_DID, status=PhoneStatus.ACTIVE)
    )
    session.commit()
    assert AuthService(session).get_user_profile(TEST_USER_ID).setup_complete is False


def test_update_profile_changes_the_name_only(session):
    _user(session)
    profile = AuthService(session).update_profile(TEST_USER_ID, "Sam Rivera")
    assert profile.name == "Sam Rivera"
    assert profile.email == "sam@example.com"
    assert session.get(User, TEST_USER_ID).name == "Sam Rivera"


def test_update_profile_request_rejects_a_blank_or_long_name():
    assert UpdateProfileRequest(name="  Sam   Rivera ").name == "Sam Rivera"
    for bad in ("", "   ", "x" * 101):
        with pytest.raises(ValidationError):
            UpdateProfileRequest(name=bad)
    with pytest.raises(ValidationError):
        UpdateProfileRequest.model_validate({"email": "new@example.com"})


def test_patch_me(client, session):
    _user(session)
    resp = client.patch("/auth/me", json={"name": "Sam Rivera"}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["name"] == "Sam Rivera"

    resp = client.patch("/auth/me", json={"name": " "}, headers=CSRF_HEADERS)
    assert resp.status_code == 422


# --- balance ---


@pytest.mark.parametrize(
    ("balance", "low"),
    [("25.00", False), ("5.00", False), ("4.99", True), ("0", True), ("n/a", True)],
)
def test_is_low_balance(balance, low):
    assert is_low_balance(balance) is low


@pytest.mark.asyncio
async def test_balance_service_marks_a_low_balance():
    def balance(amount: str) -> AccountBalance:
        return AccountBalance(
            current_balance=amount,
            calls_in_progress=0,
            calls_total=0,
            time_played="00:00:00",
        )

    low = await BalanceService(FakeBalanceRepository(balance("4.12"))).get_balance()
    fine = await BalanceService(FakeBalanceRepository(balance("24.18"))).get_balance()
    assert (low.is_low, fine.is_low) == (True, False)


# --- 911 address ---

from unittest.mock import AsyncMock  # noqa: E402

from app.clients.voipms import VoipMsClient, VoipMsError  # noqa: E402
from app.models.wizard import E911Address  # noqa: E402
from app.repositories.protocols import ProviderLookupError  # noqa: E402
from app.repositories.voipms.models.wizard import (  # noqa: E402
    VoipMsE911Info,
    VoipMsE911InfoResponse,
)
from app.repositories.voipms.scope import VoipMsAccess  # noqa: E402
from app.repositories.voipms.wizard import (  # noqa: E402
    VoipMsWizardProviderRepository,
)
from app.services.e911 import E911Service  # noqa: E402

ADDRESS = E911Address(
    full_name="Sam Rivera",
    street_number="100",
    street_name="Example St",
    address_number="2B",
    address_type="Apartment",
    city="Denver",
    state="CO",
    zip_code="80202",
    country="US",
)


def _provider_repo() -> tuple[VoipMsWizardProviderRepository, AsyncMock]:
    client = AsyncMock(spec=VoipMsClient)
    return VoipMsWizardProviderRepository(VoipMsAccess(client)), client


@pytest.mark.asyncio
async def test_repository_reads_the_address_on_file():
    repo, client = _provider_repo()
    client.e911_info = AsyncMock(
        return_value=VoipMsE911InfoResponse(
            status="success",
            info=[
                VoipMsE911Info(
                    did=DID,
                    email="sam@example.com",
                    language="EN",
                    **ADDRESS.model_dump(),
                )
            ],
        )
    )
    assert await repo.fetch_e911_address(DID) == ADDRESS


@pytest.mark.asyncio
async def test_repository_reads_no_address_as_none():
    repo, client = _provider_repo()
    client.e911_info = AsyncMock(side_effect=VoipMsError("e911_disable"))
    assert await repo.fetch_e911_address(DID) is None

    client.e911_info = AsyncMock(
        return_value=VoipMsE911InfoResponse(status="success", info=[])
    )
    assert await repo.fetch_e911_address(DID) is None


@pytest.mark.asyncio
async def test_repository_does_not_mistake_a_failure_for_no_address():
    repo, client = _provider_repo()
    client.e911_info = AsyncMock(side_effect=VoipMsError("invalid_did"))
    with pytest.raises((ProviderLookupError, VoipMsError)):
        await repo.fetch_e911_address(DID)


def _e911_service(session: Session, address: E911Address | None) -> E911Service:
    provider = AsyncMock()
    provider.fetch_e911_address = AsyncMock(return_value=address)
    return E911Service(session, TEST_ACCOUNT_ID, provider)


@pytest.mark.asyncio
async def test_e911_read_returns_the_address_and_corrects_the_record(session):
    _adopted_phone(session)  # nothing recorded locally
    status = await _e911_service(session, ADDRESS).get(DID)
    assert status.configured is True
    assert status.address == ADDRESS
    assert _only(session).e911_configured is True


@pytest.mark.asyncio
async def test_e911_read_clears_a_record_the_provider_no_longer_backs(session):
    _wizard_phone(session, e911_configured=True)
    status = await _e911_service(session, None).get(DID)
    assert (status.configured, status.address) == (False, None)
    assert _only(session).e911_configured is False


@pytest.mark.asyncio
async def test_e911_read_refuses_another_households_phone(session):
    _adopted_phone(session, did=OTHER_DID, account=OTHER_ACCOUNT)
    service = _e911_service(session, ADDRESS)
    with pytest.raises(PhoneNotOwnedError):
        await service.get(OTHER_DID)
    service._provider.fetch_e911_address.assert_not_awaited()


def test_get_e911_of_another_household_is_a_404(client, session):
    _adopted_phone(session, did=OTHER_DID, account=OTHER_ACCOUNT)
    resp = client.get(f"/api/v1/phones/{OTHER_DID}/e911")
    assert resp.status_code == 404


# --- 911 address: changing it ---

from app.models.wizard import (  # noqa: E402
    ConfigureE911Request,
    E911AddressRejectedError,
    E911NotActivatableError,
    E911ProvisioningError,
)

NEW_ADDRESS = ConfigureE911Request(
    full_name="Sam Rivera",
    street_number="200",
    street_name="Sample Ave",
    city="Denver",
    state="CO",
    zip_code="80203",
    email="sam@example.com",
    address_type="1",
)


def _editing_service(
    session: Session, *, on_file: E911Address | None
) -> tuple[E911Service, AsyncMock]:
    """A service whose provider starts with ``on_file`` and has an address
    once a write succeeds."""
    provider = AsyncMock()
    state = {"address": on_file}

    async def write(**_: str) -> None:
        state["address"] = ADDRESS

    provider.fetch_e911_address = AsyncMock(side_effect=lambda did: state["address"])
    provider.provision_e911 = AsyncMock(side_effect=write)
    provider.update_e911 = AsyncMock(side_effect=write)
    return E911Service(session, TEST_ACCOUNT_ID, provider), provider


@pytest.mark.asyncio
async def test_setting_a_first_address_validates_then_provisions(session):
    _adopted_phone(session)
    service, provider = _editing_service(session, on_file=None)

    status = await service.set(DID, NEW_ADDRESS)

    provider.validate_e911.assert_awaited_once()
    provider.provision_e911.assert_awaited_once()
    provider.update_e911.assert_not_awaited()
    assert provider.provision_e911.await_args.kwargs["street_name"] == "Sample Ave"
    assert status.configured is True
    assert _only(session).e911_configured is True


@pytest.mark.asyncio
async def test_changing_an_address_updates_instead_of_provisioning(session):
    _wizard_phone(session, e911_configured=True)
    service, provider = _editing_service(session, on_file=ADDRESS)

    await service.set(DID, NEW_ADDRESS)

    provider.update_e911.assert_awaited_once()
    provider.provision_e911.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [E911NotActivatableError(), ProviderLookupError("upstream", "e911Validate")],
)
async def test_a_refused_address_changes_nothing(session, failure):
    _wizard_phone(session, e911_configured=True)
    service, provider = _editing_service(session, on_file=ADDRESS)
    provider.validate_e911 = AsyncMock(side_effect=failure)

    with pytest.raises(E911AddressRejectedError):
        await service.set(DID, NEW_ADDRESS)

    provider.update_e911.assert_not_awaited()
    provider.provision_e911.assert_not_awaited()
    assert _only(session).e911_configured is True


@pytest.mark.asyncio
async def test_an_unreachable_provider_is_not_blamed_on_the_address(session):
    _wizard_phone(session, e911_configured=True)
    service, provider = _editing_service(session, on_file=ADDRESS)
    provider.validate_e911 = AsyncMock(side_effect=ProviderLookupError("timeout"))

    with pytest.raises(ProviderLookupError):
        await service.set(DID, NEW_ADDRESS)
    provider.update_e911.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failed_save_after_a_good_check_is_its_own_error(session):
    _wizard_phone(session, e911_configured=True)
    service, provider = _editing_service(session, on_file=ADDRESS)
    provider.update_e911 = AsyncMock(
        side_effect=ProviderLookupError("upstream", "e911Update")
    )

    with pytest.raises(E911ProvisioningError):
        await service.set(DID, NEW_ADDRESS)
    assert _only(session).e911_configured is True


@pytest.mark.asyncio
async def test_setting_an_address_refuses_another_households_phone(session):
    _adopted_phone(session, did=OTHER_DID, account=OTHER_ACCOUNT)
    service, provider = _editing_service(session, on_file=None)

    with pytest.raises(PhoneNotOwnedError):
        await service.set(OTHER_DID, NEW_ADDRESS)
    provider.validate_e911.assert_not_awaited()


def test_put_e911_of_another_household_is_a_404(client, session):
    _adopted_phone(session, did=OTHER_DID, account=OTHER_ACCOUNT)
    resp = client.put(
        f"/api/v1/phones/{OTHER_DID}/e911",
        json=NEW_ADDRESS.model_dump(),
        headers=CSRF_HEADERS,
    )
    assert resp.status_code == 404


def test_changing_a_911_address_needs_the_csrf_header(client, session):
    _adopted_phone(session)
    put = client.put(f"/api/v1/phones/{DID}/e911", json=NEW_ADDRESS.model_dump())
    patch = client.patch(f"/api/v1/phones/{DID}", json={"friendly_name": "Den"})
    assert (put.status_code, patch.status_code) == (403, 403)
    assert _only(session).friendly_name != "Den"


def test_an_empty_unit_is_not_sent_to_the_provider():
    assert "address_number" not in NEW_ADDRESS.provider_params()
    with_unit = NEW_ADDRESS.model_copy(update={"address_number": "2B"})
    assert with_unit.provider_params()["address_number"] == "2B"
