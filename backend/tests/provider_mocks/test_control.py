"""The control API under ``/_mock`` (spec §7): every route, its errors, and
the Host check."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from app.devtools.provider_mocks.clock import ManualClock
from app.devtools.provider_mocks.server import MockServer, build_app
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK
from app.devtools.provider_mocks.voipms.world import Did, SubAccount, VoipMsWorld

LINE = "100000_kitchen"
DID = "7205550101"
CREDS = {"api_username": "dev@example.com", "api_password": "secret-pw"}


@pytest.fixture
def server(tmp_path: Path) -> MockServer:
    return MockServer(
        VOIPMS_MOCK, scenario="fresh-account", clock=ManualClock(), state_dir=tmp_path
    )


@pytest.fixture
def api(server: MockServer) -> Iterator[TestClient]:
    with TestClient(build_app(server), base_url="http://localhost:8100") as client:
        yield client


def _world(server: MockServer) -> VoipMsWorld:
    world = server.world
    assert isinstance(world, VoipMsWorld)
    return world


def _with_line(server: MockServer) -> VoipMsWorld:
    world = _world(server)
    world.sub_accounts.append(SubAccount("5001", LINE))
    world.dids.append(Did(DID, f"account:{LINE}"))
    return world


def _call(api: TestClient, method: str = "getBalance", **params: str):
    return api.get(
        "/api/v1/rest.php", params={**CREDS, "method": method, **params}
    ).json()


# --- Host check ------------------------------------------------------------------


@pytest.mark.parametrize(
    "host",
    ["localhost:8100", "127.0.0.1:8100", "[::1]:8100", "voipms-mock:8100"],
)
def test_local_hosts_are_served(api: TestClient, host: str) -> None:
    assert api.get("/_mock/health", headers={"host": host}).status_code == 200


@pytest.mark.parametrize(
    "host", ["evil.example.com", "203.0.113.5:8100", "localhost.example.com:8100"]
)
@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/_mock/state"), ("POST", "/_mock/reset"), ("DELETE", "/_mock/faults")],
)
def test_other_hosts_are_refused(
    api: TestClient, server: MockServer, host: str, method: str, path: str
) -> None:
    """A page on another site that rebinds its name to 127.0.0.1 still sends
    its own name as the Host."""
    world = server.world
    response = api.request(method, path, headers={"host": host})
    assert response.status_code == 403
    assert server.world is world  # nothing was reset


@pytest.mark.parametrize("host", ["", "LOCALHOST:8100"])
def test_a_missing_host_is_refused_and_case_does_not_matter(
    api: TestClient, host: str
) -> None:
    expected = 403 if host == "" else 200
    assert api.get("/_mock/health", headers={"host": host}).status_code == expected


@pytest.mark.parametrize(
    "headers",
    [
        {"origin": "https://evil.example.com"},
        {"origin": "null"},
        {"sec-fetch-site": "cross-site"},
    ],
)
def test_a_page_on_another_site_is_refused(
    api: TestClient, server: MockServer, headers: dict[str, str]
) -> None:
    """A page elsewhere can post to localhost from the developer's browser;
    the Host is then local, but the Origin (or Sec-Fetch-Site) is not."""
    world = server.world
    response = api.post("/_mock/scenario/bad-credentials", headers=headers)
    assert response.status_code == 403
    assert server.world is world and server.scenario == "fresh-account"


def test_the_apps_own_pages_and_tools_are_served(api: TestClient) -> None:
    for headers in (
        {"origin": "http://localhost:3000", "sec-fetch-site": "same-site"},
        {},  # curl, seed, tests
    ):
        assert api.post("/_mock/reset", headers=headers).status_code == 200


def test_a_body_that_is_not_json_typed_is_refused(
    api: TestClient, server: MockServer
) -> None:
    """``text/plain`` is what a page can send without a preflight."""
    response = api.post(
        "/_mock/faults",
        content='{"match": {"all": true}, "effect": {"kind": "hang"}}',
        headers={"content-type": "text/plain"},
    )
    assert response.status_code == 415
    assert server.world.faults.armed() == []


def test_the_provider_api_is_not_host_checked(api: TestClient) -> None:
    """The backend reaches the mock by its compose service name; the API keeps
    VoIP.ms's own behaviour."""
    body = api.get(
        "/api/v1/rest.php",
        params={**CREDS, "method": "getBalance"},
        headers={"host": "voipms-mock:8100"},
    ).json()
    assert body["status"] == "success"


# --- lifecycle -------------------------------------------------------------------


def test_health(api: TestClient) -> None:
    assert api.get("/_mock/health").json() == {
        "status": "ok",
        "provider": "voipms",
        "scenario": "fresh-account",
    }


def test_scenarios_lists_them_and_the_current_one(api: TestClient) -> None:
    body = api.get("/_mock/scenarios").json()
    assert body["current"] == "fresh-account"
    assert {"fresh-account", "low-balance", "api-degraded"} <= set(body["available"])


