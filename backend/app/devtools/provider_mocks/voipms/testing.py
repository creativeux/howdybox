"""VoIP.ms test helpers, for core's tests and a deployment's.

- ``voipms_world(scenario)``: a world in a named scenario (or an empty
  one), on a clock the test controls.
- ``voipms_client(world)``: the real ``VoipMsClient``, served by the mock
  in-process.
- ``use_world(world)``: every VoIP.ms client the app builds (adapter, wizard)
  is served by ``world`` until the block ends; yields a ``ClientRecorder``
  showing which clients were built, with what username, and how often each
  was closed.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from app.clients.voipms import VoipMsClient
from app.clients.voipms_transport import DEFAULT_TIMEOUT_SECONDS
from app.devtools.provider_mocks.clock import ManualClock
from app.devtools.provider_mocks.engine import MockEngine
from app.devtools.provider_mocks.plugins import prepare_world
from app.devtools.provider_mocks.scenarios import load_world
from app.devtools.provider_mocks.testing import engine_transport
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK
from app.devtools.provider_mocks.voipms.world import VoipMsWorld
from app.repositories.voipms.client_factory import (
    set_client_factory,
)

TEST_USERNAME = "operator@example.com"
TEST_PASSWORD = "mock-password"


def voipms_world(scenario: str | None = None) -> VoipMsWorld:
    """An empty world, or one in ``scenario``; time moves only when the test
    advances ``world.clock``."""
    if scenario is None:
        empty = VoipMsWorld()
        prepare_world(VOIPMS_MOCK, empty, None)  # plugins' state
        return empty
    world = load_world(VOIPMS_MOCK, scenario, ManualClock())
    if not isinstance(world, VoipMsWorld):
        raise TypeError("the VoIP.ms mock made another provider's world")
    return world


def voipms_client(
    world: VoipMsWorld,
    *,
    username: str = TEST_USERNAME,
    password: str = TEST_PASSWORD,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    on_close: Callable[[], None] | None = None,
) -> VoipMsClient:
    """The real client, served by ``world`` in-process."""
    transport = engine_transport(MockEngine(VOIPMS_MOCK, world), on_close=on_close)
    return VoipMsClient(username, password, http_transport=transport, timeout=timeout)


@dataclass
class BuiltClient:
    username: str
    password: str = field(repr=False)
    closes: int = 0


@dataclass
class ClientRecorder:
    world: VoipMsWorld
    built: list[BuiltClient] = field(default_factory=list)

    @property
    def credentials(self) -> list[tuple[str, str]]:
        return [(b.username, b.password) for b in self.built]


@contextmanager
def use_world(world: VoipMsWorld) -> Iterator[ClientRecorder]:
    recorder = ClientRecorder(world)

    def factory(username: str, password: str) -> VoipMsClient:
        built = BuiltClient(username, password)
        recorder.built.append(built)

        def closed() -> None:
            built.closes += 1

        return voipms_client(
            world, username=username, password=password, on_close=closed
        )

    previous = set_client_factory(factory)
    try:
        yield recorder
    finally:
        set_client_factory(previous)
