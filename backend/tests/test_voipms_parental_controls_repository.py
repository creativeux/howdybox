from datetime import time
from unittest.mock import AsyncMock

import httpx
import pytest

from app.clients.voipms import VoipMsClient, VoipMsError
from app.repositories.protocols import (
    ParentalControlsProviderRepository,
    ProviderLookupError,
)
from app.repositories.voipms.models.diagnostics import (
    VoipMsCallerIDFilter,
    VoipMsCallerIDFilteringResponse,
    VoipMsDIDInfo,
    VoipMsDIDsInfoResponse,
    VoipMsSubAccount,
    VoipMsSubAccountsResponse,
    VoipMsVoicemail,
    VoipMsVoicemailsResponse,
)
from app.repositories.voipms.models.parental_controls import (
    VoipMsSetFilteringResponse,
    VoipMsSetTimeConditionResponse,
)
from app.repositories.voipms.parental_controls import VoipMsParentalControlsRepository
from app.repositories.voipms.reference_clock import Weekday, WeeklyRange
from app.repositories.voipms.scope import VoipMsAccess


def _repo() -> tuple[VoipMsParentalControlsRepository, AsyncMock]:
    client = AsyncMock(spec=VoipMsClient)
    return VoipMsParentalControlsRepository(VoipMsAccess(client)), client


def test_conforms_to_protocol():
    assert issubclass(
        VoipMsParentalControlsRepository, ParentalControlsProviderRepository
    )


class TestResolveSubAccount:
    @pytest.mark.asyncio
    async def test_fast_path_account_routing(self):
        repo, client = _repo()
        client.get_dids_info = AsyncMock(
            return_value=VoipMsDIDsInfoResponse(
                status="success",
                dids=[VoipMsDIDInfo(did="555", routing="account:100000_VoIP")],
            )
        )
        client.get_sub_accounts = AsyncMock(
            return_value=VoipMsSubAccountsResponse(
                status="success",
                accounts=[VoipMsSubAccount(id="1", account="100000_VoIP")],
            )
        )
        username, config = await repo.resolve_sub_account("555")
        assert username == "100000_VoIP"
        assert config["account"] == "100000_VoIP"
        client.get_sub_accounts.assert_awaited_once_with(account="100000_VoIP")

    @pytest.mark.asyncio
    async def test_fallback_by_callerid(self):
        repo, client = _repo()
        client.get_dids_info = AsyncMock(
            return_value=VoipMsDIDsInfoResponse(
                status="success",
                dids=[VoipMsDIDInfo(did="555", routing="vm:101")],
            )
        )
        client.get_sub_accounts = AsyncMock(
            return_value=VoipMsSubAccountsResponse(
                status="success",
                accounts=[
                    VoipMsSubAccount(id="1", account="other", callerid_number="999"),
                    VoipMsSubAccount(id="2", account="mine", callerid_number="555"),
                ],
            )
        )
        username, _ = await repo.resolve_sub_account("555")
        assert username == "mine"

    @pytest.mark.asyncio
    async def test_did_not_found_raises_value_error(self):
        repo, client = _repo()
        client.get_dids_info = AsyncMock(
            return_value=VoipMsDIDsInfoResponse(status="success", dids=[])
        )
        with pytest.raises(ValueError, match="not found"):
            await repo.resolve_sub_account("555")

    @pytest.mark.asyncio
    async def test_translates_provider_error(self):
        repo, client = _repo()
        client.get_dids_info = AsyncMock(side_effect=VoipMsError("boom"))
        with pytest.raises(ProviderLookupError) as excinfo:
            await repo.resolve_sub_account("555")
        assert excinfo.value.kind == "upstream"


