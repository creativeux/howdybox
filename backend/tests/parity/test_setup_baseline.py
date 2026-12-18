"""The setup baseline's own guarantees (WS8b-2 spec §7.1, §7.3): it is
frozen, has one file per scenario and tenancy, never touches the call-policy
set (or the other way round), sees setup's windows on the frozen clock, and
keeps every password a token."""

import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.models.wizard import BillingType, WizardPath
from app.repositories.phone import PhoneRepository
from app.repositories.wizard import PENDING_DID_ORDER_KEY, WizardRepository
from app.services.e911 import _recently_started
from app.services.wizard import _may_still_arrive
from tests.parity import conftest, harness
from tests.parity.conftest import FROZEN_AT
from tests.parity.harness import BaselineSet, read_v0_hashes, v0_hashes
from tests.parity.setup_harness import (
    SETUP_REFERENCE,
    active_setup_set,
    setup_set,
    tokenise,
    untokenised_passwords,
)
from tests.parity.test_setup_parity import SCENARIOS

# The main-line commit setup-v0 records (WS8b-2 P1: main after the spec).
SETUP_V0_BASE = "0b27329cc9dddd29c67714910bf5c35c870a7a9c"


def _files(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*.json")}


def test_setup_v0_is_frozen() -> None:
    reference = setup_set()
    base, recorded = read_v0_hashes(reference.hashes)
    assert base == SETUP_V0_BASE, f"{reference.hashes.name} records another base"
    assert recorded == v0_hashes(reference.v0), (
        f"baseline/{SETUP_REFERENCE} changed, gained or lost a file; it is frozen"
    )


def test_one_setup_baseline_per_scenario_and_tenancy() -> None:
    expected = {
        f"{tenancy}/{s.name}.json" for s in SCENARIOS for tenancy in s.tenancies
    }
    assert _files(setup_set().current) == expected
    assert _files(setup_set().v0) <= expected, "a setup-v0 file has no scenario"


# --- the two sets stay apart --------------------------------------------------------


@pytest.fixture
def scratch(tmp_path, monkeypatch: pytest.MonkeyPatch) -> BaselineSet:
    """A scratch call-policy set (the module's names) and a scratch setup
    set beside it."""
    monkeypatch.setattr(harness, "V0", tmp_path / "v0")
    monkeypatch.setattr(harness, "CURRENT", tmp_path / "current")
    monkeypatch.setattr(harness, "V0_HASHES", tmp_path / "v0.sha256")
    monkeypatch.delenv("REGENERATE_PARITY", raising=False)
    real = setup_set()
    return BaselineSet(
        v0=tmp_path / "setup-v0",
        current=tmp_path / "setup-current",
        hashes=tmp_path / "setup-v0.sha256",
        record_mode=real.record_mode,
        deviations=real.deviations,
        owns=real.owns,
        frozen_message=real.frozen_message,
    )


def _record(calls: list[str]) -> dict:
    return {
        "scenario": "s",
        "tenancy": "dedicated",
        "deviations": [],
        "steps": [{"calls": calls}],
    }


def test_a_setup_recording_leaves_the_call_policy_set_alone(
    scratch: BaselineSet, monkeypatch, tmp_path
) -> None:
    monkeypatch.setenv("REGENERATE_PARITY", "v0")
    harness.check(_record(["a"]))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.json")}

    monkeypatch.setenv("REGENERATE_PARITY", "setup-v0")
    harness.check(_record(["a"]))  # the call-policy set only checks
    harness.check(_record(["b"]), scratch)  # the setup set records
    with pytest.raises(AssertionError, match="differs from its baseline"):
        harness.check(_record(["b"]))  # and the call-policy set still checks

    assert {p: p.read_bytes() for p in (tmp_path / "v0").rglob("*.json")} == {
        p: b for p, b in before.items() if (tmp_path / "v0") in p.parents
    }
    assert _files(scratch.v0) == {"dedicated/s.json"}


def test_a_call_policy_recording_leaves_the_setup_set_alone(
    scratch: BaselineSet, monkeypatch
) -> None:
    monkeypatch.setenv("REGENERATE_PARITY", "setup-v0")
    harness.check(_record(["a"]), scratch)
    monkeypatch.setenv("REGENERATE_PARITY", "v0")
    harness.check(_record(["b"]))  # the call-policy set records
    with pytest.raises(AssertionError, match="differs from its baseline"):
        harness.check(_record(["b"]), scratch)  # the setup set only checks


def test_a_setup_deviation_must_be_reviewed(scratch: BaselineSet, monkeypatch) -> None:
    monkeypatch.setenv("REGENERATE_PARITY", "setup-v0")
    harness.check(_record(["a"]), scratch)
    monkeypatch.setenv("REGENERATE_PARITY", "setup-D1")
    with pytest.raises(AssertionError, match="not a reviewed deviation"):
        harness.check(_record(["b"]), scratch)


def test_a_frozen_setup_v0_is_not_rewritten(scratch: BaselineSet, monkeypatch) -> None:
    scratch.hashes.write_text("base x\n")
    monkeypatch.setenv("REGENERATE_PARITY", "setup-v0")
    with pytest.raises(AssertionError, match="frozen"):
        harness.check(_record(["a"]), scratch)


def test_a_setup_v1_run_records_setup_v1(
    scratch: BaselineSet, monkeypatch, tmp_path
) -> None:
    """The re-recording rule (spec §7.3): ``setup-v1`` records its own set
    beside a frozen ``setup-v0`` and is not taken for a deviation."""
    monkeypatch.setattr("tests.parity.setup_harness.HERE", tmp_path)
    monkeypatch.setenv("REGENERATE_PARITY", "setup-v1")
    active = active_setup_set()
    assert active.record_mode == "setup-v1"
    assert active.v0 == tmp_path / "baseline" / "setup-v1"
    assert "setup-v1 is frozen" in active.frozen_message
    harness.check(_record(["a"]), active)
    assert _files(active.v0) == {"dedicated/s.json"}
    monkeypatch.delenv("REGENERATE_PARITY")
    assert active_setup_set().record_mode == SETUP_REFERENCE


@pytest.mark.parametrize(
    ("mode", "recorded"),
    [("v0", None), ("setup-v0", "setup-v0"), ("setup-v1", "setup-v1")],
)
def test_each_recording_mode_names_its_own_set(
    mode: str, recorded: str | None, monkeypatch
) -> None:
    monkeypatch.setenv("REGENERATE_PARITY", mode)
    found = conftest._recording()
    assert (found.record_mode if found else None) == recorded


@pytest.mark.parametrize("mode", ["", "D4", "setup-D1"])
def test_a_deviation_mode_records_no_set(mode: str, monkeypatch) -> None:
    monkeypatch.setenv("REGENERATE_PARITY", mode)
    with pytest.raises(LookupError):
        conftest._recording()


# --- the clock (spec §7.1) ---------------------------------------------------------


def test_setup_windows_read_and_write_the_frozen_clock(tmp_path, setup_clock) -> None:
    """Every module that writes a time a setup window compares against
    writes the frozen one, and both comparisons read it. A module missed
    here would make a window silently always open (or never)."""
    engine = create_engine(f"sqlite:///{tmp_path / 'clock.db'}")
    SQLModel.metadata.create_all(engine)
    account = uuid.uuid4()
    with Session(engine) as s:
        wizard = WizardRepository(s)  # app.repositories.wizard
        ws = wizard.create_session(uuid.uuid4(), account, WizardPath.FULL)
        assert ws.created_at == FROZEN_AT  # app.models.wizard's default factory
        wizard.set_pending_did_order(ws.id, "7205550199")
        pending = dict(ws.step_data[PENDING_DID_ORDER_KEY])
        assert pending["ordered_at"] == FROZEN_AT.isoformat()

        phones = PhoneRepository(s)  # app.repositories.phone
        phone = phones.create(account, "7205550199", BillingType.PER_MINUTE)
        phone = phones.update(phone.id, e911_configured=True)
        assert phone.updated_at == FROZEN_AT

        wizard.deactivate_session(ws.id)  # what _just_finished compares with
        assert ws.updated_at == FROZEN_AT

        # app.services.wizard and app.services.e911 compare on the same clock.
        assert _may_still_arrive(pending) and _recently_started(phone)
        # The order window (10 minutes) closes before the 911 one (15).
        setup_clock(FROZEN_AT + timedelta(minutes=11))
        assert not _may_still_arrive(pending) and _recently_started(phone)
        setup_clock(FROZEN_AT + timedelta(minutes=16))
        assert not _recently_started(phone)
    engine.dispose()


# --- secrets (spec §7.1) -----------------------------------------------------------


def test_each_secret_gets_its_own_token_in_first_seen_order() -> None:
    record = {
        "a": {"sip_password": "Second-pw!"},
        "b": ["First-pw", "Second-pw!", {"password": "First-pw"}],
    }
    assert tokenise(record, ["Second-pw!", "First-pw"]) == {
        "a": {"sip_password": "<secret#1>"},
        "b": ["<secret#2>", "<secret#1>", {"password": "<secret#2>"}],
    }


def test_an_unknown_password_is_caught() -> None:
    record = {
        "steps": [{"body": {"api_password": "<secret#1>"}}],
        "state": {"line_password": "plain-text", "password": ""},
    }
    assert untokenised_passwords(record) == ["state/line_password"]
