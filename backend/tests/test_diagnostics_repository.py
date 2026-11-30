from datetime import datetime, time
from unittest.mock import AsyncMock

import httpx
import pytest

from app.clients.voipms import VoipMsClient, VoipMsError
from app.models.diagnostics import RegistrationStatus, RoutingMode
from app.models.parental_controls import (
    AfterHoursAction,
    AllowedContact,
    ParentalControls,
    PhoneSchedule,
    ScheduleType,
)
from app.repositories.protocols import DiagnosticsRepository
from app.repositories.voipms.diagnostics import (
    VoipMsDiagnosticsRepository,
    _resolves_to_sub_account,
    build_pop_map,
    to_did_routing,
    to_sip_registrations,
    to_sub_account_status,
)
from app.repositories.voipms.models.diagnostics import (
    VoipMsDIDInfo,
    VoipMsDIDsInfoResponse,
    VoipMsRegistrationEntry,
    VoipMsRegistrationStatusResponse,
    VoipMsServerInfo,
    VoipMsServersInfoResponse,
    VoipMsSubAccount,
    VoipMsSubAccountsResponse,
    VoipMsTimeCondition,
    VoipMsTimeConditionsResponse,
)
from app.repositories.voipms.scope import OwnedProviderRefs, VoipMsAccess
from app.services.diagnostics import (
    _is_in_active_window,
    build_parental_controls_summary,
)


def _pop_map() -> dict[str, str]:
    raw = VoipMsServersInfoResponse(
        status="success",
        servers=[
            VoipMsServerInfo(
                server_name="Denver",
                server_shortname="denver",
                server_hostname="denver.voip.ms",
                server_ip="1.2.3.4",
                server_country="US",
                server_pop="1",
            ),
            VoipMsServerInfo(
                server_name="Chicago",
                server_shortname="chicago",
                server_hostname="chicago.voip.ms",
                server_ip="5.6.7.8",
                server_country="US",
                server_pop="5",
            ),
        ],
    )
    return build_pop_map(raw)


class TestBuildPopMap:
    def test_maps_pop_ids_to_hostnames(self):
        result = _pop_map()

        assert result["1"] == "denver.voip.ms"
        assert result["5"] == "chicago.voip.ms"

    def test_empty_servers(self):
        raw = VoipMsServersInfoResponse(status="success", servers=[])
        assert build_pop_map(raw) == {}

    def test_skips_entries_without_pop_or_hostname(self):
        raw = VoipMsServersInfoResponse(
            status="success",
            servers=[
                VoipMsServerInfo(server_pop="1", server_hostname=""),
                VoipMsServerInfo(server_pop="", server_hostname="denver.voip.ms"),
            ],
        )
        assert build_pop_map(raw) == {}


class TestToSipRegistrations:
    def test_single_registration(self):
        raw = VoipMsRegistrationStatusResponse(
            status="success",
            registered="yes",
            registrations=[
                VoipMsRegistrationEntry(
                    server_name="sip1.voip.ms",
                    server_ip="1.2.3.4",
                    register_ip="192.168.1.5",
                    register_port="5060",
                )
            ],
        )
        result = to_sip_registrations(raw)

        assert len(result) == 1
        assert result[0].status == RegistrationStatus.REGISTERED
        assert result[0].server_name == "sip1.voip.ms"
        assert result[0].register_ip == "192.168.1.5"

    def test_multiple_registrations(self):
        raw = VoipMsRegistrationStatusResponse(
            status="success",
            registered="yes",
            registrations=[
                VoipMsRegistrationEntry(
                    server_name="atlanta1.voip.ms",
                    server_ip="1.2.3.4",
                    register_ip="192.168.1.5",
                ),
                VoipMsRegistrationEntry(
                    server_name="chicago1.voip.ms",
                    server_ip="5.6.7.8",
                    register_ip="192.168.1.5",
                ),
            ],
        )
        result = to_sip_registrations(raw)

        assert len(result) == 2
        assert result[0].server_name == "atlanta1.voip.ms"
        assert result[1].server_name == "chicago1.voip.ms"
        assert all(r.status == RegistrationStatus.REGISTERED for r in result)

    def test_not_registered(self):
        raw = VoipMsRegistrationStatusResponse(
            status="success",
            registered="no",
            registrations=[],
        )
        result = to_sip_registrations(raw)

        assert len(result) == 1
        assert result[0].status == RegistrationStatus.NOT_REGISTERED
        assert result[0].server_name is None

    def test_registered_yes_but_empty_entries(self):
        raw = VoipMsRegistrationStatusResponse(
            status="success",
            registered="yes",
            registrations=[],
        )
        result = to_sip_registrations(raw)

        assert len(result) == 1
        assert result[0].status == RegistrationStatus.NOT_REGISTERED


