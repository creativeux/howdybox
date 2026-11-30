from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.clients.voipms import VoipMsError
from app.db import get_session
from app.main import app
from app.repositories.voipms.models.diagnostics import (
    VoipMsDIDInfo,
    VoipMsDIDsInfoResponse,
)
from tests.provider_fakes import patch_get_provider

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
    vc = AsyncMock()
    with patch_get_provider("app.routers.parental_controls.get_provider", vc):
        yield vc


# --- GET /api/v1/account/dids ---


class TestListDIDs:
    def test_200(self, mock_client):
        resp_obj = VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(
                    did="5551234567",
                    description="Home Phone",
                    routing="account:100000_home",
                    reseller_account="0",
                )
            ],
        )
        mock_client.get_dids_info = AsyncMock(return_value=resp_obj)

        resp = client.get("/api/v1/account/dids")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["did"] == "5551234567"
        assert data[0]["description"] == "Home Phone"

    def test_skips_numbers_assigned_to_a_reseller_client(self, mock_client):
        # Dedicated tenancy: a number assigned to a reseller client's
        # sub-account belongs to that client, so it is neither listed nor
        # adopted. Unassigned numbers ("0" or absent) are listed.
        resp_obj = VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(did="5551230001", reseller_account="0"),
                VoipMsDIDInfo(did="5551230002", reseller_account="100000_client"),
                VoipMsDIDInfo(did="5551230003"),
            ],
        )
        mock_client.get_dids_info = AsyncMock(return_value=resp_obj)

        resp = client.get("/api/v1/account/dids")
        assert resp.status_code == 200
        assert [d["did"] for d in resp.json()] == ["5551230001", "5551230003"]

    def test_empty(self, mock_client):
        resp_obj = VoipMsDIDsInfoResponse(status="success", dids=[])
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
        resp_obj = VoipMsDIDsInfoResponse(status="success", dids=[])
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
