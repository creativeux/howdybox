from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.db import get_session
from app.main import app
from app.models.wizard import (
    AccountConnectionResponse,
    AccountNotConnectedError,
    E911NotActivatableError,
    InvalidCredentialsError,
    IpNotWhitelistedError,
    NoActiveSessionError,
    PhoneStatus,
    SubAccountUsernameTakenError,
    WizardCompleteResponse,
    WizardNotCancellableError,
    WizardPath,
    WizardStatusResponse,
    WizardStep,
)
from app.repositories.protocols import ProviderLookupError
from tests.conftest import CSRF_HEADERS


@pytest.fixture(autouse=True)
def _override_session():
    app.dependency_overrides[get_session] = lambda: MagicMock()
    yield
    app.dependency_overrides.pop(get_session, None)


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
    @patch("app.dependencies.WizardService")
    def test_200(self, mock_cls):
        svc = AsyncMock()
        svc.start_wizard = AsyncMock(return_value=_ok_status())
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/start", json={"path": "full"}, headers=CSRF_HEADERS)
        assert resp.status_code == 200
        assert resp.json()["path"] == "full"

    def test_400_invalid_path(self):
        resp = client.post(
            f"{BASE}/start", json={"path": "invalid"}, headers=CSRF_HEADERS
        )
        assert resp.status_code == 422


# --- GET /status ---


class TestGetStatus:
    @patch("app.dependencies.WizardService")
    def test_200(self, mock_cls):
        svc = AsyncMock()
        svc.get_status = AsyncMock(return_value=_ok_status())
        mock_cls.return_value = svc

        resp = client.get(f"{BASE}/status")
        assert resp.status_code == 200

    @patch("app.dependencies.WizardService")
    def test_404_no_session(self, mock_cls):
        svc = AsyncMock()
        svc.get_status = AsyncMock(side_effect=NoActiveSessionError())
        mock_cls.return_value = svc

        resp = client.get(f"{BASE}/status")
        assert resp.status_code == 404


# --- POST /connect-account ---


class TestConnectAccount:
    @patch("app.dependencies.WizardService")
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
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        assert resp.json()["connected"] is True

    def _post_connect(self, mock_cls, error):
        svc = AsyncMock()
        svc.connect_account = AsyncMock(side_effect=error)
        mock_cls.return_value = svc
        return client.post(
            f"{BASE}/connect-account",
            json={"api_username": "u@example.com", "api_password": "p"},
            headers=CSRF_HEADERS,
        )

    @patch("app.dependencies.WizardService")
    def test_401_invalid_credentials(self, mock_cls):
        resp = self._post_connect(mock_cls, InvalidCredentialsError())
        assert resp.status_code == 401

    @patch("app.dependencies.WizardService")
    def test_502_ip_not_whitelisted(self, mock_cls):
        resp = self._post_connect(mock_cls, IpNotWhitelistedError())
        assert resp.status_code == 502
        assert "whitelisted" in resp.json()["detail"]

    @patch("app.dependencies.WizardService")
    def test_504_on_timeout(self, mock_cls):
        resp = self._post_connect(mock_cls, ProviderLookupError("timeout"))
        assert resp.status_code == 504

    @patch("app.dependencies.WizardService")
    def test_502_on_generic_provider_error(self, mock_cls):
        resp = self._post_connect(mock_cls, ProviderLookupError("upstream"))
        assert resp.status_code == 502

    @patch("app.dependencies.WizardService")
    def test_422_e911_not_activatable(self, mock_cls):
        # The context manager maps E911NotActivatableError → 422 regardless of
        # which provider call raised it.
        resp = self._post_connect(mock_cls, E911NotActivatableError())
        assert resp.status_code == 422

    @patch("app.dependencies.WizardService")
    def test_502_sub_account_username_exhausted(self, mock_cls):
        # An exhausted sub-account username retry surfaces as a generic 502.
        resp = self._post_connect(mock_cls, SubAccountUsernameTakenError())
        assert resp.status_code == 502


# --- POST /complete ---