class TestToSubAccountStatus:
    def test_finds_matching_account(self):
        raw = VoipMsSubAccountsResponse(
            status="success",
            accounts=[
                VoipMsSubAccount(
                    id="1",
                    account="100000_VoIP",
                    username="100000_VoIP",
                    description="HowdyBox Phone",
                    protocol="3",
                    device_type="ATA / IP Phone",
                    nat="yes",
                    allowed_codecs="ulaw;g729",
                    internal_dialtime="60",
                    callerid_number="5551234567",
                ),
            ],
        )
        result = to_sub_account_status(raw, "100000_VoIP")

        assert result is not None
        assert result.account == "100000_VoIP"
        assert result.description == "HowdyBox Phone"
        # repo defaults to False; service derives from DID routing
        assert result.is_active is False
        assert result.nat == "yes"
        assert result.allowed_codecs == "ulaw;g729"
        assert result.internal_dialtime == "60"
        assert result.callerid_number == "5551234567"

    def test_pop_restriction_resolved_with_map(self):
        raw = VoipMsSubAccountsResponse(
            status="success",
            accounts=[
                VoipMsSubAccount(
                    account="100000_VoIP",
                    username="100000_VoIP",
                    description="HowdyBox Phone",
                    pop_restriction="1,5",
                    enable_pop_restriction="1",
                ),
            ],
        )
        result = to_sub_account_status(raw, "100000_VoIP", _pop_map())

        assert result is not None
        assert result.pop_servers == ["denver.voip.ms", "chicago.voip.ms"]

    def test_pop_restriction_disabled_returns_empty(self):
        raw = VoipMsSubAccountsResponse(
            status="success",
            accounts=[
                VoipMsSubAccount(
                    account="100000_VoIP",
                    username="100000_VoIP",
                    description="HowdyBox Phone",
                    pop_restriction="1,5",
                    enable_pop_restriction="0",
                ),
            ],
        )
        result = to_sub_account_status(raw, "100000_VoIP", _pop_map())

        assert result is not None
        assert result.pop_servers == []

    def test_pop_restriction_without_map_returns_ids(self):
        raw = VoipMsSubAccountsResponse(
            status="success",
            accounts=[
                VoipMsSubAccount(
                    account="100000_VoIP",
                    username="100000_VoIP",
                    description="HowdyBox Phone",
                    pop_restriction="1,5",
                    enable_pop_restriction="1",
                ),
            ],
        )
        result = to_sub_account_status(raw, "100000_VoIP")

        assert result is not None
        assert result.pop_servers == ["1", "5"]

    def test_no_matching_account(self, caplog):
        raw = VoipMsSubAccountsResponse(
            status="success",
            accounts=[
                VoipMsSubAccount(
                    id="1",
                    account="other_account",
                    username="other_account",
                    description="Other",
                ),
            ],
        )
        with caplog.at_level("WARNING", logger="app.repositories.voipms.diagnostics"):
            result = to_sub_account_status(raw, "100000_VoIP")

        assert result is None
        assert "not found" in caplog.text

    def test_empty_accounts_list(self, caplog):
        raw = VoipMsSubAccountsResponse(
            status="success",
            accounts=[],
        )
        with caplog.at_level("WARNING", logger="app.repositories.voipms.diagnostics"):
            result = to_sub_account_status(raw, "100000_VoIP")

        assert result is None


