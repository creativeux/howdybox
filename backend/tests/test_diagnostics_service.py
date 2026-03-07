from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.clients.voipms import VoipMsError
from app.models.diagnostics import (
    RegistrationStatus,
    RoutingMode,
    VoipMsDIDInfo,
    VoipMsDIDsInfoResponse,
    VoipMsRegistrationEntry,
    VoipMsRegistrationStatusResponse,
    VoipMsServersInfoResponse,
    VoipMsSubAccount,
    VoipMsSubAccountsResponse,
    VoipMsTimeCondition,
    VoipMsTimeConditionsResponse,
)
from app.services.diagnostics import DiagnosticsService


def _mock_registration(registered: str = "yes") -> VoipMsRegistrationStatusResponse:
    entries = []
    if registered == "yes":
        entries = [
            VoipMsRegistrationEntry(
                server_name="sip1.voip.ms",
                server_ip="1.2.3.4",
                register_ip="192.168.1.5",
            )
        ]
    return VoipMsRegistrationStatusResponse(
        status="success",
        registered=registered,
        registrations=entries,
    )


def _mock_sub_accounts() -> VoipMsSubAccountsResponse:
    return VoipMsSubAccountsResponse(
        status="success",
        accounts=[
            VoipMsSubAccount(
                id="1",
                account="100000_VoIP",
                username="100000_VoIP",
                description="HowdyBox Phone",
                nat="yes",
                allowed_codecs="ulaw;g729",
                internal_dialtime="60",
                callerid_number="5551234567",
            )
        ],
    )


def _mock_dids() -> VoipMsDIDsInfoResponse:
    return VoipMsDIDsInfoResponse(
        status="success",
        dids=[
            VoipMsDIDInfo(
                did="5551234567",
                routing="account:100000_VoIP",
                description="Main",
                failover_busy="sys:busy",
                failover_unreachable="sys:busy",
                failover_noanswer="sys:busy",
                dialtime="60",
            )
        ],
    )


def _mock_servers() -> VoipMsServersInfoResponse:
    return VoipMsServersInfoResponse(status="success", servers=[])


def _make_service() -> DiagnosticsService:
    with patch.object(DiagnosticsService, "__init__", lambda self: None):
        service = DiagnosticsService()
        service._client = AsyncMock()
        from app.repositories.diagnostics import DiagnosticsRepository

        service._repo = DiagnosticsRepository()
        service._pc_repo = None
        return service


@pytest.mark.asyncio
async def test_all_checks_succeed():
    service = _make_service()
    service._client.get_registration_status = AsyncMock(
        return_value=_mock_registration()
    )
    service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids())
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())

    result = await service.run_diagnostics(account="100000_VoIP")

    assert len(result.sip_registrations) == 1
    assert result.sip_registrations[0].status == RegistrationStatus.REGISTERED
    assert result.sub_account is not None
    assert result.sub_account.account == "100000_VoIP"
    assert result.did_routing is not None
    assert result.did_routing.routes_to_sub_account is True
    assert result.did_routing.routing_mode == RoutingMode.DIRECT
    assert result.checked_at is not None


@pytest.mark.asyncio
async def test_registration_failure_degrades_to_unknown():
    service = _make_service()
    service._client.get_registration_status = AsyncMock(
        side_effect=VoipMsError(status="api_error")
    )
    service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids())
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())

    result = await service.run_diagnostics(account="100000_VoIP")

    assert len(result.sip_registrations) == 1
    assert result.sip_registrations[0].status == RegistrationStatus.UNKNOWN
    assert result.sub_account is not None


@pytest.mark.asyncio
async def test_sub_account_failure_degrades_to_none():
    service = _make_service()
    service._client.get_registration_status = AsyncMock(
        return_value=_mock_registration()
    )
    service._client.get_sub_accounts = AsyncMock(
        side_effect=VoipMsError(status="api_error")
    )
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids())
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())

    result = await service.run_diagnostics(account="100000_VoIP")

    assert result.sub_account is None
    assert len(result.sip_registrations) >= 1


