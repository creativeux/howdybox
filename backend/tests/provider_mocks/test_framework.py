"""The provider-neutral engine: faults, the call log, the registry, and how
each wire fault reaches the provider's real client in-process."""

import pytest
from pydantic import ValidationError

from app.clients.voipms import (
    IndeterminateReason,
    VoipMsError,
    VoipMsIndeterminateError,
)
from app.devtools.provider_mocks import (
    PROVIDER_MOCKS,
    ProviderMockRegistrationError,
    ProviderRequest,
    World,
    get_provider_mock,
    register_provider_mock,
    reset_provider_mocks,
)
from app.devtools.provider_mocks import faults as F
from app.devtools.provider_mocks.calllog import CallLog
from app.devtools.provider_mocks.clock import ManualClock
from app.devtools.provider_mocks.faults import Fault, FaultMatch, OperationKind
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK
from app.devtools.provider_mocks.voipms.testing import voipms_client
from app.devtools.provider_mocks.voipms.world import Did, VoipMsWorld

DID = "7205550101"


@pytest.fixture
def world() -> VoipMsWorld:
    return VoipMsWorld(known_clients={"c1"}, operator_balance="12.00")


# --- the fault model ------------------------------------------------------------


def test_a_match_names_exactly_one_selector() -> None:
    with pytest.raises(ValidationError):
        FaultMatch()
    with pytest.raises(ValidationError):
        FaultMatch(operations=["getBalance"], all=True)
    assert FaultMatch(kind=OperationKind.WRITE).matches("orderDID", OperationKind.WRITE)
    assert not FaultMatch(kind=OperationKind.WRITE).matches(
        "getBalance", OperationKind.READ
    )


@pytest.mark.parametrize("effect", [{"kind": "status"}, {"kind": "http"}])
def test_an_effect_carries_what_its_kind_needs(effect) -> None:
    with pytest.raises(ValidationError):
        Fault.model_validate({"match": {"all": True}, "effect": effect})


def test_a_fault_is_plain_data() -> None:
    fault = F.on("orderDID", effect=F.hang(), apply=True, times=None)
    assert Fault.model_validate_json(fault.model_dump_json()) == fault


# --- the fault engine, through the real client ------------------------------------


async def test_times_and_after(world) -> None:
    world.faults.add(F.on("getBalance", effect=F.status("api_down"), times=2, after=1))
    client = voipms_client(world)
    results = []
    for _ in range(4):
        try:
            await client.get_balance()
            results.append("ok")
        except VoipMsError as exc:
            results.append(exc.status)
    assert results == ["ok", "api_down", "api_down", "ok"]


async def test_times_none_is_every_call(world) -> None:
    world.faults.add(F.on("getBalance", effect=F.status("api_down"), times=None))
    client = voipms_client(world)
    for _ in range(3):
        with pytest.raises(VoipMsError):
            await client.get_balance()


async def test_match_by_kind_spares_the_other_kind(world) -> None:
    world.faults.add(
        Fault(match=FaultMatch(kind=OperationKind.WRITE), effect=F.status("down"))
    )
    client = voipms_client(world)
    assert (await client.get_balance()).balance["current_balance"] == "12.00"
    with pytest.raises(VoipMsError):
        await client.set_did_routing(DID, "sys:busy")


@pytest.mark.parametrize("apply", [True, False])
async def test_apply_decides_whether_the_lost_answer_changed_state(
    world, apply
) -> None:
    world.faults.add(F.on("orderDID", effect=F.empty(), apply=apply))
    with pytest.raises(VoipMsIndeterminateError):
        await voipms_client(world).order_did(DID, "account:x", "5", 60, 0, 1)
    assert [d.did for d in world.dids] == ([DID] if apply else [])


async def test_a_before_hook_changes_the_world_mid_call(world) -> None:
    def meanwhile(w: World, request: ProviderRequest) -> None:
        assert isinstance(w, VoipMsWorld)
        w.dids.append(Did(str(request.params["did"]), "account:other", "c2"))

    world.faults.add(F.on("orderDID", effect=F.reply()), before=meanwhile)
    with pytest.raises(VoipMsError) as info:
        await voipms_client(world).order_did(DID, "account:x", "5", 60, 0, 1)
    assert info.value.status == "did_not_available"


async def test_latency_waits_on_the_worlds_clock(world) -> None:
    clock = ManualClock()
    world.clock = clock
    started = clock.now()
    world.faults.add(F.on("getBalance", effect=F.latency(2500)))
    await voipms_client(world).get_balance()
    assert (clock.now() - started).total_seconds() == 2.5