class TestToDIDRouting:
    def test_routes_to_sub_account(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(
                    did="5551234567",
                    routing="account:100000_VoIP",
                    description="Main Number",
                    failover_busy="sys:busy",
                    failover_unreachable="sys:busy",
                    failover_noanswer="sys:busy",
                    dialtime="60",
                )
            ],
        )
        result = to_did_routing(raw, "100000_VoIP")

        assert result is not None
        assert result.did == "5551234567"
        assert result.routing_target == "account:100000_VoIP"
        assert result.routes_to_sub_account is True
        assert result.failover_busy == "sys:busy"
        assert result.failover_unreachable == "sys:busy"
        assert result.failover_noanswer == "sys:busy"
        assert result.dialtime == "60"

    def test_pop_resolved_with_map(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(
                    did="5551234567",
                    routing="account:100000_VoIP",
                    pop="5",
                )
            ],
        )
        result = to_did_routing(raw, "100000_VoIP", _pop_map())

        assert result is not None
        assert result.pop_server == "chicago.voip.ms"

    def test_pop_without_map_returns_id(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(
                    did="5551234567",
                    routing="account:100000_VoIP",
                    pop="5",
                )
            ],
        )
        result = to_did_routing(raw, "100000_VoIP")

        assert result is not None
        assert result.pop_server == "5"

    def test_no_pop_field(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(
                    did="5551234567",
                    routing="account:100000_VoIP",
                )
            ],
        )
        result = to_did_routing(raw, "100000_VoIP", _pop_map())

        assert result is not None
        assert result.pop_server is None

    def test_routes_to_different_account(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(
                    did="5551234567",
                    routing="account:other_account",
                    description="Main Number",
                )
            ],
        )
        result = to_did_routing(raw, "100000_VoIP")

        assert result is not None
        assert result.routes_to_sub_account is False

    def test_substring_does_not_false_positive(self):
        """Sub-account 'VoIP' must NOT match routing 'account:100000_VoIP'."""
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(
                    did="5551234567",
                    routing="account:100000_VoIP",
                )
            ],
        )
        result = to_did_routing(raw, "VoIP")

        assert result is not None
        assert result.routes_to_sub_account is False

    def test_empty_dids(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[],
        )
        result = to_did_routing(raw, "100000_VoIP")

        assert result is None


def _tc(
    tc_id: str,
    routing_match: str,
    routing_nomatch: str = "sys:noservice",
) -> VoipMsTimeCondition:
    return VoipMsTimeCondition(
        timecondition=tc_id,
        name=f"TC {tc_id}",
        routing_match=routing_match,
        routing_nomatch=routing_nomatch,
    )


class TestResolvesToSubAccount:
    def test_direct_routing(self):
        assert _resolves_to_sub_account("account:100000_VoIP", "100000_VoIP")

    def test_direct_routing_mismatch(self):
        assert not _resolves_to_sub_account("account:other_sub", "100000_VoIP")

    def test_tc_routing_match(self):
        tcs = [_tc("123", "account:100000_VoIP")]
        assert _resolves_to_sub_account("tc:123", "100000_VoIP", tcs)

    def test_tc_routing_via_nomatch_path(self):
        tcs = [_tc("123", "sys:noservice", "account:100000_VoIP")]
        assert _resolves_to_sub_account("tc:123", "100000_VoIP", tcs)

    def test_chained_tc_routing(self):
        tcs = [
            _tc("1", "account:100000_VoIP", "tc:2"),
            _tc("2", "account:100000_VoIP"),
        ]
        assert _resolves_to_sub_account("tc:1", "100000_VoIP", tcs)

    def test_tc_routes_to_different_sub(self):
        tcs = [_tc("123", "account:other_sub", "sys:noservice")]
        assert not _resolves_to_sub_account("tc:123", "100000_VoIP", tcs)

    def test_missing_tc_id_returns_false(self):
        tcs = [_tc("999", "account:100000_VoIP")]
        assert not _resolves_to_sub_account("tc:123", "100000_VoIP", tcs)

    def test_cycle_protection(self):
        tcs = [
            _tc("1", "tc:2", "sys:noservice"),
            _tc("2", "tc:1", "sys:noservice"),
        ]
        assert not _resolves_to_sub_account("tc:1", "100000_VoIP", tcs)

    def test_tc_without_tc_list(self):
        assert not _resolves_to_sub_account("tc:123", "100000_VoIP")

    def test_non_account_non_tc_routing(self):
        assert not _resolves_to_sub_account("ivr:5", "100000_VoIP")


