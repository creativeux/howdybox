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


@pytest.fixture(autouse=True)
def _encryption(monkeypatch):
    """A key of its own, so the file does not depend on a local .env."""
    from cryptography.fernet import Fernet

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


def test_known_line_is_the_line_setup_recorded(session):
    _wizard_phone(session)
    phones = PhoneSettingsService(session, TEST_ACCOUNT_ID)
    assert phones.known_line(DID) == "100000_kitchen"


def test_known_line_is_none_for_an_adopted_phone(session):
    _adopted_phone(session)
    assert PhoneSettingsService(session, TEST_ACCOUNT_ID).known_line(DID) is None


def test_known_line_is_none_for_another_households_phone(session):
    _wizard_phone(session)
    assert PhoneSettingsService(session, OTHER_ACCOUNT).known_line(DID) is None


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
    email="pat@example.com",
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


@pytest.mark.asyncio
async def test_repository_does_not_read_an_empty_success_as_no_address():
    repo, client = _provider_repo()
    client.e911_info = AsyncMock(
        return_value=VoipMsE911InfoResponse(status="success", info=[])
    )
    with pytest.raises(ProviderLookupError):
        await repo.fetch_e911_address(DID)


@pytest.mark.asyncio
async def test_e911_read_that_fails_leaves_the_record_alone(session):
    _wizard_phone(session, e911_configured=True)
    repo, client = _provider_repo()
    client.e911_info = AsyncMock(
        return_value=VoipMsE911InfoResponse(status="success", info=[])
    )
    with pytest.raises(ProviderLookupError):
        await E911Service(session, TEST_ACCOUNT_ID, repo).get(DID)
    assert _only(session).e911_configured is True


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
    from datetime import UTC, datetime, timedelta

    phone = _wizard_phone(session, e911_configured=True)
    # Recorded long enough ago for the provider to have caught up.
    phone.updated_at = datetime.now(UTC) - timedelta(hours=1)
    session.add(phone)
    session.commit()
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
    "failure", [E911NotActivatableError(), E911AddressRejectedError()]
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
@pytest.mark.parametrize(
    "failure",
    [
        ProviderLookupError("timeout"),
        ProviderLookupError("unreachable"),
        # The provider answered, but not about the address.
        ProviderLookupError("upstream", "e911Validate: invalid_did"),
    ],
)
async def test_a_provider_failure_is_not_blamed_on_the_address(session, failure):
    _wizard_phone(session, e911_configured=True)
    service, provider = _editing_service(session, on_file=ADDRESS)
    provider.validate_e911 = AsyncMock(side_effect=failure)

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
    # Replacing an address: sent blank, so a unit on file is cleared.
    assert NEW_ADDRESS.provider_params(replacing=True)["address_number"] == ""
    with_unit = NEW_ADDRESS.model_copy(update={"address_number": "2B"})
    assert with_unit.provider_params()["address_number"] == "2B"


def test_a_house_is_filed_with_no_kind_of_unit() -> None:
    """The provider's address types are all kinds of unit. With no unit number
    the type is left out (first address) or blanked (replacing), whatever the
    client sent; with a unit number it is kept."""
    house = NEW_ADDRESS.model_copy(
        update={"address_number": "", "address_type": "Apartment"}
    )
    assert "address_type" not in house.provider_params()
    assert house.provider_params(replacing=True)["address_type"] == ""

    flat = NEW_ADDRESS.model_copy(
        update={"address_number": "2B", "address_type": "Apartment"}
    )
    assert flat.provider_params()["address_type"] == "Apartment"
    assert flat.provider_params(replacing=True)["address_type"] == "Apartment"

    untyped = NEW_ADDRESS.model_copy(
        update={"address_number": "2B", "address_type": ""}
    )
    assert "address_type" not in untyped.provider_params()


@pytest.mark.asyncio
async def test_replacing_an_address_clears_a_unit_no_longer_given(session):
    _wizard_phone(session, e911_configured=True)
    service, provider = _editing_service(session, on_file=ADDRESS)

    await service.set(DID, NEW_ADDRESS)

    assert provider.update_e911.await_args.kwargs["address_number"] == ""
    # The check is made on the address as a first one would be sent.
    assert "address_number" not in provider.validate_e911.await_args.kwargs


