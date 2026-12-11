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
from typing import TYPE_CHECKING, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    ValidationError,
    field_validator,
    model_validator,
)

from app.devtools.provider_mocks.clock import Clock
from app.devtools.provider_mocks.faults import Fault
from app.devtools.provider_mocks.plugins import (
    prepare_world,
    scenario_dirs_for,
    scenario_model_for,
)

if TYPE_CHECKING:
    from app.devtools.provider_mocks import ProviderMock, World

DEFAULT_SCENARIO = "fresh-account"
DEFAULT_STATE_DIR = Path(".provider-mocks")
_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class Repeat(BaseModel):
    """Apply a step ``count`` times, ``every_minutes`` apart (further back in
    time for a step with ``ago_minutes``)."""

    model_config = ConfigDict(extra="forbid")

    count: int = Field(ge=1, le=1000)
    every_minutes: int = Field(ge=1)


class AfterStep(BaseModel):
    """One thing ``seed`` does after the wizard: exactly one of an event (its
    fields beside ``event``, validated by the provider's event model), a
    fault, or settings."""

    model_config = ConfigDict(extra="allow")

    event: str | None = None
    fault: Fault | None = None
    settings: dict[str, JsonValue] | None = None
    repeat: Repeat | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        chosen = (self.event, self.fault, self.settings)
        if sum(x is not None for x in chosen) != 1:
            raise ValueError("a step needs exactly one of event, fault or settings")
        if self.event is None and self.model_extra:
            raise ValueError(f"unknown keys: {sorted(self.model_extra)}")
        return self

    def event_body(self) -> dict[str, JsonValue]:
        """The event's own fields (everything beside ``event`` and
        ``repeat``)."""
        return dict(self.model_extra or {})


class AppSeed(BaseModel):
    """The app state ``seed`` creates through the app's own API (spec §6.5):
    the wizard on ``path`` up to and including ``through``, then ``after``."""

    model_config = ConfigDict(extra="forbid")

    path: Literal["full", "has_hardware"] = "full"
    through: str = "complete"
    after: list[AfterStep] = []


class ScenarioBase(BaseModel):
    """What every scenario has. A provider's model adds its own sections;
    unknown keys are an error."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    faults: list[Fault] = []
    app_seed: AppSeed | None = None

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
    return sorted(discover([*scenario_dirs_for(mock), *extra_dirs]))


def load_world(
    mock: "ProviderMock",
    name: str,
    clock: Clock,
    extra_dirs: Iterable[Path] = (),
) -> "World":
    """A fresh world in scenario ``name``: plugins' state and sections
    applied, its faults armed."""
    files = discover([*scenario_dirs_for(mock), *extra_dirs])
    path = files.get(name)
    if path is None:
        raise UnknownScenarioError(name, files)
    scenario = read_scenario(path, _model(mock))
    world = mock.world_from_scenario(scenario, clock)
    prepare_world(mock, world, scenario)
    for fault in scenario.faults:
        world.faults.add(fault)
    return world


def validate_all(mock: "ProviderMock", extra_dirs: Iterable[Path] = ()) -> None:
    """Every scenario file parses, and its ``app_seed`` steps name events and
    settings the provider has, with valid fields (start-up fails on a bad
    built-in one)."""
    for path in discover([*scenario_dirs_for(mock), *extra_dirs]).values():
        scenario = read_scenario(path, _model(mock))
        if scenario.app_seed is not None:
            for step in scenario.app_seed.after:
                _check_step(mock, path, step)


def _model(mock: "ProviderMock") -> type[ScenarioBase]:
    model = scenario_model_for(mock)
    assert issubclass(model, ScenarioBase)
    return model


def _check_step(mock: "ProviderMock", path: Path, step: AfterStep) -> None:
    try:
        if step.event is not None:
            event = mock.events.get(step.event)
            if event is None:
                raise ScenarioError(f"no event {step.event!r}")
            # ``seed`` fills a missing line or number from the walk.
            event.model.model_validate(step.event_body())
        elif step.settings is not None:
            if mock.settings is None:
                raise ScenarioError("this provider has no settings")
            mock.settings.model.model_validate(step.settings)
    except (ScenarioError, ValidationError) as exc:
        raise ScenarioError(f"Scenario file {path.name}: app_seed: {exc}") from None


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