class TestCommands:
    @pytest.mark.asyncio
    async def test_set_lock_international_excludes_identity_fields(self):
        repo, client = _repo()
        client.set_sub_account = AsyncMock()
        config = {
            "account": "100000_VoIP",
            "username": "100000_VoIP",
            "id": "1",
            "nat": "route",
            "lock_international": "0",
        }
        await repo.set_lock_international(config, lock=True)

        kwargs = client.set_sub_account.call_args.kwargs
        assert kwargs["lock_international"] == "1"
        assert kwargs["id"] == "1"
        assert "account" not in kwargs
        assert "username" not in kwargs

    @pytest.mark.asyncio
    async def test_create_time_condition_returns_id(self):
        repo, client = _repo()
        client.set_time_condition = AsyncMock(
            return_value=VoipMsSetTimeConditionResponse(
                status="success", timecondition="tc_42"
            )
        )
        tc_id = await repo.create_time_condition(
            name="HBwd_555",
            routing_match="account:sub",
            routing_nomatch="vm:101",
            ranges=[WeeklyRange(time(8, 0), time(20, 0), Weekday.MON, Weekday.FRI)],
        )
        assert tc_id == "tc_42"
        client.set_time_condition.assert_awaited_once_with(
            name="HBwd_555",
            routing_match="account:sub",
            routing_nomatch="vm:101",
            starthour="08",
            startminute="00",
            endhour="20",
            endminute="00",
            weekdaystart="mon",
            weekdayend="fri",
        )

    @pytest.mark.asyncio
    async def test_set_caller_id_filter_returns_id(self):
        repo, client = _repo()
        client.set_caller_id_filtering = AsyncMock(
            return_value=VoipMsSetFilteringResponse(status="success", filtering="f_7")
        )
        fid = await repo.set_caller_id_filter(
            callerid="555", did="555", routing="account:sub", note="Gran"
        )
        assert fid == "f_7"

    @pytest.mark.asyncio
    async def test_set_caller_id_filter_reuses_existing_on_used_filter(self):
        # A filter for this number already exists on the (shared) account.
        repo, client = _repo()
        client.set_caller_id_filtering = AsyncMock(
            side_effect=VoipMsError("used_filter")
        )
        client.get_caller_id_filtering = AsyncMock(
            return_value=VoipMsCallerIDFilteringResponse(
                status="success",
                filtering=[
                    VoipMsCallerIDFilter(
                        filtering="f_existing",
                        callerid="3035550199",
                        did="3035550101",
                        routing="account:sub",
                    )
                ],
            )
        )
        fid = await repo.set_caller_id_filter(
            callerid="3035550199",
            did="3035550101",
            routing="account:sub",
            note="Gran",
        )
        assert fid == "f_existing"
        # Pre-create snapshot, then the used_filter reconciliation lookup.
        assert client.get_caller_id_filtering.await_count == 2
        client.get_caller_id_filtering.assert_awaited_with(did="3035550101")

    @pytest.mark.asyncio
    async def test_reuse_warns_when_routing_diverges(self, caplog):
        repo, client = _repo()
        client.set_caller_id_filtering = AsyncMock(
            side_effect=VoipMsError("used_filter")
        )
        client.get_caller_id_filtering = AsyncMock(
            return_value=VoipMsCallerIDFilteringResponse(
                status="success",
                filtering=[
                    VoipMsCallerIDFilter(
                        filtering="f_existing",
                        callerid="3035550199",
                        did="3035550101",
                        routing="account:OTHER",
                    )
                ],
            )
        )
        logger_name = "app.repositories.voipms.parental_controls"
        with caplog.at_level("WARNING", logger=logger_name):
            fid = await repo.set_caller_id_filter(
                callerid="3035550199",
                did="3035550101",
                routing="tc:40523",
                note="Gran",
            )
        assert fid == "f_existing"
        assert "routing differs" in caplog.text

    @pytest.mark.asyncio
    async def test_reuse_does_not_warn_when_routing_matches(self, caplog):
        repo, client = _repo()
        client.set_caller_id_filtering = AsyncMock(
            side_effect=VoipMsError("used_filter")
        )
        client.get_caller_id_filtering = AsyncMock(
            return_value=VoipMsCallerIDFilteringResponse(
                status="success",
                filtering=[
                    VoipMsCallerIDFilter(
                        filtering="f_existing",
                        callerid="3035550199",
                        did="3035550101",
                        routing="account:sub",
                    )
                ],
            )
        )
        logger_name = "app.repositories.voipms.parental_controls"
        with caplog.at_level("WARNING", logger=logger_name):
            await repo.set_caller_id_filter(
                callerid="3035550199",
                did="3035550101",
                routing="account:sub",
                note="Gran",
            )
        assert "routing differs" not in caplog.text

    @pytest.mark.asyncio
    async def test_used_filter_matches_across_number_formatting(self):
        # Stored filter carries a leading 1; the add uses the 10-digit form.
        repo, client = _repo()
        client.set_caller_id_filtering = AsyncMock(
            side_effect=VoipMsError("used_filter")
        )
        client.get_caller_id_filtering = AsyncMock(
            return_value=VoipMsCallerIDFilteringResponse(
                status="success",
                filtering=[
                    VoipMsCallerIDFilter(
                        filtering="f_existing",
                        callerid="13035550199",
                        did="3035550101",
                    )
                ],
            )
        )
        fid = await repo.set_caller_id_filter(
            callerid="3035550199", did="3035550101", routing="r", note="n"
        )
        assert fid == "f_existing"

    @pytest.mark.asyncio
    async def test_used_filter_no_match_translates(self):
        repo, client = _repo()
        client.set_caller_id_filtering = AsyncMock(
            side_effect=VoipMsError("used_filter")
        )
        client.get_caller_id_filtering = AsyncMock(
            return_value=VoipMsCallerIDFilteringResponse(status="no_filter")
        )
        with pytest.raises(ProviderLookupError) as exc_info:
            await repo.set_caller_id_filter(
                callerid="3035550199", did="3035550101", routing="r", note="n"
            )
        assert exc_info.value.kind == "upstream"

    @pytest.mark.asyncio
    async def test_used_filter_lookup_failure_translates_original(self):
        repo, client = _repo()
        client.set_caller_id_filtering = AsyncMock(
            side_effect=VoipMsError("used_filter")
        )
        client.get_caller_id_filtering = AsyncMock(side_effect=VoipMsError("boom"))
        with pytest.raises(ProviderLookupError):
            await repo.set_caller_id_filter(
                callerid="3035550199", did="3035550101", routing="r", note="n"
            )

    @pytest.mark.asyncio
    async def test_list_voicemails_maps_options(self):
        repo, client = _repo()
        client.get_voicemails = AsyncMock(
            return_value=VoipMsVoicemailsResponse(
                status="success",
                voicemails=[VoipMsVoicemail(mailbox="101", name="Kids")],
            )
        )
        result = await repo.list_voicemails()
        assert [(v.mailbox, v.name) for v in result] == [("101", "Kids")]

    @pytest.mark.asyncio
    async def test_get_sub_account_config_found(self):
        repo, client = _repo()
        client.get_sub_accounts = AsyncMock(
            return_value=VoipMsSubAccountsResponse(
                status="success",
                accounts=[VoipMsSubAccount(id="1", account="sub", nat="route")],
            )
        )
        config = await repo.get_sub_account_config("sub")
        assert config["account"] == "sub"
        assert config["nat"] == "route"

    @pytest.mark.asyncio
    async def test_get_sub_account_config_not_found_raises(self):
        repo, client = _repo()
        client.get_sub_accounts = AsyncMock(
            return_value=VoipMsSubAccountsResponse(status="success", accounts=[])
        )
        with pytest.raises(ValueError, match="not found"):
            await repo.get_sub_account_config("missing")

    @pytest.mark.asyncio
    async def test_apply_did_routing_translates_error(self):
        repo, client = _repo()
        client.set_did_routing = AsyncMock(side_effect=httpx.ConnectError("down"))
        with pytest.raises(ProviderLookupError) as excinfo:
            await repo.apply_did_routing("555", "account:sub")
        assert excinfo.value.kind == "unreachable"

    @pytest.mark.asyncio
    async def test_delete_commands_translate_error(self):
        repo, client = _repo()
        client.del_time_condition = AsyncMock(side_effect=VoipMsError("boom"))
        with pytest.raises(ProviderLookupError):
            await repo.delete_time_condition("tc_1")

        repo2, client2 = _repo()
        client2.del_caller_id_filtering = AsyncMock(side_effect=VoipMsError("boom"))
        with pytest.raises(ProviderLookupError):
            await repo2.delete_caller_id_filter("f_1")

    @pytest.mark.asyncio
    async def test_create_voicemail_passthrough(self):
        repo, client = _repo()
        client.create_voicemail = AsyncMock()
        await repo.create_voicemail(digits="101", name="HB", password="secret")
        client.create_voicemail.assert_awaited_once_with(
            digits="101", name="HB", password="secret"
        )

    @pytest.mark.asyncio
    async def test_non_provider_error_propagates_unchanged(self):
        # A programming error (not a provider failure) must NOT be reclassified
        # to ProviderLookupError — it propagates as-is.
        repo, client = _repo()
        client.set_did_routing = AsyncMock(side_effect=KeyError("bug"))
        with pytest.raises(KeyError):
            await repo.apply_did_routing("555", "account:sub")

    @pytest.mark.asyncio
    async def test_close_delegates_to_client(self):
        repo, client = _repo()
        await repo.close()
        client.close.assert_awaited_once()


