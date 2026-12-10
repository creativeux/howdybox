"""The VoIP.ms provider mock.

``VOIPMS_MOCK`` describes VoIP.ms to the provider-neutral engine: its wire
format, the methods it serves (``handlers.py``) and which parameters are
secret. Its slug is the app's VoIP.ms adapter slug.
"""

from collections.abc import Mapping

from app.devtools.provider_mocks import (
    Operation,
    ProviderRequest,
    WireAdapter,
    World,
)
from app.devtools.provider_mocks.clock import SystemClock
from app.devtools.provider_mocks.voipms.handlers import OPERATIONS
from app.devtools.provider_mocks.voipms.wire import VoipMsWire
from app.devtools.provider_mocks.voipms.world import SECRET_PARAMS, VoipMsWorld

SLUG = "voipms"


class VoipMsMock:
    slug: str = SLUG
    wire: WireAdapter = VoipMsWire()
    operations: Mapping[str, Operation] = OPERATIONS
    secret_params: frozenset[str] = SECRET_PARAMS

    def check_credentials(
        self, world: World, request: ProviderRequest
    ) -> tuple[str, str] | None:
        if request.credentials is None:
            return ("missing_credentials", "Missing API credentials")
        return None

    def unknown_operation(self, operation: str) -> tuple[str, str]:
        if not operation:
            return ("missing_method", "Missing method")
        return ("invalid_method", "Invalid method")

    def new_world(self) -> VoipMsWorld:
        """A world for a running server: real time, real waits."""
        return VoipMsWorld(clock=SystemClock())


VOIPMS_MOCK = VoipMsMock()

__all__ = ["SLUG", "VOIPMS_MOCK", "VoipMsMock", "VoipMsWorld"]
