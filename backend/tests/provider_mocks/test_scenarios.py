"""Scenarios: discovery, validation, loading and the last-scenario file
(spec §6). Provider-neutral rules, checked through the VoIP.ms mock."""

import json
from pathlib import Path

import pytest

from app.devtools.provider_mocks.clock import ManualClock
from app.devtools.provider_mocks.scenarios import (
    ScenarioError,
    UnknownScenarioError,
    choose_start_scenario,
    load_world,
    read_last_scenario,
    scenario_names,
    validate_all,
    write_last_scenario,
)
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK
from app.devtools.provider_mocks.voipms.testing import voipms_client, voipms_world
from tests.provider_mocks.voipms.test_behaviour import LINE


def _write(directory: Path, name: str, body: dict) -> Path:
    path = directory / f"{name}.json"
    path.write_text(json.dumps(body))
    return path


def test_every_built_in_scenario_is_valid() -> None:
    validate_all(VOIPMS_MOCK)
    assert "fresh-account" in scenario_names(VOIPMS_MOCK)


async def test_fresh_account_has_numbers_to_buy_and_registers_lines() -> None:
    world = voipms_world("fresh-account")
    client = voipms_client(world)
    assert (await client.get_balance()).balance["current_balance"] == "50.00"
    numbers = (await client.get_dids_usa("CO", ratecenter="DENVER")).dids
    assert numbers and all(d.did[3:8] == "55501" for d in numbers)
    created = await client.create_sub_account(username="kitchen", **LINE)
    assert (await client.get_registration_status(created.account)).registered == "no"
    world.clock.advance(3)
    assert (await client.get_registration_status(created.account)).registered == "yes"


def test_an_unknown_scenario_names_the_ones_there_are() -> None:
    with pytest.raises(UnknownScenarioError) as raised:
        load_world(VOIPMS_MOCK, "nope", ManualClock())
    assert "fresh-account" in raised.value.available


def test_loading_arms_the_scenarios_faults(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "slow-balance",
        {
            "name": "slow-balance",
            "description": "Balance hangs once.",
            "faults": [
                {"match": {"operations": ["getBalance"]}, "effect": {"kind": "hang"}}
            ],
        },
    )
    world = load_world(VOIPMS_MOCK, "slow-balance", ManualClock(), [tmp_path])
    assert len(world.faults.armed()) == 1


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ({"name": "bad", "description": "x", "surprise": 1}, "unknown key"),
        ({"name": "bad", "description": "x", "operator_balance": 5}, "a float"),
        (
            {
                "name": "bad",
                "description": "x",
                "dids": [{"did": "1230001234", "routing": "sys:hangup"}],
            },
            "a real-looking number",
        ),
        (
            {
                "name": "bad",
                "description": "x",
                "inventory": {"numbers": {"CO/DENVER": [{"did": "3035550000x"}]}},
            },
            "not ten digits",
        ),
        (
            {
                "name": "bad",
                "description": "x",
                "dids": [{"did": "3035559999", "routing": "sys:hangup"}],
            },
            "a 555 number outside 0100-0199",
        ),
        (
            {
                "name": "bad",
                "description": "x",
                "inventory": {"numbers": {"DENVER": [{"did": "7205550101"}]}},
            },
            "key without a state",
        ),
        ({"name": "other", "description": "x"}, "name and file differ"),
        ({"name": "Bad_Name", "description": "x"}, "name rule"),
    ],
)
def test_an_invalid_file_is_refused(tmp_path: Path, body: dict, why: str) -> None:
    _write(tmp_path, "bad", body)
    with pytest.raises(ScenarioError):
        load_world(VOIPMS_MOCK, "bad", ManualClock(), [tmp_path])


def test_a_name_defined_twice_is_refused(tmp_path: Path) -> None:
    _write(tmp_path, "fresh-account", {"name": "fresh-account", "description": "x"})
    with pytest.raises(ScenarioError, match="defined twice"):
        scenario_names(VOIPMS_MOCK, [tmp_path])


def test_the_last_scenario_round_trips(tmp_path: Path) -> None:
    assert read_last_scenario(tmp_path, "voipms") is None
    write_last_scenario(tmp_path, "voipms", "fresh-account")
    assert read_last_scenario(tmp_path, "voipms") == "fresh-account"
    assert (tmp_path / "voipms" / "last-scenario").exists()


def test_a_garbled_last_scenario_file_is_ignored(tmp_path: Path) -> None:
    write_last_scenario(tmp_path, "voipms", "fresh-account")
    (tmp_path / "voipms" / "last-scenario").write_text("../../etc/passwd")
    assert read_last_scenario(tmp_path, "voipms") is None


@pytest.mark.parametrize(
    ("explicit", "env", "last", "expected"),
    [
        ("low-balance", {"PROVIDER_MOCK_SCENARIO": "x"}, "y", "low-balance"),
        (None, {"PROVIDER_MOCK_SCENARIO": "env-one"}, "last-one", "env-one"),
        (None, {}, "last-one", "last-one"),
        (None, {}, None, "fresh-account"),
    ],
)
def test_start_up_precedence(explicit, env, last, expected) -> None:
    assert (
        choose_start_scenario(explicit=explicit, environment=env, last=last) == expected
    )


# --- what a scenario names must exist ----------------------------------------------


def _scenario(tmp_path: Path, **extra: object) -> Path:
    return _write(tmp_path, "checked", {"name": "checked", "description": "x", **extra})


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (
            {
                "faults": [
                    {"match": {"operations": ["nope"]}, "effect": {"kind": "hang"}}
                ]
            },
            "does not serve: nope",
        ),
        ({"app_seed": {"through": "nope"}}, "not a step on the full path"),
        (
            {"app_seed": {"path": "has_hardware", "through": "hardware_guide"}},
            "not a step on the has_hardware path",
        ),
        (
            {
                "app_seed": {
                    "after": [
                        {
                            "fault": {
                                "match": {"all": True},
                                "effect": {"kind": "hang"},
                            },
                            "repeat": {"count": 2, "every_minutes": 1},
                        }
                    ]
                }
            },
            "repeat is for events only",
        ),
        (
            {
                "app_seed": {
                    "after": [
                        {
                            "event": "call",
                            "callerid": "3035550100",
                            "at": "2026-12-01T12:00:00Z",
                            "repeat": {"count": 2, "every_minutes": 1},
                        }
                    ]
                }
            },
            "use it, not at",
        ),
        (
            {
                "app_seed": {
                    "after": [
                        {
                            "event": "registration",
                            "registered": False,
                            "repeat": {"count": 2, "every_minutes": 1},
                        }
                    ]
                }
            },
            "repeat needs an event with ago_minutes",
        ),
        (
            {
                "app_seed": {
                    "after": [
                        {
                            "fault": {
                                "match": {"operations": ["nope"]},
                                "effect": {"kind": "hang"},
                            }
                        }
                    ]
                }
            },
            "does not serve: nope",
        ),
    ],
)
def test_start_up_and_loading_refuse_what_cannot_apply(
    tmp_path: Path, extra: dict, message: str
) -> None:
    _scenario(tmp_path, **extra)
    with pytest.raises(ScenarioError, match=message):
        validate_all(VOIPMS_MOCK, [tmp_path])
    with pytest.raises(ScenarioError, match=message):
        load_world(VOIPMS_MOCK, "checked", ManualClock(), [tmp_path])