class TestToDIDRoutingWithTimeConditions:
    def test_tc_routing_resolves_with_tcs(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(
                    did="5551234567",
                    routing="tc:42",
                    failover_busy="sys:busy",
                    failover_unreachable="sys:busy",
                    failover_noanswer="sys:busy",
                    dialtime="60",
                )
            ],
        )
        tcs = [_tc("42", "account:100000_VoIP")]
        result = to_did_routing(raw, "100000_VoIP", time_conditions=tcs)

        assert result is not None
        assert result.routes_to_sub_account is True
        assert result.routing_target == "tc:42"

    def test_tc_routing_without_tcs_is_false(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[VoipMsDIDInfo(did="5551234567", routing="tc:42")],
        )
        result = to_did_routing(raw, "100000_VoIP")

        assert result is not None
        assert result.routes_to_sub_account is False

    def test_chained_tc_routing_resolves(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[VoipMsDIDInfo(did="5551234567", routing="tc:1")],
        )
        tcs = [
            _tc("1", "account:100000_VoIP", "tc:2"),
            _tc("2", "account:100000_VoIP"),
        ]
        result = to_did_routing(raw, "100000_VoIP", time_conditions=tcs)

        assert result is not None
        assert result.routes_to_sub_account is True


class TestRoutingMode:
    def test_direct_routing_mode(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[VoipMsDIDInfo(did="5551234567", routing="account:100000_VoIP")],
        )
        result = to_did_routing(raw, "100000_VoIP")
        assert result is not None
        assert result.routing_mode == RoutingMode.DIRECT

    def test_tc_routing_mode(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[VoipMsDIDInfo(did="5551234567", routing="tc:42")],
        )
        tcs = [_tc("42", "account:100000_VoIP")]
        result = to_did_routing(raw, "100000_VoIP", time_conditions=tcs)
        assert result is not None
        assert result.routing_mode == RoutingMode.TIME_CONDITIONED

    def test_unreachable_vm_routing(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[VoipMsDIDInfo(did="5551234567", routing="vm:100")],
        )
        result = to_did_routing(raw, "100000_VoIP")
        assert result is not None
        assert result.routing_mode == RoutingMode.UNREACHABLE

    def test_unreachable_sys_routing(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[VoipMsDIDInfo(did="5551234567", routing="sys:busy")],
        )
        result = to_did_routing(raw, "100000_VoIP")
        assert result is not None
        assert result.routing_mode == RoutingMode.UNREACHABLE

    def test_tc_without_tcs_is_unreachable(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[VoipMsDIDInfo(did="5551234567", routing="tc:42")],
        )
        result = to_did_routing(raw, "100000_VoIP")
        assert result is not None
        assert result.routing_mode == RoutingMode.UNREACHABLE

    def test_tc_no_match_is_unreachable(self):
        raw = VoipMsDIDsInfoResponse(
            status="success",
            dids=[VoipMsDIDInfo(did="5551234567", routing="tc:42")],
        )
        tcs = [_tc("42", "account:other_sub", "sys:busy")]
        result = to_did_routing(raw, "100000_VoIP", time_conditions=tcs)
        assert result is not None
        assert result.routing_mode == RoutingMode.UNREACHABLE


