import uuid
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.clients.voipms import VoipMsError
from app.db import get_session
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def mock_client():
    # WS1: the DID listing reconciles with phone ownership (adopts unclaimed
    # lines), so it needs a real session and the provider-account id.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    with (
        patch("app.routers.parental_controls.get_voipms_client") as mock,
        patch(
            "app.routers.parental_controls.get_voipms_provider_account_id",
            return_value=uuid.uuid4(),
        ),
    ):
        vc = AsyncMock()
        mock.return_value = vc
        yield vc


# --- GET /api/v1/account/dids ---


class TestListDIDs:
    def test_200(self, mock_client):
        did_obj = AsyncMock()
        did_obj.did = "5551234567"
        did_obj.description = "Home Phone"
        did_obj.routing = "account:100000_home"
        resp_obj = AsyncMock()
        resp_obj.dids = [did_obj]
        mock_client.get_dids_info = AsyncMock(return_value=resp_obj)

        resp = client.get("/api/v1/account/dids")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["did"] == "5551234567"
        assert data[0]["description"] == "Home Phone"

    def test_empty(self, mock_client):
        resp_obj = AsyncMock()
        resp_obj.dids = []
        mock_client.get_dids_info = AsyncMock(return_value=resp_obj)

        resp = client.get("/api/v1/account/dids")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_502_voipms_error(self, mock_client):
        mock_client.get_dids_info = AsyncMock(
            side_effect=VoipMsError("invalid_credentials")
        )

        resp = client.get("/api/v1/account/dids")
        assert resp.status_code == 502

    def test_504_timeout(self, mock_client):
        mock_client.get_dids_info = AsyncMock(
            side_effect=httpx.ReadTimeout("timed out")
        )

        resp = client.get("/api/v1/account/dids")
        assert resp.status_code == 504

    def test_client_closed(self, mock_client):
        resp_obj = AsyncMock()
        resp_obj.dids = []
        mock_client.get_dids_info = AsyncMock(return_value=resp_obj)

        client.get("/api/v1/account/dids")
        mock_client.close.assert_awaited_once()


# --- GET /api/v1/account/voicemails ---


class TestListVoicemails:
    def test_200(self, mock_client):
        vm = AsyncMock()
        vm.mailbox = "101"
        vm.name = "Kids VM"
        resp_obj = AsyncMock()
        resp_obj.voicemails = [vm]
        mock_client.get_voicemails = AsyncMock(return_value=resp_obj)

        resp = client.get("/api/v1/account/voicemails")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["mailbox"] == "101"
        assert data[0]["name"] == "Kids VM"

    def test_empty(self, mock_client):
        resp_obj = AsyncMock()
        resp_obj.voicemails = []
        mock_client.get_voicemails = AsyncMock(return_value=resp_obj)

        resp = client.get("/api/v1/account/voicemails")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_502_voipms_error(self, mock_client):
        mock_client.get_voicemails = AsyncMock(
            side_effect=VoipMsError("invalid_credentials")
        )

        resp = client.get("/api/v1/account/voicemails")
        assert resp.status_code == 502

    def test_client_closed(self, mock_client):
        resp_obj = AsyncMock()
        resp_obj.voicemails = []
        mock_client.get_voicemails = AsyncMock(return_value=resp_obj)

        client.get("/api/v1/account/voicemails")
        mock_client.close.assert_awaited_once()
