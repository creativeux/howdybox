from unittest.mock import AsyncMock

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.clients.voipms import VoipMsClient, VoipMsError
from app.models.parental_controls import (
    AlreadyDisabledError,
    AlreadyEnabledError,
    DuplicateContactError,
    MultipleVoicemailsError,
    NotConfiguredError,
    UnknownVoicemailError,
)
from app.repositories.protocols import ProviderLookupError
from app.repositories.voipms.models.diagnostics import (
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
from app.repositories.voipms.parental_controls import (
    VoipMsParentalControlsRepository,
)
from app.repositories.voipms.scope import VoipMsAccess
from app.services.parental_controls import (
    ParentalControlsService,
    _parse_time,
)
from tests.conftest import TEST_ACCOUNT_ID


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def _make_service(
    session: Session,
) -> ParentalControlsService:
    # Inject the real (thin) provider repository over a mocked client, and expose
    # the client as `service._client` so the existing tests can configure and
    # assert on the underlying VoIP.ms calls, which the thin commands pass
    # through unchanged. Provider failures surface as ProviderLookupError.
    client = AsyncMock(spec=VoipMsClient)
    service = ParentalControlsService(
        session, VoipMsParentalControlsRepository(VoipMsAccess(client)), TEST_ACCOUNT_ID
    )
    # The account's own mailbox: a supplied voicemail_id must be one of them
    # (WS6 review). Tests that need other boxes override this.
    client.get_voicemails = AsyncMock(
        return_value=VoipMsVoicemailsResponse(
            status="success", voicemails=[VoipMsVoicemail(mailbox="101", name="VM")]
        )
    )
    service._client = client  # type: ignore[attr-defined]  # test handle
    return service


def _mock_voicemails(
    count: int = 1,
) -> VoipMsVoicemailsResponse:
    # Boxes start at 101: the mailbox the enable tests pass explicitly must be
    # one of the account's own (WS6 review).
    vms = [VoipMsVoicemail(mailbox=str(101 + i), name=f"VM {i}") for i in range(count)]
    return VoipMsVoicemailsResponse(status="success", voicemails=vms)


def _mock_dids_info(
    routing: str = "account:100000_VoIP",
) -> VoipMsDIDsInfoResponse:
    return VoipMsDIDsInfoResponse(
        status="success",
        dids=[VoipMsDIDInfo(did="5551234567", routing=routing)],
    )


def _mock_sub_accounts(
    account: str = "100000_VoIP",
    numeric_id: str = "100001",
    callerid_number: str = "5551234567",
) -> VoipMsSubAccountsResponse:
    return VoipMsSubAccountsResponse(
        status="success",
        accounts=[
            VoipMsSubAccount(
                id=numeric_id,
                account=account,
                callerid_number=callerid_number,
            )
        ],
    )


def _mock_filtering() -> VoipMsSetFilteringResponse:
    return VoipMsSetFilteringResponse(status="success", filtering="12345")


def _mock_time_condition() -> VoipMsSetTimeConditionResponse:
    return VoipMsSetTimeConditionResponse(status="success", timecondition="tc_999")


# --- _parse_time ---


class TestParseTime:
    def test_valid(self):
        assert _parse_time("08:30").hour == 8
        assert _parse_time("08:30").minute == 30

    def test_midnight(self):
        assert _parse_time("00:00").hour == 0

    def test_invalid_format(self):
        with pytest.raises(ValueError):
            _parse_time("8")

    def test_invalid_values(self):
        with pytest.raises(ValueError):
            _parse_time("25:00")

    def test_non_numeric(self):
        with pytest.raises(ValueError):
            _parse_time("ab:cd")


# --- Enable / Disable ---


class TestEnableControls:
    def _mock_sub_resolution(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())

    @pytest.mark.asyncio
    async def test_enable_new(self, session):
        service = _make_service(session)
        self._mock_sub_resolution(service)
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()

        result = await service.enable_controls(did="5551234567")

        assert result.enabled is True
        assert result.did == "5551234567"
        service._client.set_did_routing.assert_awaited_once()
        # Verify set_sub_account was called with lock_international
        call_kwargs = service._client.set_sub_account.call_args.kwargs
        assert call_kwargs["lock_international"] == "1"
        assert call_kwargs["id"] == "100001"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("given", "stored"),
        [
            ("America/Denver", "America/Denver"),
            ("Europe/London", "America/New_York"),
            (None, "America/New_York"),
        ],
    )
    async def test_a_new_phone_starts_on_the_given_timezone_if_supported(
        self, session, given, stored
    ):
        service = _make_service(session)
        self._mock_sub_resolution(service)
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()

        result = await service.enable_controls(did="5551234567", timezone=given)

        assert result.timezone == stored

    @pytest.mark.asyncio
    async def test_turning_back_on_keeps_the_chosen_timezone(self, session):
        service = _make_service(session)
        self._mock_sub_resolution(service)
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        service._client.del_time_condition = AsyncMock()
        await service.enable_controls(did="5551234567", timezone="America/Denver")
        await service.disable_controls("5551234567")

        result = await service.enable_controls(
            did="5551234567", timezone="America/Chicago"
        )

        assert result.timezone == "America/Denver"

    @pytest.mark.asyncio
    async def test_enable_with_explicit_voicemail(self, session):
        service = _make_service(session)
        self._mock_sub_resolution(service)
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()

        result = await service.enable_controls(
            did="5551234567",
            voicemail_id="101",
        )

        assert result.enabled is True
        assert result.voicemail_id == "101"
        # WS6 review: a supplied ID is checked against the account's boxes.
        service._client.get_voicemails.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_enable_with_unknown_voicemail_is_rejected(self, session):
        service = _make_service(session)
        self._mock_sub_resolution(service)
        service._client.set_did_routing = AsyncMock()

        with pytest.raises(UnknownVoicemailError):
            await service.enable_controls(did="5551234567", voicemail_id="999")
        service._client.set_did_routing.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_enable_already_enabled_raises(self, session):
        service = _make_service(session)
        self._mock_sub_resolution(service)
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))

        await service.enable_controls("5551234567")

        with pytest.raises(AlreadyEnabledError):
            await service.enable_controls("5551234567")

    @pytest.mark.asyncio
    async def test_enable_auto_creates_voicemail(self, session):
        service = _make_service(session)
        self._mock_sub_resolution(service)
        service._client.get_voicemails = AsyncMock(
            return_value=VoipMsVoicemailsResponse(status="no_voicemail")
        )
        service._client.create_voicemail = AsyncMock()
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()

        result = await service.enable_controls("5551234567")

        assert result.enabled is True
        service._client.create_voicemail.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_enable_multiple_voicemails_raises(self, session):
        service = _make_service(session)
        self._mock_sub_resolution(service)
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(3))

        with pytest.raises(MultipleVoicemailsError):
            await service.enable_controls("5551234567")

    @pytest.mark.asyncio
    async def test_enable_rollback_on_voipms_error(self, session):
        service = _make_service(session)
        self._mock_sub_resolution(service)
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock(
            side_effect=VoipMsError(status="api_error")
        )
        service._client.set_sub_account = AsyncMock()

        with pytest.raises(ProviderLookupError):
            await service.enable_controls("5551234567")

        # DB should have rolled back
        assert service._repo.get_controls("5551234567") is None

    @pytest.mark.asyncio
    async def test_enable_resolves_via_callerid_fallback(self, session):
        """When DID routing is vm:..., resolve sub-account by callerid_number."""
        service = _make_service(session)
        service._client.get_dids_info = AsyncMock(
            return_value=_mock_dids_info(routing="vm:1")
        )
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()

        result = await service.enable_controls("5551234567")
        assert result.enabled is True

    @pytest.mark.asyncio
    async def test_enable_no_matching_sub_account_raises(self, session):
        service = _make_service(session)
        service._client.get_dids_info = AsyncMock(
            return_value=_mock_dids_info(routing="vm:1")
        )
        # Return sub-accounts with non-matching callerid_number
        from app.repositories.voipms.models.diagnostics import (
            VoipMsSubAccount,
            VoipMsSubAccountsResponse,
        )

        service._client.get_sub_accounts = AsyncMock(
            return_value=VoipMsSubAccountsResponse(
                status="success",
                accounts=[
                    VoipMsSubAccount(
                        id="100001",
                        account="100000_VoIP",
                        callerid_number="9999999999",
                    )
                ],
            )
        )

        with pytest.raises(ValueError, match="No sub-account found"):
            await service.enable_controls("5551234567")


