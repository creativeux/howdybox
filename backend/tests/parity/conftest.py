"""Fixtures for the WS8b parity harness (spec §8.1)."""

import itertools
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime, tzinfo

import pytest

from app.config import settings
from app.providers.credentials import register_credential_resolver
from app.services.provisioning import register_strategy
from tests.parity.harness import (
    SETUP_MODE_PREFIX,
    V0,
    V0_FROZEN,
    V0_HASHES,
    BaselineSet,
    regenerate_mode,
    write_v0_hashes,
)
from tests.parity.setup_harness import setup_set

# Imported, never edited (R11): the encryption key fixture (autouse here
# too), and the shared-tenancy operator and strategy.
from tests.test_shared_tenancy_isolation import (  # noqa: F401
    ManagedStrategy,
    OperatorResolver,
    _key,
)

# Wednesday 15 July 2026, noon in US Eastern: summer, so Eastern and Denver
# keep their usual two-hour offset, and inside the scenarios' weekday hours.
FROZEN_AT = datetime(2026, 7, 15, 16, 0, tzinfo=UTC)


def frozen_datetime(at: datetime) -> type[datetime]:
    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "FrozenDatetime":  # type: ignore[override]
            moment = at.astimezone(tz) if tz is not None else at.replace(tzinfo=None)
            return cls.combine(moment.date(), moment.timetz())

    return FrozenDatetime


@pytest.fixture
def frozen_clock(monkeypatch: pytest.MonkeyPatch):
    """Pin ``datetime.now`` wherever a recorded value comes from it: the
    reference-clock conversion, the diagnostic's in-hours check and the
    provider's date. Returns a function to move it. The parity test also
    fails a recording that contains the real date, so a new clock read
    cannot slip in unnoticed."""

    def freeze(at: datetime = FROZEN_AT) -> None:
        cls = frozen_datetime(at)
        monkeypatch.setattr("app.repositories.voipms.reference_clock.datetime", cls)
        monkeypatch.setattr("app.services.diagnostics.datetime", cls)
        # The provider's "today" (a shared line's next billing date).
        monkeypatch.setattr("app.repositories.voipms.scope.datetime", cls)

    freeze()
    return freeze


# Where setup's windows read and write the time (WS8b-2 spec §7.1): the
# services compare (``_may_still_arrive``, ``_recently_started``,
# ``_just_finished``) against times the repositories and the models' default
# factories wrote. Both sides must read the frozen clock.
SETUP_CLOCK_WRITERS = (
    "app.repositories.wizard",
    "app.repositories.phone",
    "app.models.wizard",
)
SETUP_CLOCK_READERS = ("app.services.wizard", "app.services.e911")


@pytest.fixture
def setup_clock(monkeypatch: pytest.MonkeyPatch, frozen_clock):
    """``frozen_clock``, plus setup's own clock reads. Returns a function to
    move it."""

    def freeze(at: datetime = FROZEN_AT) -> None:
        frozen_clock(at)
        cls = frozen_datetime(at)
        for module in (*SETUP_CLOCK_WRITERS, *SETUP_CLOCK_READERS):
            monkeypatch.setattr(f"{module}.datetime", cls)

    freeze()
    return freeze


@pytest.fixture(autouse=True)
def deterministic_randbelow(monkeypatch: pytest.MonkeyPatch) -> None:
    """Shared tenancy allocates mailbox numbers with ``secrets.randbelow``
    (WS6). Give it a fixed sequence, wherever the caller lives, so the
    recorded mailbox is the same every run (3000, 3001, … for
    ``1000 + randbelow(9000)``; well clear of the mock's 5000+ ids)."""
    sequence = itertools.count(2000)
    monkeypatch.setattr("secrets.randbelow", lambda n: next(sequence) % n)


@pytest.fixture(params=["dedicated", "shared"])
def tenancy(request, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    # The root conftest's autouse fixtures reset the resolver and strategy
    # registries after every test; monkeypatch restores the setting.
    if request.param == "shared":
        register_credential_resolver(OperatorResolver())
        register_strategy(ManagedStrategy())
        monkeypatch.setattr(settings, "provisioning_strategy", "managed_test")
    yield request.param


def _recording() -> BaselineSet | None:
    """The set a ``REGENERATE_PARITY`` value records, if it records one."""
    mode = regenerate_mode()
    if mode == "v0":
        return None  # the call-policy set (the module's own names)
    if mode.startswith(SETUP_MODE_PREFIX) and mode.removeprefix(
        SETUP_MODE_PREFIX
    ).startswith("v"):
        return setup_set(mode)
    raise LookupError(mode)


def pytest_sessionstart(session) -> None:
    # A recording starts from nothing: no hash file and no recording
    # directory, so a partial run cannot leave files from two recordings side
    # by side. Each set is refused on its own files only.
    try:
        recording = _recording()
    except LookupError:
        return
    if recording is None:
        if V0_HASHES.exists() or V0.exists():
            pytest.exit(V0_FROZEN, returncode=2)
    elif recording.hashes.exists() or recording.v0.exists():
        pytest.exit(recording.frozen_message, returncode=2)


def pytest_sessionfinish(session, exitstatus) -> None:
    try:
        recording = _recording()
    except LookupError:
        return
    if exitstatus == 0:
        # The main-line commit the recording describes; the branch itself
        # carries only the harness and the mock.
        base = subprocess.run(
            ["git", "merge-base", "HEAD", "origin/main"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        write_v0_hashes(base, recording)
