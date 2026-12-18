"""Fixtures for the WS8b behaviour suite (spec §9.4).

Each test gets one household on a real SQLite database, reached through the
real API, with a real ``provider_account`` row (``get_provider`` runs
unpatched). The clock where pushes read it is pinned by ``clock``.

Variants: ``voipms-dedicated`` runs every scenario; ``voipms-shared`` runs
the tests marked ``smoke``. The memory variant joins at P5.
"""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from app.config import settings
from app.providers.credentials import register_credential_resolver
from app.services.provisioning import register_strategy
from tests.parity.conftest import frozen_datetime
from tests.parity.harness import Env, environment

# Imported, never edited (R11).
from tests.test_shared_tenancy_isolation import (  # noqa: F401
    ManagedStrategy,
    OperatorResolver,
    _key,
)

# Wednesday 15 July 2026, noon Eastern: summer.
PUSHED_AT = datetime(2026, 7, 15, 16, 0, tzinfo=UTC)

VARIANTS = ("voipms-dedicated", "voipms-shared")


def pytest_configure(config) -> None:
    config.addinivalue_line(
        "markers", "smoke: also run on the voipms-shared variant (§9.4)"
    )
    config.addinivalue_line("markers", "boxes(n): household mailboxes (default 1)")


def pytest_generate_tests(metafunc) -> None:
    if "variant" in metafunc.fixturenames:
        smoke = metafunc.definition.get_closest_marker("smoke") is not None
        metafunc.parametrize("variant", VARIANTS if smoke else VARIANTS[:1])


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch):
    """Pin ``datetime.now`` where a push reads it. Returns a function to move
    it (B20 pushes on one date and decides on another)."""

    def freeze(at: datetime = PUSHED_AT) -> None:
        cls = frozen_datetime(at)
        for module in (
            "app.repositories.voipms.reference_clock",
            "app.services.diagnostics",
            "app.repositories.voipms.scope",
        ):
            monkeypatch.setattr(f"{module}.datetime", cls)

    freeze()
    return freeze


@pytest.fixture
def env(request, variant: str, tmp_path, clock, monkeypatch) -> Iterator[Env]:
    tenancy = variant.removeprefix("voipms-")
    if tenancy == "shared":
        # The root conftest resets the registries after each test.
        register_credential_resolver(OperatorResolver())
        register_strategy(ManagedStrategy())
        monkeypatch.setattr(settings, "provisioning_strategy", "managed_test")
    marker = request.node.get_closest_marker("boxes")
    boxes = marker.args[0] if marker else 1
    with environment(tmp_path, tenancy, boxes) as e:
        yield e