class TestDisableControls:
    def _mock_sub_resolution(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())

    @pytest.mark.asyncio
    async def test_disable(self, session):
        service = _make_service(session)
        self._mock_sub_resolution(service)
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()

        await service.enable_controls("5551234567")

        result = await service.disable_controls("5551234567")

        assert result.enabled is False

    @pytest.mark.asyncio
    async def test_disable_not_configured_raises(self, session):
        service = _make_service(session)

        with pytest.raises(NotConfiguredError):
            await service.disable_controls("9999999999")

    @pytest.mark.asyncio
    async def test_disable_already_disabled_raises(self, session):
        service = _make_service(session)
        self._mock_sub_resolution(service)
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()

        await service.enable_controls("5551234567")
        await service.disable_controls("5551234567")

        with pytest.raises(AlreadyDisabledError):
            await service.disable_controls("5551234567")


# --- Contacts ---


class TestContacts:
    async def _enable(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        await service.enable_controls("5551234567")

    @pytest.mark.asyncio
    async def test_add_contact(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )

        result = await service.add_contact("5551234567", "5559876543", "Grandma")

        assert result.phone_number == "5559876543"
        assert result.display_name == "Grandma"
        service._client.set_caller_id_filtering.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_add_contact_normalizes_phone(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )

        result = await service.add_contact("5551234567", "(555) 987-6543", "Grandma")

        assert result.phone_number == "5559876543"

    @pytest.mark.asyncio
    async def test_add_duplicate_raises(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )

        await service.add_contact("5551234567", "5559876543", "Grandma")

        with pytest.raises(DuplicateContactError):
            await service.add_contact("5551234567", "5559876543", "Also Grandma")

    @pytest.mark.asyncio
    async def test_add_contact_not_configured_raises(self, session):
        service = _make_service(session)

        with pytest.raises(NotConfiguredError):
            await service.add_contact("9999999999", "5559876543", "Grandma")

    @pytest.mark.asyncio
    async def test_get_contacts(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        await service.add_contact("5551234567", "5559876543", "Grandma")

        result = await service.get_contacts("5551234567")
        assert result.total == 1
        assert result.contacts[0].display_name == "Grandma"

    @pytest.mark.asyncio
    async def test_remove_contact(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        contact = await service.add_contact("5551234567", "5559876543", "Grandma")

        service._client.del_caller_id_filtering = AsyncMock()
        await service.remove_contact("5551234567", contact.id)

        result = await service.get_contacts("5551234567")
        assert result.total == 0

    @pytest.mark.asyncio
    async def test_remove_contact_wrong_did_raises(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        contact = await service.add_contact("5551234567", "5559876543", "Grandma")

        # Create controls for a different DID
        service._repo.create_controls("5559999999", "100002", "102")
        session.commit()

        with pytest.raises(ValueError, match="not found"):
            await service.remove_contact("5559999999", contact.id)


# --- Schedules ---


class TestSchedules:
    async def _enable(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        await service.enable_controls("5551234567", voicemail_id="101")

    @pytest.mark.asyncio
    async def test_set_weekday_schedule(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.set_did_routing = AsyncMock()

        from app.models.parental_controls import (
            ScheduleInput,
        )

        result = await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday",
                    active_start="08:00",
                    active_end="20:00",
                )
            ],
        )

        assert len(result) == 1
        assert result[0].schedule_type == "weekday"
        assert result[0].active_start == "08:00"

    @pytest.mark.asyncio
    async def test_set_duplicate_type_raises(self, session):
        service = _make_service(session)
        await self._enable(service)

        from app.models.parental_controls import (
            ScheduleInput,
        )

        with pytest.raises(ValueError, match="Duplicate"):
            await service.set_schedules(
                "5551234567",
                [
                    ScheduleInput(
                        schedule_type="weekday",
                        active_start="08:00",
                        active_end="20:00",
                    ),
                    ScheduleInput(
                        schedule_type="weekday",
                        active_start="09:00",
                        active_end="21:00",
                    ),
                ],
            )

    @pytest.mark.asyncio
    async def test_overnight_window_is_pushed_as_evening_and_morning(self, session):
        service = _make_service(session)
        await self._enable(service)  # default timezone = America/New_York
        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )

        from app.models.parental_controls import ScheduleInput

        result = await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday",
                    active_start="20:00",
                    active_end="08:00",
                )
            ],
        )

        # Stored as entered (line-local, end before start = overnight).
        assert (result[0].active_start, result[0].active_end) == ("20:00", "08:00")
        kwargs = service._client.set_time_condition.call_args.kwargs
        # Mon-Fri 20:00-23:59, then Tue-Sat 00:00-08:00, in one condition.
        assert kwargs["starthour"] == "20;00"
        assert kwargs["startminute"] == "00;00"
        assert kwargs["endhour"] == "23;08"
        assert kwargs["endminute"] == "59;00"
        assert kwargs["weekdaystart"] == "mon;tue"
        assert kwargs["weekdayend"] == "fri;sat"

    @pytest.mark.asyncio
    async def test_empty_window_raises_without_writes(self, session):
        service = _make_service(session)
        await self._enable(service)
        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )

        from app.models.parental_controls import ScheduleInput
        from app.schedule_timezone import EmptyWindowError

        # The API model refuses this too; the service must not rely on it.
        empty = ScheduleInput.model_construct(
            schedule_type="weekday", active_start="08:00", active_end="08:00"
        )
        with pytest.raises(EmptyWindowError):
            await service.set_schedules("5551234567", [empty])
        service._client.set_time_condition.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_overnight_weekday_and_weekend_chain(self, session):
        # Weekday nights 19:00-07:00 and weekend nights 21:00-09:00. The
        # weekend's Sunday-night tail (Monday morning) stays in the weekend
        # condition: the chain rings when either condition matches.
        service = _make_service(session)
        await self._enable(service)
        service._client.set_time_condition = AsyncMock(
            side_effect=[
                VoipMsSetTimeConditionResponse(status="success", timecondition="1"),
                VoipMsSetTimeConditionResponse(status="success", timecondition="2"),
                VoipMsSetTimeConditionResponse(status="success", timecondition="we"),
                VoipMsSetTimeConditionResponse(status="success", timecondition="wd"),
            ]
        )
        service._client.del_time_condition = AsyncMock()
        service._client.set_did_routing = AsyncMock()

        from app.models.parental_controls import ScheduleInput

        await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday", active_start="19:00", active_end="07:00"
                ),
                ScheduleInput(
                    schedule_type="weekend", active_start="21:00", active_end="09:00"
                ),
            ],
        )

        calls = [c.kwargs for c in service._client.set_time_condition.call_args_list]
        weekend, weekday = calls[2], calls[3]
        assert weekend["name"] == "HBwe_5551234567"
        assert weekend["weekdaystart"] == "sat;mon;sun"
        assert weekend["weekdayend"] == "sun;mon;sun"
        assert weekend["starthour"] == "21;00;00"
        assert weekend["endhour"] == "23;09;09"
        assert weekday["name"] == "HBwd_5551234567"
        assert weekday["weekdaystart"] == "mon;tue"
        assert weekday["weekdayend"] == "fri;sat"
        assert weekday["routing_nomatch"] == "tc:we"

    @pytest.mark.asyncio
    async def test_not_configured_raises(self, session):
        service = _make_service(session)

        from app.models.parental_controls import (
            ScheduleInput,
        )

        with pytest.raises(NotConfiguredError):
            await service.set_schedules(
                "9999999999",
                [
                    ScheduleInput(
                        schedule_type="weekday",
                        active_start="08:00",
                        active_end="20:00",
                    )
                ],
            )

    @pytest.mark.asyncio
    async def test_remove_schedules(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.set_did_routing = AsyncMock()
        service._client.del_time_condition = AsyncMock()

        from app.models.parental_controls import (
            ScheduleInput,
        )

        await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday",
                    active_start="08:00",
                    active_end="20:00",
                )
            ],
        )

        await service.remove_schedules("5551234567")

        result = service._repo.get_schedules("5551234567")
        assert len(result) == 0
        service._client.del_time_condition.assert_awaited()


