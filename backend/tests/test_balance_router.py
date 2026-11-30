from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.balance import AccountBalance
from app.repositories.protocols import ProviderLookupError
from tests.provider_fakes import patch_get_provider

client = TestClient(app)


@pytest.fixture(autouse=True)
def _mock_get_client():
    with patch_get_provider("app.routers.balance.get_provider"):
        yield


def _balance() -> AccountBalance:
    return AccountBalance(
        current_balance="25.43",
        calls_in_progress=0,
        calls_total=150,
        time_played="05:30:00",
    )


@patch("app.routers.balance.BalanceService")
def test_200_returns_balance(mock_cls):
    service = AsyncMock()
    service.get_balance = AsyncMock(return_value=_balance())
    mock_cls.return_value = service

    response = client.get("/api/balance")
    assert response.status_code == 200
    assert response.json()["current_balance"] == "25.43"


@patch("app.routers.balance.BalanceService")
def test_504_on_timeout(mock_cls):
    service = AsyncMock()
    service.get_balance = AsyncMock(side_effect=ProviderLookupError("timeout"))
    mock_cls.return_value = service

    response = client.get("/api/balance")
    assert response.status_code == 504
    assert "timed out" in response.json()["detail"].lower()


@patch("app.routers.balance.BalanceService")
def test_502_on_unreachable(mock_cls):
    service = AsyncMock()
    service.get_balance = AsyncMock(side_effect=ProviderLookupError("unreachable"))
    mock_cls.return_value = service

    response = client.get("/api/balance")
    assert response.status_code == 502
    assert "Unable to reach phone service" in response.json()["detail"]


@patch("app.routers.balance.BalanceService")
def test_502_on_upstream(mock_cls):
    service = AsyncMock()
    service.get_balance = AsyncMock(side_effect=ProviderLookupError("upstream"))
    mock_cls.return_value = service

    response = client.get("/api/balance")
    assert response.status_code == 502
    assert "Unable to retrieve account balance" in response.json()["detail"]


@patch("app.routers.balance.BalanceService")
def test_500_on_unexpected(mock_cls):
    service = AsyncMock()
    service.get_balance = AsyncMock(side_effect=ValueError("bug"))
    mock_cls.return_value = service

    response = client.get("/api/balance")
    assert response.status_code == 500
    assert "unexpected error" in response.json()["detail"].lower()


@patch("app.routers.balance.BalanceService")
def test_service_closed_on_success(mock_cls):
    service = AsyncMock()
    service.get_balance = AsyncMock(return_value=_balance())
    mock_cls.return_value = service

    client.get("/api/balance")
    service.close.assert_awaited_once()


@patch("app.routers.balance.BalanceService")
def test_service_closed_on_error(mock_cls):
    service = AsyncMock()
    service.get_balance = AsyncMock(side_effect=ProviderLookupError("upstream"))
    mock_cls.return_value = service

    client.get("/api/balance")
    service.close.assert_awaited_once()
