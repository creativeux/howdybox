from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.db import get_session
from app.main import app

client = TestClient(app)


def _mock_httpx(head_side_effect=None):
    """Return a patched httpx.AsyncClient context manager."""
    mock_http = AsyncMock()
    if head_side_effect:
        mock_http.head.side_effect = head_side_effect
    else:
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_http.head.return_value = mock_resp

    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_http)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)
    return mock_ctx


@patch("app.repositories.voipms.adapter.httpx.AsyncClient")
def test_health_returns_ok(mock_http_cls):
    mock_http_cls.return_value = _mock_httpx()

    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["voipms"] == "reachable"


@patch("app.repositories.voipms.adapter.httpx.AsyncClient")
def test_health_voipms_unavailable(mock_http_cls):
    mock_http_cls.return_value = _mock_httpx(
        head_side_effect=httpx.ReadTimeout("timeout")
    )

    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["voipms"] == "unavailable"


@patch("app.repositories.voipms.adapter.httpx.AsyncClient")
def test_health_database_unavailable(mock_http_cls):
    mock_http_cls.return_value = _mock_httpx()

    failing_session = MagicMock(spec=Session)
    failing_session.exec.side_effect = SQLAlchemyError("connection refused")

    app.dependency_overrides[get_session] = lambda: failing_session
    try:
        response = client.get("/api/health")
    finally:
        app.dependency_overrides.pop(get_session, None)

    assert response.status_code == 200
    data = response.json()
    assert data["database"] == "unavailable"
    # VoIP.ms half is healthy, proving the two checks are independent.
    assert data["voipms"] == "reachable"