class TestSetAllowAllCallers:
    async def _enable(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        await service.enable_controls("5551234567", voicemail_id="101")

    @pytest.mark.asyncio
    async def test_allow_all_routes_to_account_no_schedules(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.set_did_routing = AsyncMock()

        result = await service.set_allow_all_callers("5551234567", True)

        assert result.allow_all_callers is True
        service._client.set_did_routing.assert_awaited_once()
        call_args = service._client.set_did_routing.call_args
        assert call_args.kwargs["routing"] == "account:100000_VoIP"

    @pytest.mark.asyncio
    async def test_allow_all_false_routes_to_vm(self, session):
        service = _make_service(session)
        await self._enable(service)

        # First set to true
        service._client.set_did_routing = AsyncMock()
        await service.set_allow_all_callers("5551234567", True)

        # Then set back to false
        service._client.set_did_routing = AsyncMock()
        result = await service.set_allow_all_callers("5551234567", False)

        assert result.allow_all_callers is False
        call_args = service._client.set_did_routing.call_args
        assert call_args.kwargs["routing"] == "vm:101"

    @pytest.mark.asyncio
    async def test_not_configured_raises(self, session):
        service = _make_service(session)

        with pytest.raises(NotConfiguredError):
            await service.set_allow_all_callers("9999999999", True)

    async def _with_weekday_hours(self, service):
        from app.models.parental_controls import ScheduleInput

        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.set_did_routing = AsyncMock()
        await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday",
                    active_start="08:00",
                    active_end="20:00",
                )
            ],
        )
        return service._client.set_did_routing.call_args.kwargs["routing"]

    @pytest.mark.asyncio
    async def test_hours_do_not_let_unlisted_callers_through(self, session):
        """With the list enforced (the default), setting ringing hours must
        leave the number itself on voicemail: only contacts' filters reach
        the hours check."""
        service = _make_service(session)
        await self._enable(service)

        assert await self._with_weekday_hours(service) == "vm:101"

    @pytest.mark.asyncio
    async def test_hours_apply_to_everyone_when_anyone_may_call(self, session):
        service = _make_service(session)
        await self._enable(service)
        service._client.set_did_routing = AsyncMock()
        await service.set_allow_all_callers("5551234567", True)

        assert (await self._with_weekday_hours(service)).startswith("tc:")

    @pytest.mark.asyncio
    async def test_switching_the_list_re_routes_the_number_with_hours_set(
        self, session
    ):
        service = _make_service(session)
        await self._enable(service)
        await self._with_weekday_hours(service)
        service._client.set_time_condition = AsyncMock()
        service._client.del_time_condition = AsyncMock()

        service._client.set_did_routing = AsyncMock()
        await service.set_allow_all_callers("5551234567", True)
        opened = service._client.set_did_routing.call_args.kwargs["routing"]

        service._client.set_did_routing = AsyncMock()
        await service.set_allow_all_callers("5551234567", False)
        closed = service._client.set_did_routing.call_args.kwargs["routing"]

        assert opened.startswith("tc:")
        assert closed == "vm:101"
        # The hours themselves are not rebuilt by this switch.
        service._client.set_time_condition.assert_not_awaited()
        service._client.del_time_condition.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_remove_schedules_respects_allow_all(self, session):
        service = _make_service(session)
        await self._enable(service)

        # Set allow_all first
        service._client.set_did_routing = AsyncMock()
        await service.set_allow_all_callers("5551234567", True)

        # Add a schedule
        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.set_did_routing = AsyncMock()

        from app.models.parental_controls import ScheduleInput

        await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday",
                    active_start="08:00",
                    active_end="20:00",
                )
            ],
        )

        # Now remove schedules — should route to account: (allow_all=True)
        service._client.del_time_condition = AsyncMock()
        service._client.set_did_routing = AsyncMock()

        await service.remove_schedules("5551234567")

        call_args = service._client.set_did_routing.call_args
        assert call_args.kwargs["routing"] == "account:100000_VoIP"


