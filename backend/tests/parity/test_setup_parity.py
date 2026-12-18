"""WS8b-2 setup parity scenarios (spec §7.2): phone setup and the 911
address, their happy paths and one proven failure path per provider write,
in both tenancies unless noted, recorded at the provider boundary and
compared with the frozen setup baseline (§7.3).

Each fault states its effect, whether the write still applied (``apply``),
how many times it must fire and how many matching calls it lets pass first
(``after``); a scenario whose fault fired any other number of times fails.
"""

import json
from datetime import date

import pytest

from app.devtools.provider_mocks.faults import drop, hang, on, status
from app.devtools.provider_mocks.voipms.world import Did
from app.repositories.voipms.reference_data import reset_reference_data
from tests.parity.conftest import FROZEN_AT
from tests.parity.harness import CLIENT, check
from tests.parity.setup_harness import (
    ADAPTER_SETTINGS,
    API_PASSWORD,
    ATA_COMPLETE,
    ATA_CONFIG,
    CANCEL,
    COMPLETE,
    COMPLETE_CONNECTION,
    CONFIRM_ORDER,
    E911_TYPES,
    LOCATIONS,
    NEIGHBOUR_CLIENT,
    NEIGHBOUR_LINE,
    NUMBER,
    NUMBERS,
    OTHER_NUMBER,
    RATE_CENTERS,
    REGISTRATION,
    SERVERS,
    SETTINGS_E911,
    STATUS,
    Act,
    Env,
    SetupScenario,
    Step,
    active_setup_set,
    advance,
    arm,
    configure_e911,
    connect,
    create_line,
    purchase,
    record_of,
    settings_e911,
    setup_environment,
    unfired,
)

# A provider error the app does not treat specially: a definite failure.
FAILED = status("internal_error", "parity test failure")

LINE = [create_line()]
BOUGHT = [*LINE, purchase()]
AT_911 = [*BOUGHT, ATA_CONFIG, ATA_COMPLETE]
IN_SERVICE = [*AT_911, configure_e911(), COMPLETE]


def _client(env: Env) -> str:
    return CLIENT if env.tenancy == "shared" else ""


def _earlier_order_bought(did: str, *, ours: bool) -> Act:
    """An order this session placed, never confirmed, that did buy ``did``:
    routed to this household's line, or (``ours=False``) another's."""

    def do(env: Env) -> None:
        env.set_pending_order(did)
        if ours:
            line, client = env.line_name(), _client(env)
        else:
            line = NEIGHBOUR_LINE
            client = NEIGHBOUR_CLIENT if env.tenancy == "shared" else ""
        env.world.dids.append(Did(did, f"account:{line}", client))

    return Act(f"earlier order bought {did} ({'ours' if ours else 'theirs'})", do)


def _marker_without_line(env: Env) -> None:
    env.set_pending_line("phone0042", "Earlier-pw-0042!")


def _low_balance(env: Env) -> None:
    env.world.operator_balance = "0.50"


def _held_elsewhere(env: Env) -> None:
    env.give_number_to_other_household(NUMBER)