class TestRouteCallerIdFilter:
    @pytest.mark.asyncio
    async def test_changes_the_filter_in_place(self):
        repo, client = _repo()
        client.set_caller_id_filtering = AsyncMock(
            return_value=VoipMsSetFilteringResponse(status="success", filtering="77")
        )

        result = await repo.route_caller_id_filter(
            filtering_id="77",
            callerid="5559876543",
            did="5551234567",
            routing="tc:9",
            note="Grandma",
        )

        assert result == "77"
        assert client.set_caller_id_filtering.await_args.kwargs["filtering"] == "77"
        client.del_caller_id_filtering.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_filter_the_carrier_no_longer_has_is_made_again(self):
        repo, client = _repo()
        calls: list[str | None] = []

        async def _set(**kwargs):
            calls.append(kwargs.get("filtering"))
            if kwargs.get("filtering"):
                raise VoipMsError(status="invalid_filter")
            return VoipMsSetFilteringResponse(status="success", filtering="88")

        client.set_caller_id_filtering = AsyncMock(side_effect=_set)
        client.get_caller_id_filtering = AsyncMock(
            return_value=VoipMsCallerIDFilteringResponse(status="success", filtering=[])
        )

        result = await repo.route_caller_id_filter(
            filtering_id="77",
            callerid="5559876543",
            did="5551234567",
            routing="tc:9",
            note="Grandma",
        )

        assert result == "88"
        assert calls == ["77", None]

    @pytest.mark.asyncio
    async def test_other_failures_are_not_papered_over(self):
        repo, client = _repo()
        client.set_caller_id_filtering = AsyncMock(
            side_effect=VoipMsError(status="api_error")
        )

        with pytest.raises(ProviderLookupError):
            await repo.route_caller_id_filter(
                filtering_id="77",
                callerid="5559876543",
                did="5551234567",
                routing="tc:9",
                note="Grandma",
            )