class TestSetLockInternational:
    async def _enable(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        await service.enable_controls("5551234567", voicemail_id="101")

    @pytest.mark.asyncio
    async def test_unlock_international(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.set_sub_account = AsyncMock()

        result = await service.set_lock_international("5551234567", False)

        assert result.lock_international is False
        service._client.set_sub_account.assert_awaited_once()
        call_args = service._client.set_sub_account.call_args
        assert call_args.kwargs["lock_international"] == "0"

    @pytest.mark.asyncio
    async def test_relock_international(self, session):
        service = _make_service(session)
        await self._enable(service)

        # Unlock first
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.set_sub_account = AsyncMock()
        await service.set_lock_international("5551234567", False)

        # Re-lock
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.set_sub_account = AsyncMock()
        result = await service.set_lock_international("5551234567", True)

        assert result.lock_international is True
        call_args = service._client.set_sub_account.call_args
        assert call_args.kwargs["lock_international"] == "1"

    @pytest.mark.asyncio
    async def test_not_configured_raises(self, session):
        service = _make_service(session)

        with pytest.raises(NotConfiguredError):
            await service.set_lock_international("9999999999", False)

    @pytest.mark.asyncio
    async def test_voipms_error_rolls_back(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.set_sub_account = AsyncMock(
            side_effect=VoipMsError("api_error")
        )

        with pytest.raises(ProviderLookupError):
            await service.set_lock_international("5551234567", False)

        # DB should still show locked (rollback)
        result = await service.get_status("5551234567")
        assert result.lock_international is True


class TestSetAfterHoursAction:
    async def _enable(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        await service.enable_controls("5551234567", voicemail_id="101")

    @pytest.mark.asyncio
    async def test_set_after_hours_action(self, session):
        service = _make_service(session)
        await self._enable(service)

        service._client.set_did_routing = AsyncMock()

        from app.models.parental_controls import AfterHoursAction

        result = await service.set_after_hours_action(
            "5551234567", AfterHoursAction.BUSY
        )

        assert result.after_hours_action == "busy"
        # Callers who are not on the list get the same choice, hours or not.
        routing = service._client.set_did_routing.await_args.kwargs["routing"]
        assert routing == "sys:busy"

        await service.set_after_hours_action("5551234567", AfterHoursAction.VOICEMAIL)
        routing = service._client.set_did_routing.await_args.kwargs["routing"]
        assert routing == "vm:101"

    @pytest.mark.asyncio
    async def test_the_choice_does_not_apply_when_anyone_may_call(self, session):
        service = _make_service(session)
        await self._enable(service)
        service._client.set_did_routing = AsyncMock()
        await service.set_allow_all_callers("5551234567", True)

        from app.models.parental_controls import AfterHoursAction

        await service.set_after_hours_action("5551234567", AfterHoursAction.BUSY)

        routing = service._client.set_did_routing.await_args.kwargs["routing"]
        assert routing.startswith("account:")

    @pytest.mark.asyncio
    async def test_set_after_hours_action_not_configured(self, session):
        service = _make_service(session)

        from app.models.parental_controls import AfterHoursAction

        with pytest.raises(NotConfiguredError):
            await service.set_after_hours_action("9999999999", AfterHoursAction.BUSY)

    @pytest.mark.asyncio
    async def test_set_after_hours_action_with_schedules(self, session):
        """Changing after-hours action re-creates TCs with new nomatch routing."""
        service = _make_service(session)
        await self._enable(service)

        from app.models.parental_controls import AfterHoursAction, ScheduleInput

        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.set_did_routing = AsyncMock()
        service._client.del_time_condition = AsyncMock()

        await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday",
                    active_start="08:00",
                    active_end="20:00",
                )
            ],
        )

        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.del_time_condition = AsyncMock()
        service._client.set_did_routing = AsyncMock()

        result = await service.set_after_hours_action(
            "5551234567", AfterHoursAction.BUSY
        )

        assert result.after_hours_action == "busy"
        # TC should have been re-created
        service._client.del_time_condition.assert_awaited()
        service._client.set_time_condition.assert_awaited()


class TestWeekdayWeekendTCChaining:
    """Two-schedule TC chaining: weekday nomatch → weekend TC."""

    async def _enable(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        await service.enable_controls("5551234567", voicemail_id="101")

    @pytest.mark.asyncio
    async def test_weekday_weekend_tc_chaining(self, session):
        service = _make_service(session)
        await self._enable(service)

        from app.models.parental_controls import ScheduleInput

        tc_counter = {"count": 0}

        def _tc_factory(*args, **kwargs):
            tc_counter["count"] += 1
            return VoipMsSetTimeConditionResponse(
                status="success", timecondition=f"tc_{tc_counter['count']}"
            )

        # Record del/set ordering across both calls on a shared timeline.
        order: list[str] = []
        orig_factory = _tc_factory

        async def _set_tc(*args, **kwargs):
            order.append("set")
            return orig_factory(*args, **kwargs)

        async def _del_tc(*args, **kwargs):
            order.append("del")

        service._client.set_time_condition = AsyncMock(side_effect=_set_tc)
        service._client.del_time_condition = AsyncMock(side_effect=_del_tc)
        service._client.set_did_routing = AsyncMock()

        result = await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday",
                    active_start="08:00",
                    active_end="20:00",
                ),
                ScheduleInput(
                    schedule_type="weekend",
                    active_start="09:00",
                    active_end="21:00",
                ),
            ],
        )

        assert len(result) == 2

        # Inspect the final routing wiring produced during _update_did_routing_.
        wd_name = "HBwd_5551234567"[:15]
        we_name = "HBwe_5551234567"[:15]
        tc_calls = service._client.set_time_condition.await_args_list
        # Map each create call to the tc id it returned (tc_1, tc_2, ... in order).
        last_wd_id = last_we_id = None
        last_wd_nomatch = None
        for i, call in enumerate(tc_calls):
            tc_id = f"tc_{i + 1}"
            name = call.kwargs["name"]
            if name == wd_name:
                last_wd_id = tc_id
                last_wd_nomatch = call.kwargs["routing_nomatch"]
            elif name == we_name:
                last_we_id = tc_id

        # The weekday TC's nomatch must chain to the (latest) weekend TC...
        assert last_wd_nomatch == f"tc:{last_we_id}"
        # ...and the DID must route to the weekday TC (not the weekend TC).
        # The list is enforced by default, so the number itself stays on
        # voicemail; the chain above is what contacts' filters enter.
        final_routing = service._client.set_did_routing.await_args.kwargs["routing"]
        assert final_routing == "vm:101"
        assert last_wd_id and last_wd_id != last_we_id

        # Once anyone may call, the number enters the weekday condition (the
        # head of the chain), never the weekend one.
        await service.set_allow_all_callers("5551234567", True)
        final_routing = service._client.set_did_routing.await_args.kwargs["routing"]
        assert final_routing == f"tc:{last_wd_id}"
        # The re-created weekday TC is deleted immediately before being re-set
        # (del-before-set — VoIP.ms has no update, only create/delete).
        assert order[-2:] == ["del", "set"]


