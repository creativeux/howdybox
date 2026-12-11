"""Resolving a number to its line never logs the number (spec §10.4)."""

import logging

from app.devtools.provider_mocks import faults as F
from app.devtools.provider_mocks.voipms.testing import voipms_client
from app.devtools.provider_mocks.voipms.world import Did, VoipMsWorld
from app.repositories.voipms.routing import resolve_did_to_sub_account
from app.repositories.voipms.scope import VoipMsAccess


async def test_a_failed_resolution_logs_no_number(caplog) -> None:
    world = VoipMsWorld()
    world.dids.append(Did("7205550101", "tc:42"))
    world.faults.add(F.on("getTimeConditions", effect=F.http(500)))
    access = VoipMsAccess(voipms_client(world))
    with caplog.at_level(logging.WARNING, logger="app.repositories.voipms.routing"):
        assert await resolve_did_to_sub_account(access, "7205550101") is None
    assert "Failed to resolve a number" in caplog.text
    assert "7205550101" not in caplog.text