@pytest.mark.asyncio
async def test_a_first_address_without_a_unit_sends_none(session):
    _adopted_phone(session)
    service, provider = _editing_service(session, on_file=None)

    await service.set(DID, NEW_ADDRESS)

    assert "address_number" not in provider.provision_e911.await_args.kwargs


# --- 911 address: which provider answers are a refusal ---

from app.clients.voipms import (  # noqa: E402
    IndeterminateReason,
    VoipMsIndeterminateError,
)
from app.devtools.provider_mocks import faults as F  # noqa: E402
from app.devtools.provider_mocks.faults import FaultEffect  # noqa: E402
from app.devtools.provider_mocks.voipms.testing import voipms_client  # noqa: E402
from app.devtools.provider_mocks.voipms.world import VoipMsWorld  # noqa: E402
from app.models.wizard import (  # noqa: E402
    E911SaveUnconfirmedError,
    InvalidCredentialsError,
    IpNotWhitelistedError,
)
from app.repositories.protocols import E911WriteUnconfirmedError  # noqa: E402
from tests.provider_fakes import patch_get_provider  # noqa: E402


def _indeterminate(reason: IndeterminateReason) -> VoipMsIndeterminateError:
    return VoipMsIndeterminateError(reason, "indeterminate", "")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status",
    [
        "no_provision",
        "invalid_e911",
        "invalid_address",
        "invalid_street_name",
        "invalid_city",
        "invalid_state",
        "invalid_zip_code",
        "invalid_country",
        "missing_full_name",
    ],
)
async def test_repository_reports_an_address_the_provider_refused(status):
    repo, client = _provider_repo()
    client.e911_validate = AsyncMock(side_effect=VoipMsError(status))
    with pytest.raises(E911AddressRejectedError):
        await repo.validate_e911(did=DID, **NEW_ADDRESS.provider_params())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [
        VoipMsError("invalid_did"),
        VoipMsError("api_limit_exceeded"),
        VoipMsError("method_maintenance"),
        VoipMsError("provider_outofservice"),
        VoipMsError("e911_disabled"),
        _indeterminate(IndeterminateReason.SERVER_ERROR),
        _indeterminate(IndeterminateReason.EMPTY_BODY),
        _indeterminate(IndeterminateReason.INVALID_BODY),
        _indeterminate(IndeterminateReason.TIMEOUT),
    ],
)
async def test_repository_does_not_call_a_provider_failure_a_refusal(failure):
    repo, client = _provider_repo()
    client.e911_validate = AsyncMock(side_effect=failure)
    with pytest.raises(ProviderLookupError):
        await repo.validate_e911(did=DID, **NEW_ADDRESS.provider_params())


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["provision_e911", "update_e911"])
async def test_repository_reports_a_write_with_an_unknown_outcome(method):
    repo, client = _provider_repo()
    failure = _indeterminate(IndeterminateReason.TIMEOUT)
    client.e911_provision = AsyncMock(side_effect=failure)
    client.e911_update = AsyncMock(side_effect=failure)
    with pytest.raises(E911WriteUnconfirmedError):
        await getattr(repo, method)(did=DID, **NEW_ADDRESS.provider_params())


@pytest.mark.asyncio
async def test_repository_reports_a_write_the_provider_turned_down():
    repo, client = _provider_repo()
    client.e911_update = AsyncMock(side_effect=VoipMsError("invalid_did"))
    with pytest.raises(ProviderLookupError):
        await repo.update_e911(did=DID, **NEW_ADDRESS.provider_params())


# --- 911 address: a save that worked is never reported as failed ---


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [ProviderLookupError("timeout"), InvalidCredentialsError()],
)
async def test_a_save_whose_read_back_fails_is_still_a_success(session, failure):
    _adopted_phone(session)  # nothing recorded locally yet
    service, provider = _editing_service(session, on_file=None)
    # No address before the write; the read after it fails.
    provider.fetch_e911_address = AsyncMock(side_effect=[None, failure])

    status = await service.set(DID, NEW_ADDRESS.model_copy(update={"state": "CO"}))

    provider.provision_e911.assert_awaited_once()
    assert status.configured is True
    assert status.address is not None
    assert (status.address.street_number, status.address.street_name) == (
        "200",
        "Sample Ave",
    )
    assert status.address.email == "sam@example.com"
    assert _only(session).e911_configured is True


