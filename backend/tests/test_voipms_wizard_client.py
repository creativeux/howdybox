import httpx
import pytest

from app.clients.voipms import VoipMsClient, VoipMsError


@pytest.fixture
def client():
    return VoipMsClient(username="test@example.com", password="testpass")


def _mock_response(json_data):
    return httpx.Response(
        200,
        json=json_data,
        request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
    )


def _mock_get(json_data):
    response = _mock_response(json_data)

    async def mock(*args, **kwargs):
        return response

    return mock


# --- get_ip (unauthenticated) ---


@pytest.mark.asyncio
async def test_get_ip_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "success", "ip": "174.132.203.114"}),
    )
    result = await client.get_ip()
    assert result.ip == "174.132.203.114"


# --- get_states / get_provinces ---


@pytest.mark.asyncio
async def test_get_states_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "states": [
                    {"state": "CO", "description": "COLORADO"},
                    {"state": "CA", "description": "CALIFORNIA"},
                ],
            }
        ),
    )
    result = await client.get_states()
    assert len(result.states) == 2
    assert result.states[0].state == "CO"


@pytest.mark.asyncio
async def test_get_provinces_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "provinces": [
                    {"province": "ON", "description": "ONTARIO"},
                ],
            }
        ),
    )
    result = await client.get_provinces()
    assert len(result.provinces) == 1
    assert result.provinces[0].province == "ON"


# --- get_rate_centers ---


@pytest.mark.asyncio
async def test_get_rate_centers_usa(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "ratecenters": [
                    {"ratecenter": "DENVER", "available": "yes"},
                ],
            }
        ),
    )
    result = await client.get_rate_centers_usa("CO")
    assert result.ratecenters[0].ratecenter == "DENVER"


@pytest.mark.asyncio
async def test_get_rate_centers_can(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "ratecenters": [
                    {"ratecenter": "TORONTO", "available": "yes"},
                ],
            }
        ),
    )
    result = await client.get_rate_centers_can("ON")
    assert result.ratecenters[0].ratecenter == "TORONTO"


# --- get_dids ---


@pytest.mark.asyncio
async def test_get_dids_usa(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "dids": [
                    {
                        "did": "3035551234",
                        "ratecenter": "DENVER",
                        "state": "CO",
                        "perminute_monthly": "0.85",
                        "perminute_minute": "0.009",
                        "perminute_setup": "0.00",
                        "flat_monthly": "4.25",
                        "flat_minute": "0.00",
                        "flat_setup": "0.00",
                        "sms": "yes",
                    }
                ],
            }
        ),
    )
    result = await client.get_dids_usa("CO", ratecenter="DENVER")
    assert len(result.dids) == 1
    assert result.dids[0].did == "3035551234"
    assert result.dids[0].perminute_monthly == "0.85"


@pytest.mark.asyncio
async def test_get_dids_can(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "dids": [
                    {
                        "did": "4165551234",
                        "ratecenter": "TORONTO",
                        "province": "ON",
                        "perminute_monthly": "0.85",
                        "perminute_minute": "0.009",
                        "perminute_setup": "0.00",
                        "flat_monthly": "4.25",
                        "flat_minute": "0.00",
                        "flat_setup": "0.00",
                        "sms": "no",
                    }
                ],
            }
        ),
    )
    result = await client.get_dids_can("ON")
    assert result.dids[0].sms == "no"


# --- order_did ---


@pytest.mark.asyncio
async def test_order_did_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "did": "3035551234",
                "order_id": "12345",
            }
        ),
    )
    result = await client.order_did(
        did="3035551234",
        routing="none:",
        pop="denver",
        dialtime=60,
        cnam=0,
        billing_type=1,
    )
    assert result.did == "3035551234"
    assert result.order_id == "12345"


@pytest.mark.asyncio
async def test_order_did_not_available(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "did_not_available", "message": ""}),
    )
    with pytest.raises(VoipMsError) as exc_info:
        await client.order_did(
            did="3035551234",
            routing="none:",
            pop="denver",
            dialtime=60,
            cnam=0,
            billing_type=1,
        )
    assert exc_info.value.status == "did_not_available"


# --- create_sub_account ---


@pytest.mark.asyncio
async def test_create_sub_account_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "id": "999",
                "account": "123456_kids-phone",
            }
        ),
    )
    result = await client.create_sub_account(
        username="kids-phone",
        protocol="3",
        auth_type="1",
        password="secret123",
        device_type="1",
        lock_international="1",
        international_route="1",
        music_on_hold="default",
        allowed_codecs="ulaw;g729",
        dtmf_mode="auto",
        nat="route",
    )
    assert result.id == "999"
    assert result.account == "123456_kids-phone"


# --- e911 ---


@pytest.mark.asyncio
async def test_e911_validate_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "success"}),
    )
    result = await client.e911_validate(
        did="3035551234",
        street_number="123",
        street_name="Main St",
    )
    assert result.status == "success"


@pytest.mark.asyncio
async def test_e911_provision_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "success"}),
    )
    result = await client.e911_provision(did="3035551234")
    assert result.status == "success"


@pytest.mark.asyncio
async def test_e911_info_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "success"}),
    )
    result = await client.e911_info(did="3035551234")
    assert result.status == "success"


# --- Error handling ---


@pytest.mark.asyncio
async def test_api_error_raises_voipms_error(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "invalid_credentials", "message": "Bad creds"}),
    )
    with pytest.raises(VoipMsError) as exc_info:
        await client.get_states()
    assert exc_info.value.status == "invalid_credentials"
