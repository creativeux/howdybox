"""Provider mocks: stand-ins for a phone provider's API, for local
development, automation and the test suite.

This package is provider-neutral. Each provider lives in a sub-package
(``voipms/``) and describes itself as a ``ProviderMock``: how its requests and
answers look on the wire, which operations it serves and how, which
parameters are secret, and how to make a fresh world. Everything else (the
engine, faults, the call log, the front ends) is shared, so a second provider
adds a sub-package and reuses the rest.

See ``specs/2026-12-10_feature_voipmsMockServer/spec.md``.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from pydantic import BaseModel, JsonValue

from app.devtools.provider_mocks.calllog import CallLog
from app.devtools.provider_mocks.clock import Clock
from app.devtools.provider_mocks.concurrency import LoopLock
from app.devtools.provider_mocks.faults import FaultEngine, OperationKind
from app.devtools.provider_mocks.outcome import Payload, RawResponse, Reply

if TYPE_CHECKING:
    from app.devtools.provider_mocks.scenarios import ScenarioBase


@dataclass(frozen=True)
class Credentials:
    username: str | None
    password: str | None = field(repr=False)


@dataclass(frozen=True)
class RawRequest:
    """One request as it arrived, before the provider's wire reads it."""

    method: str
    path: str
    query: Mapping[str, str]
    body: bytes = b""


@dataclass(frozen=True)
class ProviderRequest:
    """One call, in the provider's own terms."""

    operation: str  # VoIP.ms: the ``method`` query parameter
    params: Mapping[str, JsonValue]  # strings for VoIP.ms; JSON values elsewhere
    credentials: Credentials | None


@dataclass(frozen=True)
class WireRoute:
    path: str
    methods: tuple[str, ...]


class WireAdapter(Protocol):
    """How a provider's requests and answers look on the wire."""

    routes: Sequence[WireRoute]

    def parse(self, request: RawRequest) -> ProviderRequest: ...

    def encode(self, reply: Reply) -> RawResponse: ...

    def encode_error(self, status: str, message: str) -> RawResponse: ...


class World(Protocol):
    """What the engine needs from any provider's state."""

    faults: FaultEngine
    call_log: CallLog
    clock: Clock
    lock: LoopLock
    # Plugins' state, by the name each registered (``plugins.py``).
    plugin_state: dict[str, BaseModel]

    def snapshot(self) -> BaseModel:
        """The whole state for ``GET /_mock/state``, credentials omitted."""
        ...


Handler = Callable[[World, ProviderRequest], Payload]


@dataclass(frozen=True)
class Operation:
    name: str
    kind: OperationKind
    handler: Handler


class EventError(ValueError):
    """An event cannot be applied to this world (an unknown line, say). The
    control API answers 409 with the message."""


@dataclass(frozen=True)
class MockEvent:
    """Something that happens at the provider without an API call (an
    adapter registers, a call is made): ``POST /_mock/events/<name>`` and a
    scenario's ``app_seed`` steps. ``apply`` runs under the world's lock and
    returns what it did, as JSON."""

    name: str
    model: type[BaseModel]
    apply: Callable[[World, BaseModel], JsonValue]


@dataclass(frozen=True)
class MockSettings:
    """The world's adjustable behaviour: ``PUT /_mock/settings``."""

    model: type[BaseModel]
    apply: Callable[[World, BaseModel], JsonValue]


class ProviderMock(Protocol):
    slug: str  # equals the app's provider adapter slug
    wire: WireAdapter
    operations: Mapping[str, Operation]
    secret_params: frozenset[str]
    # The provider's scenario files and the model that validates them.
    scenario_dir: Path
    scenario_model: "type[ScenarioBase]"
    events: Mapping[str, MockEvent]
    settings: MockSettings | None

    def world_from_scenario(self, scenario: "ScenarioBase", clock: Clock) -> World:
        """A fresh world in this scenario (its faults are armed by the
        loader)."""
        ...

    def check_credentials(
        self, world: World, request: ProviderRequest
    ) -> tuple[str, str] | None:
        """``(status, message)`` to refuse the call, or ``None`` to serve it."""
        ...

    def unknown_operation(self, operation: str) -> tuple[str, str]:
        """The ``(status, message)`` for an operation the mock does not serve."""
        ...


class ProviderMockRegistrationError(ValueError):
    """A provider mock could not be registered (duplicate slug)."""


PROVIDER_MOCKS: dict[str, ProviderMock] = {}


def register_provider_mock(mock: ProviderMock) -> None:
    if mock.slug in PROVIDER_MOCKS:
        msg = f"A provider mock is already registered for {mock.slug!r}"
        raise ProviderMockRegistrationError(msg)
    PROVIDER_MOCKS[mock.slug] = mock


def get_provider_mock(slug: str) -> ProviderMock | None:
    return PROVIDER_MOCKS.get(slug)


def reset_provider_mocks() -> None:
    PROVIDER_MOCKS.clear()
