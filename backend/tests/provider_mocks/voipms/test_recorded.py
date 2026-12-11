"""Fidelity (spec §10.3): the mock answers with the keys and JSON types
VoIP.ms really sends. Compared on the raw wire JSON, before the app's models
coerce anything, so the mock cannot agree with the app instead of the
provider."""

import json
import re
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import JsonValue

from app.devtools.provider_mocks.engine import MockEngine
from app.devtools.provider_mocks.testing import engine_transport
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK
from app.devtools.provider_mocks.voipms.testing import voipms_world
from app.devtools.provider_mocks.voipms.world import (
    CallerIdFilter,
    Did,
    SubAccount,
    TimeCondition,
    VoipMsWorld,
)

PACKAGE = Path(VOIPMS_MOCK.scenario_dir).parent
RECORDED = PACKAGE / "recorded"
LINE = "100000_kitchen"
DID = "7205550101"

# Recorded file -> the call that should answer like it.
CALLS: dict[str, dict[str, str]] = {
    "getBalance": {"method": "getBalance"},
    "getBalance-advanced": {"method": "getBalance", "advanced": "true"},
    "getSubAccounts": {"method": "getSubAccounts"},
    "getDIDsInfo": {"method": "getDIDsInfo"},
    "getCDR": {
        "method": "getCDR",
        "date_from": "2026-01-01",
        "date_to": "2026-12-31",
        "timezone": "0",
        "answered": "1",
        "noanswer": "1",
        "busy": "1",
        "failed": "1",
    },
    "getCDR-invalid-date": {
        "method": "getCDR",
        "date_from": "yesterday",
        "date_to": "2026-12-31",
        "timezone": "0",
    },
    "getRegistrationStatus-unregistered": {
        "method": "getRegistrationStatus",
        "account": LINE,
    },
    "getServersInfo": {"method": "getServersInfo"},
    "getTimeConditions": {"method": "getTimeConditions"},
    "getCallerIDFiltering": {"method": "getCallerIDFiltering"},
    "getStates": {"method": "getStates"},
    "getRateCentersUSA": {"method": "getRateCentersUSA", "state": "CO"},
    "getDIDsUSA": {"method": "getDIDsUSA", "state": "CO", "ratecenter": "DENVER"},
    "getDIDsUSA-none-for-sale": {
        "method": "getDIDsUSA",
        "state": "CO",
        "ratecenter": "NOSUCHPLACE",
    },
    "e911Info": {"method": "e911Info", "did": DID},
    **{
        f"{m}-none": {"method": m}
        for m in (
            "getRingGroups",
            "getIVRs",
            "getForwardings",
            "getCallHuntings",
            "getQueues",
            "getDISAs",
            "getSIPURIs",
        )
    },
}


def _populated() -> VoipMsWorld:
    world = voipms_world("fresh-account")
    world.sub_accounts.append(SubAccount(id="5001", account=LINE, password="pw"))
    world.dids.append(Did(DID, f"account:{LINE}"))
    world.add_call(
        callerid="3035550100",
        destination=DID,
        at=world.clock.now() - timedelta(hours=1),
    )
    world.filters.append(CallerIdFilter("6001", "3035550100", DID, "sys:hangup"))
    world.time_conditions.append(TimeCondition("7001", "HBhours_kitchen"))
    world.e911[DID] = {"full_name": "Example Family", "street_name": "Elm"}
    return world


async def _answer(world: VoipMsWorld, params: dict[str, str]) -> JsonValue:
    transport = engine_transport(MockEngine(VOIPMS_MOCK, world))
    async with httpx.AsyncClient(transport=transport) as http:
        resp = await http.get(
            "https://voip.ms/api/v1/rest.php",
            params={"api_username": "u@example.com", "api_password": "p", **params},
        )
    return resp.json()


def _differences(recorded: JsonValue, mock: JsonValue, path: str = "") -> list[str]:
    if isinstance(recorded, dict):
        if not isinstance(mock, dict):
            return [f"{path or '.'}: object, got {type(mock).__name__}"]
        found: list[str] = []
        for key, value in recorded.items():
            if key not in mock:
                found.append(f"{path}.{key}: missing")
            else:
                found += _differences(value, mock[key], f"{path}.{key}")
        return found
    if isinstance(recorded, list):
        if not isinstance(mock, list):
            return [f"{path}: list, got {type(mock).__name__}"]
        if recorded and mock:
            return _differences(recorded[0], mock[0], f"{path}[0]")
        if recorded and not mock:
            return [f"{path}: empty in the mock, so its items are unchecked"]
        return []
    if type(recorded) is not type(mock):
        return [f"{path}: {type(recorded).__name__}, got {type(mock).__name__}"]
    return []


def test_every_recording_has_a_call() -> None:
    assert {p.stem for p in RECORDED.glob("*.json")} == set(CALLS)


@pytest.mark.parametrize("name", sorted(CALLS))
async def test_the_mock_answers_like_the_recording(name: str) -> None:
    recorded = json.loads((RECORDED / f"{name}.json").read_text())
    mock = await _answer(_populated(), CALLS[name])
    assert isinstance(mock, dict)
    # Types alone would pass "invalid_state" for "success" (both strings).
    assert mock["status"] == recorded["status"]
    assert _differences(recorded, mock) == []


def test_the_comparison_catches_a_wrong_type() -> None:
    assert _differences({"a": [{"n": 0}]}, {"a": [{"n": "0"}]}) == [
        ".a[0].n: int, got str"
    ]
    assert _differences({"a": "x"}, {}) == [".a: missing"]


# A North American number however it is written: 7205550100, 17205550100,
# +1 720 555 0100, (720) 555-0100, 720.555.0100.
_PHONE = re.compile(
    r"(?<![\d.])(?:\+?1[ .-]?)?\(?(\d{3})\)?[ .-]?(\d{3})[ .-]?(\d{4})(?![\d.])"
)


def _phone_numbers(text: str) -> list[str]:
    return ["".join(m) for m in _PHONE.findall(text)]


@pytest.mark.parametrize(
    "text",
    [
        "7205550199",
        "17205550199",
        "+1 720 555 0199",
        "(720) 555-0199",
        "720.555.0199",
        '"did": "1-720-555-0199"',
    ],
)
def test_the_scan_finds_a_number_however_written(text: str) -> None:
    assert _phone_numbers(text) == ["7205550199"]


@pytest.mark.parametrize("folder", ["recorded", "scenarios"])
def test_only_example_numbers_are_kept(folder: str) -> None:
    """Public repository: no real phone number may be committed here. Only
    NXX-555-0100 to 0199 are reserved for fiction."""
    offenders = [
        f"{path.name}: {number}"
        for path in sorted((PACKAGE / folder).glob("*"))
        for number in _phone_numbers(path.read_text())
        if number[3:8] != "55501"
    ]
    assert offenders == []
