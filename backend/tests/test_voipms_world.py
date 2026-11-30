"""The shared-account fake (``voipms_world``) keeps the real API's semantics.

The isolation suites are only as strong as this fake: a fake that silently
accepts a write against an object that does not exist would let a test pass
while the real provider would reject the call.
"""

import pytest

from app.clients.voipms import VoipMsError
from tests.voipms_world import Did, FakeVoipMs, VoipMsWorld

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


@pytest.mark.asyncio
async def test_set_time_condition_with_id_updates_in_place(world):
    fake = FakeVoipMs(world)
    created = await fake.set_time_condition(**ROUTING)

    await fake.set_time_condition(
        **{**ROUTING, "endhour": "21"}, timecondition=created.timecondition
    )

    assert [tc.timecondition for tc in world.time_conditions] == [created.timecondition]
    assert world.time_conditions[0].endhour == "21"


@pytest.mark.asyncio
async def test_set_time_condition_unknown_id_is_rejected(world):
    with pytest.raises(VoipMsError) as info:
        await FakeVoipMs(world).set_time_condition(**ROUTING, timecondition="999")
    assert info.value.status == "invalid_timecondition"
    assert world.time_conditions == []


@pytest.mark.asyncio
async def test_ordering_a_number_already_in_the_account_is_not_available(world):
    world.dids.append(Did(did="3035551234", routing="account:100000_other"))

    with pytest.raises(VoipMsError) as info:
        await FakeVoipMs(world).order_did(
            did="3035551234",
            routing="account:100000_kid",
            pop="5",
            dialtime=60,
            cnam=0,
            billing_type=1,
        )
    assert info.value.status == "did_not_available"
    assert len(world.dids) == 1


@pytest.mark.asyncio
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
        await getattr(FakeVoipMs(world), method)(**kwargs)
    assert info.value.status == status


@pytest.mark.asyncio
async def test_unknown_client_is_rejected_and_time_conditions_ignore_scope(world):
    fake = FakeVoipMs(world)
    with pytest.raises(VoipMsError) as info:
        await fake.get_dids_info(client="nope")
    assert info.value.status == "invalid_client"

    await fake.set_time_condition(**ROUTING)
    # No client filter exists for time conditions: the whole account, always.
    resp = await fake.get_time_conditions()
    assert len(resp.timeconditions) == 1
