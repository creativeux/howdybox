"""The baseline's own guarantees (WS8b spec §8.1, §8.3): v0 is frozen, every
scenario has exactly one baseline file per tenancy, and the check refuses a
difference that cites no reviewed deviation."""

from pathlib import Path

import pytest

from tests.parity import harness
from tests.parity.harness import CURRENT, V0, read_v0_hashes, v0_hashes
from tests.parity.test_call_policy_parity import SCENARIOS


def _files(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*.json")}


# The main-line commit v0 records (P1; ``origin/main`` at or after 99b76a2).
V0_BASE = "c869c5bd768874a5ef8c7b1d2237b6a739df8c4e"


def test_v0_is_frozen() -> None:
    base, recorded = read_v0_hashes()
    assert base == V0_BASE, "v0.sha256 records a different base commit"
    assert recorded == v0_hashes(), (
        "baseline/v0 changed, gained or lost a file; v0 is frozen (spec §8.1)"
    )


def test_one_baseline_per_scenario_and_tenancy() -> None:
    expected = {
        f"{tenancy}/{s.name}.json" for s in SCENARIOS for tenancy in s.tenancies
    }
    # Every scenario has a current file. A scenario added after P1 has no v0
    # file, so check() requires its current file to cite a deviation.
    assert _files(CURRENT) == expected
    assert _files(V0) <= expected, "a v0 file has no scenario"


# --- the check itself, on a scratch baseline ---------------------------------------


@pytest.fixture
def scratch(tmp_path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(harness, "V0", tmp_path / "v0")
    monkeypatch.setattr(harness, "CURRENT", tmp_path / "current")
    monkeypatch.setattr(harness, "V0_HASHES", tmp_path / "v0.sha256")
    monkeypatch.delenv("REGENERATE_PARITY", raising=False)
    return tmp_path


def _record(calls: list[str]) -> dict:
    return {
        "scenario": "s",
        "tenancy": "dedicated",
        "deviations": [],
        "steps": [{"calls": calls}],
    }


def _baseline(monkeypatch: pytest.MonkeyPatch, record: dict) -> None:
    monkeypatch.setenv("REGENERATE_PARITY", "v0")
    harness.check(record)
    monkeypatch.delenv("REGENERATE_PARITY")


def test_an_unchanged_scenario_passes(scratch, monkeypatch) -> None:
    _baseline(monkeypatch, _record(["a"]))
    harness.check(_record(["a"]))


def test_a_difference_from_current_fails(scratch, monkeypatch) -> None:
    _baseline(monkeypatch, _record(["a"]))
    with pytest.raises(AssertionError, match="differs from its baseline"):
        harness.check(_record(["b"]))


def test_regenerating_stamps_the_deviation(scratch, monkeypatch) -> None:
    _baseline(monkeypatch, _record(["a"]))
    monkeypatch.setenv("REGENERATE_PARITY", "D4")
    harness.check(_record(["b"]))
    monkeypatch.delenv("REGENERATE_PARITY")
    harness.check(_record(["b"]))  # current now differs from v0, citing D4
    stamped = harness._read(harness.baseline_path(harness.CURRENT, "dedicated", "s"))
    assert stamped is not None and stamped["deviations"] == ["D4"]


def test_an_unknown_deviation_is_refused(scratch, monkeypatch) -> None:
    _baseline(monkeypatch, _record(["a"]))
    monkeypatch.setenv("REGENERATE_PARITY", "D99")
    with pytest.raises(AssertionError, match="not a reviewed deviation"):
        harness.check(_record(["b"]))


def test_a_difference_from_v0_must_cite_a_known_deviation(scratch, monkeypatch) -> None:
    _baseline(monkeypatch, _record(["a"]))
    current = harness.baseline_path(harness.CURRENT, "dedicated", "s")
    harness._write(current, _record(["b"]))  # edited by hand, citing nothing
    with pytest.raises(AssertionError, match="cites no deviation"):
        harness.check(_record(["b"]))
    harness._write(current, {**_record(["b"]), "deviations": ["D99"]})
    with pytest.raises(AssertionError, match="unknown deviations"):
        harness.check(_record(["b"]))


def test_normalisation_names_ids_in_first_seen_order() -> None:
    record = {
        "a": "tc:5003",
        "b": ["5001", "5003"],
        "c": "3035550100",  # a DID is not an id, even where it contains one
        "id": "5bc5e1b4-0000-4000-8000-000000000001",
        "at": "2026-12-17T10:00:00+00:00",
    }
    normalised = harness.normalise(record, ["5001", "5003"])
    assert normalised == {
        "a": "tc:<id#1>",
        "b": ["<id#2>", "<id#1>"],
        "c": "3035550100",
        "id": "<uuid#1>",
        "at": "<ts>",
    }


def test_returning_to_v0_clears_the_citation(scratch, monkeypatch) -> None:
    _baseline(monkeypatch, _record(["a"]))
    monkeypatch.setenv("REGENERATE_PARITY", "D4")
    harness.check(_record(["b"]))
    harness.check(_record(["a"]))
    stamped = harness._read(harness.baseline_path(harness.CURRENT, "dedicated", "s"))
    assert stamped is not None and stamped["deviations"] == []


def test_v0_is_not_rewritten_once_frozen(scratch, monkeypatch) -> None:
    (scratch / "v0.sha256").write_text("base x\n")
    monkeypatch.setenv("REGENERATE_PARITY", "v0")
    with pytest.raises(AssertionError, match="frozen"):
        harness.check(_record(["a"]))
