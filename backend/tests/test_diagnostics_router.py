from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.clients.voipms import VoipMsError
from app.main import app
from app.models.diagnostics import (
    DiagnosticsResponse,
    RegistrationStatus,
    SipRegistration,
)

client = TestClient(app)


@pytest.fixture(autouse=True)
def _mock_get_client():
    with (
        patch("app.routers.diagnostics.get_voipms_client"),
        patch("app.routers.diagnostics.get_voipms_client_for_phone"),
    ):
        yield


def _ok_response() -> DiagnosticsResponse:
    return DiagnosticsResponse(
        sip_registrations=[
            SipRegistration(
                status=RegistrationStatus.REGISTERED,
                server_name="sip1.voip.ms",
                register_ip="192.168.1.5",
            ),
        ],
        checked_at=datetime.now(UTC),
    )


class TestGetDiagnosticsSuccess:
    @patch("app.routers.diagnostics.DiagnosticsService")
    def test_200_default(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.run_diagnostics = AsyncMock(return_value=_ok_response())
        mock_cls.return_value = mock_service

        response = client.get("/api/diagnostics")
        assert response.status_code == 200
        data = response.json()
        assert data["sip_registrations"][0]["status"] == "registered"

    @patch("app.routers.diagnostics.DiagnosticsService")
    def test_200_with_account_param(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.run_diagnostics = AsyncMock(return_value=_ok_response())
        mock_cls.return_value = mock_service

        response = client.get("/api/diagnostics", params={"account": "100000_VoIP"})
        assert response.status_code == 200
        mock_service.run_diagnostics.assert_awaited_once_with(
            account="100000_VoIP", did=None
        )


class TestGetDiagnosticsValidation:
    def test_empty_account_param(self):
        response = client.get("/api/diagnostics", params={"account": "  "})
        assert response.status_code == 400
        assert "empty" in response.json()["detail"].lower()


class TestGetDiagnosticsErrors:
    @patch("app.routers.diagnostics.DiagnosticsService")
    def test_502_on_voipms_error(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.run_diagnostics = AsyncMock(
            side_effect=VoipMsError(status="api_error")
        )
        mock_cls.return_value = mock_service

        response = client.get("/api/diagnostics")
        assert response.status_code == 502
        assert "Unable to retrieve diagnostics" in response.json()["detail"]

    @patch("app.routers.diagnostics.DiagnosticsService")
    def test_504_on_timeout(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.run_diagnostics = AsyncMock(
            side_effect=httpx.ReadTimeout("timed out")
        )
        mock_cls.return_value = mock_service

        response = client.get("/api/diagnostics")
        assert response.status_code == 504
        assert "timed out" in response.json()["detail"].lower()

    @patch("app.routers.diagnostics.DiagnosticsService")
    def test_502_on_connect_error(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.run_diagnostics = AsyncMock(
            side_effect=httpx.ConnectError("connection refused")
        )
        mock_cls.return_value = mock_service

        response = client.get("/api/diagnostics")
        assert response.status_code == 502
        assert "Unable to reach phone service" in response.json()["detail"]

    @patch("app.routers.diagnostics.DiagnosticsService")
    def test_service_closed_on_success(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.run_diagnostics = AsyncMock(return_value=_ok_response())
        mock_cls.return_value = mock_service

        client.get("/api/diagnostics")
        mock_service.close.assert_awaited_once()

    @patch("app.routers.diagnostics.DiagnosticsService")
    def test_service_closed_on_error(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.run_diagnostics = AsyncMock(
            side_effect=VoipMsError(status="api_error")
        )
        mock_cls.return_value = mock_service

        client.get("/api/diagnostics")
        mock_service.close.assert_awaited_once()
