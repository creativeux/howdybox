"""The extension seam (spec §8): a plugin adds operations, scenarios, state
and scenario sections, keyed by provider; it never replaces; loading goes
through the shared entry-point loader."""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from pydantic import BaseModel
from starlette.testclient import TestClient

from app import entry_points as entry_points_module
from app.devtools.provider_mocks import (
    PROVIDER_MOCKS,
    ProviderRequest,
    World,
    register_provider_mock,
    reset_provider_mocks,
)
from app.devtools.provider_mocks.__main__ import main
from app.devtools.provider_mocks.clock import ManualClock
from app.devtools.provider_mocks.faults import OperationKind
from app.devtools.provider_mocks.plugins import (
    PluginError,
    load_plugins,
    operations_for,
    plugin_names_from,
    register_operation,
    register_scenario_dir,
    register_scenario_section,
    register_state,
    reset_plugins,
)
from app.devtools.provider_mocks.scenarios import ScenarioError, scenario_names
from app.devtools.provider_mocks.server import MockServer, build_app
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK
from app.devtools.provider_mocks.voipms.testing import voipms_world

CREDS = {"api_username": "dev@example.com", "api_password": "pw"}


class Counter(BaseModel):
    count: int = 0


class Greeting(BaseModel):
    text: str


def get_example_count(world: World, request: ProviderRequest) -> dict:
    state = world.plugin_state["example"]
    assert isinstance(state, Counter)
    state.count += 1
    return {"count": state.count}


def _apply_greeting(world: World, section: BaseModel) -> None:
    assert isinstance(section, Greeting)
    world.plugin_state["example"] = Counter(count=len(section.text))


@pytest.fixture(autouse=True)
def _voipms_registered() -> Iterator[None]:
    reset_provider_mocks()
    reset_plugins()
    register_provider_mock(VOIPMS_MOCK)
    yield
    reset_plugins()
    reset_provider_mocks()


@pytest.fixture
def scenario_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "scenarios"
    folder.mkdir()
    (folder / "greeted.json").write_text(
        json.dumps(
            {
                "name": "greeted",
                "description": "A plugin's scenario, with its own section.",
                "greeting": {"text": "howdy"},
            }
        )
    )
    return folder


def _register_example(scenario_dir: Path) -> None:
    register_state("voipms", "example", Counter)
    register_operation("voipms", "getExampleCount", get_example_count, "read")
    register_scenario_dir("voipms", scenario_dir)
    register_scenario_section("voipms", "greeting", Greeting, _apply_greeting)


def test_a_plugin_adds_an_operation_state_and_a_scenario(
    scenario_dir: Path, tmp_path: Path
) -> None:
    _register_example(scenario_dir)
    assert "greeted" in scenario_names(VOIPMS_MOCK)
    server = MockServer(
        VOIPMS_MOCK, scenario="greeted", clock=ManualClock(), state_dir=tmp_path
    )
    with TestClient(build_app(server), base_url="http://localhost") as api:
        params = {**CREDS, "method": "getExampleCount"}
        assert api.get("/api/v1/rest.php", params=params).json() == {
            "status": "success",
            "count": 6,  # "howdy" set it to 5
        }
        state = api.get("/_mock/state").json()
        assert state["plugin_state"] == {"example": {"count": 6}}
        # The built-in operations are untouched.
        balance = api.get("/api/v1/rest.php", params={**CREDS, "method": "getBalance"})
        assert balance.json()["status"] == "success"
        calls = api.get("/_mock/calls").json()["calls"]
        assert [c["operation"] for c in calls] == ["getExampleCount", "getBalance"]


def test_a_test_world_has_the_plugins_state(scenario_dir: Path) -> None:
    _register_example(scenario_dir)
    assert voipms_world().plugin_state == {"example": Counter()}
    assert voipms_world("fresh-account").plugin_state == {"example": Counter()}


def test_an_operation_is_added_never_replaced() -> None:
    with pytest.raises(PluginError, match="only adds"):
        register_operation("voipms", "getBalance", get_example_count, "read")
    register_operation("voipms", "getExampleCount", get_example_count, "read")
    with pytest.raises(PluginError, match="only adds"):
        register_operation("voipms", "getExampleCount", get_example_count, "write")
    assert operations_for(VOIPMS_MOCK)["getExampleCount"].kind == OperationKind.READ


def test_a_scenario_name_cannot_be_taken_twice(tmp_path: Path) -> None:
    (tmp_path / "fresh-account.json").write_text(
        json.dumps({"name": "fresh-account", "description": "x"})
    )
    register_scenario_dir("voipms", tmp_path)
    with pytest.raises(ScenarioError, match="defined twice"):
        scenario_names(VOIPMS_MOCK)