def test_loading_a_scenario_replaces_everything(
    api: TestClient, server: MockServer, tmp_path: Path
) -> None:
    _call(api)
    api.post("/_mock/faults", json={"match": {"all": True}, "effect": {"kind": "hang"}})
    response = api.post("/_mock/scenario/low-balance")
    assert response.json() == {"scenario": "low-balance"}
    assert api.get("/_mock/calls").json() == {"calls": []}
    assert api.get("/_mock/faults").json() == {"faults": []}
    assert _call(api)["balance"]["current_balance"] == "1.25"
    remembered = tmp_path / "voipms" / "last-scenario"
    assert remembered.read_text().strip() == "low-balance"


def test_loading_a_scenario_with_faults_arms_them(api: TestClient) -> None:
    api.post("/_mock/scenario/api-degraded")
    faults = api.get("/_mock/faults").json()["faults"]
    assert [f["effect"]["kind"] for f in faults] == ["latency", "hang", "http"]


def test_an_unknown_scenario_is_404_with_the_names(api: TestClient) -> None:
    response = api.post("/_mock/scenario/nope")
    assert response.status_code == 404
    assert "fresh-account" in response.json()["detail"]["available"]


def test_reset_reloads_the_current_scenario(
    api: TestClient, server: MockServer
) -> None:
    _with_line(server)
    api.post("/_mock/reset")
    assert _world(server).sub_accounts == []
    assert api.get("/_mock/health").json()["scenario"] == "fresh-account"


def test_state_is_the_world_without_credentials(
    api: TestClient, server: MockServer
) -> None:
    _with_line(server)
    _call(api)
    state = api.get("/_mock/state").json()
    assert (state["provider"], state["scenario"]) == ("voipms", "fresh-account")
    assert state["operator_balance"] == "50.00"
    assert state["sub_accounts"][0]["account"] == LINE
    assert state["dids"] == [
        {
            "did": DID,
            "routing": f"account:{LINE}",
            "client": "",
            "pop": "",
            "billing_type": "",
        }
    ]
    assert "secret-pw" not in api.get("/_mock/state").text


# --- call log --------------------------------------------------------------------


def test_the_call_log_filters_and_never_holds_secrets(api: TestClient) -> None:
    _call(api)
    _call(api, "getServersInfo")
    _call(api)
    calls = api.get("/_mock/calls").json()["calls"]
    assert [c["operation"] for c in calls] == [
        "getBalance",
        "getServersInfo",
        "getBalance",
    ]
    assert calls[0]["outcome"] == "success"
    assert "secret-pw" not in api.get("/_mock/calls").text
    assert "api_password" not in calls[0]["params"]
    only = api.get("/_mock/calls", params={"operation": "getBalance"}).json()["calls"]
    assert [c["seq"] for c in only] == [calls[0]["seq"], calls[2]["seq"]]
    since = api.get("/_mock/calls", params={"since": calls[1]["seq"]}).json()
    assert [c["seq"] for c in since["calls"]] == [calls[2]["seq"]]


def test_since_must_be_a_number(api: TestClient) -> None:
    assert api.get("/_mock/calls", params={"since": "x"}).status_code == 422


def test_clearing_the_call_log(api: TestClient) -> None:
    _call(api)
    assert api.delete("/_mock/calls").status_code == 204
    assert api.get("/_mock/calls").json() == {"calls": []}


# --- faults ----------------------------------------------------------------------


def test_a_fault_from_the_api_applies_and_counts(api: TestClient) -> None:
    created = api.post(
        "/_mock/faults",
        json={
            "match": {"operations": ["getBalance"]},
            "effect": {"kind": "status", "status": "no_balance"},
            "times": 1,
            "after": 1,
        },
    )
    assert created.status_code == 201
    assert _call(api)["status"] == "success"  # skipped (after: 1)
    assert _call(api)["status"] == "no_balance"
    assert _call(api)["status"] == "success"  # used up
    [fault] = api.get("/_mock/faults").json()["faults"]
    assert (fault["id"], fault["seen"], fault["fired"], fault["exhausted"]) == (
        created.json()["id"],
        2,
        1,
        True,
    )


@pytest.mark.parametrize(
    "body",
    [
        {"match": {"all": True}, "effect": {"kind": "status"}},  # no status
        {"match": {}, "effect": {"kind": "hang"}},  # match needs one thing
        {"match": {"all": True}, "effect": {"kind": "teleport"}},
        {"match": {"all": True}, "effect": {"kind": "hang"}, "before": "x"},
    ],
)
def test_a_bad_fault_is_422(api: TestClient, body: dict) -> None:
    assert api.post("/_mock/faults", json=body).status_code == 422


