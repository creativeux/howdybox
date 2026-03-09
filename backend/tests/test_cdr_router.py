from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.clients.voipms import VoipMsError
from app.main import app
from app.models.cdr import CallLogResponse, CallStats

client = TestClient(app)


@pytest.fixture(autouse=True)
def _mock_get_client():
    with (
        patch("app.routers.cdr.get_voipms_client"),
        patch("app.routers.cdr.get_voipms_client_for_phone"),
    ):
        yield


def _empty_response() -> CallLogResponse:
    return CallLogResponse(
        calls=[],
        total=0,
        stats=CallStats(
            total_calls=0,
            incoming_calls=0,
            outgoing_calls=0,
            missed_calls=0,
            total_talk_seconds=0,
            total_talk_display="0s",
            top_callers=[],
        ),
    )


class TestGetCallsValidation:
    def test_invalid_date_format(self):
        response = client.get("/api/calls", params={"date_from": "not-a-date"})
        assert response.status_code == 400
        assert "Invalid date format" in response.json()["detail"]

    def test_date_from_after_date_to(self):
        response = client.get(
            "/api/calls",
            params={"date_from": "2026-03-05", "date_to": "2026-03-01"},
        )
        assert response.status_code == 400
        assert "Start date must be before end date" in response.json()["detail"]

    def test_timezone_too_low(self):
        response = client.get("/api/calls", params={"timezone": -13})
        assert response.status_code == 400
        assert "Timezone offset" in response.json()["detail"]

    def test_timezone_too_high(self):
        response = client.get("/api/calls", params={"timezone": 14})
        assert response.status_code == 400
        assert "Timezone offset" in response.json()["detail"]

    def test_invalid_disposition(self):
        response = client.get("/api/calls", params={"disposition": "bogus"})
        assert response.status_code == 422


class TestGetCallsSuccess:
    @patch("app.routers.cdr.CDRService")
    def test_200_with_valid_params(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(return_value=_empty_response())
        mock_cls.return_value = mock_service

        response = client.get(
            "/api/calls",
            params={
                "date_from": "2026-03-01",
                "date_to": "2026-03-04",
                "timezone": -5,
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 0
        assert data["calls"] == []

    @patch("app.routers.cdr.CDRService")
    def test_200_with_defaults(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(return_value=_empty_response())
        mock_cls.return_value = mock_service

        response = client.get("/api/calls")
        assert response.status_code == 200


class TestGetCallsErrors:
    @patch("app.routers.cdr.CDRService")
    def test_502_on_voipms_error(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(
            side_effect=VoipMsError(status="api_error")
        )
        mock_cls.return_value = mock_service

        response = client.get(
            "/api/calls",
            params={"date_from": "2026-03-01", "date_to": "2026-03-04"},
        )
        assert response.status_code == 502
        assert "Unable to retrieve call history" in response.json()["detail"]

    @patch("app.routers.cdr.CDRService")
    def test_504_on_timeout(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(
            side_effect=httpx.ReadTimeout("timed out")
        )
        mock_cls.return_value = mock_service

        response = client.get(
            "/api/calls",
            params={"date_from": "2026-03-01", "date_to": "2026-03-04"},
        )
        assert response.status_code == 504
        assert "timed out" in response.json()["detail"].lower()

    @patch("app.routers.cdr.CDRService")
    def test_502_on_connect_error(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(
            side_effect=httpx.ConnectError("connection refused")
        )
        mock_cls.return_value = mock_service

        response = client.get(
            "/api/calls",
            params={"date_from": "2026-03-01", "date_to": "2026-03-04"},
        )
        assert response.status_code == 502
        assert "Unable to reach phone service" in response.json()["detail"]

    @patch("app.routers.cdr.CDRService")
    def test_service_closed_on_success(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(return_value=_empty_response())
        mock_cls.return_value = mock_service

        client.get("/api/calls")
        mock_service.close.assert_awaited_once()

    @patch("app.routers.cdr.CDRService")
    def test_service_closed_on_error(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(
            side_effect=VoipMsError(status="api_error")
        )
        mock_cls.return_value = mock_service

        client.get(
            "/api/calls",
            params={"date_from": "2026-03-01", "date_to": "2026-03-04"},
        )
        mock_service.close.assert_awaited_once()
