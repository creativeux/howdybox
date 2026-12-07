from unittest.mock import AsyncMock

import httpx
import pytest

from app.clients.voipms import VoipMsClient, VoipMsError
from app.models.wizard import (
    DIDNotAvailableError,
    E911NotActivatableError,
    InvalidCredentialsError,
    IpNotWhitelistedError,
    SubAccountUsernameTakenError,
)
from app.repositories.protocols import (
    ProviderLookupError,
    WizardProviderRepository,
)
from app.repositories.voipms.models.balance import VoipMsBalanceResponse
from app.repositories.voipms.models.diagnostics import (
    VoipMsRegistrationEntry,
    VoipMsRegistrationStatusResponse,
    VoipMsServerInfo,
    VoipMsServersInfoResponse,
)
from app.repositories.voipms.models.wizard import (
    VoipMsAvailableDID,
    VoipMsAvailableDIDsResponse,
    VoipMsCreateSubAccountResponse,
    VoipMsIPResponse,
    VoipMsState,
    VoipMsStatesResponse,
)
from app.repositories.voipms.scope import VoipMsAccess
from app.repositories.voipms.wizard import VoipMsWizardProviderRepository


def _repo() -> tuple[VoipMsWizardProviderRepository, AsyncMock]:
    client = AsyncMock(spec=VoipMsClient)
    return VoipMsWizardProviderRepository(VoipMsAccess(client)), client


def test_conforms_to_protocol():
    assert issubclass(VoipMsWizardProviderRepository, WizardProviderRepository)


def test_from_credentials_builds_repo():
    repo = VoipMsWizardProviderRepository.from_credentials("user", "pass")
    assert isinstance(repo, VoipMsWizardProviderRepository)