class TestSyncConfig:
    async def _enable_with_contact(self, service, session):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        await service.enable_controls("5551234567", voicemail_id="101")

        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        await service.add_contact("5551234567", "5559876543", "Grandma")

    @pytest.mark.asyncio
    async def test_sync_config_repushes_empty_filtering(self, session):
        """Sync re-creates missing CallerIDFiltering rules."""
        service = _make_service(session)
        await self._enable_with_contact(service, session)

        # Simulate drift: clear the filtering ID
        contacts = service._repo.get_contacts("5551234567")
        assert len(contacts) == 1
        service._repo.update_contact_filtering_id(contacts[0].id, "")
        session.flush()

        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        service._client.set_did_routing = AsyncMock()

        await service.sync_config("5551234567")

        service._client.set_caller_id_filtering.assert_awaited_once()


class TestDisableRollback:
    async def _enable(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        await service.enable_controls("5551234567", voicemail_id="101")

    @pytest.mark.asyncio
    async def test_disable_rollback_on_voipms_error(self, session):
        """DB rolls back when VoIP.ms fails during disable."""
        service = _make_service(session)
        await self._enable(service)

        service._client.set_did_routing = AsyncMock(
            side_effect=VoipMsError(status="api_error")
        )

        with pytest.raises(ProviderLookupError):
            await service.disable_controls("5551234567")

        # Controls should still be enabled (rolled back)
        result = await service.get_status("5551234567")
        assert result.enabled is True


class TestReenableControls:
    @pytest.mark.asyncio
    async def test_reenable_reuses_voicemail_id(self, session):
        """Re-enable after disable reuses existing voicemail_id."""
        service = _make_service(session)
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()

        # Enable with explicit voicemail
        await service.enable_controls("5551234567", voicemail_id="101")

        # Disable
        await service.disable_controls("5551234567")

        # Re-enable without specifying voicemail — should reuse "101"
        service._client.get_voicemails = AsyncMock()  # should NOT be called
        result = await service.enable_controls("5551234567")

        assert result.enabled is True
        assert result.voicemail_id == "101"
        service._client.get_voicemails.assert_not_awaited()


class TestScheduleTimezoneConversion:
    """Schedule windows are converted from the line's tz to VoIP.ms Eastern."""

    async def _enable(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        await service.enable_controls("5551234567", voicemail_id="101")

    def _set_timezone(self, service, tz_name: str) -> None:
        controls = service._repo.get_controls("5551234567")
        controls.timezone = tz_name
        service._session.add(controls)
        service._session.commit()

    @pytest.mark.asyncio
    async def test_mountain_window_pushed_as_eastern(self, session):
        service = _make_service(session)
        await self._enable(service)
        self._set_timezone(service, "America/Denver")

        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.set_did_routing = AsyncMock()

        from app.models.parental_controls import ScheduleInput

        await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday",
                    active_start="07:00",
                    active_end="20:30",
                )
            ],
        )

        kwargs = service._client.set_time_condition.call_args.kwargs
        # Denver -> New York is +2h year-round (both observe DST).
        assert kwargs["starthour"] == "09"
        assert kwargs["startminute"] == "00"
        assert kwargs["endhour"] == "22"
        assert kwargs["endminute"] == "30"
        # Unique TC name within VoIP.ms's 15-char truncation limit.
        assert kwargs["name"] == "HBwd_5551234567"
        assert len(kwargs["name"]) <= 15

    @pytest.mark.asyncio
    async def test_window_crossing_midnight_after_conversion_is_split(self, session):
        service = _make_service(session)
        await self._enable(service)
        self._set_timezone(service, "America/Denver")

        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.del_time_condition = AsyncMock()
        service._client.set_did_routing = AsyncMock()

        from app.models.parental_controls import ScheduleInput

        # Denver 16:00-22:30 -> Eastern 18:00-00:30 (crosses midnight there).
        await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday",
                    active_start="16:00",
                    active_end="22:30",
                )
            ],
        )
        kwargs = service._client.set_time_condition.call_args.kwargs
        assert kwargs["starthour"] == "18;00"
        assert kwargs["endhour"] == "23;00"
        assert kwargs["endminute"] == "59;30"
        assert kwargs["weekdaystart"] == "mon;tue"
        assert kwargs["weekdayend"] == "fri;sat"

    @pytest.mark.asyncio
    async def test_after_hours_change_splits_now_wrapping_window(self, session):
        # A window that is same-day in Eastern crosses midnight once the
        # line's timezone changes. set_after_hours_action routes through
        # _update_did_routing_for_schedules, which re-pushes it split.
        service = _make_service(session)
        await self._enable(service)  # default timezone = America/New_York

        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.del_time_condition = AsyncMock()
        service._client.set_did_routing = AsyncMock()

        from app.models.parental_controls import AfterHoursAction, ScheduleInput

        # 16:00-22:30 is valid under Eastern (identity) and gets stored.
        await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday",
                    active_start="16:00",
                    active_end="22:30",
                )
            ],
        )

        # Flip the line to Denver: 16:00-22:30 -> Eastern 18:00-00:30 (wraps).
        self._set_timezone(service, "America/Denver")

        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.del_time_condition = AsyncMock()
        service._client.set_did_routing = AsyncMock()

        await service.set_after_hours_action("5551234567", AfterHoursAction.BUSY)

        kwargs = service._client.set_time_condition.call_args.kwargs
        assert kwargs["starthour"] == "18;00"
        assert kwargs["weekdaystart"] == "mon;tue"
        assert kwargs["routing_nomatch"] == "sys:busy"

    @pytest.mark.asyncio
    async def test_eastern_default_is_identity(self, session):
        service = _make_service(session)
        await self._enable(service)  # default timezone = America/New_York

        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.set_did_routing = AsyncMock()

        from app.models.parental_controls import ScheduleInput

        await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday",
                    active_start="08:00",
                    active_end="20:00",
                )
            ],
        )

        kwargs = service._client.set_time_condition.call_args.kwargs
        assert kwargs["starthour"] == "08"
        assert kwargs["endhour"] == "20"


