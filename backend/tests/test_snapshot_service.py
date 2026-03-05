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
    """Create a mock VoipMsClient that returns raw dicts from call()."""
    mock = AsyncMock()

    async def fake_call(method, **params):
        responses = {
            "getDIDsInfo": {
                "status": "success",
                "dids": [
                    {
                        "did": "5551234567",
                        "routing": "account:test_sub",
                        "pop": "1",
                        "failover_busy": "vm:1",
                        "failover_unreachable": "vm:1",
                        "failover_noanswer": "vm:1",
                    }
                ],
            },
            "getSubAccounts": {
                "status": "success",
                "accounts": [{"account": "test_sub"}],
            },
            "getRegistrationStatus": {
                "status": "success",
                "registered": "yes",
                "registrations": [
                    {
                        "server_name": "denver1.voip.ms",
                        "server_pop": "1",
                    }
                ],
            },
            "getServersInfo": {"status": "success", "servers": []},
            "getCDR": {"status": "no_cdr", "cdr": []},
            "getBalance": {
                "status": "success",
                "balance": {
                    "current_balance": "25.43",
                    "spent_total": 0,
                    "calls_total": 0,
                    "time_total": "",
                    "spent_today": 0,
                    "calls_today": 0,
                    "time_today": "",
                },
            },
            "getCallerIDFiltering": {"status": "no_filtering"},
            "getTimeConditions": {"status": "no_timecondition"},
            "getRingGroups": {"status": "no_ringgroup"},
            "getIVRs": {"status": "no_ivr"},
            "getForwardings": {"status": "no_forwarding"},
            "getVoicemails": {"status": "no_voicemail"},
            "getCallHuntings": {"status": "no_callhunting"},
            "getQueues": {"status": "no_queue"},
            "getDISAs": {"status": "no_disa"},
            "getSIPURIs": {"status": "no_sipuri"},
        }
        return responses[method]

    mock.call = AsyncMock(side_effect=fake_call)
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
    assert "did_config" in row.snapshot_data

    # Verify raw_data stores pre-Pydantic API responses
    assert "getDIDsInfo" in row.raw_data
    assert row.raw_data["getDIDsInfo"]["dids"][0]["did"] == "5551234567"


@pytest.mark.asyncio
async def test_capture_stores_raw_data_separately(db_session):
    """raw_data contains API method keys, snapshot_data contains processed."""
    service = SnapshotService(db_session)
    service._client = _mock_client()

    events = []
    async for event in service.capture(account="test_sub"):
        events.append(event)

    report = events[-1]
    # raw_data keys are API method names
    assert "getDIDsInfo" in report.raw_data
    assert "getBalance" in report.raw_data
    # snapshot_data keys are domain names
    assert "did_config" in report.snapshot_data
    assert "balance" in report.snapshot_data


@pytest.mark.asyncio
async def test_capture_marks_failed_on_error(db_session):
    service = SnapshotService(db_session)
    mock_client = _mock_client()
    mock_client.call.side_effect = RuntimeError("API down")
    service._client = mock_client

    # With return_exceptions=True, gather catches exceptions.
    # All results will be exceptions, leading to collection_errors.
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

    service = SnapshotService(db_session)
    report = service.get_report(row.id)
    assert report is not None
    assert report.did == "5551234567"
    assert len(report.anomalies) == 1
    assert report.anomalies[0].id == "test"
    assert "did_config" in report.snapshot_data
    assert "getDIDsInfo" in report.raw_data


def test_get_report_not_found(db_session):
    service = SnapshotService(db_session)
    assert service.get_report("nonexistent") is None