async def test_latency_does_not_hide_a_later_fault(world) -> None:
    """Slow reads (as in ``api-degraded``) and then a failure on one read:
    the read is slow and fails; both faults count it."""
    clock = ManualClock()
    world.clock = clock
    started = clock.now()
    slow = world.faults.add(
        Fault(
            match=FaultMatch(kind=OperationKind.READ),
            effect=F.latency(2000),
            times=None,
        )
    )
    failing = world.faults.add(F.on("getBalance", effect=F.status("x")))
    with pytest.raises(VoipMsError) as info:
        await voipms_client(world).get_balance()
    assert info.value.status == "x"
    assert (clock.now() - started).total_seconds() == 2.0
    fired = {a.id: a.fired for a in world.faults.armed()}
    assert fired == {slow: 1, failing: 1}


async def test_latencies_add_up(world) -> None:
    clock = ManualClock()
    world.clock = clock
    started = clock.now()
    world.faults.add(F.on("getBalance", effect=F.latency(1000)))
    world.faults.add(F.on("getBalance", effect=F.latency(500)))
    await voipms_client(world).get_balance()
    assert (clock.now() - started).total_seconds() == 1.5


async def test_removed_and_cleared_faults_stop_applying(world) -> None:
    fid = world.faults.add(F.on("getBalance", effect=F.status("x"), times=None))
    assert world.faults.remove(fid)
    assert not world.faults.remove(fid)
    world.faults.add(F.on("getBalance", effect=F.status("x"), times=None))
    world.faults.clear()
    await voipms_client(world).get_balance()


# --- every wire fault reaches the real client as it would live ---------------------


@pytest.mark.parametrize(
    ("effect", "reason"),
    [
        (F.hang(), IndeterminateReason.TIMEOUT),
        (F.drop(), IndeterminateReason.CONNECTION_LOST),
        (F.http(500), IndeterminateReason.SERVER_ERROR),
        (F.http(503), IndeterminateReason.SERVER_ERROR),
        (F.empty(), IndeterminateReason.EMPTY_BODY),
        (F.invalid_json(), IndeterminateReason.INVALID_BODY),
    ],
    ids=["hang", "drop", "http_500", "http_503", "empty", "invalid_json"],
)
async def test_indeterminate_wire_faults(world, effect, reason) -> None:
    world.faults.add(F.on("getBalance", effect=effect))
    with pytest.raises(VoipMsIndeterminateError) as info:
        await voipms_client(world).get_balance()
    assert info.value.reason == reason


async def test_a_4xx_is_a_definite_failure(world) -> None:
    world.faults.add(F.on("getBalance", effect=F.http(403)))
    with pytest.raises(VoipMsError) as info:
        await voipms_client(world).get_balance()
    assert not isinstance(info.value, VoipMsIndeterminateError)
    assert info.value.status == "http_error"


async def test_a_status_fault_carries_its_message(world) -> None:
    world.faults.add(
        F.on("getBalance", effect=F.status("invalid_credentials", "Wrong password"))
    )
    with pytest.raises(VoipMsError) as info:
        await voipms_client(world).get_balance()
    assert (info.value.status, info.value.message) == (
        "invalid_credentials",
        "Wrong password",
    )


# --- the call log -----------------------------------------------------------------


async def test_the_call_log_records_outcomes_in_order(world) -> None:
    world.faults.add(F.on("getBalance", effect=F.http(500)))
    client = voipms_client(world)
    with pytest.raises(VoipMsError):
        await client.get_balance()
    await client.get_balance()
    with pytest.raises(VoipMsError):
        await client.get_dids_info(did=DID)
    entries = world.call_log.entries
    assert [(e.seq, e.operation, e.outcome) for e in entries] == [
        (1, "getBalance", "http_500"),
        (2, "getBalance", "success"),
        (3, "getDIDsInfo", "invalid_did"),
    ]


def test_the_call_log_keeps_the_newest_up_to_its_cap() -> None:
    log = CallLog(frozenset({"password"}), cap=3)
    clock = ManualClock()
    for n in range(5):
        log.record("op", {"n": str(n), "password": "x"}, clock.now())
    assert [e.params for e in log.entries] == [{"n": "2"}, {"n": "3"}, {"n": "4"}]
    assert [e.seq for e in log.entries] == [3, 4, 5]


# --- the registry -----------------------------------------------------------------


def test_the_voipms_call_log_never_keeps_a_password() -> None:
    """Every password a VoIP.ms call can carry, signupClient's confirmation
    included (an add-on's reseller methods send it)."""
    log = VoipMsWorld().call_log
    entry = log.record(
        "signupClient",
        {
            "api_username": "dev@example.com",
            "api_password": "api-secret",
            "password": "client-secret",
            "confirm_password": "client-secret",
            "email": "family@example.com",
        },
        ManualClock().now(),
    )
    assert entry.params == {"email": "family@example.com"}