class TestToParentalControlsSummary:
    def _make_controls(self) -> ParentalControls:
        return ParentalControls(
            did="5551234567",
            sub_account_id="100000_VoIP",
            voicemail_id="100",
            enabled=True,
            allow_all_callers=False,
            after_hours_action=AfterHoursAction.VOICEMAIL,
        )

    def _make_contacts(self, count: int = 2) -> list[AllowedContact]:
        return [
            AllowedContact(
                did="5551234567",
                phone_number=f"555000{i:04d}",
                display_name=f"Contact {i}",
                provider_ref=str(i + 1),
            )
            for i in range(count)
        ]

    def _make_schedules(self) -> list[PhoneSchedule]:
        return [
            PhoneSchedule(
                did="5551234567",
                schedule_type=ScheduleType.WEEKDAY,
                active_start=time(8, 0),
                active_end=time(20, 0),
                provider_ref="10",
            ),
        ]

    def test_basic_summary(self):
        controls = self._make_controls()
        contacts = self._make_contacts(3)
        schedules = self._make_schedules()

        result = build_parental_controls_summary(controls, contacts, schedules)

        assert result.enabled is True
        assert result.allow_all_callers is False
        assert result.contact_count == 3
        assert result.after_hours_action == "voicemail"
        assert len(result.schedules) == 1
        assert result.schedules[0].schedule_type == "weekday"
        assert result.schedules[0].active_start == "08:00"
        assert result.schedules[0].active_end == "20:00"

    def test_no_schedules(self):
        controls = self._make_controls()

        result = build_parental_controls_summary(controls, [], [])

        assert result.contact_count == 0
        assert result.schedules == []

    def test_allow_all_summary(self):
        controls = self._make_controls()
        controls.allow_all_callers = True

        result = build_parental_controls_summary(controls, [], [])

        assert result.allow_all_callers is True


class TestIsInActiveWindow:
    def _make_weekday_schedule(self) -> PhoneSchedule:
        return PhoneSchedule(
            did="5551234567",
            schedule_type=ScheduleType.WEEKDAY,
            active_start=time(8, 0),
            active_end=time(20, 0),
            provider_ref="10",
        )

    def _make_weekend_schedule(self) -> PhoneSchedule:
        return PhoneSchedule(
            did="5551234567",
            schedule_type=ScheduleType.WEEKEND,
            active_start=time(9, 0),
            active_end=time(21, 0),
            provider_ref="11",
        )

    def test_weekday_match(self):
        """Wednesday 10:00 should match weekday schedule."""
        schedules = [self._make_weekday_schedule()]
        # Wednesday = weekday 2
        now = datetime(2026, 3, 4, 10, 0)
        assert _is_in_active_window(schedules, "America/New_York", now) is True

    def test_weekend_match(self):
        """Saturday 10:00 should match weekend schedule."""
        schedules = [self._make_weekend_schedule()]
        # Saturday = weekday 5
        now = datetime(2026, 3, 7, 10, 0)
        assert _is_in_active_window(schedules, "America/New_York", now) is True

    def test_boundary_time_start(self):
        """Exactly at start time should be active."""
        schedules = [self._make_weekday_schedule()]
        now = datetime(2026, 3, 4, 8, 0)
        assert _is_in_active_window(schedules, "America/New_York", now) is True

    def test_boundary_time_end(self):
        """Exactly at end time should NOT be active (half-open interval)."""
        schedules = [self._make_weekday_schedule()]
        now = datetime(2026, 3, 4, 20, 0)
        assert _is_in_active_window(schedules, "America/New_York", now) is False

    def test_no_schedules(self):
        """No schedules means always active."""
        assert _is_in_active_window([], "America/New_York") is True

    def test_wrong_day_type(self):
        """Weekday schedule on Saturday should not match."""
        schedules = [self._make_weekday_schedule()]
        now = datetime(2026, 3, 7, 10, 0)  # Saturday
        assert _is_in_active_window(schedules, "America/New_York", now) is False


# --- Orchestration: VoipMsDiagnosticsRepository.fetch_line_diagnostics --------


