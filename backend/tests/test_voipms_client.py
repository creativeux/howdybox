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


@pytest.mark.asyncio
async def test_http_error_does_not_leak_credentials(client, monkeypatch):
    # httpx embeds the full request URL (with api_username/api_password) in an
    # HTTPStatusError. The client must convert it to a credential-free
    # VoipMsError so the secret never reaches logs downstream.
    leaky_url = (
        "https://voip.ms/api/v1/rest.php"
        "?api_username=test@example.com&api_password=testpass&method=getBalance"
    )
    mock_response = httpx.Response(
        500,
        text="Internal Server Error",
        request=httpx.Request("GET", leaky_url),
    )

    async def mock_get(*args, **kwargs):
        return mock_response

    monkeypatch.setattr(client._http, "get", mock_get)

    with pytest.raises(VoipMsError) as exc_info:
        await client.get_balance()

    err = exc_info.value
    assert err.status == "http_error"
    assert "500" in err.message
    # The credentials must not appear anywhere in the raised exception.
    assert "testpass" not in str(err)
    assert "api_password" not in str(err)
    assert exc_info.value.__cause__ is None


@pytest.mark.asyncio
async def test_get_registration_status_success(client, monkeypatch):
    mock_response = httpx.Response(
        200,
        json={
            "status": "success",
            "registered": "yes",
            "registrations": [
                {
                    "server_name": "sip1.voip.ms",
                    "server_ip": "1.2.3.4",
                    "register_ip": "192.168.1.5",
                    "register_port": "5060",
                    "register_next": "2026-03-04 15:00:00",
                    "register_expiry": "120",
                }
            ],
        },
        request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
    )

    async def mock_get(*args, **kwargs):
        return mock_response

    monkeypatch.setattr(client._http, "get", mock_get)

    result = await client.get_registration_status("100000_VoIP")
    assert result.status == "success"
    assert result.registered == "yes"
    assert len(result.registrations) == 1
    assert result.registrations[0].server_name == "sip1.voip.ms"


@pytest.mark.asyncio
async def test_get_sub_accounts_success(client, monkeypatch):
    mock_response = httpx.Response(
        200,
        json={
            "status": "success",
            "accounts": [
                {
                    "id": "1",
                    "account": "100000_VoIP",
                    "username": "100000_VoIP",
                    "description": "HowdyBox Phone",
                    "protocol": "3",
                    "device_type": "ATA / IP Phone",
                }
            ],
        },
        request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
    )

    async def mock_get(*args, **kwargs):
        return mock_response

    monkeypatch.setattr(client._http, "get", mock_get)

    result = await client.get_sub_accounts("100000_VoIP")
    assert result.status == "success"
    assert len(result.accounts) == 1
    assert result.accounts[0].account == "100000_VoIP"


@pytest.mark.asyncio
async def test_get_dids_info_success(client, monkeypatch):
    mock_response = httpx.Response(
        200,
        json={
            "status": "success",
            "dids": [
                {
                    "did": "5551234567",
                    "routing": "account:100000_VoIP",
                    "description": "Main Number",
                }
            ],
        },
        request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
    )

    async def mock_get(*args, **kwargs):
        return mock_response

    monkeypatch.setattr(client._http, "get", mock_get)

    result = await client.get_dids_info("5551234567")
    assert result.status == "success"
    assert len(result.dids) == 1
    assert result.dids[0].did == "5551234567"
    assert result.dids[0].routing == "account:100000_VoIP"


@pytest.mark.asyncio
async def test_get_servers_info_success(client, monkeypatch):
    mock_response = httpx.Response(
        200,
        json={
            "status": "success",
            "servers": [
                {
                    "server_name": "Denver",
                    "server_shortname": "denver",
                    "server_hostname": "denver.voip.ms",
                    "server_ip": "1.2.3.4",
                    "server_country": "US",
                    "server_pop": "1",
                }
            ],
        },
        request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
    )

    async def mock_get(*args, **kwargs):
        return mock_response

    monkeypatch.setattr(client._http, "get", mock_get)

    result = await client.get_servers_info()
    assert result.status == "success"
    assert len(result.servers) == 1
    assert result.servers[0].server_hostname == "denver.voip.ms"
    assert result.servers[0].server_pop == "1"


@pytest.mark.asyncio
async def test_get_caller_id_filtering_scopes_by_did(client, monkeypatch):
    captured: dict[str, str] = {}

    async def mock_get(url, **kwargs):
        captured.update(kwargs.get("params", {}))
        return httpx.Response(
            200,
            json={"status": "success", "filtering": []},
            request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
        )

    monkeypatch.setattr(client._http, "get", mock_get)

    await client.get_caller_id_filtering(did="3035550101")
    assert captured["method"] == "getCallerIDFiltering"
    assert captured["did"] == "3035550101"
    assert "account" not in captured


@pytest.mark.asyncio
async def test_get_caller_id_filtering_no_filter_is_empty(client, monkeypatch):
    mock_response = httpx.Response(
        200,
        json={"status": "no_filter"},
        request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
    )

    async def mock_get(*args, **kwargs):
        return mock_response

    monkeypatch.setattr(client._http, "get", mock_get)

    result = await client.get_caller_id_filtering(did="3035550101")
    assert result.status == "no_filter"
    assert result.filtering == []


def _answer(client, monkeypatch, status):
    """Every request gets a VoIP.ms error answer with this status."""
    response = httpx.Response(
        200,
        json={"status": status},
        request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
    )

    async def mock_get(*args, **kwargs):
        return response

    monkeypatch.setattr(client._http, "get", mock_get)


@pytest.mark.asyncio
async def test_listing_the_numbers_of_a_client_with_none_is_empty(client, monkeypatch):
    _answer(client, monkeypatch, "no_did")
    result = await client.get_dids_info(client="100001")
    assert result.dids == []


@pytest.mark.asyncio
async def test_looking_up_a_number_that_is_not_there_still_says_so(client, monkeypatch):
    _answer(client, monkeypatch, "no_did")
    with pytest.raises(VoipMsError) as exc_info:
        await client.get_dids_info(did="3035550142")
    assert exc_info.value.status == "no_did"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["no_cdr", "no_subaccount"])
async def test_calls_of_a_client_with_no_lines_or_calls_are_empty(
    client, monkeypatch, status
):
    _answer(client, monkeypatch, status)
    result = await client.get_reseller_cdr(
        client="100001", date_from="2026-12-01", date_to="2026-12-07", timezone=0
    )
    assert result.cdr == []


@pytest.mark.asyncio
async def test_other_reseller_cdr_errors_still_raise(client, monkeypatch):
    _answer(client, monkeypatch, "invalid_client")
    with pytest.raises(VoipMsError):
        await client.get_reseller_cdr(
            client="100001", date_from="2026-12-01", date_to="2026-12-07", timezone=0
        )