def _tc_factory():
    counter = {"n": 0}

    def _make(*args, **kwargs):
        counter["n"] += 1
        return VoipMsSetTimeConditionResponse(
            status="success", timecondition=f"tc_{counter['n']}"
        )

    return _make


class TestEmergencyContactRouting:
    """Per-contact emergency flag drives CallerID filter routing."""

    async def _enable(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        await service.enable_controls("5551234567", voicemail_id="101")

    async def _set_weekday_schedule(self, service):
        from app.models.parental_controls import ScheduleInput

        service._client.set_time_condition = AsyncMock(side_effect=_tc_factory())
        service._client.del_time_condition = AsyncMock()
        service._client.set_did_routing = AsyncMock()
        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday", active_start="08:00", active_end="20:00"
                )
            ],
        )

    @pytest.mark.asyncio
    async def test_emergency_contact_routes_to_account(self, session):
        service = _make_service(session)
        await self._enable(service)
        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        await service.add_contact("5551234567", "5550001111", "Dad", emergency=True)
        kwargs = service._client.set_caller_id_filtering.call_args.kwargs
        assert kwargs["routing"] == "account:100000_VoIP"

    @pytest.mark.asyncio
    async def test_allowed_contact_routes_to_weekday_tc(self, session):
        service = _make_service(session)
        await self._enable(service)
        await self._set_weekday_schedule(service)

        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        await service.add_contact("5551234567", "5550002222", "Friend", emergency=False)
        kwargs = service._client.set_caller_id_filtering.call_args.kwargs
        assert kwargs["routing"].startswith("tc:")

    @pytest.mark.asyncio
    async def test_allowed_contact_no_schedule_routes_to_account(self, session):
        service = _make_service(session)
        await self._enable(service)
        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        await service.add_contact("5551234567", "5550003333", "Friend", emergency=False)
        kwargs = service._client.set_caller_id_filtering.call_args.kwargs
        assert kwargs["routing"] == "account:100000_VoIP"

    @pytest.mark.asyncio
    async def test_toggle_emergency_repushes_filter(self, session):
        service = _make_service(session)
        await self._enable(service)
        await self._set_weekday_schedule(service)

        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        contact = await service.add_contact(
            "5551234567", "5550004444", "Friend", emergency=False
        )

        # Toggle to emergency → re-push to account.
        service._client.del_caller_id_filtering = AsyncMock()
        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        result = await service.set_contact_emergency(
            "5551234567", contact.id, emergency=True
        )
        assert result.emergency is True
        kwargs = service._client.set_caller_id_filtering.call_args.kwargs
        assert kwargs["routing"] == "account:100000_VoIP"

    @pytest.mark.asyncio
    async def test_schedule_change_refreshes_nonemergency_contact_filter(self, session):
        service = _make_service(session)
        await self._enable(service)

        # Add a non-emergency contact while there are no schedules (→ account).
        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        await service.add_contact("5551234567", "5550005555", "Friend", emergency=False)

        # Now add a schedule; the contact's filter must be re-pushed to tc:.
        service._client.del_caller_id_filtering = AsyncMock()
        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        await self._set_weekday_schedule(service)
        # The last filtering push (from _refresh_contact_filters) routes to tc:.
        kwargs = service._client.set_caller_id_filtering.call_args.kwargs
        assert kwargs["routing"].startswith("tc:")

    @pytest.mark.asyncio
    async def test_set_emergency_rejects_contact_from_another_did(self, session):
        service = _make_service(session)
        await self._enable(service)

        # A contact belonging to a different DID (tenant isolation).
        other = service._repo.add_contact("9998887777", "5550009999", "Other")
        session.commit()

        with pytest.raises(ValueError):
            await service.set_contact_emergency(
                "5551234567", str(other.id), emergency=True
            )

    @pytest.mark.asyncio
    async def test_disabled_controls_routes_contact_to_account(self, session):
        service = _make_service(session)
        await self._enable(service)
        await self._set_weekday_schedule(service)
        # Disable: VoIP.ms TCs are gone but phone_schedule rows keep stale tc ids.
        service._repo.update_enabled("5551234567", False)
        session.commit()

        service._client.set_caller_id_filtering = AsyncMock(
            return_value=_mock_filtering()
        )
        await service.add_contact("5551234567", "5550007777", "Friend", emergency=False)
        kwargs = service._client.set_caller_id_filtering.call_args.kwargs
        # Must NOT point at a now-deleted tc — route to the sub-account instead.
        assert kwargs["routing"] == "account:100000_VoIP"


