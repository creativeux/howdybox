from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.models.wizard import (
    AccountConnectionResponse,
    NoActiveSessionError,
    PhoneStatus,
    WizardCompleteResponse,
    WizardPath,
    WizardStatusResponse,
    WizardStep,
)

client = TestClient(app)

BASE = "/api/v1/wizard"


def _ok_status() -> WizardStatusResponse:
    return WizardStatusResponse(
        session_id="abc-123",
        path=WizardPath.FULL,
        current_step=WizardStep.WELCOME,
        phone_id=None,
        step_data={},
        account_connected=False,
        existing_phones=[],
    )


# --- POST /start ---


class TestStartWizard:
    @patch("app.routers.wizard.WizardService")
    def test_200(self, mock_cls):
        svc = AsyncMock()
        svc.start_wizard = AsyncMock(return_value=_ok_status())
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/start", json={"path": "full"})
        assert resp.status_code == 200
        assert resp.json()["path"] == "full"

    def test_400_invalid_path(self):
        resp = client.post(f"{BASE}/start", json={"path": "invalid"})
        assert resp.status_code == 422


# --- GET /status ---


class TestGetStatus:
    @patch("app.routers.wizard.WizardService")
    def test_200(self, mock_cls):
        svc = AsyncMock()
        svc.get_status = AsyncMock(return_value=_ok_status())
        mock_cls.return_value = svc

        resp = client.get(f"{BASE}/status")
        assert resp.status_code == 200

    @patch("app.routers.wizard.WizardService")
    def test_404_no_session(self, mock_cls):
        svc = AsyncMock()
        svc.get_status = AsyncMock(side_effect=NoActiveSessionError())
        mock_cls.return_value = svc

        resp = client.get(f"{BASE}/status")
        assert resp.status_code == 404


# --- POST /connect-account ---


class TestConnectAccount:
    @patch("app.routers.wizard.WizardService")
    def test_200(self, mock_cls):
        svc = AsyncMock()
        svc.connect_account = AsyncMock(
            return_value=AccountConnectionResponse(
                connected=True,
                balance="50.00",
                low_balance_warning=False,
                server_ip="1.2.3.4",
            )
        )
        mock_cls.return_value = svc

        resp = client.post(
            f"{BASE}/connect-account",
            json={
                "api_username": "user@example.com",
                "api_password": "pass123",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["connected"] is True


# --- POST /complete ---


class TestComplete:
    @patch("app.routers.wizard.WizardService")
    def test_200(self, mock_cls):
        svc = AsyncMock()
        svc.complete_wizard = AsyncMock(
            return_value=WizardCompleteResponse(
                phone_id="abc",
                did="3035551234",
                display_number="+1 (303) 555-1234",
                friendly_name="Kitchen",
                pop_server="denver.voip.ms",
                e911_configured=True,
                status=PhoneStatus.ACTIVE,
            )
        )
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/complete")
        assert resp.status_code == 200
        assert resp.json()["status"] == "active"

    @patch("app.routers.wizard.WizardService")
    def test_404_no_session(self, mock_cls):
        svc = AsyncMock()
        svc.complete_wizard = AsyncMock(side_effect=NoActiveSessionError())
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/complete")
        assert resp.status_code == 404


# --- GET /locations ---


class TestLocations:
    def test_400_invalid_country(self):
        resp = client.get(f"{BASE}/locations", params={"country": "MX"})
        assert resp.status_code == 422


# --- POST /skip-e911 ---


class TestSkipE911:
    def test_400_not_acknowledged(self):
        resp = client.post(
            f"{BASE}/skip-e911",
            json={"acknowledged": False},
        )
        assert resp.status_code == 400
        assert "acknowledge" in resp.json()["detail"]


# --- Service closed ---


class TestServiceClosed:
    @patch("app.routers.wizard.WizardService")
    def test_service_closed_after_request(self, mock_cls):
        svc = AsyncMock()
        svc.start_wizard = AsyncMock(return_value=_ok_status())
        mock_cls.return_value = svc

        client.post(f"{BASE}/start", json={"path": "full"})
        svc.close.assert_awaited_once()