def _ok_client() -> AsyncMock:
    """A client whose four diagnostics calls all succeed (DID routes direct)."""
    client = AsyncMock(spec=VoipMsClient)
    client.get_registration_status = AsyncMock(
        return_value=VoipMsRegistrationStatusResponse(
            status="success",
            registered="yes",
            registrations=[
                VoipMsRegistrationEntry(
                    server_name="sip1.voip.ms",
                    server_ip="1.2.3.4",
                    register_ip="192.168.1.5",
                )
            ],
        )
    )
    client.get_sub_accounts = AsyncMock(
        return_value=VoipMsSubAccountsResponse(
            status="success",
            accounts=[
                VoipMsSubAccount(
                    account="100000_VoIP",
                    username="100000_VoIP",
                    description="HowdyBox Phone",
                )
            ],
        )
    )
    client.get_dids_info = AsyncMock(
        return_value=VoipMsDIDsInfoResponse(
            status="success",
            dids=[VoipMsDIDInfo(did="5551234567", routing="account:100000_VoIP")],
        )
    )
    client.get_servers_info = AsyncMock(
        return_value=VoipMsServersInfoResponse(status="success", servers=[])
    )
    return client


class TestFetchLineDiagnostics:
    def test_conforms_to_protocol(self):
        assert issubclass(VoipMsDiagnosticsRepository, DiagnosticsRepository)

    @pytest.mark.asyncio
    async def test_maps_all_provider_pieces(self):
        repo = VoipMsDiagnosticsRepository(VoipMsAccess(_ok_client()))
        line = await repo.fetch_line_diagnostics(account="100000_VoIP", did=None)

        assert line.sip_registrations[0].status == RegistrationStatus.REGISTERED
        assert line.sub_account is not None
        assert line.sub_account.account == "100000_VoIP"
        # repo leaves is_active False — the service derives it
        assert line.sub_account.is_active is False
        assert line.did_routing is not None
        assert line.did_routing.routes_to_sub_account is True

    @pytest.mark.asyncio
    async def test_degrades_on_partial_failure(self):
        """A single failed sub-call yields a degraded field, never a raise."""
        client = _ok_client()
        client.get_registration_status = AsyncMock(
            side_effect=VoipMsError("registration boom")
        )
        repo = VoipMsDiagnosticsRepository(VoipMsAccess(client))

        line = await repo.fetch_line_diagnostics(account="100000_VoIP", did=None)

        assert line.sip_registrations[0].status == RegistrationStatus.UNKNOWN
        # other pieces still populated
        assert line.sub_account is not None
        assert line.did_routing is not None

    @pytest.mark.asyncio
    async def test_sub_account_failure_degrades_to_none(self):
        client = _ok_client()
        client.get_sub_accounts = AsyncMock(side_effect=VoipMsError("sub boom"))
        repo = VoipMsDiagnosticsRepository(VoipMsAccess(client))

        line = await repo.fetch_line_diagnostics(account="100000_VoIP", did=None)

        assert line.sub_account is None
        # other pieces unaffected
        assert line.sip_registrations[0].status == RegistrationStatus.REGISTERED
        assert line.did_routing is not None

    @pytest.mark.asyncio
    async def test_did_routing_failure_degrades_to_none(self):
        client = _ok_client()
        client.get_dids_info = AsyncMock(side_effect=httpx.ConnectError("down"))
        repo = VoipMsDiagnosticsRepository(VoipMsAccess(client))

        line = await repo.fetch_line_diagnostics(account="100000_VoIP", did=None)

        assert line.did_routing is None
        assert line.sub_account is not None
        assert line.sip_registrations[0].status == RegistrationStatus.REGISTERED

    @pytest.mark.asyncio
    async def test_servers_info_failure_yields_empty_pop_map(self):
        """A failed servers-info call leaves POP IDs unresolved, never raises."""
        client = _ok_client()
        client.get_servers_info = AsyncMock(side_effect=VoipMsError("servers boom"))
        client.get_sub_accounts = AsyncMock(
            return_value=VoipMsSubAccountsResponse(
                status="success",
                accounts=[
                    VoipMsSubAccount(
                        account="100000_VoIP",
                        username="100000_VoIP",
                        description="HowdyBox Phone",
                        pop_restriction="5",
                        enable_pop_restriction="1",
                    )
                ],
            )
        )
        repo = VoipMsDiagnosticsRepository(VoipMsAccess(client))

        line = await repo.fetch_line_diagnostics(account="100000_VoIP", did=None)

        # POP id falls through unresolved (no hostname map available)
        assert line.sub_account is not None
        assert line.sub_account.pop_servers == ["5"]

    @pytest.mark.asyncio
    async def test_all_sub_calls_fail_returns_fully_degraded(self):
        client = _ok_client()
        error = VoipMsError("everything down")
        client.get_registration_status = AsyncMock(side_effect=error)
        client.get_sub_accounts = AsyncMock(side_effect=error)
        client.get_dids_info = AsyncMock(side_effect=error)
        client.get_servers_info = AsyncMock(side_effect=error)
        repo = VoipMsDiagnosticsRepository(VoipMsAccess(client))

        line = await repo.fetch_line_diagnostics(account="100000_VoIP", did=None)

        assert line.sip_registrations[0].status == RegistrationStatus.UNKNOWN
        assert line.sub_account is None
        assert line.did_routing is None

    @pytest.mark.asyncio
    async def test_resolves_did_to_sub_account(self):
        from unittest.mock import patch

        client = _ok_client()
        repo = VoipMsDiagnosticsRepository(VoipMsAccess(client))
        with patch(
            "app.repositories.voipms.diagnostics.resolve_did_to_sub_account",
            AsyncMock(return_value="100000_VoIP"),
        ) as resolver:
            await repo.fetch_line_diagnostics(account=None, did="5551234567")

        resolver.assert_awaited_once()
        # resolved sub-account is passed to the registration/sub-account calls
        assert client.get_registration_status.call_args.args[0] == "100000_VoIP"

    @pytest.mark.asyncio
    async def test_time_condition_reevaluation(self):
        client = _ok_client()
        client.get_dids_info = AsyncMock(
            return_value=VoipMsDIDsInfoResponse(
                status="success",
                dids=[VoipMsDIDInfo(did="5551234567", routing="tc:42")],
            )
        )
        client.get_time_conditions = AsyncMock(
            return_value=VoipMsTimeConditionsResponse(
                status="success",
                timeconditions=[
                    VoipMsTimeCondition(
                        timecondition="42",
                        name="TC 42",
                        routing_match="account:100000_VoIP",
                        routing_nomatch="sys:noservice",
                    )
                ],
            )
        )
        # WS6: only time conditions stored for the account are followed.
        repo = VoipMsDiagnosticsRepository(
            VoipMsAccess(
                client,
                owned=OwnedProviderRefs(time_conditions=lambda: frozenset({"42"})),
            )
        )
        line = await repo.fetch_line_diagnostics(account="100000_VoIP", did=None)

        client.get_time_conditions.assert_awaited_once()
        assert line.did_routing is not None
        assert line.did_routing.routes_to_sub_account is True
        assert line.did_routing.routing_mode == RoutingMode.TIME_CONDITIONED

    @pytest.mark.asyncio
    async def test_tc_fetch_failure_is_swallowed(self):
        client = _ok_client()
        client.get_dids_info = AsyncMock(
            return_value=VoipMsDIDsInfoResponse(
                status="success",
                dids=[VoipMsDIDInfo(did="5551234567", routing="tc:42")],
            )
        )
        client.get_time_conditions = AsyncMock(side_effect=httpx.ConnectError("down"))
        repo = VoipMsDiagnosticsRepository(VoipMsAccess(client))

        line = await repo.fetch_line_diagnostics(account="100000_VoIP", did=None)

        # No raise; routing stays unresolved (tc: without conditions)
        assert line.did_routing is not None
        assert line.did_routing.routes_to_sub_account is False

    @pytest.mark.asyncio
    async def test_close_delegates_to_client(self):
        client = _ok_client()
        repo = VoipMsDiagnosticsRepository(VoipMsAccess(client))
        await repo.close()
        client.close.assert_awaited_once()
