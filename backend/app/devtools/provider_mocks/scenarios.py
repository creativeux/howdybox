"""Named scenarios: a provider mock's starting state, from JSON files.

Provider-neutral: discovery, the name rule, validation errors, and the
last-scenario file a server reloads on restart. What a scenario contains is
the provider's (``ProviderMock.scenario_model``); building a world from it is
too (``ProviderMock.world_from_scenario``).
"""

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from app.devtools.provider_mocks.clock import Clock
from app.devtools.provider_mocks.faults import Fault

if TYPE_CHECKING:
    from app.devtools.provider_mocks import ProviderMock, World

DEFAULT_SCENARIO = "fresh-account"
DEFAULT_STATE_DIR = Path(".provider-mocks")
_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class ScenarioBase(BaseModel):
    """What every scenario has. A provider's model adds its own sections;
    unknown keys are an error."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    faults: list[Fault] = []

    @field_validator("name")
    @classmethod
    def _name_rule(cls, value: str) -> str:
        if not _NAME.match(value):
            raise ValueError("lowercase letters, digits and single hyphens only")
        return value


class ScenarioError(ValueError):
    """A scenario could not be loaded (unknown, unreadable or invalid)."""


class UnknownScenarioError(ScenarioError):
    def __init__(self, name: str, available: Iterable[str]) -> None:
        self.name = name
        self.available = sorted(available)
        super().__init__(
            f"No scenario {name!r}; available: {', '.join(self.available) or 'none'}"
        )


def discover(dirs: Iterable[Path]) -> dict[str, Path]:
    """Scenario name → file, from every ``*.json`` in ``dirs``. A name found
    twice is an error (a plugin may add scenarios, never replace one)."""
    found: dict[str, Path] = {}
    for directory in dirs:
        for path in sorted(directory.glob("*.json")):
            name = path.stem
            if name in found:
                raise ScenarioError(f"Scenario {name!r} is defined twice")
            found[name] = path
    return found


def read_scenario[S: ScenarioBase](path: Path, model: type[S]) -> S:
    try:
        raw = json.loads(path.read_text())
        scenario = model.model_validate(raw)
    except (OSError, ValueError, ValidationError) as exc:
        # The validation message names fields, never values worth hiding:
        # scenario files are example data checked into the repository.
        raise ScenarioError(f"Scenario file {path.name} is invalid: {exc}") from None
    if scenario.name != path.stem:
        raise ScenarioError(
            f"Scenario file {path.name} is named {scenario.name!r}; "
            "the file name and the name must match"
        )
    return scenario


def scenario_names(mock: "ProviderMock", extra_dirs: Iterable[Path] = ()) -> list[str]:
    return sorted(discover([mock.scenario_dir, *extra_dirs]))


def load_world(
    mock: "ProviderMock",
    name: str,
    clock: Clock,
    extra_dirs: Iterable[Path] = (),
) -> "World":
    """A fresh world in scenario ``name``, its faults armed."""
    files = discover([mock.scenario_dir, *extra_dirs])
    path = files.get(name)
    if path is None:
        raise UnknownScenarioError(name, files)
    scenario = read_scenario(path, mock.scenario_model)
    world = mock.world_from_scenario(scenario, clock)
    for fault in scenario.faults:
        world.faults.add(fault)
    return world


def validate_all(mock: "ProviderMock", extra_dirs: Iterable[Path] = ()) -> None:
    """Every scenario file parses (start-up fails on a bad built-in one)."""
    for path in discover([mock.scenario_dir, *extra_dirs]).values():
        read_scenario(path, mock.scenario_model)


# --- the last scenario, reloaded on restart -------------------------------------


def last_scenario_file(state_dir: Path, slug: str) -> Path:
    return state_dir / slug / "last-scenario"


def read_last_scenario(state_dir: Path, slug: str) -> str | None:
    try:
        name = last_scenario_file(state_dir, slug).read_text().strip()
    except OSError:
        return None
    return name if _NAME.match(name) else None


def write_last_scenario(state_dir: Path, slug: str, name: str) -> None:
    path = last_scenario_file(state_dir, slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{name}\n")


def choose_start_scenario(
    *,
    explicit: str | None,
    environment: Mapping[str, str],
    last: str | None,
) -> str:
    """``--scenario``, else ``PROVIDER_MOCK_SCENARIO``, else the last one
    loaded, else ``fresh-account``: an explicit choice always wins, so
    automation is never overridden by a remembered file."""
    return (
        explicit
        or environment.get("PROVIDER_MOCK_SCENARIO")
        or last
        or DEFAULT_SCENARIO
    )