def test_registry_refuses_a_duplicate_and_resets() -> None:
    reset_provider_mocks()
    try:
        register_provider_mock(VOIPMS_MOCK)
        with pytest.raises(ProviderMockRegistrationError):
            register_provider_mock(VOIPMS_MOCK)
        assert get_provider_mock("voipms") is VOIPMS_MOCK
    finally:
        reset_provider_mocks()
    assert PROVIDER_MOCKS == {}
    assert get_provider_mock("voipms") is None


def test_the_voipms_mock_uses_the_adapters_slug() -> None:
    from app.repositories.voipms.adapter import VoipMsAdapter

    assert VOIPMS_MOCK.slug == VoipMsAdapter.slug


# --- the seams the mock reaches the app through ------------------------------------


def test_the_factory_makes_real_clients_until_one_is_set() -> None:
    from app.clients.voipms import VoipMsClient
    from app.repositories.voipms.client_factory import (
        make_client,
        reset_client_factory,
        set_client_factory,
    )

    made = make_client("u@example.com", "pw")
    assert type(made) is VoipMsClient
    sentinel = VoipMsClient("x", "y")
    set_client_factory(lambda u, p: sentinel)
    try:
        assert make_client("u@example.com", "pw") is sentinel
    finally:
        reset_client_factory()
    assert make_client("u@example.com", "pw") is not sentinel


async def test_the_client_passes_its_transport_and_timeout_through(world) -> None:
    client = voipms_client(world, timeout=2.0)
    assert client._http.timeout.read == 2.0
    assert (await client.get_balance()).balance["current_balance"] == "12.00"
    await client.close()


async def test_use_world_records_each_built_client_and_its_closes(world) -> None:
    from app.devtools.provider_mocks.voipms.testing import use_world
    from app.repositories.voipms.client_factory import make_client

    with use_world(world) as clients:
        first = make_client("a@example.com", "pw-a")
        make_client("b@example.com", "pw-b")
        await first.get_balance()
        await first.close()
    assert [c.username for c in clients.built] == ["a@example.com", "b@example.com"]
    assert [c.closes for c in clients.built] == [1, 0]
    assert "pw-a" not in repr(clients.built)
    assert type(make_client("u", "p")).__name__ == "VoipMsClient"


async def test_a_test_built_world_never_really_waits() -> None:
    import time

    from app.devtools.provider_mocks.clock import ManualClock, SystemClock
    from app.devtools.provider_mocks.voipms import VOIPMS_MOCK, VoipMsWorld

    world = VoipMsWorld()
    assert isinstance(world.clock, ManualClock)
    before = world.clock.now()
    world.faults.add(F.on("getBalance", effect=F.latency(30_000)))
    started = time.monotonic()
    await voipms_client(world).get_balance()
    assert time.monotonic() - started < 1
    assert (world.clock.now() - before).total_seconds() == 30
    assert isinstance(VOIPMS_MOCK.new_world().clock, SystemClock)


def test_nested_use_world_restores_the_outer_world() -> None:
    from app.devtools.provider_mocks.voipms import VoipMsWorld
    from app.devtools.provider_mocks.voipms.testing import use_world
    from app.repositories.voipms.client_factory import make_client

    with use_world(VoipMsWorld()) as outer:
        with use_world(VoipMsWorld()) as inner:
            make_client("a@example.com", "pw")
        make_client("b@example.com", "pw")
    assert [c.username for c in inner.built] == ["a@example.com"]
    assert [c.username for c in outer.built] == ["b@example.com"]


async def test_the_call_log_line_carries_no_values(caplog) -> None:
    import logging

    from app.devtools.provider_mocks.voipms import VoipMsWorld

    world = VoipMsWorld()
    client = voipms_client(world, username="private@example.com", password="s3cret")
    with caplog.at_level(logging.INFO, logger="app.devtools.provider_mocks.calls"):
        await client.e911_validate("7205550123", street_name="Elm Street")
        with pytest.raises(VoipMsError):
            await client._call("deleteEverything7205550123")
    lines = [
        r.getMessage()
        for r in caplog.records
        if r.name == "app.devtools.provider_mocks.calls"
    ]
    assert lines[0].startswith(
        "provider_mock provider=voipms operation=e911Validate outcome=success "
    )
    assert "operation=unknown outcome=invalid_method" in lines[1]
    text = "\n".join(lines)
    for value in ("7205550123", "Elm Street", "private@example.com", "s3cret"):
        assert value not in text
    await client.close()