class TestSetTimezone:
    async def _enable(self, service):
        service._client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        service._client.get_voicemails = AsyncMock(return_value=_mock_voicemails(1))
        service._client.set_did_routing = AsyncMock()
        service._client.set_sub_account = AsyncMock()
        await service.enable_controls("5551234567", voicemail_id="101")

    @pytest.mark.asyncio
    async def test_unsupported_timezone_raises(self, session):
        service = _make_service(session)
        await self._enable(service)
        with pytest.raises(ValueError):
            await service.set_timezone("5551234567", "Mars/Olympus_Mons")

    @pytest.mark.asyncio
    async def test_a_change_that_crosses_midnight_pushes_split_hours(self, session):
        from app.models.parental_controls import ScheduleInput

        service = _make_service(session)
        await self._enable(service)  # default timezone = America/New_York
        service._client.set_time_condition = AsyncMock(
            return_value=_mock_time_condition()
        )
        service._client.del_time_condition = AsyncMock()
        await service.set_schedules(
            "5551234567",
            [
                ScheduleInput(
                    schedule_type="weekday", active_start="16:00", active_end="22:30"
                )
            ],
        )

        # Denver: 16:00-22:30 becomes 18:00-00:30 Eastern, across midnight.
        result = await service.set_timezone("5551234567", "America/Denver")

        assert result.timezone == "America/Denver"
        kwargs = service._client.set_time_condition.call_args.kwargs
        assert kwargs["starthour"] == "18;00"
        assert kwargs["endhour"] == "23;00"
        assert kwargs["endminute"] == "59;30"

    @pytest.mark.asyncio
    async def test_set_timezone_updates_status(self, session):
        service = _make_service(session)
        await self._enable(service)
        service._client.set_did_routing = AsyncMock()
        result = await service.set_timezone("5551234567", "America/Denver")
        assert result.timezone == "America/Denver"

    def test_get_supported_timezones_nonempty(self, session):
        service = _make_service(session)
        zones = service.get_supported_timezones()
        assert any(z.id == "America/Denver" for z in zones)


