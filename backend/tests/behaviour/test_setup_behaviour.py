"""The setup behaviour suite (WS8b-2 spec §8.3).

What setup leaves behind, asserted through a neutral view (``SetupView``):
which lines exist, which line each number rings, the caller ID each line
shows and each number's 911 street. The scenarios are the parity ones
(``tests/parity/test_setup_parity.py``), driven over HTTP from the same
seeds; here the outcome is asserted, not the calls.

P2 runs the VoIP.ms variants (dedicated, shared) on today's code; the memory
variant joins at P4. The view never holds a password: the password checks
read the world and the database in-process and compare them, so no
assertion message prints one.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime

import pytest
from sqlmodel import select

from app.config import settings
from app.encryption import decrypt
from app.models.wizard import Phone, WizardSession
from app.providers.credentials import register_credential_resolver
from app.repositories.wizard import PENDING_DID_ORDER_KEY
from app.services.provisioning import register_strategy
from tests.parity.conftest import (
    FROZEN_AT,
    SETUP_CLOCK_READERS,
    SETUP_CLOCK_WRITERS,
    frozen_datetime,
)
from tests.parity.harness import ACCOUNT_ID
from tests.parity.setup_harness import (
    NEIGHBOUR_LINE,
    NUMBER,
    OTHER_NUMBER,
    Env,
    SetupScenario,
    Step,
    run,
    send,
    setup_environment,
)
from tests.parity.test_setup_parity import SCENARIOS
from tests.test_shared_tenancy_isolation import ManagedStrategy, OperatorResolver

DEDICATED, SHARED = "dedicated", "shared"
_BY_NAME = {s.name: s for s in SCENARIOS}

# A line HowdyBox set up: SIP, re-registering every two minutes.
_SIP = "1"
_SETUP_EXPIRY = "120"


@dataclass
class SetupView:
    lines: list[str]  # usernames of lines that exist
    rings: dict[str, str]  # number → line username
    caller_id: dict[str, str]  # line username → number shown
    emergency: dict[str, str]  # number → street name of the fixture address


def view(env: Env) -> SetupView:
    world = env.world
    lines = sorted(
        s.account
        for s in world.sub_accounts
        if s.settings.get("protocol") == _SIP and s.max_expiry == _SETUP_EXPIRY
    )
    return SetupView(
        lines=lines,
        rings={
            d.did: d.routing.removeprefix("account:")
            for d in world.dids
            if d.routing.startswith("account:")
        },
        caller_id={
            s.account: s.callerid_number
            for s in world.sub_accounts
            if s.account in lines and s.callerid_number
        },
        emergency={did: str(a["street_name"]) for did, a in world.e911.items()},
    )


# --- environment ----------------------------------------------------------------


@pytest.fixture(params=[DEDICATED, SHARED])
def tenancy(request, monkeypatch: pytest.MonkeyPatch) -> str:
    if request.param == SHARED:
        # The root conftest resets the registries after each test.
        register_credential_resolver(OperatorResolver())
        register_strategy(ManagedStrategy())
        monkeypatch.setattr(settings, "provisioning_strategy", "managed_test")
    return request.param


@pytest.fixture
def freeze(monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], None]:
    def at(moment: datetime) -> None:
        cls = frozen_datetime(moment)
        for module in (
            "app.repositories.voipms.reference_clock",
            "app.repositories.voipms.scope",
            *SETUP_CLOCK_WRITERS,
            *SETUP_CLOCK_READERS,
        ):
            monkeypatch.setattr(f"{module}.datetime", cls)

    at(FROZEN_AT)
    return at


@dataclass
class Outcome:
    env: Env
    before: dict  # the database after the scenario's setup
    after: dict  # and after its steps
    statuses: list[int] = field(default_factory=list)


@pytest.fixture
def play(tmp_path, tenancy: str, freeze) -> Iterator[Callable[[str], Outcome]]:
    """Run a parity scenario by name: its setup, then its steps (with its
    faults), noting the database between the two."""
    from tests.parity.setup_harness import _stored_state

    opened = []

    def go(name: str) -> Outcome:
        # One scenario per test: the database file is named by tenancy.
        assert not opened, "play runs one scenario per test"
        scenario = _BY_NAME[name]
        if tenancy not in scenario.tenancies:
            pytest.skip(f"{name} runs in {scenario.tenancies} only")
        context = setup_environment(tmp_path, tenancy, scenario, freeze, FROZEN_AT)
        env = context.__enter__()
        opened.append(context)
        run(env, SetupScenario(f"{name}-setup", (), setup=scenario.setup))
        before = _redacted(_stored_state(env))
        record = run(env, SetupScenario(name, scenario.steps, faults=scenario.faults))
        statuses = [s["status"] for s in record["steps"] if "status" in s]
        return Outcome(env, before, _redacted(_stored_state(env)), statuses)

    yield go
    for context in opened:
        context.__exit__(None, None, None)


def _redacted(state: object) -> object:
    """``state`` with every password replaced by whether it is set, so a
    failing comparison never prints one."""
    if isinstance(state, dict):
        return {
            k: bool(v) if "password" in k else _redacted(v) for k, v in state.items()
        }
    if isinstance(state, list):
        return [_redacted(v) for v in state]
    return state


def household_lines(env: Env) -> list[str]:
    """Every line at the provider but the seeded neighbour's, however it was
    left: the view counts only finished lines, so a half-made duplicate
    shows here."""
    return [s.account for s in env.world.sub_accounts if s.account != NEIGHBOUR_LINE]


# --- passwords (never printed) ---------------------------------------------------


def _phone(env: Env) -> Phone | None:
    with env.session() as s:
        return s.exec(select(Phone).where(Phone.account_id == ACCOUNT_ID)).first()


def _line_step(env: Env) -> dict:
    """What the household's (one) setup session recorded about its line,
    whether or not setup has finished."""
    with env.session() as s:
        ws = s.exec(
            select(WizardSession).where(WizardSession.account_id == ACCOUNT_ID)
        ).one()
        return dict((ws.step_data or {})["sub_account"])


def _line(env: Env) -> str:
    return str(_line_step(env)["sub_account_name"])


def _stored_line_password(env: Env) -> str:
    """The line password the session recorded when it made the line."""
    return decrypt(_line_step(env)["encrypted_sub_account_password"])


def assert_one_password(env: Env, line: str, *, phone_expected: bool) -> None:
    """The provider's, the stored and the shown password are one. Compared
    as booleans so a failure never prints a password. ``phone_expected``:
    the scenario bought a number, so the phone row and its adapter settings
    must hold the password too."""
    at_provider = next(s.password for s in env.world.sub_accounts if s.account == line)
    stored = _stored_line_password(env)
    same = at_provider == stored
    assert same, "the provider's line password is not the one setup stored"
    phone = _phone(env)
    if not phone_expected:
        assert phone is None, "a phone row before any number was bought"
        return
    assert phone is not None, "no phone row after the number was bought"
    assert phone.encrypted_sub_account_password, "the phone has no password"
    same = decrypt(phone.encrypted_sub_account_password) == stored
    assert same, "the phone's password is not the session's"
    response = env.http.get(f"/api/v1/phones/{phone.did}/adapter-settings")
    status, body = response.status_code, response.json()
    assert status == 200
    same = body["authenticate_password"] == stored
    assert same, "adapter settings show another password"


# --- scenarios ---------------------------------------------------------------------


def test_s1_full_setup(play) -> None:
    out = play("full_setup")
    line = _line(out.env)
    assert view(out.env) == SetupView(
        lines=[line],
        rings={NUMBER: line},
        caller_id={line: NUMBER},
        emergency={NUMBER: "Main St"},
    )
    assert household_lines(out.env) == [line]
    assert out.statuses == [200] * 7
    assert_one_password(out.env, line, phone_expected=True)
    # The adapter settings carry the provider's profile.
    _, body = send(out.env, Step("GET", "/api/v1/phones/{number}/adapter-settings"))
    assert body["stun_server"] == "stun.voip.ms"
    assert body["nat_traversal"] == "Keep-Alive"


@pytest.mark.parametrize(
    "name",
    [
        "line_create_answer_lost",  # S2
        "line_settings_write_fails_then_resumes",  # S3
        "line_name_taken_twice",  # S4
        "line_marker_without_line",  # S5
        "line_settings_write_unsettled",  # S24
    ],
)
def test_line_retries_leave_exactly_one_line(play, name: str) -> None:
    out = play(name)
    line = _line(out.env)
    assert view(out.env) == SetupView(
        lines=[line], rings={}, caller_id={}, emergency={}
    )
    assert household_lines(out.env) == [line], "a retry left another line"
    assert out.statuses[-1] == 200
    assert_one_password(out.env, line, phone_expected=False)
    if name in {
        "line_settings_write_fails_then_resumes",
        "line_settings_write_unsettled",
    }:
        # The resume kept the password the line was made with.
        same = out.env.create_passwords == [_stored_line_password(out.env)]
        assert same, "the resume changed the line's password"


@pytest.mark.parametrize(
    "name",
    [
        "order_answer_lost_then_confirmed",  # S7
        "order_answer_lost_never_arrives",  # S8
        "caller_id_save_fails_then_finishes",  # S12
        "caller_id_write_unsettled_at_finish",  # S25
    ],
)
def test_the_number_is_bought_once_and_rings_the_line(play, name: str) -> None:
    out = play(name)
    line = _line(out.env)
    assert view(out.env) == SetupView(
        lines=[line], rings={NUMBER: line}, caller_id={line: NUMBER}, emergency={}
    )
    assert household_lines(out.env) == [line]
    assert [d.did for d in out.env.world.dids].count(NUMBER) == 1
    assert out.statuses[-1] == 200
    # The caller-ID writes kept the line's password.
    assert_one_password(out.env, line, phone_expected=True)


def test_s9_an_earlier_order_for_another_number_is_kept(play) -> None:
    out = play("earlier_order_bought_other_number")
    line = _line(out.env)
    assert view(out.env) == SetupView(
        lines=[line],
        rings={OTHER_NUMBER: line},
        caller_id={line: OTHER_NUMBER},
        emergency={},
    )
    assert household_lines(out.env) == [line]
    phone = _phone(out.env)
    assert phone is not None and phone.did == OTHER_NUMBER
    assert_one_password(out.env, line, phone_expected=True)


@pytest.mark.parametrize(
    ("name", "refused"),
    [
        ("number_held_by_other_household", 409),  # S10
        ("purchase_vetoed_low_balance", 402),  # S11
        ("earlier_order_rings_another_household", 409),  # S17
    ],
)
def test_a_refused_purchase_changes_nothing(play, name: str, refused: int) -> None:
    out = play(name)
    line = _line(out.env)
    expected_rings = (
        {OTHER_NUMBER: NEIGHBOUR_LINE}
        if name == "earlier_order_rings_another_household"
        else {}
    )
    assert view(out.env) == SetupView(
        lines=[line], rings=expected_rings, caller_id={}, emergency={}
    )
    assert household_lines(out.env) == [line]
    assert out.statuses[0] == refused
    if name == "earlier_order_rings_another_household":
        # The earlier order's marker goes; nothing else changes.
        [held] = out.before["sessions"]
        [left] = out.after["sessions"]
        assert PENDING_DID_ORDER_KEY in held["step_data"]
        assert PENDING_DID_ORDER_KEY not in left["step_data"]
        held["step_data"].pop(PENDING_DID_ORDER_KEY)
    assert out.after == out.before


def test_s14_a_911_start_whose_answer_was_lost_is_replaced(play) -> None:
    out = play("e911_start_answer_lost_applied")
    line = _line(out.env)
    assert view(out.env).emergency == {NUMBER: "Elm St"}
    assert out.statuses == [504, 200]
    phone = _phone(out.env)
    assert phone is not None and phone.e911_configured
    assert_one_password(out.env, line, phone_expected=True)


def test_s16_cancel_removes_the_line(play) -> None:
    out = play("cancel_after_line")
    assert view(out.env) == SetupView(lines=[], rings={}, caller_id={}, emergency={})
    assert household_lines(out.env) == []
    assert out.after["sessions"][0]["active"] is False
    assert _phone(out.env) is None


def test_s1_then_controls_the_policy_names_the_setup_line(play) -> None:
    """The call policy reaches the line setup made (spec §4.2): its
    ``line_ref`` is the line's username."""
    from app.models.provider import ProviderAccount
    from app.services.call_policy import CallPolicyService

    out = play("full_setup")
    status, body = send(
        out.env, Step("POST", "/api/v1/phones/{number}/controls/enable", {})
    )
    assert status == 200, body
    with out.env.session() as s:
        account = s.exec(
            select(ProviderAccount).where(ProviderAccount.account_id == ACCOUNT_ID)
        ).one()
        policy = CallPolicyService(s).policy_for(account.id, NUMBER)
    assert policy is not None
    assert policy.line_ref == _line(out.env)


def test_the_adapter_step_shows_the_deployment_adapters_profile(
    play, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.models.line_provisioning import LineProfile
    from app.providers.registry import get_adapter

    out = play("order_answer_lost_then_confirmed")  # active, with a phone
    profile = LineProfile(
        stun_server="stun.example.net", nat_traversal="NAT", random_ports=False
    )
    monkeypatch.setattr(type(get_adapter(settings.provider)), "line_profile", profile)
    status, body = send(out.env, Step("GET", "/api/v1/wizard/ata-config"))
    assert status == 200
    assert (body["stun_server"], body["nat_traversal"]) == ("stun.example.net", "NAT")
    assert body["use_random_sip_port"] is False
