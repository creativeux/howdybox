"""The VoIP.ms provider mock.

``VOIPMS_MOCK`` describes VoIP.ms to the provider-neutral engine: its wire
format, the methods it serves (``handlers.py``) and which parameters are
secret. Its slug is the app's VoIP.ms adapter slug.
"""

from collections.abc import Mapping
from pathlib import Path

from app.devtools.provider_mocks import (
    MockEvent,
    MockSettings,
    Operation,
    ProviderRequest,
    WireAdapter,
    World,
)
from app.devtools.provider_mocks.clock import Clock, SystemClock
from app.devtools.provider_mocks.scenarios import ScenarioBase
from app.devtools.provider_mocks.voipms.events import EVENTS, SETTINGS
from app.devtools.provider_mocks.voipms.handlers import OPERATIONS
from app.devtools.provider_mocks.voipms.scenario import (
    VoipMsScenario,
    world_from_scenario,
)
from app.devtools.provider_mocks.voipms.wire import VoipMsWire
from app.devtools.provider_mocks.voipms.world import SECRET_PARAMS, VoipMsWorld

SLUG = "voipms"


class VoipMsMock:
    slug: str = SLUG
    wire: WireAdapter = VoipMsWire()
    operations: Mapping[str, Operation] = OPERATIONS
    secret_params: frozenset[str] = SECRET_PARAMS
    scenario_dir: Path = Path(__file__).parent / "scenarios"
    scenario_model: type[ScenarioBase] = VoipMsScenario
    events: Mapping[str, MockEvent] = EVENTS
    settings: MockSettings | None = SETTINGS

    def check_credentials(
        self, world: World, request: ProviderRequest
    ) -> tuple[str, str] | None:
        if request.credentials is None:
            return ("missing_credentials", "Missing API credentials")
        if not isinstance(world, VoipMsWorld):
            raise TypeError("the VoIP.ms mock serves a VoipMsWorld")
        account = world.account
        if account.username and (
            request.credentials.username != account.username
            or request.credentials.password != account.password
        ):
            return ("invalid_credentials", "Username or password is incorrect")
        if not account.ip_whitelisted:
            return ("ip_not_enabled", "This IP is not enabled for API use")
        return None

    def unknown_operation(self, operation: str) -> tuple[str, str]:
        if not operation:
            return ("missing_method", "Missing method")
        return ("invalid_method", "Invalid method")

    def world_from_scenario(self, scenario: ScenarioBase, clock: Clock) -> VoipMsWorld:
        if not isinstance(scenario, VoipMsScenario):
            raise TypeError("a VoIP.ms world comes from a VoipMsScenario")
        return world_from_scenario(scenario, clock)

    def new_world(self) -> VoipMsWorld:
        """A world for a running server: real time, real waits."""
        return VoipMsWorld(clock=SystemClock())


VOIPMS_MOCK = VoipMsMock()

__all__ = ["SLUG", "VOIPMS_MOCK", "VoipMsMock", "VoipMsWorld"]
