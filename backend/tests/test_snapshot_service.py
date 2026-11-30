from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.models.snapshot import DiagnosticSnapshot, SnapshotData, SnapshotStatus
from app.repositories.voipms.models.cdr import VoipMsCDRResponse
from app.repositories.voipms.models.diagnostics import (
    VoipMsBalanceAdvancedResponse,
    VoipMsBalanceDetail,
    VoipMsCallerIDFilteringResponse,
    VoipMsCallHuntingsResponse,
    VoipMsDIDInfo,
    VoipMsDIDsInfoResponse,
    VoipMsDISAsResponse,
    VoipMsForwardingsResponse,
    VoipMsIVRsResponse,
    VoipMsQueuesResponse,
    VoipMsRegistrationEntry,
    VoipMsRegistrationStatusResponse,
    VoipMsRingGroupsResponse,
    VoipMsServersInfoResponse,
    VoipMsSIPURIsResponse,
    VoipMsSubAccount,
    VoipMsSubAccountsResponse,
    VoipMsTimeCondition,
    VoipMsTimeConditionsResponse,
    VoipMsVoicemailsResponse,
)
from app.services.snapshot import _MAX_READ_ATTEMPTS, SnapshotService


@pytest.fixture
def db_session():
    """In-memory SQLite session for testing.

    check_same_thread=False is needed because SnapshotService uses
    asyncio.to_thread() to run blocking DB operations off the event loop.
    """
    engine = create_engine(
        "sqlite://",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def _mock_client():
    """Create a mock VoipMsClient with typed method returns."""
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
            VoipMsRegistrationEntry(
                server_name="denver1.voip.ms",
                server_pop="1",
            )
        ],
    )
    mock.get_servers_info.return_value = VoipMsServersInfoResponse(
        status="success",
        servers=[],
    )
    mock.get_cdr.return_value = VoipMsCDRResponse(status="no_cdr", cdr=[])
    mock.get_balance_advanced.return_value = VoipMsBalanceAdvancedResponse(
        status="success",
        balance=VoipMsBalanceDetail(
            current_balance="25.43",
            spent_total="0.00",
            calls_total=0,
            time_total="",
            spent_today="0.00",
            calls_today=0,
            time_today="",
        ),
    )
    mock.get_caller_id_filtering.return_value = VoipMsCallerIDFilteringResponse(
        status="no_filtering",
    )
    mock.get_time_conditions.return_value = VoipMsTimeConditionsResponse(
        status="no_timecondition",
    )
    mock.get_ring_groups.return_value = VoipMsRingGroupsResponse(
        status="no_ringgroup",
    )
    mock.get_ivrs.return_value = VoipMsIVRsResponse(status="no_ivr")
    mock.get_forwardings.return_value = VoipMsForwardingsResponse(
        status="no_forwarding",
    )
    mock.get_voicemails.return_value = VoipMsVoicemailsResponse(
        status="no_voicemail",
    )
    mock.get_call_huntings.return_value = VoipMsCallHuntingsResponse(
        status="no_callhunting",
    )
    mock.get_queues.return_value = VoipMsQueuesResponse(status="no_queue")
    mock.get_disas.return_value = VoipMsDISAsResponse(status="no_disa")
    mock.get_sip_uris.return_value = VoipMsSIPURIsResponse(status="no_sipuri")
    mock.close.return_value = None
    return mock


@pytest.mark.asyncio
async def test_capture_creates_complete_snapshot(db_session):
    service = SnapshotService(db_session, _mock_client())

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
    assert "did_config" in row.snapshot_data

    # Verify raw_data stores pre-Pydantic API responses
    assert "getDIDsInfo" in row.raw_data


@pytest.mark.asyncio
async def test_capture_stores_raw_data_separately(db_session):
    """raw_data contains API method keys, snapshot_data contains processed."""
    service = SnapshotService(db_session, _mock_client())

    events = []
    async for event in service.capture(account="test_sub"):
        events.append(event)

    report = events[-1]
    # raw_data keys are API method names
    assert "getDIDsInfo" in report.raw_data
    assert "getBalance" in report.raw_data
    # snapshot_data is typed SnapshotData
    assert isinstance(report.snapshot_data, SnapshotData)
    assert report.snapshot_data.did_config is not None
    assert report.snapshot_data.balance is not None


@pytest.mark.asyncio
async def test_capture_marks_failed_on_all_critical_errors(db_session):
    """When all critical sections fail, snapshot status should be FAILED."""
    mock_client = _mock_client()
    # Make all critical-section methods raise
    mock_client.get_dids_info.side_effect = RuntimeError("API down")
    mock_client.get_sub_accounts.side_effect = RuntimeError("API down")
    mock_client.get_registration_status.side_effect = RuntimeError("API down")
    service = SnapshotService(db_session, mock_client)

    events = []
    async for event in service.capture(account="test_sub"):
        events.append(event)

    report = events[-1]
    assert report.status == SnapshotStatus.FAILED
    assert len(report.collection_errors) > 0


@pytest.mark.asyncio
async def test_capture_partial_errors_still_complete(db_session):
    """When only some endpoints fail, snapshot should still be COMPLETE."""
    mock_client = _mock_client()
    # Only one non-critical method fails
    mock_client.get_servers_info.side_effect = RuntimeError("timeout")
    service = SnapshotService(db_session, mock_client)

    events = []
    async for event in service.capture(account="test_sub"):
        events.append(event)

    report = events[-1]
    assert report.status == SnapshotStatus.COMPLETE
    assert "server_info" in report.collection_errors


