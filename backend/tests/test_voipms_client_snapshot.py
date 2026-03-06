import httpx
import pytest

from app.clients.voipms import VoipMsClient, VoipMsError


@pytest.fixture
def client():
    return VoipMsClient(username="test@example.com", password="testpass")


def _mock_response(data):
    return httpx.Response(
        200,
        json=data,
        request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
    )


def _mock_get(data):
    response = _mock_response(data)

    async def _get(*args, **kwargs):
        return response

    return _get


# --- get_balance_advanced ---


@pytest.mark.asyncio
async def test_get_balance_advanced_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "balance": {
                    "current_balance": "25.43",
                    "spent_total": "12.50",
                    "calls_total": 42,
                    "time_total": "01:23:45",
                    "spent_today": "1.20",
                    "calls_today": 3,
                    "time_today": "00:05:12",
                },
            }
        ),
    )
    result = await client.get_balance_advanced()
    assert result.status == "success"
    assert result.balance.current_balance == "25.43"
    assert result.balance.calls_today == 3


# --- get_caller_id_filtering ---


@pytest.mark.asyncio
async def test_get_caller_id_filtering_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "filtering": [
                    {
                        "filtering": "1",
                        "callerid": "5551234567",
                        "routing": "sys:busy",
                    }
                ],
            }
        ),
    )
    result = await client.get_caller_id_filtering("100000_VoIP")
    assert result.status == "success"
    assert len(result.filtering) == 1


@pytest.mark.asyncio
async def test_get_caller_id_filtering_none(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "no_filtering"}),
    )
    result = await client.get_caller_id_filtering("100000_VoIP")
    assert result.status == "no_filtering"
    assert result.filtering == []


@pytest.mark.asyncio
async def test_get_caller_id_filtering_no_filter(client, monkeypatch):
    """VoIP.ms sometimes returns 'no_filter' instead of 'no_filtering'."""
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "no_filter"}),
    )
    result = await client.get_caller_id_filtering("100000_VoIP")
    assert result.status == "no_filter"
    assert result.filtering == []


# --- get_time_conditions ---


@pytest.mark.asyncio
async def test_get_time_conditions_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "timeconditions": [{"timecondition": "1", "name": "Business Hours"}],
            }
        ),
    )
    result = await client.get_time_conditions("100000_VoIP")
    assert len(result.timeconditions) == 1


@pytest.mark.asyncio
async def test_get_time_conditions_none(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "no_timecondition"}),
    )
    result = await client.get_time_conditions("100000_VoIP")
    assert result.timeconditions == []


# --- get_voicemails ---


@pytest.mark.asyncio
async def test_get_voicemails_success(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get(
            {
                "status": "success",
                "voicemails": [{"mailbox": "1", "name": "Main VM"}],
            }
        ),
    )
    result = await client.get_voicemails()
    assert len(result.voicemails) == 1


@pytest.mark.asyncio
async def test_get_voicemails_none(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "no_voicemail"}),
    )
    result = await client.get_voicemails()
    assert result.voicemails == []


# --- get_ring_groups ---


@pytest.mark.asyncio
async def test_get_ring_groups_none(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "no_ringgroup"}),
    )
    result = await client.get_ring_groups()
    assert result.ring_groups == []


# --- get_ivrs ---


@pytest.mark.asyncio
async def test_get_ivrs_none(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "no_ivr"}),
    )
    result = await client.get_ivrs()
    assert result.ivrs == []


# --- get_forwardings ---


@pytest.mark.asyncio
async def test_get_forwardings_none(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "no_forwarding"}),
    )
    result = await client.get_forwardings()
    assert result.forwardings == []


# --- generic list methods ---


@pytest.mark.asyncio
async def test_get_call_huntings_none(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "no_callhunting"}),
    )
    result = await client.get_call_huntings()
    assert result.callhuntings == []


@pytest.mark.asyncio
async def test_get_queues_none(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "no_queue"}),
    )
    result = await client.get_queues()
    assert result.queues == []


@pytest.mark.asyncio
async def test_get_disas_none(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "no_disa"}),
    )
    result = await client.get_disas()
    assert result.disas == []


@pytest.mark.asyncio
async def test_get_sip_uris_none(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "no_sipuri"}),
    )
    result = await client.get_sip_uris()
    assert result.sipuris == []


# --- get_servers_info with server_pop ---


@pytest.mark.asyncio
async def test_get_servers_info_with_pop(client, monkeypatch):
    captured_params = {}

    async def mock_get(*args, **kwargs):
        captured_params.update(kwargs.get("params", {}))
        return _mock_response(
            {
                "status": "success",
                "servers": [
                    {
                        "server_name": "Denver",
                        "server_pop": "88",
                        "server_recommended": "Yes",
                    }
                ],
            }
        )

    monkeypatch.setattr(client._http, "get", mock_get)
    result = await client.get_servers_info(server_pop="88")
    assert result.servers[0].server_pop == "88"
    assert captured_params.get("server_pop") == "88"


# --- error propagation ---


@pytest.mark.asyncio
async def test_unknown_error_propagates(client, monkeypatch):
    monkeypatch.setattr(
        client._http,
        "get",
        _mock_get({"status": "internal_error", "message": "Something broke"}),
    )
    with pytest.raises(VoipMsError) as exc_info:
        await client.get_voicemails()
    assert exc_info.value.status == "internal_error"