@pytest.mark.asyncio
async def test_a_save_returns_what_the_provider_holds_when_it_can_be_read(session):
    _adopted_phone(session)
    service, _ = _editing_service(session, on_file=None)
    status = await service.set(DID, NEW_ADDRESS)
    assert status.address == ADDRESS  # the fake's read-back, not the request


@pytest.mark.asyncio
async def test_a_failed_read_before_the_write_writes_nothing(session):
    _wizard_phone(session, e911_configured=True)
    service, provider = _editing_service(session, on_file=ADDRESS)
    provider.fetch_e911_address = AsyncMock(
        side_effect=ProviderLookupError("upstream", "e911Info")
    )

    with pytest.raises(ProviderLookupError):
        await service.set(DID, NEW_ADDRESS)

    provider.update_e911.assert_not_awaited()
    provider.provision_e911.assert_not_awaited()
    assert _only(session).e911_configured is True


@pytest.mark.asyncio
async def test_a_write_with_an_unknown_outcome_is_its_own_error(session):
    _adopted_phone(session)
    service, provider = _editing_service(session, on_file=None)
    provider.provision_e911 = AsyncMock(side_effect=E911WriteUnconfirmedError())

    with pytest.raises(E911SaveUnconfirmedError):
        await service.set(DID, NEW_ADDRESS)
    # The service may have started (and been billed), so it is recorded as
    # started: trying again replaces the address instead of starting it again.
    assert _only(session).e911_configured is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", [InvalidCredentialsError(), IpNotWhitelistedError()]
)
async def test_a_credential_failure_on_the_write_is_a_failed_save(session, failure):
    _wizard_phone(session, e911_configured=True)
    service, provider = _editing_service(session, on_file=ADDRESS)
    provider.update_e911 = AsyncMock(side_effect=failure)
    with pytest.raises(E911ProvisioningError):
        await service.set(DID, NEW_ADDRESS)


# --- 911 address: the endpoints, over the real service and repository ---

E911_URL = f"/api/v1/phones/{DID}/e911"
GENERIC_502 = "Unable to reach phone service. Please try again later."


class _Provider:
    """The provider mock's world for one test; requests are served by the
    real client over it."""

    def __init__(self, world: VoipMsWorld) -> None:
        self.world = world

    def fail(self, method: str, effect: FaultEffect, **kw: int | None) -> None:
        """``method`` answers with ``effect`` (every time, unless ``times``)."""
        self.world.faults.add(F.on(method, effect=effect, **{"times": None, **kw}))


def _fake_client(**on_file: str) -> _Provider:
    world = VoipMsWorld()
    if on_file:
        world.e911[DID] = on_file
    return _Provider(world)


def _put(client: TestClient, provider: _Provider, body: dict | None = None):
    provider_client = voipms_client(provider.world)
    with patch_get_provider("app.routers.phones.get_provider", provider_client):
        return client.put(
            E911_URL,
            json=body or NEW_ADDRESS.model_dump(),
            headers=CSRF_HEADERS,
        )


def _get(client: TestClient, provider: _Provider):
    provider_client = voipms_client(provider.world)
    with patch_get_provider("app.routers.phones.get_provider", provider_client):
        return client.get(E911_URL)


def test_get_e911_returns_the_address_and_is_never_cached(client, session):
    _adopted_phone(session)
    resp = _get(client, _fake_client(**ADDRESS.model_dump()))
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    body = resp.json()
    assert body["configured"] is True
    assert body["address"]["street_name"] == "Example St"
    # The contact email on file comes back, so a change can keep it.
    assert body["address"]["email"] == "pat@example.com"


def test_get_e911_with_no_address_on_file(client, session):
    _adopted_phone(session)
    resp = _get(client, _fake_client())
    assert resp.status_code == 200
    assert resp.json() == {"configured": False, "address": None}


