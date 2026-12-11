"""The extension seam (spec §8): another package adds to a provider mock
without patching it.

A plugin is an entry point in the group ``howdybox.provider_mocks``, named
in ``PROVIDER_MOCK_PLUGINS`` (comma-separated). Its value is a zero-argument
callable that registers what the plugin adds, naming the provider each time:

- ``register_operation(provider, name, handler, kind)``: an operation the
  built-in mock does not serve (adds, never replaces);
- ``register_scenario_dir(provider, path)``: more scenario files (a name
  that is already taken fails start-up);
- ``register_state(provider, name, model)``: a Pydantic model the plugin
  keeps in every world as ``world.plugin_state[name]`` (shown in
  ``GET /_mock/state``);
- ``register_scenario_section(provider, name, model, apply)``: a scenario
  key of the plugin's, validated by ``model`` and applied to a new world.

The tests use the same registry (``reset_plugins`` between them), so a
deployment's fake of its extra operations is its plugin, not a copy.
Everything here is keyed by provider; naming one that has no mock fails.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, create_model

from app.devtools.provider_mocks import (
    PROVIDER_MOCKS,
    Handler,
    Operation,
    ProviderMock,
    World,
)
from app.devtools.provider_mocks.faults import OperationKind
from app.entry_points import load_entry_points

ENTRY_POINT_GROUP = "howdybox.provider_mocks"
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")

SectionApply = Callable[[World, BaseModel], None]


class PluginError(RuntimeError):
    """A plugin could not be loaded or registered something invalid."""


@dataclass(frozen=True)
class ScenarioSection:
    name: str
    model: type[BaseModel]
    apply: SectionApply


@dataclass
class ProviderPlugins:
    """What plugins added to one provider's mock."""

    operations: dict[str, Operation] = field(default_factory=dict)
    scenario_dirs: list[Path] = field(default_factory=list)
    states: dict[str, type[BaseModel]] = field(default_factory=dict)
    sections: dict[str, ScenarioSection] = field(default_factory=dict)


_PLUGINS: dict[str, ProviderPlugins] = {}


def _for(provider: str) -> ProviderPlugins:
    if provider not in PROVIDER_MOCKS:
        known = ", ".join(sorted(PROVIDER_MOCKS)) or "none"
        raise PluginError(f"No provider mock {provider!r} (registered: {known})")
    return _PLUGINS.setdefault(provider, ProviderPlugins())


def _check_name(kind: str, name: str) -> None:
    if not _NAME.match(name):
        raise PluginError(f"Invalid {kind} name {name!r}")


def register_operation(
    provider: str, name: str, handler: Handler, kind: OperationKind
) -> None:
    _check_name("operation", name)
    plugins = _for(provider)
    if name in PROVIDER_MOCKS[provider].operations or name in plugins.operations:
        raise PluginError(f"{provider} already serves {name!r}; a plugin only adds")
    plugins.operations[name] = Operation(name, OperationKind(kind), handler)


def register_scenario_dir(provider: str, path: Path) -> None:
    if not path.is_dir():
        raise PluginError(f"Scenario directory {path} does not exist")
    _for(provider).scenario_dirs.append(path)


def register_state(provider: str, name: str, model: type[BaseModel]) -> None:
    _check_name("state", name)
    plugins = _for(provider)
    if name in plugins.states:
        raise PluginError(f"Plugin state {name!r} is registered twice")
    try:
        model()
    except Exception as exc:
        raise PluginError(
            f"Plugin state {name!r} needs defaults for every field"
        ) from exc
    plugins.states[name] = model


def register_scenario_section(
    provider: str, name: str, model: type[BaseModel], apply: SectionApply
) -> None:
    _check_name("scenario section", name)
    plugins = _for(provider)
    base_fields = PROVIDER_MOCKS[provider].scenario_model.model_fields
    if name in base_fields or name in plugins.sections:
        raise PluginError(f"Scenario section {name!r} already exists")
    plugins.sections[name] = ScenarioSection(name, model, apply)


def reset_plugins() -> None:
    """Forget every plugin registration (tests)."""
    _PLUGINS.clear()


def load_plugins(names: Sequence[str]) -> list[str]:
    """Load and run each plugin in ``PROVIDER_MOCK_PLUGINS``, in order."""
    loaded = load_entry_points(
        ENTRY_POINT_GROUP,
        names,
        noun="provider mock plugin",
        setting="PROVIDER_MOCK_PLUGINS",
        error=PluginError,
    )
    return [name for name, _, _ in loaded]


def plugin_names_from(environment: Mapping[str, str]) -> list[str]:
    raw = environment.get("PROVIDER_MOCK_PLUGINS", "")
    return [n.strip() for n in raw.split(",") if n.strip()]


# --- what the framework reads -------------------------------------------------


def _plugins(mock: ProviderMock) -> ProviderPlugins:
    return _PLUGINS.get(mock.slug) or ProviderPlugins()


def operations_for(mock: ProviderMock) -> Mapping[str, Operation]:
    """The built-in operations and every plugin's."""
    added = _plugins(mock).operations
    return {**mock.operations, **added} if added else mock.operations


def scenario_dirs_for(mock: ProviderMock) -> list[Path]:
    return [mock.scenario_dir, *_plugins(mock).scenario_dirs]


def scenario_model_for(mock: ProviderMock) -> type[BaseModel]:
    """The provider's scenario model with every plugin section (optional)."""
    sections = _plugins(mock).sections
    if not sections:
        return mock.scenario_model
    fields: dict[str, object] = {
        name: (section.model | None, None) for name, section in sections.items()
    }
    return create_model(  # type: ignore[call-overload]
        f"{mock.scenario_model.__name__}WithPlugins",
        __base__=mock.scenario_model,
        **fields,
    )


def prepare_world(mock: ProviderMock, world: World, scenario: BaseModel | None) -> None:
    """Give a new world every plugin's state, then apply the scenario's
    plugin sections."""
    plugins = _plugins(mock)
    for name, model in plugins.states.items():
        world.plugin_state[name] = model()
    if scenario is None:
        return
    for name, section in plugins.sections.items():
        value = getattr(scenario, name, None)
        if value is not None:
            section.apply(world, value)