def test_a_body_that_is_not_json_is_422(api: TestClient) -> None:
    response = api.post(
        "/_mock/faults",
        content=b"{nope",
        headers={"content-type": "application/json"},
    )
    assert (response.status_code, response.json()["detail"]) == (
        422,
        "the body is not JSON",
    )


def test_a_fault_on_an_operation_the_mock_does_not_serve_is_422(
    api: TestClient, server: MockServer
) -> None:
    """It would never fire."""
    response = api.post(
        "/_mock/faults",
        json={"match": {"operations": ["getBalanse"]}, "effect": {"kind": "hang"}},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "getBalanse" in detail["message"] and "getBalance" in detail["available"]
    assert server.world.faults.armed() == []


def test_removing_one_fault_and_all(api: TestClient) -> None:
    hang = {"match": {"all": True}, "effect": {"kind": "hang"}}
    first = api.post("/_mock/faults", json=hang).json()["id"]
    api.post("/_mock/faults", json=hang)
    assert api.delete(f"/_mock/faults/{first}").status_code == 204
    assert api.delete(f"/_mock/faults/{first}").status_code == 404
    assert api.delete("/_mock/faults/x").status_code == 404
    assert len(api.get("/_mock/faults").json()["faults"]) == 1
    assert api.delete("/_mock/faults").status_code == 204
    assert api.get("/_mock/faults").json() == {"faults": []}


# --- events and settings -----------------------------------------------------------


def test_registration_event(api: TestClient, server: MockServer) -> None:
    world = _with_line(server)
    response = api.post("/_mock/events/registration", json={"registered": True})
    assert response.json() == {
        "event": "registration",
        "result": {"account": LINE, "registered": True},
    }
    assert world.registration_of(LINE).registered
    status = _call(api, "getRegistrationStatus", account=LINE)
    assert status["registered"] == "yes"
    api.post("/_mock/events/registration", json={"account": LINE, "registered": False})
    assert not world.registration_of(LINE).registered


def test_call_event_becomes_a_call_record(api: TestClient, server: MockServer) -> None:
    world = _with_line(server)
    response = api.post(
        "/_mock/events/call",
        json={"callerid": "3035550100", "seconds": 42, "ago_minutes": 90},
    )
    assert response.status_code == 200
    [cdr] = world.cdrs
    assert (cdr.callerid, cdr.destination, cdr.account, cdr.seconds) == (
        "3035550100",
        DID,
        LINE,
        42,
    )
    assert (world.clock.now() - cdr.at).total_seconds() == 90 * 60


def test_an_outgoing_call_is_from_the_number(
    api: TestClient, server: MockServer
) -> None:
    world = _with_line(server)
    api.post(
        "/_mock/events/call",
        json={
            "callerid": "3035550104",
            "direction": "outgoing",
            "at": "2026-07-15T13:00:00Z",
        },
    )
    [cdr] = world.cdrs
    assert (cdr.callerid, cdr.destination, cdr.direction) == (
        DID,
        "3035550104",
        "outgoing",
    )
    assert cdr.at.isoformat() == "2026-07-15T13:00:00+00:00"


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"registered": True}, 409),  # no line yet
        ({"registered": "maybe"}, 422),
        ({"account": "100000_nope", "registered": True}, 409),
    ],
)
def test_registration_event_errors(api: TestClient, body: dict, status: int) -> None:
    assert api.post("/_mock/events/registration", json=body).status_code == status


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"callerid": "3035550100", "did": "7205550199"}, 409),  # not ours
        ({"callerid": ""}, 422),
        ({"callerid": "3035550100", "at": "2026-07-15T13:00:00"}, 422),  # naive
        (
            {"callerid": "3035550100", "at": "2026-07-15T13:00:00Z", "ago_minutes": 5},
            422,
        ),
        ({"callerid": "3035550100", "disposition": "MAYBE"}, 422),
    ],
)
def test_call_event_errors(
    api: TestClient, server: MockServer, body: dict, status: int
) -> None:
    _with_line(server)
    assert api.post("/_mock/events/call", json=body).status_code == status


def test_an_unknown_event_is_404_with_the_names(api: TestClient) -> None:
    response = api.post("/_mock/events/earthquake", json={})
    assert response.status_code == 404
    assert response.json()["detail"]["available"] == ["call", "registration"]


def test_settings_change_auto_registration(api: TestClient, server: MockServer) -> None:
    world = _with_line(server)
    world.sub_accounts[0].created_at = world.clock.now()
    response = api.put("/_mock/settings", json={"auto_register_after_seconds": None})
    assert response.json() == {"settings": {"auto_register_after_seconds": None}}
    world.clock.advance(3600)
    assert not world.registration_of(LINE).registered
    api.put("/_mock/settings", json={"auto_register_after_seconds": 10})
    assert world.registration_of(LINE).registered
    bad = api.put("/_mock/settings", json={"auto_register_after_seconds": -1})
    assert bad.status_code == 422