class TestReads:
    @pytest.mark.asyncio
    async def test_validate_credentials(self):
        repo, client = _repo()
        client.get_balance = AsyncMock(
            return_value=VoipMsBalanceResponse(
                status="success", balance={"current_balance": "42.00"}
            )
        )
        client.get_ip = AsyncMock(
            return_value=VoipMsIPResponse(status="success", ip="1.2.3.4")
        )
        balance, ip = await repo.validate_credentials()
        assert balance == "42.00"
        assert ip == "1.2.3.4"

    @pytest.mark.asyncio
    async def test_get_balance(self):
        repo, client = _repo()
        client.get_balance = AsyncMock(
            return_value=VoipMsBalanceResponse(
                status="success", balance={"current_balance": "7.50"}
            )
        )
        assert await repo.get_balance() == "7.50"

    @pytest.mark.asyncio
    async def test_list_locations_us(self):
        repo, client = _repo()
        client.get_states = AsyncMock(
            return_value=VoipMsStatesResponse(
                status="success",
                states=[VoipMsState(state="CO", description="colorado")],
            )
        )
        result = await repo.list_locations("US")
        assert [(o.value, o.label) for o in result] == [("CO", "Colorado")]

    @pytest.mark.asyncio
    async def test_list_available_numbers(self):
        repo, client = _repo()
        client.get_dids_usa = AsyncMock(
            return_value=VoipMsAvailableDIDsResponse(
                status="success",
                dids=[
                    VoipMsAvailableDID(
                        did="3035551234",
                        ratecenter="DENVER",
                        perminute_monthly="0.85",
                        perminute_minute="0.01",
                        perminute_setup="0.00",
                        flat_monthly="4.25",
                        flat_minute="0.00",
                        flat_setup="0.00",
                        sms="yes",
                    )
                ],
            )
        )
        result = await repo.list_available_numbers("US", "CO", "DENVER")
        assert result[0].did == "3035551234"
        assert result[0].display_number == "(303) 555-1234"

    @pytest.mark.asyncio
    async def test_get_registration_status(self):
        repo, client = _repo()
        client.get_registration_status = AsyncMock(
            return_value=VoipMsRegistrationStatusResponse(
                status="success",
                registered="yes",
                registrations=[
                    VoipMsRegistrationEntry(
                        server_name="atlanta1.voip.ms", register_ip="5.6.7.8"
                    )
                ],
            )
        )
        result = await repo.get_registration_status("sub")
        assert result.registered is True
        assert result.server == "atlanta1.voip.ms"

    @pytest.mark.asyncio
    async def test_list_servers(self):
        repo, client = _repo()
        client.get_servers_info = AsyncMock(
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
        result = await repo.list_servers()
        assert result[0].hostname == "atlanta1.voip.ms"
        assert result[0].recommended is True

    @pytest.mark.asyncio
    async def test_list_servers_leaves_out_fax_servers(self):
        repo, client = _repo()
        client.get_servers_info = AsyncMock(
            return_value=VoipMsServersInfoResponse(
                status="success",
                servers=[
                    VoipMsServerInfo(
                        server_hostname="atlanta1.voip.ms",
                        server_name="Atlanta 1, GA",
                        server_pop="54",
                    ),
                    VoipMsServerInfo(
                        server_hostname="fax1.voip.ms",
                        server_name="Fax Server 1",
                        server_pop="28",
                    ),
                    VoipMsServerInfo(
                        server_hostname="fax2.voip.ms",
                        server_name="Fax Server 2",
                        server_pop="93",
                    ),
                ],
            )
        )
        result = await repo.list_servers()
        assert [s.hostname for s in result] == ["atlanta1.voip.ms"]


class TestWrites:
    @pytest.mark.asyncio
    async def test_order_did_success(self):
        repo, client = _repo()
        client.order_did = AsyncMock()
        await repo.order_did(
            did="303", routing="account:s", pop="3", dialtime=60, cnam=0, billing_type=1
        )
        client.order_did.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_order_did_not_available(self):
        repo, client = _repo()
        client.order_did = AsyncMock(side_effect=VoipMsError(status="not_available"))
        with pytest.raises(DIDNotAvailableError):
            await repo.order_did(
                did="303",
                routing="account:s",
                pop="3",
                dialtime=60,
                cnam=0,
                billing_type=1,
            )

    @pytest.mark.asyncio
    async def test_create_sub_account_success(self):
        repo, client = _repo()
        client.create_sub_account = AsyncMock(
            return_value=VoipMsCreateSubAccountResponse(
                status="success", id="555", account="100000_kids"
            )
        )
        result = await repo.create_sub_account(username="kids")
        assert result.id == "555"
        assert result.account == "100000_kids"

    @pytest.mark.asyncio
    async def test_create_sub_account_username_taken(self):
        repo, client = _repo()
        client.create_sub_account = AsyncMock(
            side_effect=VoipMsError(status="used_username")
        )
        with pytest.raises(SubAccountUsernameTakenError):
            await repo.create_sub_account(username="kids")

    @pytest.mark.asyncio
    async def test_delete_sub_account(self):
        repo, client = _repo()
        client.del_sub_account = AsyncMock()
        await repo.delete_sub_account("555")
        client.del_sub_account.assert_awaited_once_with(id="555")


class TestErrorTranslation:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "status,exc_type",
        [
            ("invalid_credentials", InvalidCredentialsError),
            ("ip_not_enabled", IpNotWhitelistedError),
            ("no_provision", E911NotActivatableError),
        ],
    )
    async def test_status_specific_domain_errors(self, status, exc_type):
        repo, client = _repo()
        client.get_balance = AsyncMock(side_effect=VoipMsError(status=status))
        with pytest.raises(exc_type):
            await repo.get_balance()

    @pytest.mark.asyncio
    async def test_generic_voipms_error_becomes_provider_lookup(self):
        repo, client = _repo()
        client.get_balance = AsyncMock(side_effect=VoipMsError(status="other"))
        with pytest.raises(ProviderLookupError) as excinfo:
            await repo.get_balance()
        assert excinfo.value.kind == "upstream"

    @pytest.mark.asyncio
    async def test_httpx_timeout_becomes_provider_lookup(self):
        repo, client = _repo()
        client.get_balance = AsyncMock(side_effect=httpx.ReadTimeout("slow"))
        with pytest.raises(ProviderLookupError) as excinfo:
            await repo.get_balance()
        assert excinfo.value.kind == "timeout"

    @pytest.mark.asyncio
    async def test_non_provider_error_propagates(self):
        repo, client = _repo()
        client.get_balance = AsyncMock(side_effect=KeyError("bug"))
        with pytest.raises(KeyError):
            await repo.get_balance()


@pytest.mark.asyncio
async def test_close_delegates_to_client():
    repo, client = _repo()
    await repo.close()
    client.close.assert_awaited_once()
