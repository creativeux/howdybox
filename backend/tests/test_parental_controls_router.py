from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.parental_controls import (
    AfterHoursAction,
    AlreadyDisabledError,
    AlreadyEnabledError,
    ContactListResponse,
    ContactResponse,
    ControlsStatusResponse,
    DuplicateContactError,
    MultipleVoicemailsError,
    NotConfiguredError,
    ScheduleResponse,
    VoicemailOption,
)
from app.repositories.protocols import ProviderLookupError
from tests.conftest import CSRF_HEADERS
from tests.provider_fakes import patch_get_provider

client = TestClient(app)

DID = "5551234567"
BASE = f"/api/v1/phones/{DID}"


@pytest.fixture(autouse=True)
def _mock_get_client():
    with patch_get_provider("app.routers.parental_controls.get_provider"):
        yield


def _ok_status() -> ControlsStatusResponse:
    return ControlsStatusResponse(
        did=DID,
        enabled=True,
        lock_international=True,
        voicemail_id="101",
        after_hours_action="voicemail",
        allow_all_callers=False,
        timezone="America/New_York",
        contacts=[],
        schedules=[],
    )


def _ok_contact() -> ContactResponse:
    return ContactResponse(
        id="abc-123",
        phone_number="5559876543",
        display_name="Grandma",
        emergency=False,
        created_at="2026-03-05T00:00:00",
    )


def _ok_contacts() -> ContactListResponse:
    return ContactListResponse(contacts=[_ok_contact()], total=1)


def _ok_schedules() -> list[ScheduleResponse]:
    return [
        ScheduleResponse(
            schedule_type="weekday",
            active_start="08:00",
            active_end="20:00",
        )
    ]


def _mock_service():
    return AsyncMock()


# --- GET /controls ---


class TestGetControls:
    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_200(self, mock_cls):
        svc = _mock_service()
        svc.get_status = AsyncMock(return_value=_ok_status())
        mock_cls.return_value = svc

        resp = client.get(f"{BASE}/controls")
        assert resp.status_code == 200
        assert resp.json()["did"] == DID
        assert resp.json()["enabled"] is True

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_404_not_configured(self, mock_cls):
        svc = _mock_service()
        svc.get_status = AsyncMock(side_effect=NotConfiguredError(DID))
        mock_cls.return_value = svc

        resp = client.get(f"{BASE}/controls")
        assert resp.status_code == 404

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_service_closed(self, mock_cls):
        svc = _mock_service()
        svc.get_status = AsyncMock(return_value=_ok_status())
        mock_cls.return_value = svc

        client.get(f"{BASE}/controls")
        svc.close.assert_awaited_once()


# --- POST /controls/enable ---


