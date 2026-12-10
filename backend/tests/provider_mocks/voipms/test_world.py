"""The VoIP.ms mock keeps the real API's semantics.

The isolation suites are only as strong as this mock: one that silently
accepted a write against an object that does not exist would let a test pass
while the real provider would reject the call. Every check runs through the
real ``VoipMsClient``, served by the mock in-process.
"""

import pytest

from app.clients.voipms import VoipMsError
from app.devtools.provider_mocks import Credentials, ProviderRequest
from app.devtools.provider_mocks.engine import MockEngine
from app.devtools.provider_mocks.outcome import StatusError
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK
from app.devtools.provider_mocks.voipms.testing import voipms_client
from app.devtools.provider_mocks.voipms.world import Did, VoipMsWorld

ROUTING = {
    "name": "HBwd_3035551234",
    "routing_match": "account:100000_kid",
    "routing_nomatch": "sys:busy",
    "starthour": "7",
    "startminute": "0",
    "endhour": "20",
    "endminute": "0",
    "weekdaystart": "1",
    "weekdayend": "5",
}


@pytest.fixture
def world() -> VoipMsWorld:
    return VoipMsWorld(known_clients={"c1"})


async def test_set_time_condition_with_id_updates_in_place(world):
    client = voipms_client(world)
    created = await client.set_time_condition(**ROUTING)

    await client.set_time_condition(
        **{**ROUTING, "endhour": "21"}, timecondition=created.timecondition
    )

    assert [tc.timecondition for tc in world.time_conditions] == [created.timecondition]
    assert world.time_conditions[0].endhour == "21"


async def test_set_time_condition_unknown_id_is_rejected(world):
    with pytest.raises(VoipMsError) as info:
        await voipms_client(world).set_time_condition(**ROUTING, timecondition="999")
    assert info.value.status == "invalid_timecondition"
    assert world.time_conditions == []


async def test_ordering_a_number_already_in_the_account_is_not_available(world):
    world.dids.append(Did(did="3035551234", routing="account:100000_other"))

    with pytest.raises(VoipMsError) as info:
        await voipms_client(world).order_did(
            did="3035551234",
            routing="account:100000_kid",
            pop="5",
            dialtime=60,
            cnam=0,
            billing_type=1,
        )
    assert info.value.status == "did_not_available"
    assert len(world.dids) == 1


@pytest.mark.parametrize(
    ("method", "kwargs", "status"),
    [
        ("del_caller_id_filtering", {"filtering": "1"}, "invalid_filtering"),
        ("del_sub_account", {"id": "1"}, "invalid_id"),
        (
            "set_did_routing",
            {"did": "3035550000", "routing": "sys:busy"},
            "invalid_did",
        ),
    ],
)
async def test_writes_to_unknown_identifiers_fail(world, method, kwargs, status):
    with pytest.raises(VoipMsError) as info:
        await getattr(voipms_client(world), method)(**kwargs)
    assert info.value.status == status


async def test_unknown_client_is_rejected_and_time_conditions_ignore_scope(world):
    client = voipms_client(world)
    with pytest.raises(VoipMsError) as info:
        await client.get_dids_info(client="nope")
    assert info.value.status == "invalid_client"

    await client.set_time_condition(**ROUTING)
    # No client filter exists for time conditions: the whole account, always.
    resp = await client.get_time_conditions()
    assert len(resp.timeconditions) == 1


async def test_secrets_never_reach_the_call_log(world):
    client = voipms_client(world, password="hunter2-secret")
    await client.create_voicemail(digits="101", name="HB", password="1234")
    await client.create_sub_account(
        username="kid",
        protocol="3",
        auth_type="1",
        password="line-secret",
        device_type="2",
        lock_international="1",
        international_route="1",
        music_on_hold="default",
        allowed_codecs="ulaw",
        dtmf_mode="auto",
        nat="yes",
    )
    logged = repr(world.call_log.entries)
    for secret in ("hunter2-secret", "1234", "line-secret", "api_username"):
        assert secret not in logged
    assert world.methods() == ["createVoicemail", "createSubAccount"]


async def test_unknown_method_and_missing_credentials(world):
    engine = MockEngine(VOIPMS_MOCK, world)
    creds = Credentials("u", "p")
    assert await engine.handle(ProviderRequest("getBalance", {}, None)) == (
        StatusError("missing_credentials", "Missing API credentials")
    )
    assert await engine.handle(ProviderRequest("getNothing", {}, creds)) == (
        StatusError("invalid_method", "Invalid method")
    )
    assert await engine.handle(ProviderRequest("", {}, creds)) == (
        StatusError("missing_method", "Missing method")
    )