class TestComplete:
    @patch("app.dependencies.WizardService")
    def test_200(self, mock_cls):
        svc = AsyncMock()
        svc.complete_wizard = AsyncMock(
            return_value=WizardCompleteResponse(
                phone_id="abc",
                did="3035551234",
                display_number="(303) 555-1234",
                friendly_name="Kitchen",
                pop_server="denver.voip.ms",
                e911_configured=True,
                status=PhoneStatus.ACTIVE,
            )
        )
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/complete", headers=CSRF_HEADERS)
        assert resp.status_code == 200
        assert resp.json()["status"] == "active"

    @patch("app.dependencies.WizardService")
    def test_404_no_session(self, mock_cls):
        svc = AsyncMock()
        svc.complete_wizard = AsyncMock(side_effect=NoActiveSessionError())
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/complete", headers=CSRF_HEADERS)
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
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 400
        assert "acknowledge" in resp.json()["detail"]


class TestConfigureE911Router:
    _BODY = {
        "full_name": "A B",
        "street_number": "1",
        "street_name": "Main St",
        "city": "Denver",
        "state": "CO",
        "zip_code": "80202",
        "email": "a@example.com",
        "address_type": "residential",
    }

    @pytest.mark.parametrize(
        ("error", "code", "words"),
        [
            ("E911SaveUnconfirmedError", 504, "won't be charged twice"),
            ("E911ProvisioningError", 502, "couldn't be saved"),
        ],
    )
    @patch("app.dependencies.WizardService")
    def test_save_failures(self, mock_cls, error, code, words):
        import app.models.wizard as wizard_models

        svc = AsyncMock()
        svc.configure_e911 = AsyncMock(side_effect=getattr(wizard_models, error)())
        mock_cls.return_value = svc

        resp = client.post(
            f"{BASE}/configure-e911", json=self._BODY, headers=CSRF_HEADERS
        )
        assert resp.status_code == code
        assert words in resp.json()["detail"]


# --- POST /cancel ---


class TestCancelWizard:
    @patch("app.dependencies.WizardService")
    def test_204(self, mock_cls):
        svc = AsyncMock()
        svc.cancel_wizard = AsyncMock(return_value=None)
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/cancel", headers=CSRF_HEADERS)
        assert resp.status_code == 204

    @patch("app.dependencies.WizardService")
    def test_404_no_session(self, mock_cls):
        svc = AsyncMock()
        svc.cancel_wizard = AsyncMock(side_effect=NoActiveSessionError())
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/cancel", headers=CSRF_HEADERS)
        assert resp.status_code == 404

    @patch("app.dependencies.WizardService")
    def test_409_not_cancellable(self, mock_cls):
        svc = AsyncMock()
        svc.cancel_wizard = AsyncMock(side_effect=WizardNotCancellableError())
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/cancel", headers=CSRF_HEADERS)
        assert resp.status_code == 409


# --- POST /connect-account/continue ---


class TestContinueAccountStep:
    @patch("app.dependencies.WizardService")
    def test_200(self, mock_cls):
        svc = AsyncMock()
        svc.continue_account_step = AsyncMock(return_value=_ok_status())
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/connect-account/continue", headers=CSRF_HEADERS)
        assert resp.status_code == 200

    @patch("app.dependencies.WizardService")
    def test_404_no_session(self, mock_cls):
        svc = AsyncMock()
        svc.continue_account_step = AsyncMock(side_effect=NoActiveSessionError())
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/connect-account/continue", headers=CSRF_HEADERS)
        assert resp.status_code == 404

    @patch("app.dependencies.WizardService")
    def test_401_not_connected(self, mock_cls):
        svc = AsyncMock()
        svc.continue_account_step = AsyncMock(side_effect=AccountNotConnectedError())
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/connect-account/continue", headers=CSRF_HEADERS)
        assert resp.status_code == 401


# --- Service closed ---


class TestServiceClosed:
    @patch("app.dependencies.WizardService")
    def test_service_closed_after_request(self, mock_cls):
        svc = AsyncMock()
        svc.start_wizard = AsyncMock(return_value=_ok_status())
        mock_cls.return_value = svc

        client.post(f"{BASE}/start", json={"path": "full"}, headers=CSRF_HEADERS)
        svc.close.assert_awaited_once()