class TestEnableControls:
    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_200(self, mock_cls):
        svc = _mock_service()
        svc.enable_controls = AsyncMock(return_value=_ok_status())
        mock_cls.return_value = svc

        resp = client.post(
            f"{BASE}/controls/enable",
            json={
                "voicemail_id": "101",
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        assert resp.json()["enabled"] is True

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_passes_the_timezone_through(self, mock_cls):
        svc = _mock_service()
        svc.enable_controls = AsyncMock(return_value=_ok_status())
        mock_cls.return_value = svc

        client.post(
            f"{BASE}/controls/enable",
            json={"timezone": "America/Denver"},
            headers=CSRF_HEADERS,
        )

        assert svc.enable_controls.call_args.kwargs["timezone"] == "America/Denver"

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_409_already_enabled(self, mock_cls):
        svc = _mock_service()
        svc.enable_controls = AsyncMock(side_effect=AlreadyEnabledError())
        mock_cls.return_value = svc

        resp = client.post(
            f"{BASE}/controls/enable",
            json={},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 409

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_400_multiple_voicemails(self, mock_cls):
        svc = _mock_service()
        svc.enable_controls = AsyncMock(
            side_effect=MultipleVoicemailsError(
                [
                    VoicemailOption(mailbox="101", name="VM1"),
                    VoicemailOption(mailbox="102", name="VM2"),
                ]
            )
        )
        mock_cls.return_value = svc

        resp = client.post(
            f"{BASE}/controls/enable",
            json={},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 400
        assert "voicemails" in resp.json()["detail"]

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_502_voipms_error(self, mock_cls):
        svc = _mock_service()
        svc.enable_controls = AsyncMock(side_effect=ProviderLookupError("upstream"))
        mock_cls.return_value = svc

        resp = client.post(
            f"{BASE}/controls/enable",
            json={},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 502

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_504_timeout(self, mock_cls):
        svc = _mock_service()
        svc.enable_controls = AsyncMock(side_effect=ProviderLookupError("timeout"))
        mock_cls.return_value = svc

        resp = client.post(
            f"{BASE}/controls/enable",
            json={},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 504

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_502_connect_error(self, mock_cls):
        svc = _mock_service()
        svc.enable_controls = AsyncMock(side_effect=ProviderLookupError("unreachable"))
        mock_cls.return_value = svc

        resp = client.post(
            f"{BASE}/controls/enable",
            json={},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 502


# --- POST /controls/disable ---


class TestDisableControls:
    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_200(self, mock_cls):
        svc = _mock_service()
        status = _ok_status()
        status.enabled = False
        svc.disable_controls = AsyncMock(return_value=status)
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/controls/disable", headers=CSRF_HEADERS)
        assert resp.status_code == 200
        assert resp.json()["enabled"] is False

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_404_not_configured(self, mock_cls):
        svc = _mock_service()
        svc.disable_controls = AsyncMock(side_effect=NotConfiguredError(DID))
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/controls/disable", headers=CSRF_HEADERS)
        assert resp.status_code == 404

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_409_already_disabled(self, mock_cls):
        svc = _mock_service()
        svc.disable_controls = AsyncMock(side_effect=AlreadyDisabledError())
        mock_cls.return_value = svc

        resp = client.post(f"{BASE}/controls/disable", headers=CSRF_HEADERS)
        assert resp.status_code == 409


# --- GET /contacts ---


class TestGetContacts:
    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_200(self, mock_cls):
        svc = _mock_service()
        svc.get_contacts = AsyncMock(return_value=_ok_contacts())
        mock_cls.return_value = svc

        resp = client.get(f"{BASE}/contacts")
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_404_not_configured(self, mock_cls):
        svc = _mock_service()
        svc.get_contacts = AsyncMock(side_effect=NotConfiguredError(DID))
        mock_cls.return_value = svc

        resp = client.get(f"{BASE}/contacts")
        assert resp.status_code == 404


# --- POST /contacts ---


class TestAddContact:
    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_201(self, mock_cls):
        svc = _mock_service()
        svc.add_contact = AsyncMock(return_value=_ok_contact())
        mock_cls.return_value = svc

        resp = client.post(
            f"{BASE}/contacts",
            json={
                "phone_number": "5559876543",
                "display_name": "Grandma",
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 201
        assert resp.json()["display_name"] == "Grandma"

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_409_duplicate(self, mock_cls):
        svc = _mock_service()
        svc.add_contact = AsyncMock(side_effect=DuplicateContactError())
        mock_cls.return_value = svc

        resp = client.post(
            f"{BASE}/contacts",
            json={
                "phone_number": "5559876543",
                "display_name": "Grandma",
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 409

    def test_422_empty_phone(self):
        resp = client.post(
            f"{BASE}/contacts",
            json={
                "phone_number": "",
                "display_name": "Grandma",
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 422

    def test_422_whitespace_phone(self):
        resp = client.post(
            f"{BASE}/contacts",
            json={
                "phone_number": "   ",
                "display_name": "Grandma",
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 422

    def test_422_long_display_name(self):
        resp = client.post(
            f"{BASE}/contacts",
            json={
                "phone_number": "5559876543",
                "display_name": "x" * 101,
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 422

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_502_voipms_error(self, mock_cls):
        svc = _mock_service()
        svc.add_contact = AsyncMock(side_effect=ProviderLookupError("upstream"))
        mock_cls.return_value = svc

        resp = client.post(
            f"{BASE}/contacts",
            json={
                "phone_number": "5559876543",
                "display_name": "Grandma",
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 502


# --- DELETE /contacts/{contact_id} ---


class TestDeleteContact:
    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_204(self, mock_cls):
        svc = _mock_service()
        svc.remove_contact = AsyncMock()
        mock_cls.return_value = svc

        resp = client.delete(f"{BASE}/contacts/abc-123", headers=CSRF_HEADERS)
        assert resp.status_code == 204

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_404_not_found(self, mock_cls):
        svc = _mock_service()
        svc.remove_contact = AsyncMock(side_effect=ValueError("Contact not found"))
        mock_cls.return_value = svc

        resp = client.delete(f"{BASE}/contacts/abc-123", headers=CSRF_HEADERS)
        assert resp.status_code == 404

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_service_closed_on_error(self, mock_cls):
        svc = _mock_service()
        svc.remove_contact = AsyncMock(side_effect=ProviderLookupError("upstream"))
        mock_cls.return_value = svc

        client.delete(f"{BASE}/contacts/abc-123", headers=CSRF_HEADERS)
        svc.close.assert_awaited_once()


# --- PUT /schedule ---


class TestSetSchedule:
    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_200(self, mock_cls):
        svc = _mock_service()
        svc.set_schedules = AsyncMock(return_value=_ok_schedules())
        mock_cls.return_value = svc

        resp = client.put(
            f"{BASE}/schedule",
            json={
                "schedules": [
                    {
                        "schedule_type": "weekday",
                        "active_start": "08:00",
                        "active_end": "20:00",
                    }
                ]
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_400_too_many_schedules(self):
        resp = client.put(
            f"{BASE}/schedule",
            json={
                "schedules": [
                    {
                        "schedule_type": "weekday",
                        "active_start": "08:00",
                        "active_end": "20:00",
                    },
                    {
                        "schedule_type": "weekend",
                        "active_start": "09:00",
                        "active_end": "21:00",
                    },
                    {
                        "schedule_type": "weekday",
                        "active_start": "10:00",
                        "active_end": "22:00",
                    },
                ]
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 400

    def test_422_start_after_end(self):
        resp = client.put(
            f"{BASE}/schedule",
            json={
                "schedules": [
                    {
                        "schedule_type": "weekday",
                        "active_start": "20:00",
                        "active_end": "08:00",
                    }
                ]
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 422

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_502_voipms_error(self, mock_cls):
        svc = _mock_service()
        svc.set_schedules = AsyncMock(side_effect=ProviderLookupError("upstream"))
        mock_cls.return_value = svc

        resp = client.put(
            f"{BASE}/schedule",
            json={
                "schedules": [
                    {
                        "schedule_type": "weekday",
                        "active_start": "08:00",
                        "active_end": "20:00",
                    }
                ]
            },
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 502


# --- DELETE /schedule ---


class TestDeleteSchedule:
    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_204(self, mock_cls):
        svc = _mock_service()
        svc.remove_schedules = AsyncMock()
        mock_cls.return_value = svc

        resp = client.delete(f"{BASE}/schedule", headers=CSRF_HEADERS)
        assert resp.status_code == 204

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_404_not_configured(self, mock_cls):
        svc = _mock_service()
        svc.remove_schedules = AsyncMock(side_effect=NotConfiguredError(DID))
        mock_cls.return_value = svc

        resp = client.delete(f"{BASE}/schedule", headers=CSRF_HEADERS)
        assert resp.status_code == 404

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_service_closed(self, mock_cls):
        svc = _mock_service()
        svc.remove_schedules = AsyncMock()
        mock_cls.return_value = svc

        client.delete(f"{BASE}/schedule", headers=CSRF_HEADERS)
        svc.close.assert_awaited_once()


# --- PUT /controls/after-hours ---


class TestSetAfterHoursAction:
    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_200(self, mock_cls):
        svc = _mock_service()
        status = _ok_status()
        status.after_hours_action = AfterHoursAction.BUSY
        svc.set_after_hours_action = AsyncMock(return_value=status)
        mock_cls.return_value = svc

        resp = client.put(
            f"{BASE}/controls/after-hours",
            json={"after_hours_action": "busy"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        assert resp.json()["after_hours_action"] == "busy"

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_404_not_configured(self, mock_cls):
        svc = _mock_service()
        svc.set_after_hours_action = AsyncMock(side_effect=NotConfiguredError(DID))
        mock_cls.return_value = svc

        resp = client.put(
            f"{BASE}/controls/after-hours",
            json={"after_hours_action": "busy"},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 404


# --- PUT /controls/allow-all ---


class TestSetAllowAllCallers:
    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_200(self, mock_cls):
        svc = _mock_service()
        status = _ok_status()
        status.allow_all_callers = True
        svc.set_allow_all_callers = AsyncMock(return_value=status)
        mock_cls.return_value = svc

        resp = client.put(
            f"{BASE}/controls/allow-all",
            json={"allow_all_callers": True},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 200
        assert resp.json()["allow_all_callers"] is True

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_404_not_configured(self, mock_cls):
        svc = _mock_service()
        svc.set_allow_all_callers = AsyncMock(side_effect=NotConfiguredError(DID))
        mock_cls.return_value = svc

        resp = client.put(
            f"{BASE}/controls/allow-all",
            json={"allow_all_callers": True},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 404

    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_502_voipms_error(self, mock_cls):
        svc = _mock_service()
        svc.set_allow_all_callers = AsyncMock(
            side_effect=ProviderLookupError("upstream")
        )
        mock_cls.return_value = svc

        resp = client.put(
            f"{BASE}/controls/allow-all",
            json={"allow_all_callers": True},
            headers=CSRF_HEADERS,
        )
        assert resp.status_code == 502


class TestHoursTheCarrierCannotTake:
    """Turning controls back on, or switching who can call, rebuilds the
    hours; hours the carrier cannot take answer 400 with the reason, not 500."""

    @pytest.mark.parametrize(
        ("method", "path", "body", "service_method"),
        [
            ("post", "/controls/enable", {}, "enable_controls"),
            (
                "put",
                "/controls/allow-all",
                {"allow_all_callers": True},
                "set_allow_all_callers",
            ),
        ],
    )
    @patch("app.routers.parental_controls.ParentalControlsService")
    def test_400_with_the_reason(self, mock_cls, method, path, body, service_method):
        from app.services.parental_controls import ScheduleWrapsMidnightError

        svc = _mock_service()
        setattr(
            svc, service_method, AsyncMock(side_effect=ScheduleWrapsMidnightError())
        )
        mock_cls.return_value = svc

        resp = getattr(client, method)(f"{BASE}{path}", json=body, headers=CSRF_HEADERS)

        assert resp.status_code == 400
        assert "earlier end time" in resp.json()["detail"]
