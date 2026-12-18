"""The memory provider (WS8b §3.9, §9.2): a call-time provider registered by
an extension, with every capability flag it turns off checked end to end."""

import pytest
from sqlmodel import select

from app.config import settings
from app.models.parental_controls import AllowedContact, PhoneSchedule
from app.models.provider import ProviderAccount
from app.models.provisioning import ProviderTenancy
from app.providers.base import CapabilityUnavailableError
from app.providers.registry import PROVIDERS
from tests.fakes.memory_provider import (
    MEMORY,
    MEMORY_CAPABILITIES,
    MemoryAdapter,
    MemoryBoundProvider,
    MemoryProviderState,
)
from tests.parity.harness import DID, GRANDMA, WEEKDAY, Env, Step, environment, send


@pytest.fixture
def env(tmp_path):
    with environment(tmp_path, "dedicated", 1, memory=MemoryProviderState()) as e:
        yield e


def _ok(env: Env, method: str, path: str, body=None):
    status, payload = send(env, Step(method, path, body))
    assert status < 300, (status, payload)
    return payload


def test_the_extension_registers_the_adapter(env: Env) -> None:
    adapter = PROVIDERS[MEMORY]
    assert isinstance(adapter, MemoryAdapter)
    assert adapter.capabilities == MEMORY_CAPABILITIES
    assert not MEMORY_CAPABILITIES.stores_rules
    assert not MEMORY_CAPABILITIES.registration_tuning
    assert not MEMORY_CAPABILITIES.account_snapshot


def test_controls_go_through_the_contract_and_store_no_handles(env: Env) -> None:
    assert env.memory is not None
    _ok(env, "POST", "controls/enable", {})
    _ok(
        env,
        "POST",
        "contacts",
        {"phone_number": GRANDMA, "display_name": "Grandma", "emergency": False},
    )
    _ok(env, "PUT", "schedule", {"schedules": [WEEKDAY]})
    assert env.memory.calls == ["attach_line", "reconcile", "apply", "apply"]
    with env.session() as s:
        refs = [c.provider_ref for c in s.exec(select(AllowedContact))]
        refs += [w.provider_ref for w in s.exec(select(PhoneSchedule))]
    assert refs == ["", ""]


def test_a_failure_rolls_back_and_says_why(env: Env) -> None:
    assert env.memory is not None
    _ok(env, "POST", "controls/enable", {})
    env.memory.fail_next()
    status, payload = send(
        env,
        Step(
            "POST",
            "contacts",
            {"phone_number": GRANDMA, "display_name": "Grandma", "emergency": False},
        ),
    )
    assert status == 502 and payload["detail"]
    with env.session() as s:
        assert s.exec(select(AllowedContact)).first() is None


REMEDIATION_ROUTES = [
    ("GET", "/api/diagnostics/remediate/registration-interval/status"),
    ("POST", "/api/diagnostics/remediate/registration-interval"),
]


@pytest.mark.parametrize("method, path", REMEDIATION_ROUTES)
def test_registration_tuning_is_unavailable(
    env: Env, monkeypatch, method, path
) -> None:
    # A memory deployment: the account-level row is the memory provider's.
    monkeypatch.setattr(settings, "provider", MEMORY)
    status, payload = send(env, Step(method, path))
    assert status == 409, payload
    assert payload == {"detail": "Not available on this deployment"}


def test_the_snapshot_is_unavailable(env: Env) -> None:
    status, _ = send(env, Step("GET", f"/api/diagnostics/snapshot?did={DID}"))
    assert status == 409


def test_the_bound_provider_gates_before_building(env: Env) -> None:
    adapter = PROVIDERS[MEMORY]
    assert isinstance(adapter, MemoryAdapter)
    with env.session() as s:
        account = s.exec(select(ProviderAccount)).one()
        bound = adapter.bind(s, account, tenancy=ProviderTenancy.DEDICATED)
    with pytest.raises(CapabilityUnavailableError):
        bound.remediation()
    with pytest.raises(CapabilityUnavailableError):
        bound.account_snapshot()


@pytest.mark.parametrize("method, path", REMEDIATION_ROUTES)
def test_an_unavailable_remediation_still_closes_the_provider(
    env: Env, monkeypatch, method, path
) -> None:
    monkeypatch.setattr(settings, "provider", MEMORY)
    adapter = PROVIDERS[MEMORY]
    bound: list[MemoryBoundProvider] = []
    original = adapter.bind

    def recording_bind(*args, **kwargs):
        bound.append(original(*args, **kwargs))
        return bound[-1]

    monkeypatch.setattr(adapter, "bind", recording_bind)
    status, _ = send(env, Step(method, path))
    assert status == 409
    assert [b.closed for b in bound] == [1]