def test_put_e911_saves_and_is_never_cached(client, session):
    _adopted_phone(session)
    fake = _fake_client()
    resp = _put(client, fake)
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    assert resp.json()["configured"] is True
    assert resp.json()["address"]["street_name"] == "Sample Ave"
    assert [m for m, _ in fake.world.calls] == [
        "e911Validate",
        "e911Info",
        "e911Provision",
        "e911Info",
    ]
    assert _only(session).e911_configured is True


def test_put_e911_replacing_an_address_clears_its_unit(client, session):
    _wizard_phone(session, e911_configured=True)
    fake = _fake_client(**ADDRESS.model_dump())
    resp = _put(client, fake)
    assert resp.status_code == 200
    assert resp.json()["address"]["address_number"] == ""
    assert fake.world.e911[DID]["address_number"] == ""


def test_put_e911_refused_address_is_a_422(client, session):
    _wizard_phone(session, e911_configured=True)
    fake = _fake_client(**ADDRESS.model_dump())
    fake.fail("e911Validate", F.status("invalid_zip_code"))
    resp = _put(client, fake)
    assert resp.status_code == 422
    assert "wasn't accepted" in resp.json()["detail"]
    assert fake.world.e911[DID]["street_name"] == "Example St"


@pytest.mark.parametrize(
    "failure",
    [
        F.status("invalid_did"),
        F.status("api_limit_exceeded"),
        F.http(500),
        F.empty(),
        F.status("invalid_credentials", "Username or password is incorrect"),
        F.status("ip_not_enabled", "This IP is not enabled for API use"),
    ],
    ids=["invalid_did", "rate_limited", "http_500", "empty", "creds", "ip"],
)
def test_put_e911_provider_failure_is_a_generic_502(client, session, failure):
    _wizard_phone(session, e911_configured=True)
    fake = _fake_client(**ADDRESS.model_dump())
    fake.fail("e911Validate", failure)
    resp = _put(client, fake)
    assert resp.status_code == 502
    assert resp.json() == {"detail": GENERIC_502}
    assert fake.world.e911[DID]["street_name"] == "Example St"


@pytest.mark.parametrize(
    "failure",
    [
        F.status("invalid_did"),
        F.hang(),
        F.status("invalid_credentials", "Username or password is incorrect"),
        F.status("ip_not_enabled", "This IP is not enabled for API use"),
    ],
    ids=["invalid_did", "timeout", "creds", "ip"],
)
def test_get_e911_provider_failure_is_a_generic_502(client, session, failure):
    _wizard_phone(session, e911_configured=True)
    fake = _fake_client()
    fake.fail("e911Info", failure)
    resp = _get(client, fake)
    assert resp.status_code == 502
    assert resp.json() == {"detail": GENERIC_502}
    assert _only(session).e911_configured is True


def test_put_e911_failed_read_before_the_write_is_a_502(client, session):
    _wizard_phone(session, e911_configured=True)
    fake = _fake_client(**ADDRESS.model_dump())
    fake.fail("e911Info", F.status("api_limit_exceeded"))
    resp = _put(client, fake)
    assert resp.status_code == 502
    assert "e911Update" not in [m for m, _ in fake.world.calls]


def test_put_e911_turned_down_write_is_a_502_that_says_so(client, session):
    _wizard_phone(session, e911_configured=True)
    fake = _fake_client(**ADDRESS.model_dump())
    fake.fail("e911Update", F.status("invalid_did"))
    resp = _put(client, fake)
    assert resp.status_code == 502
    assert "couldn't be saved" in resp.json()["detail"]


def test_put_e911_write_with_an_unknown_outcome_is_a_504(client, session):
    _wizard_phone(session, e911_configured=True)
    fake = _fake_client(**ADDRESS.model_dump())
    fake.fail("e911Update", F.hang())
    resp = _put(client, fake)
    assert resp.status_code == 504
    assert "couldn't confirm" in resp.json()["detail"]


