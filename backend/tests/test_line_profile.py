"""The provider's adapter settings (``LineProfile``, WS8b-2 §3.3): read from
the adapter with no bind, copied to each ``BoundProvider`` by ``bind()``,
and passed to ``adapter_settings`` by its callers."""

import pytest

from app.devtools.provider_mocks.voipms.testing import use_world
from app.models.line_provisioning import LineProfile
from app.models.provisioning import ProviderTenancy
from app.models.wizard import Phone
from app.providers import registry
from app.providers.registry import PROVIDERS, register_provider
from app.repositories.voipms.adapter import VOIPMS_LINE_PROFILE, VoipMsAdapter
from app.services.phones import adapter_settings
from tests.fakes.memory_provider import (
    MEMORY_LINE_PROFILE,
    MemoryAdapter,
    MemoryProviderState,
)
from tests.test_provider_scope import _direct_row, _world

# The encryption key fixture (autouse here too), imported never edited.
from tests.test_shared_tenancy_isolation import _key  # noqa: F401


@pytest.fixture
def with_memory_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry, "PROVIDERS", dict(PROVIDERS))
    register_provider(MemoryAdapter(MemoryProviderState()))


@pytest.mark.usefixtures("with_memory_adapter")
def test_every_registered_adapter_binds_its_own_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert set(registry.PROVIDERS) >= {"voipms", "memory"}
    with use_world(_world()):
        for adapter in registry.PROVIDERS.values():
            # A profile no constructor defaults to: bind() must pass it on.
            sentinel = LineProfile(
                stun_server=f"stun.{adapter.slug}.example.net",
                nat_traversal="sentinel",
                random_ports=False,
            )
            monkeypatch.setattr(type(adapter), "line_profile", sentinel)
            bound = adapter.bind(
                None,  # type: ignore[arg-type]  # no adapter reads it at bind
                _direct_row(),
                tenancy=ProviderTenancy.DEDICATED,
            )
            assert bound.line_profile == adapter.line_profile, adapter.slug


def test_voipms_keeps_todays_adapter_values() -> None:
    assert VoipMsAdapter.line_profile == VOIPMS_LINE_PROFILE
    assert VOIPMS_LINE_PROFILE == LineProfile(
        stun_server="stun.voip.ms", nat_traversal="Keep-Alive", random_ports=True
    )


def _phone() -> Phone:
    from app.encryption import encrypt

    return Phone(
        did="3035550142",
        sub_account_name="100000_kitchen",
        encrypted_sub_account_password=encrypt("line-pass"),
        pop_server="denver.voip.ms",
    )


def test_adapter_settings_without_a_profile_are_todays() -> None:
    phone = _phone()
    assert adapter_settings(phone) == adapter_settings(phone, VOIPMS_LINE_PROFILE)


def test_adapter_settings_follow_the_profile() -> None:
    settings = adapter_settings(_phone(), MEMORY_LINE_PROFILE)
    assert settings.stun_server == ""  # the memory provider has none
    assert settings.nat_traversal == "Keep-Alive"
    assert settings.use_random_sip_port and settings.use_random_rtp_port

    fixed = LineProfile(
        stun_server="stun.example.net", nat_traversal="NAT", random_ports=False
    )
    settings = adapter_settings(_phone(), fixed)
    assert settings.stun_server == "stun.example.net"
    assert settings.nat_traversal == "NAT"
    assert not settings.use_random_sip_port
    assert not settings.use_random_rtp_port
