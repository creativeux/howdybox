import httpx
import pytest

from app.clients.voipms import VoipMsClient, VoipMsError


@pytest.fixture
def client():
    return VoipMsClient(username="test@example.com", password="testpass")


@pytest.mark.asyncio
async def test_get_balance_success(client, monkeypatch):
    mock_response = httpx.Response(
        200,
        json={
            "status": "success",
            "balance": {
                "current_balance": "25.43",
                "calls_in_progress": "0",
                "calls_total": "12",
                "time_played": "01:23:45",
            },
        },
        request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
    )

    async def mock_get(*args, **kwargs):
        return mock_response

    monkeypatch.setattr(client._http, "get", mock_get)

    result = await client.get_balance()
    assert result.status == "success"
    assert result.balance["current_balance"] == "25.43"


@pytest.mark.asyncio
async def test_get_balance_error(client, monkeypatch):
    mock_response = httpx.Response(
        200,
        json={"status": "invalid_credentials", "message": "Bad credentials"},
        request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
    )

    async def mock_get(*args, **kwargs):
        return mock_response

    monkeypatch.setattr(client._http, "get", mock_get)

    with pytest.raises(VoipMsError) as exc_info:
        await client.get_balance()
    assert "invalid_credentials" in str(exc_info.value)