def test_put_e911_is_a_200_when_only_the_read_back_fails(client, session):
    _adopted_phone(session)
    fake = _fake_client()
    # Before the write none is on file (the mock's own answer); the
    # read-back after it times out.
    fake.fail("e911Info", F.hang(), times=1, after=1)
    resp = _put(client, fake)
    assert resp.status_code == 200
    assert resp.json()["configured"] is True
    assert resp.json()["address"]["street_name"] == "Sample Ave"
    assert _only(session).e911_configured is True
    assert DID in fake.world.e911
    read_backs = [e for e in fake.world.call_log.entries if e.operation == "e911Info"]
    assert [e.outcome for e in read_backs][-1] == "hang"


@pytest.mark.parametrize(
    "change",
    [
        {"state": "Colorado"},
        {"state": "C1"},
        {"country": "USA"},
        {"zip_code": "8020A"},
        {"zip_code": ""},
        {"email": "not-an-email"},
        {"full_name": ""},
        {"street_name": "x" * 101},
        {"address_number": "x" * 21},
    ],
)
def test_e911_request_refuses_values_out_of_bounds(change):
    with pytest.raises(ValidationError):
        ConfigureE911Request.model_validate({**NEW_ADDRESS.model_dump(), **change})


def test_e911_request_accepts_a_zip_plus_four():
    body = {**NEW_ADDRESS.model_dump(), "zip_code": "80203-1234"}
    assert ConfigureE911Request.model_validate(body).zip_code == "80203-1234"


# --- 911 address: a confirmed save is never read back as "none on file" ---


@pytest.mark.asyncio
async def test_a_save_the_provider_does_not_show_yet_is_still_on_file(session):
    """The provider can lag after a first address. Its "none" right after a
    confirmed write must not clear the record: adding it again is billed."""
    _adopted_phone(session)
    service, provider = _editing_service(session, on_file=None)
    # None before the write, and still none when read back after it.
    provider.fetch_e911_address = AsyncMock(return_value=None)

    status = await service.set(DID, NEW_ADDRESS)

    provider.provision_e911.assert_awaited_once()
    assert status.configured is True
    assert status.address is not None
    assert (status.address.street_number, status.address.street_name) == (
        "200",
        "Sample Ave",
    )
    assert _only(session).e911_configured is True


def test_put_e911_answers_configured_when_the_read_back_lags(client, session):
    _adopted_phone(session)
    provider_client = _fake_client()
    # The provider keeps answering "none on file" after the write.
    provider_client.fail("e911Info", F.status("e911_disable"))
    resp = _put(client, provider_client)

    assert resp.status_code == 200
    body = resp.json()
    assert body["configured"] is True
    assert body["address"]["street_name"] == "Sample Ave"
    assert _only(session).e911_configured is True
    writes = [m for m, _ in provider_client.world.calls if m == "e911Provision"]
    assert len(writes) == 1


# --- 911 address: the provider's own words never reach the logs ---

import logging  # noqa: E402

from app.services.wizard import WizardService  # noqa: E402

SECRET_MESSAGE = "200 Sample Ave, Denver CO 80203 (sam@example.com) not found"
SECRET_PARTS = ("Sample Ave", "80203", "sam@example.com", "not found")


def _stamped(method: str, status: str) -> VoipMsError:
    """A failure as the transport raises it: message and method attached."""
    exc = VoipMsError(status, SECRET_MESSAGE)
    exc.method = method
    return exc


def _assert_no_provider_words(caplog: pytest.LogCaptureFixture) -> None:
    lines = [record.getMessage() for record in caplog.records]
    lines += [record.exc_text or "" for record in caplog.records]
    lines.append(caplog.text)
    for part in SECRET_PARTS:
        assert not any(part in line for line in lines), part


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("call", "client_method", "api_method", "status"),
    [
        ("validate_e911", "e911_validate", "e911Validate", "invalid_did"),
        ("validate_e911", "e911_validate", "e911Validate", "invalid_address"),
        ("provision_e911", "e911_provision", "e911Provision", "no_provision"),
        ("provision_e911", "e911_provision", "e911Provision", "invalid_did"),
        ("update_e911", "e911_update", "e911Update", "provider_outofservice"),
    ],
)
@pytest.mark.parametrize("stamped", [True, False])
async def test_a_911_failure_logs_the_method_and_status_only(
    caplog, call, client_method, api_method, status, stamped
):
    repo, client = _provider_repo()
    failure = (
        _stamped(api_method, status) if stamped else VoipMsError(status, SECRET_MESSAGE)
    )
    setattr(client, client_method, AsyncMock(side_effect=failure))

    with caplog.at_level(logging.DEBUG), pytest.raises(Exception):  # noqa: B017
        await getattr(repo, call)(did=DID, **NEW_ADDRESS.provider_params())

    _assert_no_provider_words(caplog)
    assert status in caplog.text
    if status != "invalid_address":  # a refusal logs its status alone
        assert api_method in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("stamped", [True, False])