SCENARIOS: list[SetupScenario] = [
    # S1
    SetupScenario(
        "full_setup",
        [
            create_line(),
            purchase(),
            ATA_CONFIG,
            ATA_COMPLETE,
            configure_e911(),
            REGISTRATION,
            COMPLETE,
        ],
    ),
    # S2
    SetupScenario(
        "line_create_answer_lost",
        [create_line(), STATUS],
        faults=[on("createSubAccount", effect=drop(), apply=True)],
    ),
    # S3
    SetupScenario(
        "line_settings_write_fails_then_resumes",
        [create_line(), create_line()],
        faults=[on("setSubAccount", effect=FAILED)],
    ),
    # S4
    SetupScenario(
        "line_name_taken_twice",
        [create_line()],
        faults=[on("createSubAccount", effect=status("used_username"), times=2)],
    ),
    # S5
    SetupScenario(
        "line_marker_without_line",
        [create_line()],
        setup=[Act("pending line that was never made", _marker_without_line)],
    ),
    # S6
    SetupScenario(
        "unknown_server_kept",
        [create_line(pop_server="elsewhere.example.net"), purchase()],
    ),
    # S7
    SetupScenario(
        "order_answer_lost_then_confirmed",
        [purchase(), CONFIRM_ORDER],
        setup=LINE,
        faults=[
            on("orderDID", effect=drop(), apply=True),
            on("getDIDsInfo", effect=FAILED),
        ],
    ),
    # S8
    SetupScenario(
        "order_answer_lost_never_arrives",
        [purchase(), CONFIRM_ORDER, advance(11), purchase()],
        setup=LINE,
        faults=[on("orderDID", effect=drop())],
    ),
    # S9
    SetupScenario(
        "earlier_order_bought_other_number",
        [purchase(NUMBER)],
        setup=[*LINE, _earlier_order_bought(OTHER_NUMBER, ours=True)],
    ),
    # S10
    SetupScenario(
        "number_held_by_other_household",
        [purchase(), STATUS],
        setup=[*LINE, Act("number held by another household", _held_elsewhere)],
    ),
    # S11
    SetupScenario(
        "purchase_vetoed_low_balance",
        [purchase(), STATUS],
        setup=[*LINE, Act("low balance", _low_balance)],
        tenancies=("dedicated",),
    ),
    # S12
    SetupScenario(
        "caller_id_save_fails_then_finishes",
        [purchase(), COMPLETE, COMPLETE],
        setup=LINE,
        faults=[on("setSubAccount", effect=FAILED, times=2)],
    ),
    # S13
    SetupScenario(
        "caller_id_check_read_fails",
        [
            purchase(),
            # Armed only now: under shared tenancy the save at purchase reads
            # the line too (its reseller fields), before any check.
            arm(
                on("getSubAccounts", effect=status("ip_not_enabled")),
                "the caller-ID check read fails",
            ),
            ATA_COMPLETE,
        ],
        setup=LINE,
        faults=[on("setSubAccount", effect=FAILED)],
    ),
    # S14
    SetupScenario(
        "e911_start_answer_lost_applied",
        [configure_e911(), configure_e911(street_name="Elm St")],
        setup=AT_911,
        faults=[on("e911Provision", effect=drop(), apply=True)],
    ),
    # S14b
    SetupScenario(
        "e911_start_answer_lost_not_applied",
        [configure_e911(), configure_e911()],
        setup=AT_911,
        faults=[on("e911Provision", effect=drop())],
    ),
    # S15
    SetupScenario(
        "e911_from_settings",
        [
            SETTINGS_E911,
            settings_e911(street_name="Elm St"),
            settings_e911(address_type="", address_number=""),
            settings_e911(address_type="", address_number="3C"),
        ],
        setup=IN_SERVICE,
    ),
    # S16
    SetupScenario("cancel_after_line", [CANCEL, STATUS], setup=LINE),
    # S17
    SetupScenario(
        "earlier_order_rings_another_household",
        [purchase(NUMBER), STATUS],
        setup=[*LINE, _earlier_order_bought(OTHER_NUMBER, ours=False)],
        tenancies=("shared",),
    ),
    # S18
    SetupScenario(
        "connect_account",
        [connect("wrong-password"), connect(API_PASSWORD), STATUS],
        seed="account",
        connected=False,
        tenancies=("dedicated",),
    ),
    # S19
    SetupScenario(
        "complete_account_connection",
        [Step("POST", COMPLETE_CONNECTION), Step("POST", COMPLETE_CONNECTION)],
        seed="account",
        tenancies=("shared",),
    ),
    # S20
    SetupScenario(
        "reads",
        [
            # Setup's line step filled the cache; empty it so every read here
            # reaches the provider.
            Act("reference data cache emptied", lambda _env: reset_reference_data()),
            SERVERS,
            LOCATIONS,
            RATE_CENTERS,
            NUMBERS,
            E911_TYPES,
            ATA_CONFIG,
            ADAPTER_SETTINGS,
            REGISTRATION,
        ],
        setup=BOUGHT,
    ),
    # S21
    SetupScenario(
        "e911_settings_update_answer_lost",
        [settings_e911(street_name="Elm St"), settings_e911(street_name="Elm St")],
        setup=IN_SERVICE,
        faults=[on("e911Update", effect=drop())],
    ),
    # S22
    SetupScenario(
        "e911_check_answer_lost_once",
        [configure_e911()],
        setup=AT_911,
        faults=[on("e911Validate", effect=drop())],
    ),
    # S23
    SetupScenario(
        "cancel_delete_fails",
        [CANCEL, STATUS],
        setup=LINE,
        faults=[on("delSubAccount", effect=drop(), times=2)],
    ),
    # S24
    SetupScenario(
        "line_settings_write_unsettled",
        [create_line(), create_line()],
        # A timeout (504), the branch spec §7.2 names; S3 covers a refusal.
        faults=[on("setSubAccount", effect=hang(), times=2)],
    ),
    # S25
    SetupScenario(
        "caller_id_write_unsettled_at_finish",
        [purchase(), COMPLETE, COMPLETE],
        setup=LINE,
        faults=[
            on("setSubAccount", effect=FAILED),
            on("setSubAccount", effect=drop(), times=2),
        ],
    ),
]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.name)
def test_setup_parity(
    scenario: SetupScenario, tenancy: str, tmp_path, setup_clock
) -> None:
    if tenancy not in scenario.tenancies:
        pytest.skip(f"{scenario.name} runs in {scenario.tenancies} only")
    with setup_environment(tmp_path, tenancy, scenario, setup_clock, FROZEN_AT) as env:
        record = record_of(env, scenario)
    today = date.today().isoformat()
    if today != FROZEN_AT.date().isoformat():
        assert today not in json.dumps(record), (
            "the recording holds today's date: a clock read is not frozen"
        )
    assert not unfired(record), f"faults did not fire as declared: {unfired(record)}"
    check(record, active_setup_set())


def test_setup_scenario_names_are_unique() -> None:
    names = [s.name for s in SCENARIOS]
    assert len(names) == len(set(names))
