from unittest.mock import MagicMock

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


def test_health_returns_ok():
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