@pytest.mark.asyncio
async def test_all_checks_fail_returns_degraded_response():
    service = _make_service()
    error = VoipMsError(status="api_error")
    service._client.get_registration_status = AsyncMock(side_effect=error)
    service._client.get_sub_accounts = AsyncMock(side_effect=error)
    service._client.get_dids_info = AsyncMock(side_effect=error)
    service._client.get_servers_info = AsyncMock(side_effect=error)

    result = await service.run_diagnostics(account="100000_VoIP")

    assert len(result.sip_registrations) == 1
    assert result.sip_registrations[0].status == RegistrationStatus.UNKNOWN
    assert result.sub_account is None
    assert result.did_routing is None


def _mock_dids_tc(tc_id: str = "123") -> VoipMsDIDsInfoResponse:
    return VoipMsDIDsInfoResponse(
        status="success",
        dids=[
            VoipMsDIDInfo(
                did="5551234567",
                routing=f"tc:{tc_id}",
                description="Main",
                failover_busy="sys:busy",
                failover_unreachable="sys:busy",
                failover_noanswer="sys:busy",
                dialtime="60",
            )
        ],
    )


def _mock_time_conditions(
    tcs: list[VoipMsTimeCondition],
) -> VoipMsTimeConditionsResponse:
    return VoipMsTimeConditionsResponse(status="success", timeconditions=tcs)


@pytest.mark.asyncio
async def test_routes_via_time_condition():
    service = _make_service()
    service._client.get_registration_status = AsyncMock(
        return_value=_mock_registration()
    )
    service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids_tc("123"))
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())
    service._client.get_time_conditions = AsyncMock(
        return_value=_mock_time_conditions(
            [
                VoipMsTimeCondition(
                    timecondition="123",
                    name="Weekday",
                    routing_match="account:100000_VoIP",
                    routing_nomatch="sys:noservice",
                )
            ]
        )
    )

    result = await service.run_diagnostics(account="100000_VoIP")

    assert result.did_routing is not None
    assert result.did_routing.routes_to_sub_account is True
    assert result.did_routing.routing_mode == RoutingMode.TIME_CONDITIONED
    assert result.did_routing.routing_target == "tc:123"
    assert result.sub_account is not None
    assert result.sub_account.is_active is True


@pytest.mark.asyncio
async def test_routes_via_chained_time_conditions():
    service = _make_service()
    service._client.get_registration_status = AsyncMock(
        return_value=_mock_registration()
    )
    service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids_tc("1"))
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())
    service._client.get_time_conditions = AsyncMock(
        return_value=_mock_time_conditions(
            [
                VoipMsTimeCondition(
                    timecondition="1",
                    name="Weekday",
                    routing_match="account:100000_VoIP",
                    routing_nomatch="tc:2",
                ),
                VoipMsTimeCondition(
                    timecondition="2",
                    name="Weekend",
                    routing_match="account:100000_VoIP",
                    routing_nomatch="sys:noservice",
                ),
            ]
        )
    )

    result = await service.run_diagnostics(account="100000_VoIP")

    assert result.did_routing is not None
    assert result.did_routing.routes_to_sub_account is True
    assert result.did_routing.routing_mode == RoutingMode.TIME_CONDITIONED
    assert result.sub_account is not None
    assert result.sub_account.is_active is True


@pytest.mark.asyncio
async def test_tc_routing_no_match():
    service = _make_service()
    service._client.get_registration_status = AsyncMock(
        return_value=_mock_registration()
    )
    service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids_tc("123"))
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())
    service._client.get_time_conditions = AsyncMock(
        return_value=_mock_time_conditions(
            [
                VoipMsTimeCondition(
                    timecondition="123",
                    name="Other schedule",
                    routing_match="account:other_sub",
                    routing_nomatch="sys:noservice",
                )
            ]
        )
    )

    result = await service.run_diagnostics(account="100000_VoIP")

    assert result.did_routing is not None
    assert result.did_routing.routes_to_sub_account is False
    assert result.sub_account is not None
    assert result.sub_account.is_active is False


