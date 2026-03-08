from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.db import get_session
from app.main import app
from app.models.wizard import AccountNotConnectedError


def get_mock_session():
    session = MagicMock(spec=Session)
    session.exec.return_value = None
    yield session


app.dependency_overrides[get_session] = get_mock_session
client = TestClient(app)


def test_account_not_connected_returns_403():
    """AccountNotConnectedError from get_voipms_client should return 403."""
    with patch(
        "app.routers.balance.get_voipms_client",
        side_effect=AccountNotConnectedError(),
    ):
        resp = client.get("/api/balance")
    assert resp.status_code == 403
    assert "not connected" in resp.json()["detail"].lower()
