"""Fixtures for the WS8b behaviour suite (spec §9.4).

Each test gets one household on a real SQLite database, reached through the
real API, with a real ``provider_account`` row (``get_provider`` runs
unpatched). The clock where pushes read it is pinned by ``clock``.

Variants (§9.4): ``voipms-dedicated`` and ``memory`` run every scenario,
except that tests marked ``voipms_only`` (they read or edit the VoIP.ms world)
skip ``memory``; ``voipms-shared`` runs the tests marked ``smoke``.

``@pytest.mark.deviation(id, why, variants=...)`` is a strict xfail on the
listed variants only (§9.4 "Xfails by variant").
"""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from app.config import settings
from app.providers.credentials import register_credential_resolver
from app.services.provisioning import register_strategy
from tests.fakes.memory_provider import MemoryProviderState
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

DEDICATED, MEMORY, SHARED = "voipms-dedicated", "memory", "voipms-shared"
VOIPMS = (DEDICATED, SHARED)
ALL = (DEDICATED, MEMORY, SHARED)


def pytest_configure(config) -> None:
    config.addinivalue_line(
        "markers", "smoke: also run on the voipms-shared variant (§9.4)"
    )
    config.addinivalue_line("markers", "boxes(n): household mailboxes (default 1)")
    config.addinivalue_line(
        "markers", "voipms_only: reads or edits the VoIP.ms world (no memory run)"
    )
    config.addinivalue_line(
        "markers",
        "deviation(id, why, variants): strict xfail on those variants (§9.4)",
    )


def pytest_generate_tests(metafunc) -> None:
    if "variant" in metafunc.fixturenames:
        node = metafunc.definition
        variants = [DEDICATED]
        if node.get_closest_marker("voipms_only") is None:
            variants.append(MEMORY)
        if node.get_closest_marker("smoke") is not None:
            variants.append(SHARED)
        metafunc.parametrize("variant", variants)


def pytest_collection_modifyitems(items) -> None:
    for item in items:
        marker = item.get_closest_marker("deviation")
        callspec = getattr(item, "callspec", None)
        if marker is None or callspec is None:
            continue
        deviation, why = marker.args
        variants = marker.kwargs.get("variants", VOIPMS)
        if callspec.params.get("variant") in variants:
            item.add_marker(
                pytest.mark.xfail(strict=True, reason=f"{deviation}: {why}")
            )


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
    marker = request.node.get_closest_marker("boxes")
    boxes = marker.args[0] if marker else 1
    if variant == MEMORY:
        with environment(
            tmp_path, "dedicated", boxes, memory=MemoryProviderState()
        ) as e:
            yield e
        return
    tenancy = variant.removeprefix("voipms-")
    if tenancy == "shared":
        # The root conftest resets the registries after each test.
        register_credential_resolver(OperatorResolver())
        register_strategy(ManagedStrategy())
        monkeypatch.setattr(settings, "provisioning_strategy", "managed_test")
    with environment(tmp_path, tenancy, boxes) as e:
        yield e