class TestHoursSurviveOffAndOn:
    """Turning controls off deletes the time conditions; everything that led
    to them has to be re-pointed, and rebuilt when controls come back."""

    DID = "5551234567"

    async def _household(self, service, *, allow_all: bool):
        from app.models.parental_controls import ScheduleInput

        client = service._client
        client.get_dids_info = AsyncMock(return_value=_mock_dids_info())
        client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
        client.set_did_routing = AsyncMock()
        client.set_sub_account = AsyncMock()
        client.del_time_condition = AsyncMock()
        client.del_caller_id_filtering = AsyncMock()
        counter = {"tc": 0, "f": 0}

        async def _set_tc(*args, **kwargs):
            counter["tc"] += 1
            return VoipMsSetTimeConditionResponse(
                status="success", timecondition=f"{900 + counter['tc']}"
            )

        async def _set_filter(*args, **kwargs):
            if kwargs.get("filtering"):  # changed in place: same id
                return VoipMsSetFilteringResponse(
                    status="success", filtering=kwargs["filtering"]
                )
            counter["f"] += 1
            return VoipMsSetFilteringResponse(
                status="success", filtering=f"{500 + counter['f']}"
            )

        client.set_time_condition = AsyncMock(side_effect=_set_tc)
        client.set_caller_id_filtering = AsyncMock(side_effect=_set_filter)

        await service.enable_controls(self.DID, voicemail_id="101")
        if allow_all:
            await service.set_allow_all_callers(self.DID, True)
        await service.add_contact(self.DID, "5559876543", "Grandma")
        await service.add_contact(self.DID, "5559870000", "Mum", emergency=True)
        await service.set_schedules(
            self.DID,
            [
                ScheduleInput(
                    schedule_type="weekday", active_start="08:00", active_end="20:00"
                )
            ],
        )

    @staticmethod
    def _number(service) -> str:
        return service._client.set_did_routing.await_args.kwargs["routing"]

    @staticmethod
    def _filters(service) -> dict[str, str]:
        """Latest routing pushed for each caller's filter."""
        latest: dict[str, str] = {}
        for call in service._client.set_caller_id_filtering.await_args_list:
            latest[call.kwargs["callerid"]] = call.kwargs["routing"]
        return latest

    def _entry(self, service) -> str:
        return f"tc:{service._repo.get_schedules(self.DID)[0].provider_ref}"

    @pytest.mark.asyncio
    async def test_listed_and_emergency_callers_with_the_list_and_hours(self, session):
        service = _make_service(session)
        await self._household(service, allow_all=False)

        assert self._number(service) == "vm:101"
        filters = self._filters(service)
        assert filters["5559876543"] == self._entry(service)
        assert filters["5559870000"].startswith("account:")

    @pytest.mark.asyncio
    async def test_unlisted_callers_get_busy_when_that_is_the_choice(self, session):
        from app.models.parental_controls import AfterHoursAction

        service = _make_service(session)
        await self._household(service, allow_all=False)

        await service.set_after_hours_action(self.DID, AfterHoursAction.BUSY)

        assert self._number(service) == "sys:busy"
        # Listed callers still reach the hours; emergency contacts the phone.
        filters = self._filters(service)
        assert filters["5559876543"] == self._entry(service)
        assert filters["5559870000"].startswith("account:")

        await service.remove_schedules(self.DID)
        assert self._number(service) == "sys:busy"

    @pytest.mark.asyncio
    async def test_turning_off_points_contacts_at_the_phone(self, session):
        service = _make_service(session)
        await self._household(service, allow_all=False)

        await service.disable_controls(self.DID)

        assert self._number(service).startswith("account:")
        assert all(r.startswith("account:") for r in self._filters(service).values())

    @pytest.mark.asyncio
    async def test_turning_back_on_rebuilds_the_hours(self, session):
        service = _make_service(session)
        await self._household(service, allow_all=False)
        before = self._entry(service)
        await service.disable_controls(self.DID)

        await service.enable_controls(self.DID)

        after = self._entry(service)
        assert after != before  # a new time condition, not the deleted one
        assert self._number(service) == "vm:101"
        filters = self._filters(service)
        assert filters["5559876543"] == after
        assert filters["5559870000"].startswith("account:")

    @pytest.mark.asyncio
    async def test_turning_back_on_keeps_hours_when_anyone_may_call(self, session):
        service = _make_service(session)
        await self._household(service, allow_all=True)
        await service.disable_controls(self.DID)

        await service.enable_controls(self.DID)

        # Not straight to the phone, which would ignore the hours.
        assert self._number(service) == self._entry(service)

    @pytest.mark.asyncio
    async def test_removing_hours_points_listed_callers_at_the_phone(self, session):
        service = _make_service(session)
        await self._household(service, allow_all=False)
        order: list[str] = []
        client = service._client
        refilter = client.set_caller_id_filtering.side_effect

        async def _filter(*args, **kwargs):
            order.append("filter")
            return await refilter(*args, **kwargs)

        async def _del_tc(*args, **kwargs):
            order.append("delete hours")

        client.set_caller_id_filtering = AsyncMock(side_effect=_filter)
        client.del_time_condition = AsyncMock(side_effect=_del_tc)

        await service.remove_schedules(self.DID)

        assert self._number(service) == "vm:101"
        assert all(r.startswith("account:") for r in self._filters(service).values())
        # Nothing is left pointing at the hours when they are deleted.
        assert order.index("delete hours") > max(
            i for i, step in enumerate(order) if step == "filter"
        )

    @pytest.mark.asyncio
    async def test_switching_to_anyone_never_skips_hours_it_cannot_find(self, session):
        """Hours on record but their time condition unknown: rebuild, never
        fall back to ringing the phone at any hour."""
        service = _make_service(session)
        await self._household(service, allow_all=False)
        for schedule in service._repo.get_schedules(self.DID):
            schedule.provider_ref = ""
        session.commit()

        await service.set_allow_all_callers(self.DID, True)

        assert self._number(service) == self._entry(service)
        assert self._number(service) != "tc:"

    @pytest.mark.asyncio
    async def test_a_failed_switch_with_hours_changes_nothing_here(self, session):
        service = _make_service(session)
        await self._household(service, allow_all=False)
        service._client.set_did_routing = AsyncMock(
            side_effect=VoipMsError(status="api_error")
        )

        with pytest.raises(ProviderLookupError):
            await service.set_allow_all_callers(self.DID, True)

        session.expire_all()
        assert service._repo.get_controls(self.DID).allow_all_callers is False

    @pytest.mark.asyncio
    async def test_filters_are_changed_in_place_never_deleted(self, session):
        """A filter is never deleted and recreated, so no caller (an
        emergency contact above all) is ever without one, and a failure
        part-way leaves this app holding ids the carrier still has."""
        service = _make_service(session)
        await self._household(service, allow_all=False)
        ids = {
            c.phone_number: c.provider_ref for c in service._repo.get_contacts(self.DID)
        }

        from app.models.parental_controls import AfterHoursAction

        await service.set_after_hours_action(self.DID, AfterHoursAction.BUSY)
        await service.disable_controls(self.DID)
        await service.enable_controls(self.DID)
        await service.remove_schedules(self.DID)

        service._client.del_caller_id_filtering.assert_not_awaited()
        assert {
            c.phone_number: c.provider_ref for c in service._repo.get_contacts(self.DID)
        } == ids

    @pytest.mark.asyncio
    async def test_a_failed_turn_off_keeps_filter_ids_the_carrier_has(self, session):
        service = _make_service(session)
        await self._household(service, allow_all=False)
        ids = {
            c.phone_number: c.provider_ref for c in service._repo.get_contacts(self.DID)
        }
        service._client.del_time_condition = AsyncMock(
            side_effect=VoipMsError(status="api_error")
        )

        with pytest.raises(ProviderLookupError):
            await service.disable_controls(self.DID)

        session.expire_all()
        assert service._repo.get_controls(self.DID).enabled is True
        assert {
            c.phone_number: c.provider_ref for c in service._repo.get_contacts(self.DID)
        } == ids

    @pytest.mark.asyncio
    async def test_a_failed_turn_on_puts_the_number_back_on_the_phone(self, session):
        service = _make_service(session)
        await self._household(service, allow_all=False)
        await service.disable_controls(self.DID)
        service._client.set_time_condition = AsyncMock(
            side_effect=VoipMsError(status="api_error")
        )

        with pytest.raises(ProviderLookupError):
            await service.enable_controls(self.DID)

        session.expire_all()
        assert service._repo.get_controls(self.DID).enabled is False
        assert self._number(service).startswith("account:")
