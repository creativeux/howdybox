import uuid
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.clients.voipms import VoipMsError
from app.db import get_session
from app.dependencies import get_current_account_id, get_current_user_id
from app.main import app
from app.models.snapshot import (
    DiagnosticSnapshot,
    SnapshotStatus,
)
from tests.provider_fakes import patch_get_provider


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite://",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


TEST_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000099")
TEST_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000088")


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_ID
    app.dependency_overrides[get_current_account_id] = lambda: TEST_ACCOUNT_ID
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _mock_get_client():
    with patch_get_provider("app.routers.diagnostics.get_provider"):
        yield


def _seed_snapshot(session, **kwargs):
    defaults = {
        "did": "5551234567",
        "sub_account": "test_sub",
        "status": SnapshotStatus.COMPLETE,
        "snapshot_data": {"did_config": {"did": "5551234567"}},
        "raw_data": {"getDIDsInfo": {"dids": [{"did": "5551234567"}]}},
        "anomaly_flags": [],
        "collection_errors": {},
        "account_id": TEST_ACCOUNT_ID,
        "user_id": TEST_USER_ID,
    }
    defaults.update(kwargs)
    row = DiagnosticSnapshot(**defaults)
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


class TestListSnapshots:
    def test_empty(self, client):
        resp = client.get("/api/diagnostics/snapshots?did=5551234567")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_no_did_returns_empty(self, client, db_session):
        _seed_snapshot(db_session)
        resp = client.get("/api/diagnostics/snapshots")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_returns_summaries(self, client, db_session):
        _seed_snapshot(db_session)
        _seed_snapshot(db_session, did="5559999999")
        resp = client.get("/api/diagnostics/snapshots?did=5551234567")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["did"] == "5551234567"
        assert "anomaly_count" in data[0]