def test_a_section_cannot_shadow_the_providers_own() -> None:
    with pytest.raises(PluginError, match="already exists"):
        register_scenario_section("voipms", "inventory", Greeting, _apply_greeting)


def test_without_the_section_registered_the_key_is_unknown(
    scenario_dir: Path, tmp_path: Path
) -> None:
    register_scenario_dir("voipms", scenario_dir)
    with pytest.raises(ScenarioError, match="greeting"):
        MockServer(VOIPMS_MOCK, scenario="fresh-account", state_dir=tmp_path)


@pytest.mark.parametrize(
    "register",
    [
        lambda: register_operation("nope", "getX", get_example_count, "read"),
        lambda: register_state("nope", "x", Counter),
        lambda: register_scenario_section("nope", "x", Greeting, _apply_greeting),
    ],
)
def test_an_unregistered_provider_fails(register) -> None:
    with pytest.raises(PluginError, match="No provider mock 'nope'"):
        register()


def test_state_needs_defaults() -> None:
    with pytest.raises(PluginError, match="defaults"):
        register_state("voipms", "greeting", Greeting)


def test_names_are_checked() -> None:
    with pytest.raises(PluginError, match="Invalid operation name"):
        register_operation("voipms", "get balance", get_example_count, "read")


def test_reset_forgets_everything(scenario_dir: Path) -> None:
    _register_example(scenario_dir)
    reset_plugins()
    assert "getExampleCount" not in operations_for(VOIPMS_MOCK)
    assert "greeted" not in scenario_names(VOIPMS_MOCK)


# --- loading from entry points -------------------------------------------------


@dataclass
class _FakeEntryPoint:
    name: str
    value: str
    target: object
    group: str = "howdybox.provider_mocks"

    def load(self) -> object:
        return self.target


def _install(monkeypatch: pytest.MonkeyPatch, *eps: _FakeEntryPoint) -> None:
    def fake(*, group: str) -> list[_FakeEntryPoint]:
        return [ep for ep in eps if ep.group == group]

    monkeypatch.setattr(entry_points_module, "entry_points", fake)


def test_plugins_load_by_name_only(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[str] = []
    _install(
        monkeypatch,
        _FakeEntryPoint("example", "pkg:register", lambda: ran.append("example")),
        _FakeEntryPoint("other", "pkg2:register", lambda: ran.append("other")),
    )
    assert load_plugins([]) == []
    assert load_plugins(["example"]) == ["example"]
    assert ran == ["example"]


def test_an_unknown_plugin_fails_naming_the_installed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install(monkeypatch, _FakeEntryPoint("example", "pkg:register", lambda: None))
    with pytest.raises(PluginError, match=r"PROVIDER_MOCK_PLUGINS.*nope.*example"):
        load_plugins(["nope"])


def test_a_plugins_own_error_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    def bad() -> None:
        register_operation("voipms", "getBalance", get_example_count, "read")

    _install(monkeypatch, _FakeEntryPoint("example", "pkg:register", bad))
    with pytest.raises(PluginError, match="only adds"):
        load_plugins(["example"])


def test_a_broken_plugin_names_only_the_error_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken() -> None:
        raise RuntimeError("token=hunter2")

    _install(monkeypatch, _FakeEntryPoint("example", "pkg:register", broken))
    with pytest.raises(PluginError) as raised:
        load_plugins(["example"])
    assert "RuntimeError" in str(raised.value)
    assert "hunter2" not in str(raised.value)


def test_two_packages_providing_one_name_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(
        monkeypatch,
        _FakeEntryPoint("example", "a:register", lambda: None),
        _FakeEntryPoint("example", "b:register", lambda: None),
    )
    with pytest.raises(PluginError, match="more than one"):
        load_plugins(["example"])


def test_plugin_names_from_the_environment() -> None:
    assert plugin_names_from({}) == []
    assert plugin_names_from({"PROVIDER_MOCK_PLUGINS": " a, b ,,"}) == ["a", "b"]


def test_the_cli_refuses_an_unknown_plugin(
    monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    reset_provider_mocks()  # the CLI registers the built-in mock itself
    _install(monkeypatch)
    monkeypatch.setenv("PROVIDER_MOCK_PLUGINS", "nope")
    assert main(["serve", "voipms"]) == 2
    assert "unknown provider mock plugin" in capsys.readouterr().err
    assert "voipms" in PROVIDER_MOCKS
