from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.cdr import CallLogResponse, CallStats
from app.repositories.protocols import CallLookupError
from tests.provider_fakes import patch_get_provider

client = TestClient(app)


@pytest.fixture(autouse=True)
def _mock_get_client():
    with patch_get_provider("app.routers.cdr.get_provider"):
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

    def test_invalid_disposition(self):
        response = client.get("/api/calls", params={"disposition": "bogus"})
        assert response.status_code == 422

    def test_unknown_timezone(self):
        response = client.get("/api/calls", params={"timezone": "Mars/Olympus"})
        assert response.status_code == 400
        assert response.json()["detail"] == "Invalid timezone"


class TestGetCallsSuccess:
    @patch("app.routers.cdr.CDRService")
    def test_timezone_is_passed_to_the_service(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(return_value=_empty_response())
        mock_cls.return_value = mock_service

        response = client.get(
            "/api/calls",
            params={
                "date_from": "2026-12-01",
                "date_to": "2026-12-01",
                "timezone": "America/Denver",
            },
        )
        assert response.status_code == 200
        kwargs = mock_service.get_call_log.call_args.kwargs
        assert kwargs["timezone"] == "America/Denver"
        assert kwargs["date_from"] == "2026-12-01"

    @patch("app.routers.cdr.CDRService")
    def test_timezone_is_optional(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(return_value=_empty_response())
        mock_cls.return_value = mock_service

        response = client.get("/api/calls", params={"date_from": "2026-12-01"})
        assert response.status_code == 200
        assert mock_service.get_call_log.call_args.kwargs["timezone"] is None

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
    def test_502_on_upstream_error(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(side_effect=CallLookupError("upstream"))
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
        mock_service.get_call_log = AsyncMock(side_effect=CallLookupError("timeout"))
        mock_cls.return_value = mock_service

        response = client.get(
            "/api/calls",
            params={"date_from": "2026-03-01", "date_to": "2026-03-04"},
        )
        assert response.status_code == 504
        assert "timed out" in response.json()["detail"].lower()

    @patch("app.routers.cdr.CDRService")
    def test_502_on_unreachable(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(
            side_effect=CallLookupError("unreachable")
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
        mock_service.get_call_log = AsyncMock(side_effect=CallLookupError("upstream"))
        mock_cls.return_value = mock_service

        client.get(
            "/api/calls",
            params={"date_from": "2026-03-01", "date_to": "2026-03-04"},
        )
        mock_service.close.assert_awaited_once()


class TestContactNameWiring:
    @pytest.fixture(autouse=True)
    def _no_recorded_line(self):
        # The router asks for the line setup recorded; the client here has no
        # database behind it.
        with patch("app.routers.cdr.PhoneSettingsService") as phones:
            phones.return_value.known_line.return_value = None
            self.phones = phones
            yield

    @patch("app.routers.cdr.ContactDirectoryService")
    @patch("app.routers.cdr.CDRService")
    def test_the_recorded_line_is_passed_on(self, mock_cls, mock_directory_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(return_value=_empty_response())
        mock_cls.return_value = mock_service
        mock_directory_cls.return_value.contact_name_map.return_value = {}
        self.phones.return_value.known_line.return_value = "100000_kitchen"

        response = client.get("/api/calls", params={"did": "5551234567"})

        assert response.status_code == 200
        self.phones.return_value.known_line.assert_called_once_with("5551234567")
        _, kwargs = mock_service.get_call_log.call_args
        assert kwargs["line"] == "100000_kitchen"

    @patch("app.routers.cdr.ContactDirectoryService")
    @patch("app.routers.cdr.CDRService")
    def test_contact_name_map_passed_when_did_present(self, mock_cls, mock_repo_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(return_value=_empty_response())
        mock_cls.return_value = mock_service
        mock_repo_cls.return_value.contact_name_map.return_value = {
            "5559876543": "Grandma"
        }

        response = client.get("/api/calls", params={"did": "5551234567"})

        assert response.status_code == 200
        mock_repo_cls.return_value.contact_name_map.assert_called_once_with(
            "5551234567"
        )
        _, kwargs = mock_service.get_call_log.call_args
        assert kwargs["contact_names"] == {"5559876543": "Grandma"}

    @pytest.mark.parametrize("enforced", [True, False])
    @patch("app.routers.cdr.ContactDirectoryService")
    @patch("app.routers.cdr.CDRService")
    def test_whether_the_list_is_enforced_is_passed_on(
        self, mock_cls, mock_directory_cls, enforced
    ):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(return_value=_empty_response())
        mock_cls.return_value = mock_service
        directory = mock_directory_cls.return_value
        directory.contact_name_map.return_value = {}
        directory.caller_list_enforced.return_value = enforced

        response = client.get("/api/calls", params={"did": "5551234567"})

        assert response.status_code == 200
        directory.caller_list_enforced.assert_called_once_with("5551234567")
        _, kwargs = mock_service.get_call_log.call_args
        assert kwargs["caller_list_enforced"] is enforced

    @patch("app.routers.cdr.ContactDirectoryService")
    @patch("app.routers.cdr.CDRService")
    def test_no_contact_lookup_without_did(self, mock_cls, mock_repo_cls):
        mock_service = AsyncMock()
        mock_service.get_call_log = AsyncMock(return_value=_empty_response())
        mock_cls.return_value = mock_service

        response = client.get("/api/calls")

        assert response.status_code == 200
        mock_repo_cls.assert_not_called()
        _, kwargs = mock_service.get_call_log.call_args
        assert kwargs["contact_names"] == {}
        assert kwargs["caller_list_enforced"] is False
