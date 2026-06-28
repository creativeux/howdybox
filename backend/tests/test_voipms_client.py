import httpx
import pytest

from app.clients.voipms import VoipMsClient, VoipMsError, cdr_datetime_to_utc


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


class TestCdrDatetimeToUtc:
    """VoIP.ms getCDR(timezone=0) is true UTC + the US-Eastern DST amount.

    Verified end-to-end against a controlled call (2026-06-28, EDT): a call
    placed at 18:02:59 UTC came back from timezone=0 as "2026-06-28 19:02:59".
    """

    def test_summer_edt_subtracts_one_hour(self):
        # EDT in effect -> timezone=0 is UTC+1, so subtract an hour.
        assert cdr_datetime_to_utc("2026-06-28 19:02:59") == "2026-06-28T18:02:59Z"

    def test_winter_est_is_identity(self):
        # EST in effect -> timezone=0 is already UTC, no shift.
        assert cdr_datetime_to_utc("2026-01-15 14:32:00") == "2026-01-15T14:32:00Z"

    def test_unparseable_passes_through_with_warning(self, caplog):
        with caplog.at_level("WARNING", logger="app.clients.voipms"):
            assert cdr_datetime_to_utc("not-a-date") == "not-a-date"
        assert "Unparseable CDR date" in caplog.text

    def test_dst_transition_boundary_is_binary(self):
        # US 2026 fall-back is Nov 1, 02:00 EDT -> 01:00 EST (= 06:00 UTC). The
        # DST component is binary, so the conversion flips exactly at that point:
        # before it the value is still over-added by 1h, after it it's identity.
        # (The ~1h just before fall-back is the documented worst-case error
        # window — a value that reads as post-transition no longer gets the -1h.)
        assert cdr_datetime_to_utc("2026-11-01 05:30:00") == "2026-11-01T04:30:00Z"
        assert cdr_datetime_to_utc("2026-11-01 06:30:00") == "2026-11-01T06:30:00Z"
