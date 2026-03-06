from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from app.clients.voipms import VoipMsError
from app.main import app

client = TestClient(app)


def _mock_client():
    return AsyncMock()


# --- GET /api/v1/account/dids ---


class TestListDIDs:
    @patch("app.routers.parental_controls.VoipMsClient")
    def test_200(self, mock_cls):
        vc = _mock_client()
        did_obj = AsyncMock()
        did_obj.did = "5551234567"
        did_obj.description = "Home Phone"
        resp_obj = AsyncMock()
        resp_obj.dids = [did_obj]
        vc.get_dids_info = AsyncMock(return_value=resp_obj)
        mock_cls.return_value = vc

        resp = client.get("/api/v1/account/dids")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["did"] == "5551234567"
        assert data[0]["description"] == "Home Phone"

    @patch("app.routers.parental_controls.VoipMsClient")
    def test_empty(self, mock_cls):
        vc = _mock_client()
        resp_obj = AsyncMock()
        resp_obj.dids = []
        vc.get_dids_info = AsyncMock(return_value=resp_obj)
        mock_cls.return_value = vc

        resp = client.get("/api/v1/account/dids")
        assert resp.status_code == 200
        assert resp.json() == []

    @patch("app.routers.parental_controls.VoipMsClient")
    def test_502_voipms_error(self, mock_cls):
        vc = _mock_client()
        vc.get_dids_info = AsyncMock(side_effect=VoipMsError("invalid_credentials"))
        mock_cls.return_value = vc

        resp = client.get("/api/v1/account/dids")
        assert resp.status_code == 502

    @patch("app.routers.parental_controls.VoipMsClient")
    def test_504_timeout(self, mock_cls):
        vc = _mock_client()
        vc.get_dids_info = AsyncMock(side_effect=httpx.ReadTimeout("timed out"))
        mock_cls.return_value = vc

        resp = client.get("/api/v1/account/dids")
        assert resp.status_code == 504

    @patch("app.routers.parental_controls.VoipMsClient")
    def test_client_closed(self, mock_cls):
        vc = _mock_client()
        resp_obj = AsyncMock()
        resp_obj.dids = []
        vc.get_dids_info = AsyncMock(return_value=resp_obj)
        mock_cls.return_value = vc

        client.get("/api/v1/account/dids")
        vc.close.assert_awaited_once()


# --- GET /api/v1/account/voicemails ---


class TestListVoicemails:
    @patch("app.routers.parental_controls.VoipMsClient")
    def test_200(self, mock_cls):
        vc = _mock_client()
        vm = AsyncMock()
        vm.mailbox = "101"
        vm.name = "Kids VM"
        resp_obj = AsyncMock()
        resp_obj.voicemails = [vm]
        vc.get_voicemails = AsyncMock(return_value=resp_obj)
        mock_cls.return_value = vc

        resp = client.get("/api/v1/account/voicemails")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["mailbox"] == "101"
        assert data[0]["name"] == "Kids VM"

    @patch("app.routers.parental_controls.VoipMsClient")
    def test_empty(self, mock_cls):
        vc = _mock_client()
        resp_obj = AsyncMock()
        resp_obj.voicemails = []
        vc.get_voicemails = AsyncMock(return_value=resp_obj)
        mock_cls.return_value = vc

        resp = client.get("/api/v1/account/voicemails")
        assert resp.status_code == 200
        assert resp.json() == []

    @patch("app.routers.parental_controls.VoipMsClient")
    def test_502_voipms_error(self, mock_cls):
        vc = _mock_client()
        vc.get_voicemails = AsyncMock(side_effect=VoipMsError("invalid_credentials"))
        mock_cls.return_value = vc

        resp = client.get("/api/v1/account/voicemails")
        assert resp.status_code == 502

    @patch("app.routers.parental_controls.VoipMsClient")
    def test_client_closed(self, mock_cls):
        vc = _mock_client()
        resp_obj = AsyncMock()
        resp_obj.voicemails = []
        vc.get_voicemails = AsyncMock(return_value=resp_obj)
        mock_cls.return_value = vc

        client.get("/api/v1/account/voicemails")
        vc.close.assert_awaited_once()