@pytest.mark.asyncio
async def test_tc_fetch_failure_degrades():
    service = _make_service()
    service._client.get_registration_status = AsyncMock(
        return_value=_mock_registration()
    )
    service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids_tc("123"))
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())
    service._client.get_time_conditions = AsyncMock(
        side_effect=VoipMsError(status="api_error")
    )

    result = await service.run_diagnostics(account="100000_VoIP")

    # TC fetch failed, so routes_to_sub_account stays False (graceful degradation)
    assert result.did_routing is not None
    assert result.did_routing.routes_to_sub_account is False
    assert result.did_routing.routing_mode == RoutingMode.UNREACHABLE
    assert result.sub_account is not None
    assert result.sub_account.is_active is False


# --- Parental controls scenarios ---


def _mock_dids_vm(vm_id: str = "100") -> VoipMsDIDsInfoResponse:
    return VoipMsDIDsInfoResponse(
        status="success",
        dids=[
            VoipMsDIDInfo(
                did="5551234567",
                routing=f"vm:{vm_id}",
                description="Main",
                failover_busy="sys:busy",
                failover_unreachable="sys:busy",
                failover_noanswer="sys:busy",
                dialtime="60",
            )
        ],
    )


def _mock_pc_repo(
    *,
    enabled: bool = True,
    allow_all: bool = False,
    contact_count: int = 3,
    schedule_count: int = 0,
) -> MagicMock:
    """Create a mock ParentalControlsRepository."""
    from datetime import time
    from unittest.mock import MagicMock

    from app.models.parental_controls import AfterHoursAction, ScheduleType

    repo = MagicMock()

    controls = MagicMock()
    controls.enabled = enabled
    controls.allow_all_callers = allow_all
    controls.voicemail_id = "100"
    controls.sub_account_id = "100000_VoIP"
    controls.after_hours_action = AfterHoursAction.VOICEMAIL
    repo.get_controls.return_value = controls

    contacts = []
    for i in range(contact_count):
        c = MagicMock()
        c.phone_number = f"555000{i:04d}"
        c.display_name = f"Contact {i}"
        c.voipms_filtering_id = str(i + 1)
        contacts.append(c)
    repo.get_contacts.return_value = contacts

    schedules = []
    if schedule_count >= 1:
        s = MagicMock()
        s.schedule_type = ScheduleType.WEEKDAY
        s.active_start = time(8, 0)
        s.active_end = time(20, 0)
        s.voipms_tc_id = "10"
        schedules.append(s)
    if schedule_count >= 2:
        s = MagicMock()
        s.schedule_type = ScheduleType.WEEKEND
        s.active_start = time(9, 0)
        s.active_end = time(21, 0)
        s.voipms_tc_id = "11"
        schedules.append(s)
    repo.get_schedules.return_value = schedules

    return repo


def _make_service_with_pc(
    pc_repo: MagicMock | None = None,
) -> DiagnosticsService:
    service = _make_service()
    service._pc_repo = pc_repo
    return service


@pytest.mark.asyncio
async def test_scenario4_filtered_only():
    """Controls enabled, allow_all=false, no schedules → DID routes to vm.
    But contacts exist, so routing_mode should be FILTERED_ONLY."""
    pc_repo = _mock_pc_repo(enabled=True, allow_all=False, contact_count=3)
    service = _make_service_with_pc(pc_repo)
    service._client.get_registration_status = AsyncMock(
        return_value=_mock_registration()
    )
    service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids_vm("100"))
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())

    result = await service.run_diagnostics(account="100000_VoIP")

    assert result.did_routing is not None
    assert result.did_routing.routing_mode == RoutingMode.FILTERED_ONLY
    assert result.did_routing.routes_to_sub_account is True
    assert result.sub_account is not None
    assert result.sub_account.is_active is True
    assert result.parental_controls is not None
    assert result.parental_controls.enabled is True
    assert result.parental_controls.contact_count == 3


