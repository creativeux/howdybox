"""Service-level tests: DiagnosticsService business logic against a fake repo.

Provider orchestration (gather, graceful degradation, time-condition
re-evaluation) is exercised in test_diagnostics_repository.py. Here the repo is
faked and we assert the HowdyBox logic: is_active derivation, FILTERED_ONLY
detection, parental-controls summary, and response assembly.
"""

from datetime import time
from unittest.mock import MagicMock

import pytest

from app.models.diagnostics import (
    DIDRoutingInfo,
    LineDiagnostics,
    RegistrationStatus,
    RoutingMode,
    RoutingTargetKind,
    SipRegistration,
    SubAccountStatus,
)
from app.repositories.protocols import DiagnosticsRepository
from app.services.diagnostics import DiagnosticsService


class FakeDiagnosticsRepository(DiagnosticsRepository):
    def __init__(self, line: LineDiagnostics) -> None:
        self._line = line
        self.closed = False
        self.calls: list[tuple[str | None, str | None]] = []

    async def fetch_line_diagnostics(
        self, *, account: str | None, did: str | None
    ) -> LineDiagnostics:
        self.calls.append((account, did))
        return self._line

    async def close(self) -> None:
        self.closed = True


def _sub_account() -> SubAccountStatus:
    return SubAccountStatus(
        account="100000_VoIP",
        description="HowdyBox Phone",
        is_active=False,
    )


def _direct_routing() -> DIDRoutingInfo:
    return DIDRoutingInfo(
        did="5551234567",
        routing_target="account:100000_VoIP",
        routing_mode=RoutingMode.DIRECT,
        routes_to_sub_account=True,
    )


def _vm_routing() -> DIDRoutingInfo:
    return DIDRoutingInfo(
        did="5551234567",
        routing_target="vm:100",
        routing_mode=RoutingMode.UNREACHABLE,
        routes_to_sub_account=False,
    )


def _line(
    *,
    did_routing: DIDRoutingInfo | None = None,
    sub_account: SubAccountStatus | None = None,
) -> LineDiagnostics:
    # WS8a: the repository sets the routing kind; the service no longer parses
    # the routing string.
    return LineDiagnostics(
        sip_registrations=[SipRegistration(status=RegistrationStatus.REGISTERED)],
        sub_account=sub_account,
        did_routing=did_routing,
        routing_target_kind=(
            RoutingTargetKind.VOICEMAIL if did_routing == _vm_routing() else None
        ),
    )


def _service(line: LineDiagnostics, pc_repo: MagicMock | None = None):
    repo = FakeDiagnosticsRepository(line)
    service = DiagnosticsService(repo)
    service._pc_repo = pc_repo
    return service, repo


def _mock_pc_repo(
    *,
    enabled: bool = True,
    allow_all: bool = False,
    contact_count: int = 3,
    schedule_count: int = 0,
) -> MagicMock:
    from app.models.parental_controls import AfterHoursAction, ScheduleType

    repo = MagicMock()

    controls = MagicMock()
    controls.enabled = enabled
    controls.allow_all_callers = allow_all
    controls.voicemail_id = "100"
    controls.sub_account_id = "100000_VoIP"
    controls.after_hours_action = AfterHoursAction.VOICEMAIL
    controls.timezone = "America/New_York"
    repo.get_controls.return_value = controls

    contacts = []
    for i in range(contact_count):
        c = MagicMock()
        c.phone_number = f"555000{i:04d}"
        c.display_name = f"Contact {i}"
        c.provider_ref = str(i + 1)
        contacts.append(c)
    repo.get_contacts.return_value = contacts

    schedules = []
    if schedule_count >= 1:
        s = MagicMock()
        s.schedule_type = ScheduleType.WEEKDAY
        s.active_start = time(8, 0)
        s.active_end = time(20, 0)
        s.provider_ref = "10"
        schedules.append(s)
    repo.get_schedules.return_value = schedules

    return repo


@pytest.mark.asyncio
async def test_forwards_account_and_did_to_repo():
    service, repo = _service(
        _line(did_routing=_direct_routing(), sub_account=_sub_account())
    )
    await service.run_diagnostics(account="100000_VoIP", did="5551234567")
    assert repo.calls == [("100000_VoIP", "5551234567")]


