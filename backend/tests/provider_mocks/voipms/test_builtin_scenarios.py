"""Every built-in VoIP.ms scenario does what its table row says (spec §6.2),
and the world's snapshot leaves credentials out (§7.1)."""

import json

import pytest

from app.clients.voipms import VoipMsClient, VoipMsError
from app.devtools.provider_mocks.engine import MockEngine
from app.devtools.provider_mocks.scenarios import AfterStep, scenario_names
from app.devtools.provider_mocks.testing import EngineTransport
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK
from app.devtools.provider_mocks.voipms.testing import voipms_client, voipms_world
from app.devtools.provider_mocks.voipms.world import VoipMsWorld
from tests.provider_mocks.voipms.test_behaviour import LINE

BUILT_IN = {
    "fresh-account",
    "bad-credentials",
    "ip-not-whitelisted",
    "stuck-registration",
    "low-balance",
    "no-numbers-in-area",
    "e911-rejected",
    "api-degraded",
    "account-with-ready-phone",
    "unregistered-adapter",
}


def _client(world: VoipMsWorld, username: str, password: str) -> VoipMsClient:
    transport = EngineTransport(MockEngine(VOIPMS_MOCK, world))
    return VoipMsClient(username, password, http_transport=transport)


def test_the_spec_table_is_built_in() -> None:
    assert set(scenario_names(VOIPMS_MOCK)) == BUILT_IN


async def test_bad_credentials_refuses_anything_but_its_own() -> None:
    world = voipms_world("bad-credentials")
    with pytest.raises(VoipMsError) as refused:
        await _client(world, "dev@example.com", "x").get_balance()
    assert refused.value.status == "invalid_credentials"
    ok = _client(world, "mock@example.com", "mock-api-password")
    assert (await ok.get_balance()).status == "success"


async def test_ip_not_whitelisted_refuses_every_call() -> None:
    with pytest.raises(VoipMsError) as refused:
        await voipms_client(voipms_world("ip-not-whitelisted")).get_balance()
    assert refused.value.status == "ip_not_enabled"


async def test_stuck_registration_never_registers_on_its_own() -> None:
    world = voipms_world("stuck-registration")
    client = voipms_client(world)
    line = (await client.create_sub_account(username="kitchen", **LINE)).account
    world.clock.advance(3600)
    assert (await client.get_registration_status(line)).registered == "no"


async def test_low_balance_is_under_the_apps_setup_minimum() -> None:
    from app.models.balance import LOW_BALANCE_THRESHOLD

    balance = await voipms_client(voipms_world("low-balance")).get_balance()
    current = balance.balance["current_balance"]
    assert float(current) < float(LOW_BALANCE_THRESHOLD)


async def test_no_numbers_in_area_has_places_but_nothing_for_sale() -> None:
    client = voipms_client(voipms_world("no-numbers-in-area"))
    assert (await client.get_rate_centers_usa("CO")).ratecenters
    assert (await client.get_dids_usa("CO", ratecenter="DENVER")).dids == []


async def test_e911_rejected_refuses_with_a_status_the_app_reads_as_refusal() -> None:
    from app.repositories.voipms.wizard import _is_e911_refusal_status

    client = voipms_client(voipms_world("e911-rejected"))
    with pytest.raises(VoipMsError) as refused:
        await client.e911_validate("7205550101", full_name="Example Family")
    assert _is_e911_refusal_status(refused.value.status)


async def test_api_degraded_slows_reads_and_breaks_two_writes_once() -> None:
    world = voipms_world("api-degraded")
    client = voipms_client(world)
    before = world.clock.now()
    await client.get_balance()
    assert (world.clock.now() - before).total_seconds() == 2
    line = (await client.create_sub_account(username="kitchen", **LINE)).id
    with pytest.raises(VoipMsError):  # HTTP 500, once
        await client.set_sub_account(id=line, description="Kitchen")
    await client.set_sub_account(id=line, description="Kitchen")
    armed = [a.fault for a in world.faults.armed()]
    hang = next(f for f in armed if f.match.operations == ["orderDID"])
    # The order goes through although its answer never comes.
    assert (hang.apply, hang.effect.kind, hang.times) == (True, "hang", 1)


@pytest.mark.parametrize(
    ("name", "event"),
    [("account-with-ready-phone", "call"), ("unregistered-adapter", "registration")],
)
def test_app_seed_scenarios_say_what_to_do_after_the_wizard(
    name: str, event: str
) -> None:
    raw = json.loads((VOIPMS_MOCK.scenario_dir / f"{name}.json").read_text())
    seed = VOIPMS_MOCK.scenario_model.model_validate(raw).app_seed
    assert seed is not None and seed.through == "complete"
    assert {step.event for step in seed.after} == {event}


def test_a_step_is_exactly_one_thing() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        AfterStep.model_validate({"repeat": {"count": 2, "every_minutes": 5}})
    with pytest.raises(ValueError, match="unknown keys"):
        AfterStep.model_validate({"settings": {}, "seconds": 3})
    step = AfterStep.model_validate({"event": "call", "callerid": "3035550100"})
    assert step.event_body() == {"callerid": "3035550100"}


async def test_the_snapshot_leaves_credentials_out() -> None:
    world = voipms_world("bad-credentials")
    client = _client(world, "mock@example.com", "mock-api-password")
    await client.create_sub_account(username="kitchen", **LINE)
    text = world.snapshot().model_dump_json()
    for secret in ("mock-api-password", LINE["password"], "mock@example.com"):
        assert secret not in text
    state = world.snapshot()
    assert state.account["checks_credentials"] is True
    assert state.sub_accounts[0]["account"].endswith("_kitchen")
    assert "password" not in state.sub_accounts[0]
    assert state.registrations == {
        state.sub_accounts[0]["account"]: {
            "registered": False,
            "server_name": "",
            "register_ip": "",
        }
    }