@pytest.mark.asyncio
async def test_scenario3_allow_all_no_schedule():
    """Controls enabled, allow_all=true, no schedules → direct routing."""
    pc_repo = _mock_pc_repo(
        enabled=True, allow_all=True, contact_count=0, schedule_count=0
    )
    service = _make_service_with_pc(pc_repo)
    service._client.get_registration_status = AsyncMock(
        return_value=_mock_registration()
    )
    service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids())
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())

    result = await service.run_diagnostics(account="100000_VoIP")

    assert result.did_routing is not None
    assert result.did_routing.routing_mode == RoutingMode.DIRECT
    assert result.did_routing.routes_to_sub_account is True
    assert result.parental_controls is not None
    assert result.parental_controls.enabled is True
    assert result.parental_controls.allow_all_callers is True


@pytest.mark.asyncio
async def test_scenario5_single_schedule():
    """Controls enabled, 1 schedule → DID routes via TC → TIME_CONDITIONED."""
    pc_repo = _mock_pc_repo(
        enabled=True, allow_all=False, contact_count=2, schedule_count=1
    )
    service = _make_service_with_pc(pc_repo)
    service._client.get_registration_status = AsyncMock(
        return_value=_mock_registration()
    )
    service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids_tc("10"))
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())
    service._client.get_time_conditions = AsyncMock(
        return_value=_mock_time_conditions(
            [
                VoipMsTimeCondition(
                    timecondition="10",
                    name="HB_weekday",
                    routing_match="account:100000_VoIP",
                    routing_nomatch="vm:100",
                )
            ]
        )
    )

    result = await service.run_diagnostics(account="100000_VoIP")

    assert result.did_routing is not None
    assert result.did_routing.routing_mode == RoutingMode.TIME_CONDITIONED
    assert result.did_routing.routes_to_sub_account is True
    assert result.parental_controls is not None
    assert result.parental_controls.schedules[0].schedule_type == "weekday"


@pytest.mark.asyncio
async def test_scenario6_two_schedules():
    """Controls enabled, 2 schedules → DID routes via chained TCs."""
    pc_repo = _mock_pc_repo(
        enabled=True, allow_all=False, contact_count=2, schedule_count=2
    )
    service = _make_service_with_pc(pc_repo)
    service._client.get_registration_status = AsyncMock(
        return_value=_mock_registration()
    )
    service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids_tc("10"))
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())
    service._client.get_time_conditions = AsyncMock(
        return_value=_mock_time_conditions(
            [
                VoipMsTimeCondition(
                    timecondition="10",
                    name="HB_weekday",
                    routing_match="account:100000_VoIP",
                    routing_nomatch="tc:11",
                ),
                VoipMsTimeCondition(
                    timecondition="11",
                    name="HB_weekend",
                    routing_match="account:100000_VoIP",
                    routing_nomatch="vm:100",
                ),
            ]
        )
    )

    result = await service.run_diagnostics(account="100000_VoIP")

    assert result.did_routing is not None
    assert result.did_routing.routing_mode == RoutingMode.TIME_CONDITIONED
    assert result.did_routing.routes_to_sub_account is True
    assert result.parental_controls is not None
    assert len(result.parental_controls.schedules) == 2


@pytest.mark.asyncio
async def test_no_controls_no_summary():
    """No parental controls configured → parental_controls is None."""
    service = _make_service()

    service._client.get_registration_status = AsyncMock(
        return_value=_mock_registration()
    )
    service._client.get_sub_accounts = AsyncMock(return_value=_mock_sub_accounts())
    service._client.get_dids_info = AsyncMock(return_value=_mock_dids())
    service._client.get_servers_info = AsyncMock(return_value=_mock_servers())

    result = await service.run_diagnostics(account="100000_VoIP")

    assert result.parental_controls is None
    assert result.did_routing is not None
    assert result.did_routing.routing_mode == RoutingMode.DIRECT