@pytest.mark.asyncio
async def test_capture_retries_read_on_timeout(db_session):
    """A read that times out then succeeds is retried, not surfaced as error."""
    mock_client = _mock_client()
    # First call times out, second succeeds (VoIP.ms is often transiently slow).
    mock_client.get_disas.side_effect = [
        httpx.ReadTimeout("slow"),
        VoipMsDISAsResponse(status="no_disa"),
    ]
    service = SnapshotService(db_session, mock_client)

    events = []
    async for event in service.capture(account="test_sub"):
        events.append(event)

    report = events[-1]
    assert report.status == SnapshotStatus.COMPLETE
    assert "disas" not in report.collection_errors
    assert mock_client.get_disas.call_count == 2


@pytest.mark.asyncio
async def test_capture_retries_read_on_indeterminate_timeout(db_session):
    """WS7: the transport now reports a post-send timeout as an indeterminate
    VoipMsError; reads are still retried on it exactly as on a raw timeout."""
    from app.clients.voipms import IndeterminateReason, VoipMsIndeterminateError

    mock_client = _mock_client()
    mock_client.get_disas.side_effect = [
        VoipMsIndeterminateError(
            IndeterminateReason.TIMEOUT, status="timeout", message=""
        ),
        VoipMsDISAsResponse(status="no_disa"),
    ]
    service = SnapshotService(db_session, mock_client)

    events = [event async for event in service.capture(account="test_sub")]

    assert "disas" not in events[-1].collection_errors
    assert mock_client.get_disas.call_count == 2


@pytest.mark.asyncio
async def test_capture_surfaces_error_after_retries_exhausted(db_session):
    """A read that always times out is retried to the limit, then flagged."""
    mock_client = _mock_client()
    mock_client.get_disas.side_effect = httpx.ReadTimeout("always slow")
    service = SnapshotService(db_session, mock_client)

    events = []
    async for event in service.capture(account="test_sub"):
        events.append(event)

    report = events[-1]
    # DISA is non-critical, so the snapshot still completes with an isolated error.
    assert report.status == SnapshotStatus.COMPLETE
    assert "disas" in report.collection_errors
    assert mock_client.get_disas.call_count == _MAX_READ_ATTEMPTS


@pytest.mark.asyncio
async def test_capture_does_not_retry_non_timeout(db_session):
    """Only timeouts are retried; other errors surface on the first attempt."""
    mock_client = _mock_client()
    mock_client.get_disas.side_effect = RuntimeError("boom")
    service = SnapshotService(db_session, mock_client)

    events = []
    async for event in service.capture(account="test_sub"):
        events.append(event)

    report = events[-1]
    assert report.status == SnapshotStatus.COMPLETE
    assert "disas" in report.collection_errors
    assert mock_client.get_disas.call_count == 1


@pytest.mark.asyncio
async def test_capture_retries_critical_section_then_fails(db_session):
    """Critical reads retry too; exhausting all of them still marks FAILED."""
    mock_client = _mock_client()
    # All three critical sections time out on every attempt.
    mock_client.get_dids_info.side_effect = httpx.ReadTimeout("slow")
    mock_client.get_sub_accounts.side_effect = httpx.ReadTimeout("slow")
    mock_client.get_registration_status.side_effect = httpx.ReadTimeout("slow")
    service = SnapshotService(db_session, mock_client)

    events = []
    async for event in service.capture(account="test_sub"):
        events.append(event)

    report = events[-1]
    assert report.status == SnapshotStatus.FAILED
    # Each critical read was retried to the limit before giving up.
    assert mock_client.get_dids_info.call_count == _MAX_READ_ATTEMPTS
    assert mock_client.get_sub_accounts.call_count == _MAX_READ_ATTEMPTS
    assert mock_client.get_registration_status.call_count == _MAX_READ_ATTEMPTS


@pytest.mark.asyncio
async def test_resolve_sub_account_retries_time_conditions_on_timeout(db_session):
    """The tc: sub-account resolution retries getTimeConditions on timeout."""
    mock_client = _mock_client()
    mock_client.get_time_conditions.side_effect = [
        httpx.ReadTimeout("slow"),
        VoipMsTimeConditionsResponse(
            status="success",
            timecondition=[
                VoipMsTimeCondition(
                    timecondition="10",
                    routing_match="account:resolved_sub",
                    routing_nomatch="sys:disconnected",
                )
            ],
        ),
    ]
    service = SnapshotService(db_session, mock_client)
    did_info = VoipMsDIDsInfoResponse(
        status="success",
        dids=[VoipMsDIDInfo(did="5551234567", routing="tc:10")],
    )

    resolved = await service._resolve_sub_account(did_info, "5551234567")

    assert resolved == "resolved_sub"
    assert mock_client.get_time_conditions.call_count == 2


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

    service = SnapshotService(db_session, _mock_client())

    # No DID returns empty
    assert service.list_snapshots() == []

    # Filtering by DID returns only matching snapshots
    summaries = service.list_snapshots(did="5551111111")
    assert len(summaries) == 1
    assert summaries[0].did == "5551111111"


def test_get_report_found(db_session):
    row = DiagnosticSnapshot(
        did="5551234567",
        sub_account="test",
        status=SnapshotStatus.COMPLETE,
        snapshot_data={"did_config": {"did": "5551234567"}},
        raw_data={"getDIDsInfo": {"dids": [{"did": "5551234567"}]}},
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

    service = SnapshotService(db_session, _mock_client())
    report = service.get_report(row.id)
    assert report is not None
    assert report.did == "5551234567"
    assert len(report.anomalies) == 1
    assert report.anomalies[0].id == "test"
    assert isinstance(report.snapshot_data, SnapshotData)
    assert report.snapshot_data.did_config is not None
    assert "getDIDsInfo" in report.raw_data


def test_get_report_not_found(db_session):
    service = SnapshotService(db_session, _mock_client())
    assert service.get_report("nonexistent") is None
