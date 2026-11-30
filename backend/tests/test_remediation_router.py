from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.remediation import RegistrationIntervalStatus, RemediationResult
from app.repositories.protocols import ProviderLookupError
from tests.conftest import CSRF_HEADERS

client = TestClient(app)


@pytest.fixture(autouse=True)
def _mock_get_client():
    with (
        patch("app.routers.diagnostics.get_voipms_client"),
        patch("app.routers.diagnostics.get_voipms_client_for_phone"),
    ):
        yield


_SUCCESS_RESULT = RemediationResult(
    action="fix_registration_interval",
    success=True,
    previous_value="3600",
    new_value="120",
    detail="Registration interval updated from 3600s to 120s",
)


_NEEDS_FIX_STATUS = RegistrationIntervalStatus(
    current_value="3600",
    needs_fix=True,
)

_OK_STATUS = RegistrationIntervalStatus(
    current_value="120",
    needs_fix=False,
)


class TestCheckRegistrationIntervalEndpoint:
    @patch("app.routers.diagnostics.RemediationService")
    def test_200_needs_fix(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.check_registration_interval = AsyncMock(
            return_value=_NEEDS_FIX_STATUS
        )
        mock_cls.return_value = mock_service

        response = client.get("/api/diagnostics/remediate/registration-interval/status")

        assert response.status_code == 200
        body = response.json()
        assert body["current_value"] == "3600"
        assert body["needs_fix"] is True
        mock_service.close.assert_awaited_once()

    @patch("app.routers.diagnostics.RemediationService")
    def test_200_no_fix_needed(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.check_registration_interval = AsyncMock(return_value=_OK_STATUS)
        mock_cls.return_value = mock_service

        response = client.get("/api/diagnostics/remediate/registration-interval/status")

        assert response.status_code == 200
        body = response.json()
        assert body["current_value"] == "120"
        assert body["needs_fix"] is False

    @patch("app.routers.diagnostics.RemediationService")
    def test_502_on_upstream_error(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.check_registration_interval = AsyncMock(
            side_effect=ProviderLookupError("upstream")
        )
        mock_cls.return_value = mock_service

        response = client.get("/api/diagnostics/remediate/registration-interval/status")

        assert response.status_code == 502
        mock_service.close.assert_awaited_once()


class TestFixRegistrationIntervalEndpoint:
    @patch("app.routers.diagnostics.RemediationService")
    def test_200_on_success(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.fix_registration_interval = AsyncMock(return_value=_SUCCESS_RESULT)
        mock_cls.return_value = mock_service

        response = client.post(
            "/api/diagnostics/remediate/registration-interval",
            headers=CSRF_HEADERS,
        )

        assert response.status_code == 200
        body = response.json()
        assert body["action"] == "fix_registration_interval"
        assert body["success"] is True
        assert body["previous_value"] == "3600"
        assert body["new_value"] == "120"
        mock_service.close.assert_awaited_once()

    # WS1: a request-supplied sub-account must be owned; this test's premise is
    # an owned one, so the ownership check is stubbed to pass.
    @patch("app.routers.diagnostics.require_owned_sub_account")
    @patch("app.routers.diagnostics.RemediationService")
    def test_passes_account_param(self, mock_cls, _owned):
        mock_service = AsyncMock()
        mock_service.fix_registration_interval = AsyncMock(return_value=_SUCCESS_RESULT)
        mock_cls.return_value = mock_service

        response = client.post(
            "/api/diagnostics/remediate/registration-interval",
            params={"account": "my_sub"},
            headers=CSRF_HEADERS,
        )

        assert response.status_code == 200
        mock_service.fix_registration_interval.assert_awaited_once_with(
            sub_account="my_sub"
        )

    def test_400_on_empty_account(self):
        response = client.post(
            "/api/diagnostics/remediate/registration-interval",
            params={"account": "  "},
            headers=CSRF_HEADERS,
        )
        assert response.status_code == 400
        assert "empty" in response.json()["detail"]

    @patch("app.routers.diagnostics.RemediationService")
    def test_502_on_upstream_error(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.fix_registration_interval = AsyncMock(
            side_effect=ProviderLookupError("upstream")
        )
        mock_cls.return_value = mock_service

        response = client.post(
            "/api/diagnostics/remediate/registration-interval",
            headers=CSRF_HEADERS,
        )

        assert response.status_code == 502
        assert "Unable to update" in response.json()["detail"]
        mock_service.close.assert_awaited_once()

    @patch("app.routers.diagnostics.RemediationService")
    def test_504_on_timeout(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.fix_registration_interval = AsyncMock(
            side_effect=ProviderLookupError("timeout")
        )
        mock_cls.return_value = mock_service

        response = client.post(
            "/api/diagnostics/remediate/registration-interval",
            headers=CSRF_HEADERS,
        )

        assert response.status_code == 504
        assert "timed out" in response.json()["detail"].lower()
        mock_service.close.assert_awaited_once()

    @patch("app.routers.diagnostics.RemediationService")
    def test_404_on_missing_sub_account(self, mock_cls):
        mock_service = AsyncMock()
        mock_service.fix_registration_interval = AsyncMock(
            side_effect=ValueError("Sub-account 'missing' not found")
        )
        mock_cls.return_value = mock_service

        response = client.post(
            "/api/diagnostics/remediate/registration-interval",
            headers=CSRF_HEADERS,
        )

        assert response.status_code == 404
        assert "not found" in response.json()["detail"]
        mock_service.close.assert_awaited_once()