class TestGetSnapshot:
    def test_found(self, client, db_session):
        row = _seed_snapshot(
            db_session,
            anomaly_flags=[
                {
                    "id": "test",
                    "section": "Test",
                    "severity": "warning",
                    "title": "Test Flag",
                    "detail": "detail",
                }
            ],
        )
        resp = client.get(f"/api/diagnostics/snapshots/{row.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["did"] == "5551234567"
        assert len(data["anomalies"]) == 1

    def test_not_found(self, client):
        fake_id = uuid.uuid4()
        resp = client.get(f"/api/diagnostics/snapshots/{fake_id}")
        assert resp.status_code == 404


class TestCaptureSnapshot:
    def test_empty_account_rejected(self, client):
        resp = client.get(
            "/api/diagnostics/snapshot",
            params={"account": "  "},
        )
        assert resp.status_code == 400

    @patch("app.repositories.voipms.snapshot_source.SnapshotService")
    def test_sse_streams_events(self, mock_cls, client):
        from app.models.snapshot import (
            SnapshotPhase,
            SnapshotProgress,
            SnapshotReport,
            SnapshotStatus,
        )

        progress = SnapshotProgress(
            phase=SnapshotPhase.DID_CONFIG,
            message="Collecting...",
            phase_number=1,
            total_phases=4,
        )
        report = SnapshotReport(
            id="test-id",
            created_at="2026-03-05T00:00:00",
            status=SnapshotStatus.COMPLETE,
            did="5551234567",
            sub_account="test",
            snapshot_data={},
            raw_data={},
            anomalies=[],
            collection_errors={},
        )

        async def fake_capture(account=None, did=None, user_id=None, account_id=None):
            yield progress
            yield report

        mock_service = AsyncMock()
        mock_service.capture = fake_capture
        mock_cls.return_value = mock_service

        resp = client.get("/api/diagnostics/snapshot")
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]

        body = resp.text
        assert "event: progress" in body
        assert "event: complete" in body
        assert "5551234567" in body

    @patch("app.repositories.voipms.snapshot_source.SnapshotService")
    def test_sse_voipms_error(self, mock_cls, client):
        async def failing_capture(
            account=None,
            did=None,
            user_id=None,
            account_id=None,
        ):
            raise VoipMsError("invalid_credentials")
            yield  # noqa: RUF028 – makes this an async generator

        mock_service = AsyncMock()
        mock_service.capture = failing_capture
        mock_cls.return_value = mock_service

        resp = client.get("/api/diagnostics/snapshot")
        assert resp.status_code == 200
        body = resp.text
        assert "event: error" in body
        assert "Phone service returned an error" in body
        mock_service.close.assert_awaited_once()

    @patch("app.repositories.voipms.snapshot_source.SnapshotService")
    def test_sse_timeout_error(self, mock_cls, client):
        async def failing_capture(
            account=None,
            did=None,
            user_id=None,
            account_id=None,
        ):
            raise httpx.ReadTimeout("timed out")
            yield  # noqa: RUF028

        mock_service = AsyncMock()
        mock_service.capture = failing_capture
        mock_cls.return_value = mock_service

        resp = client.get("/api/diagnostics/snapshot")
        body = resp.text
        assert "event: error" in body
        assert "Phone service timed out" in body
        mock_service.close.assert_awaited_once()

    @patch("app.repositories.voipms.snapshot_source.SnapshotService")
    def test_sse_indeterminate_timeout_reports_timeout(self, mock_cls, client):
        from app.clients.voipms import IndeterminateReason, VoipMsIndeterminateError

        async def failing_capture(
            account=None,
            did=None,
            user_id=None,
            account_id=None,
        ):
            raise VoipMsIndeterminateError(
                IndeterminateReason.TIMEOUT, status="timeout", message=""
            )
            yield  # noqa: RUF028

        mock_service = AsyncMock()
        mock_service.capture = failing_capture
        mock_cls.return_value = mock_service

        body = client.get("/api/diagnostics/snapshot").text
        assert "Phone service timed out" in body

    @patch("app.repositories.voipms.snapshot_source.SnapshotService")
    def test_sse_connection_lost_reports_unreachable(self, mock_cls, client):
        # WS7: a dropped connection after send is indeterminate for writes,
        # but the read-side message stays the network one.
        from app.clients.voipms import IndeterminateReason, VoipMsIndeterminateError

        async def failing_capture(
            account=None,
            did=None,
            user_id=None,
            account_id=None,
        ):
            raise VoipMsIndeterminateError(
                IndeterminateReason.CONNECTION_LOST,
                status="connection_lost",
                message="",
            )
            yield  # noqa: RUF028

        mock_service = AsyncMock()
        mock_service.capture = failing_capture
        mock_cls.return_value = mock_service

        body = client.get("/api/diagnostics/snapshot").text
        assert "Unable to reach phone service" in body

    @patch("app.repositories.voipms.snapshot_source.SnapshotService")
    def test_sse_http_error(self, mock_cls, client):
        async def failing_capture(
            account=None,
            did=None,
            user_id=None,
            account_id=None,
        ):
            raise httpx.ConnectError("connection refused")
            yield  # noqa: RUF028

        mock_service = AsyncMock()
        mock_service.capture = failing_capture
        mock_cls.return_value = mock_service

        resp = client.get("/api/diagnostics/snapshot")
        body = resp.text
        assert "event: error" in body
        assert "Unable to reach phone service" in body
        mock_service.close.assert_awaited_once()

    @patch("app.repositories.voipms.snapshot_source.SnapshotService")
    def test_sse_unexpected_error(self, mock_cls, client):
        async def failing_capture(
            account=None,
            did=None,
            user_id=None,
            account_id=None,
        ):
            raise RuntimeError("something broke")
            yield  # noqa: RUF028

        mock_service = AsyncMock()
        mock_service.capture = failing_capture
        mock_cls.return_value = mock_service

        resp = client.get("/api/diagnostics/snapshot")
        body = resp.text
        assert "event: error" in body
        assert "Unable to complete diagnostic" in body
        mock_service.close.assert_awaited_once()
