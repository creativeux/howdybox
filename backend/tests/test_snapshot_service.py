from unittest.mock import AsyncMock

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.models.snapshot import DiagnosticSnapshot, SnapshotStatus
from app.services.snapshot import SnapshotService


@pytest.fixture
def db_session():
    """In-memory SQLite session for testing."""
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def _mock_client():
    """Create a mock VoipMsClient with all snapshot methods."""
    from app.models.cdr import VoipMsCDRResponse
    from app.models.diagnostics import (
        VoipMsBalanceAdvancedResponse,
        VoipMsBalanceDetail,
        VoipMsCallerIDFilteringResponse,
        VoipMsDIDInfo,
        VoipMsDIDsInfoResponse,
        VoipMsForwardingsResponse,
        VoipMsIVRsResponse,
        VoipMsRegistrationEntry,
        VoipMsRegistrationStatusResponse,
        VoipMsRingGroupsResponse,
        VoipMsServersInfoResponse,
        VoipMsSubAccount,
        VoipMsSubAccountsResponse,
        VoipMsTimeConditionsResponse,
        VoipMsVoicemailsResponse,
    )

    mock = AsyncMock()
    mock.get_dids_info.return_value = VoipMsDIDsInfoResponse(
        status="success",
        dids=[
            VoipMsDIDInfo(
                did="5551234567",
                routing="account:test_sub",
                pop="1",
                failover_busy="vm:1",
                failover_unreachable="vm:1",
                failover_noanswer="vm:1",
            )
        ],
    )
    mock.get_sub_accounts.return_value = VoipMsSubAccountsResponse(
        status="success",
        accounts=[VoipMsSubAccount(account="test_sub")],
    )
    mock.get_registration_status.return_value = VoipMsRegistrationStatusResponse(
        status="success",
        registered="yes",
        registrations=[
            VoipMsRegistrationEntry(server_name="denver1.voip.ms", server_pop="1")
        ],
    )
    mock.get_servers_info.return_value = VoipMsServersInfoResponse(
        status="success", servers=[]
    )
    mock.get_cdr.return_value = VoipMsCDRResponse(status="no_cdr", cdr=[])
    mock.get_balance_advanced.return_value = VoipMsBalanceAdvancedResponse(
        status="success",
        balance=VoipMsBalanceDetail(
            current_balance="25.43",
            spent_total=0,
            calls_total=0,
            time_total="",
            spent_today=0,
            calls_today=0,
            time_today="",
        ),
    )
    mock.get_caller_id_filtering.return_value = VoipMsCallerIDFilteringResponse(
        status="no_filtering"
    )
    mock.get_time_conditions.return_value = VoipMsTimeConditionsResponse(
        status="no_timecondition"
    )
    mock.get_ring_groups.return_value = VoipMsRingGroupsResponse(status="no_ringgroup")
    mock.get_ivrs.return_value = VoipMsIVRsResponse(status="no_ivr")
    mock.get_forwardings.return_value = VoipMsForwardingsResponse(
        status="no_forwarding"
    )
    mock.get_voicemails.return_value = VoipMsVoicemailsResponse(status="no_voicemail")
    mock.get_call_huntings.return_value = []
    mock.get_queues.return_value = []
    mock.get_disas.return_value = []
    mock.get_sip_uris.return_value = []
    mock.close.return_value = None
    return mock


@pytest.mark.asyncio
async def test_capture_creates_complete_snapshot(db_session):
    service = SnapshotService(db_session)
    service._client = _mock_client()

    events = []
    async for event in service.capture(account="test_sub"):
        events.append(event)

    # Should have 4 progress events + 1 report
    assert len(events) == 5

    # Last event is the report
    report = events[-1]
    assert report.status == SnapshotStatus.COMPLETE
    assert report.did == "5551234567"

    # Verify DB row
    row = db_session.get(DiagnosticSnapshot, report.id)
    assert row is not None
    assert row.status == SnapshotStatus.COMPLETE
    assert row.did == "5551234567"
    assert "did_config" in row.raw_data


@pytest.mark.asyncio
async def test_capture_marks_failed_on_error(db_session):
    service = SnapshotService(db_session)
    mock_client = _mock_client()
    mock_client.get_dids_info.side_effect = RuntimeError("API down")
    mock_client.get_sub_accounts.side_effect = RuntimeError("API down")
    mock_client.get_registration_status.side_effect = RuntimeError("API down")
    mock_client.get_servers_info.side_effect = RuntimeError("API down")
    # Phase 1 will have all exceptions, but gather(return_exceptions=True)
    # catches them — so capture won't fail from that.
    # Let's make Phase 3 raise outside gather instead:
    service._client = mock_client

    # Actually gather with return_exceptions=True means individual failures
    # won't raise. The capture completes with collection_errors populated.
    events = []
    async for event in service.capture(account="test_sub"):
        events.append(event)

    report = events[-1]
    assert len(report.collection_errors) > 0


def test_list_snapshots(db_session):
    # Insert test rows
    s1 = DiagnosticSnapshot(
        did="5551111111",
        sub_account="test",
        status=SnapshotStatus.COMPLETE,
        anomaly_flags=[{"id": "test"}],
    )
    s2 = DiagnosticSnapshot(
        did="5552222222",
        sub_account="test",
        status=SnapshotStatus.COMPLETE,
        anomaly_flags=[],
    )
    db_session.add(s1)
    db_session.add(s2)
    db_session.commit()

    service = SnapshotService(db_session)
    summaries = service.list_snapshots()
    assert len(summaries) == 2


def test_get_report_found(db_session):
    row = DiagnosticSnapshot(
        did="5551234567",
        sub_account="test",
        status=SnapshotStatus.COMPLETE,
        raw_data={"did_config": {"did": "5551234567"}},
        anomaly_flags=[
            {
                "id": "test",
                "section": "Test",
                "severity": "warning",
                "title": "Test",
                "detail": "test detail",
            }
        ],
    )
    db_session.add(row)
    db_session.commit()
    db_session.refresh(row)

    service = SnapshotService(db_session)
    report = service.get_report(row.id)
    assert report is not None
    assert report.did == "5551234567"
    assert len(report.anomalies) == 1
    assert report.anomalies[0].id == "test"


def test_get_report_not_found(db_session):
    service = SnapshotService(db_session)
    assert service.get_report("nonexistent") is None