async def test_a_failed_911_read_logs_the_method_and_status_only(caplog, stamped):
    repo, client = _provider_repo()
    failure = (
        _stamped("e911Info", "invalid_did")
        if stamped
        else VoipMsError("invalid_did", SECRET_MESSAGE)
    )
    client.e911_info = AsyncMock(side_effect=failure)

    with caplog.at_level(logging.DEBUG), pytest.raises(ProviderLookupError):
        await repo.fetch_e911_address(DID)

    _assert_no_provider_words(caplog)
    assert "e911Info: invalid_did" in caplog.text


def test_a_failed_911_save_over_http_logs_no_provider_words(client, session, caplog):
    _adopted_phone(session)
    provider_client = _fake_client()
    provider_client.fail("e911Provision", F.status("invalid_did", SECRET_MESSAGE))
    with caplog.at_level(logging.DEBUG):
        resp = _put(client, provider_client)

    assert resp.status_code == 502
    for part in SECRET_PARTS:
        assert part not in resp.text
    _assert_no_provider_words(caplog)


@pytest.mark.asyncio
async def test_setup_logs_no_provider_words_when_the_first_save_fails(session, caplog):
    """The setup wizard's own log line used to carry a traceback, whose
    chained provider error prints the provider's message."""
    phone = _wizard_phone(session)
    repo, client = _provider_repo()
    client.e911_provision = AsyncMock(
        side_effect=_stamped("e911Provision", "invalid_did")
    )
    client.e911_info = AsyncMock(side_effect=VoipMsError("e911_disable"))
    service = WizardService.__new__(WizardService)
    service._session = session
    service._get_active_session = lambda *_: object()  # type: ignore[method-assign]
    service._get_phone = lambda _ws: phone  # type: ignore[method-assign]
    service._provider_for = lambda _account: repo  # type: ignore[method-assign]

    with caplog.at_level(logging.DEBUG), pytest.raises(E911ProvisioningError):
        await service.configure_e911(TEST_USER_ID, TEST_ACCOUNT_ID, NEW_ADDRESS)

    _assert_no_provider_words(caplog)
    assert "e911Provision: invalid_did" in caplog.text


# --- 911 address: the refusal reading, status by status ---

from app.repositories.voipms.wizard import _is_e911_refusal_status  # noqa: E402

REFUSAL_TABLE = [
    # The provider examined the address and said no.
    ("no_provision", True),
    ("invalid_e911", True),
    ("invalid_address", True),
    ("invalid_street", True),
    ("invalid_street_name", True),
    ("invalid_street_number", True),
    ("invalid_address_number", True),
    ("invalid_address_type", True),
    ("invalid_type", True),
    ("invalid_number", True),
    ("invalid_city", True),
    ("invalid_state", True),
    ("invalid_province", True),
    ("invalid_country", True),
    ("invalid_zip", True),
    ("invalid_zip_code", True),
    ("invalid_zipcode", True),
    ("invalid_postalcode", True),
    ("invalid_postal_code", True),
    ("invalid_email", True),
    ("invalid_name", True),
    ("invalid_full_name", True),
    ("invalid_fullname", True),
    ("invalid_language", True),
    ("missing_full_name", True),
    ("missing_email", True),
    ("missing_zip", True),
    ("INVALID_CITY", True),
    # About the caller, the line or the service: never the address's fault.
    ("invalid_ip_address", False),
    ("invalid_account_state", False),
    ("invalid_account_type", False),
    ("invalid_did", False),
    ("invalid_did_number", False),
    ("missing_did", False),
    ("invalid_api_email", False),
    ("invalid_method", False),
    ("missing_method", False),
    ("invalid_credentials", False),
    ("missing_credentials", False),
    ("invalid_client", False),
    # A word inside another word is not the word.
    ("invalid_estate", False),
    ("invalid_capacity", False),
    ("invalid_username", False),
    ("invalid_typeface", False),
    ("invalid_code", False),
    # No invalid_/missing_ prefix: not a judgement on a field.
    ("address_not_found", False),
    ("e911_disable", False),
    ("ip_not_enabled", False),
    ("api_limit_exceeded", False),
    ("method_maintenance", False),
    ("provider_outofservice", False),
    ("", False),
]


