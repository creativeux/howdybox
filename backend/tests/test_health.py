from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.db import get_session
from app.main import app


def get_mock_session():
    session = MagicMock(spec=Session)
    session.exec.return_value = None
    yield session


app.dependency_overrides[get_session] = get_mock_session
client = TestClient(app)


@patch("app.routers.health.VoipMsClient")
def test_health_returns_ok(mock_client_cls):
    instance = MagicMock()
    instance.get_servers_info = AsyncMock(return_value=None)
    instance.close = AsyncMock()
    mock_client_cls.return_value = instance

    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["voipms"] == "connected"


@patch("app.routers.health.VoipMsClient")
def test_health_voipms_unavailable(mock_client_cls):
    instance = MagicMock()
    instance.get_servers_info = AsyncMock(side_effect=httpx.ReadTimeout("timeout"))
    instance.close = AsyncMock()
    mock_client_cls.return_value = instance

    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["voipms"] == "unavailable"