@pytest.mark.asyncio
async def test_is_active_derived_true_when_routes_to_sub_account():
    service, _ = _service(
        _line(did_routing=_direct_routing(), sub_account=_sub_account())
    )
    result = await service.run_diagnostics(account="100000_VoIP")
    assert result.sub_account is not None
    assert result.sub_account.is_active is True
    assert result.checked_at is not None


@pytest.mark.asyncio
async def test_is_active_false_when_not_routing():
    routing = _direct_routing()
    routing.routes_to_sub_account = False
    service, _ = _service(_line(did_routing=routing, sub_account=_sub_account()))
    result = await service.run_diagnostics(account="100000_VoIP")
    assert result.sub_account is not None
    assert result.sub_account.is_active is False


@pytest.mark.asyncio
async def test_sub_account_none_is_tolerated():
    service, _ = _service(_line(did_routing=_direct_routing(), sub_account=None))
    result = await service.run_diagnostics(account="100000_VoIP")
    assert result.sub_account is None
    assert result.did_routing is not None


@pytest.mark.asyncio
async def test_filtered_only_detection():
    """vm-routed + UNREACHABLE + controls enabled + contacts → FILTERED_ONLY."""
    pc_repo = _mock_pc_repo(enabled=True, allow_all=False, contact_count=3)
    service, _ = _service(
        _line(did_routing=_vm_routing(), sub_account=_sub_account()), pc_repo
    )
    result = await service.run_diagnostics(account="100000_VoIP")

    assert result.did_routing is not None
    assert result.did_routing.routing_mode == RoutingMode.FILTERED_ONLY
    assert result.did_routing.routes_to_sub_account is True
    assert result.sub_account is not None
    assert result.sub_account.is_active is True
    assert result.parental_controls is not None
    assert result.parental_controls.contact_count == 3


@pytest.mark.asyncio
async def test_no_filtered_only_when_no_contacts():
    pc_repo = _mock_pc_repo(enabled=True, allow_all=False, contact_count=0)
    service, _ = _service(
        _line(did_routing=_vm_routing(), sub_account=_sub_account()), pc_repo
    )
    result = await service.run_diagnostics(account="100000_VoIP")
    assert result.did_routing is not None
    assert result.did_routing.routing_mode == RoutingMode.UNREACHABLE


@pytest.mark.asyncio
async def test_pc_summary_absent_without_repo():
    service, _ = _service(
        _line(did_routing=_direct_routing(), sub_account=_sub_account())
    )
    result = await service.run_diagnostics(account="100000_VoIP")
    assert result.parental_controls is None


@pytest.mark.asyncio
async def test_pc_summary_present_with_repo():
    pc_repo = _mock_pc_repo(enabled=True, allow_all=True, contact_count=2)
    service, _ = _service(
        _line(did_routing=_direct_routing(), sub_account=_sub_account()), pc_repo
    )
    result = await service.run_diagnostics(account="100000_VoIP")
    assert result.parental_controls is not None
    assert result.parental_controls.enabled is True
    assert result.parental_controls.allow_all_callers is True
    assert result.parental_controls.contact_count == 2


@pytest.mark.asyncio
async def test_no_did_routing_skips_pc_lookup():
    pc_repo = _mock_pc_repo()
    service, _ = _service(_line(did_routing=None, sub_account=_sub_account()), pc_repo)
    result = await service.run_diagnostics(account="100000_VoIP")
    assert result.parental_controls is None
    pc_repo.get_controls.assert_not_called()


@pytest.mark.asyncio
async def test_close_delegates_to_repo():
    service, repo = _service(_line())
    await service.close()
    assert repo.closed is True


@pytest.mark.asyncio
async def test_filtered_only_detection_with_busy_for_unlisted_callers():
    """Unlisted callers may get a busy signal instead of voicemail: still
    'allowed contacts only', not 'calls not reaching the phone'."""
    pc_repo = _mock_pc_repo(enabled=True, allow_all=False, contact_count=3)
    line = _line(
        did_routing=DIDRoutingInfo(
            did="5551234567",
            routing_target="sys:busy",
            routing_mode=RoutingMode.UNREACHABLE,
            routes_to_sub_account=False,
        ),
        sub_account=_sub_account(),
    )
    line = line.model_copy(update={"routing_target_kind": RoutingTargetKind.BUSY})
    service, _ = _service(line, pc_repo)

    result = await service.run_diagnostics(account="100000_VoIP")

    assert result.did_routing is not None
    assert result.did_routing.routing_mode == RoutingMode.FILTERED_ONLY