@pytest.mark.parametrize(("status", "refusal"), REFUSAL_TABLE)
def test_which_statuses_read_as_a_refused_address(status, refusal):
    assert len(REFUSAL_TABLE) >= 20
    assert _is_e911_refusal_status(status) is refusal


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "refusal"), REFUSAL_TABLE)
async def test_the_repository_files_each_status_the_same_way(status, refusal):
    repo, client = _provider_repo()
    client.e911_validate = AsyncMock(side_effect=VoipMsError(status or "unknown"))
    expected = (
        E911AddressRejectedError
        if refusal
        else (ProviderLookupError, InvalidCredentialsError, IpNotWhitelistedError)
    )
    if status == "invalid_client":
        return  # a scope rejection has its own error, covered elsewhere
    with pytest.raises(expected) as raised:
        await repo.validate_e911(did=DID, **NEW_ADDRESS.provider_params())
    if not refusal:
        assert not isinstance(raised.value, E911AddressRejectedError)


# --- the provider's profile and registration status (WS8b-2 P2) ---


def test_adapter_settings_route_passes_the_deployment_adapters_profile(
    client, session, monkeypatch
):
    """The route reads the profile from the deployment's adapter, with no
    bind: this household has no provider account row and still gets 200."""
    from app.config import settings
    from app.models.line_provisioning import LineProfile
    from app.providers.registry import get_adapter

    adapter = get_adapter(settings.provider)
    monkeypatch.setattr(
        type(adapter),
        "line_profile",
        LineProfile(
            stun_server="stun.example.net", nat_traversal="NAT", random_ports=False
        ),
    )
    _wizard_phone(session)
    resp = client.get(f"/api/v1/phones/{DID}/adapter-settings")
    assert resp.status_code == 200
    body = resp.json()
    assert body["stun_server"] == "stun.example.net"
    assert body["nat_traversal"] == "NAT"
    assert body["use_random_sip_port"] is False


class _Registrations:
    def __init__(self) -> None:
        self.asked: list[str] = []

    async def get_registration_status(self, sub_account: str):
        from app.models.wizard import RegistrationStatusResponse

        self.asked.append(sub_account)
        return RegistrationStatusResponse(registered=True, server="denver.voip.ms")


async def test_registration_status_asks_the_given_repository(session):
    _wizard_phone(session)
    repo = _Registrations()
    status = await PhoneSettingsService(session, TEST_ACCOUNT_ID).registration_status(
        DID,
        repo,  # type: ignore[arg-type]
    )
    assert status.registered is True
    assert repo.asked == ["100000_kitchen"]


async def test_registration_status_without_a_line_asks_no_one(session):
    _adopted_phone(session)
    repo = _Registrations()
    status = await PhoneSettingsService(session, TEST_ACCOUNT_ID).registration_status(
        DID,
        repo,  # type: ignore[arg-type]
    )
    assert status.registered is False
    assert repo.asked == []


async def test_registration_status_refuses_another_households_phone(session):
    _adopted_phone(session, did=OTHER_DID, account=OTHER_ACCOUNT)
    repo = _Registrations()
    with pytest.raises(PhoneNotOwnedError):
        await PhoneSettingsService(session, TEST_ACCOUNT_ID).registration_status(
            OTHER_DID,
            repo,  # type: ignore[arg-type]
        )
    assert repo.asked == []
