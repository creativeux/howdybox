"""Parity (spec §10.1): every client method has a handler, and gives the
same result in-process and over a real connection."""

import ast
import inspect
from collections.abc import Awaitable, Callable
from pathlib import Path

from pydantic import BaseModel

from app.clients import voipms as client_module
from app.clients.voipms import VoipMsClient, VoipMsError
from app.clients.voipms_transport import set_api_origin
from app.devtools.provider_mocks.server import MockServer
from app.devtools.provider_mocks.testing import running_server
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK
from app.devtools.provider_mocks.voipms.handlers import OPERATIONS
from app.devtools.provider_mocks.voipms.testing import voipms_client, voipms_world
from app.devtools.provider_mocks.voipms.world import VoipMsWorld

LINE_SETTINGS = {
    "protocol": "3",
    "auth_type": "1",
    "password": "line-pw",
    "device_type": "2",
    "lock_international": "1",
    "international_route": "1",
    "music_on_hold": "default",
    "allowed_codecs": "ulaw;g729",
    "dtmf_mode": "auto",
    "nat": "yes",
    "canada_routing": "1",
}
ADDRESS = {
    "full_name": "Example Family",
    "street_number": "1",
    "street_name": "Elm Street",
    "city": "Denver",
    "state": "CO",
    "zip_code": "80202",
    "country": "US",
    "language": "EN",
}
DID = "7205550101"
LINE = "100000_kitchen"
DATES = {"date_from": "2026-01-01", "date_to": "2026-12-31", "timezone": 0}

Call = Callable[[VoipMsClient], Awaitable[object]]

# Every public method, in an order where each write has what it needs. The
# same sequence runs against two identical worlds; ids come from the world's
# counter (5000: the call in ``_world``; 5001 the line, 5002 the filter, 5003
# the time condition), so they match too.
CALLS: list[tuple[str, Call]] = [
    ("get_balance", lambda c: c.get_balance()),
    ("get_balance_advanced", lambda c: c.get_balance_advanced()),
    ("get_ip", lambda c: c.get_ip()),
    ("get_states", lambda c: c.get_states()),
    ("get_provinces", lambda c: c.get_provinces()),
    ("get_rate_centers_usa", lambda c: c.get_rate_centers_usa("CO")),
    ("get_rate_centers_can", lambda c: c.get_rate_centers_can("ON")),
    ("get_dids_usa", lambda c: c.get_dids_usa("CO", ratecenter="DENVER")),
    ("get_dids_can", lambda c: c.get_dids_can("ON", ratecenter="TORONTO")),
    ("get_servers_info", lambda c: c.get_servers_info()),
    (
        "create_sub_account",
        lambda c: c.create_sub_account(username="kitchen", **LINE_SETTINGS),
    ),
    ("get_sub_accounts", lambda c: c.get_sub_accounts(account=LINE)),
    (
        "set_sub_account",
        lambda c: c.set_sub_account(
            id="5001", max_expiry="120", description="Kitchen", **LINE_SETTINGS
        ),
    ),
    # A blank value is sent, not dropped: the app writes back a field it read
    # blank, and blank means "clear it".
    ("set_sub_account", lambda c: c.set_sub_account(id="5001", description="")),
    ("get_sub_accounts", lambda c: c.get_sub_accounts(account=LINE)),
    ("get_registration_status", lambda c: c.get_registration_status(LINE)),
    (
        "order_did",
        lambda c: c.order_did(
            did=DID,
            routing=f"account:{LINE}",
            pop="5",
            dialtime=60,
            cnam=0,
            billing_type=1,
            account=LINE,
        ),
    ),
    ("get_dids_info", lambda c: c.get_dids_info(did=DID)),
    ("set_did_routing", lambda c: c.set_did_routing(DID, f"account:{LINE}")),
    ("e911_address_types", lambda c: c.e911_address_types()),
    ("e911_validate", lambda c: c.e911_validate(DID, **ADDRESS)),
    ("e911_provision", lambda c: c.e911_provision(DID, **ADDRESS)),
    ("e911_update", lambda c: c.e911_update(DID, street_number="2")),
    ("e911_info", lambda c: c.e911_info(DID)),
    (
        "set_caller_id_filtering",
        lambda c: c.set_caller_id_filtering("3035550100", DID, "sys:hangup"),
    ),
    ("get_caller_id_filtering", lambda c: c.get_caller_id_filtering(did=DID)),
    ("del_caller_id_filtering", lambda c: c.del_caller_id_filtering("5002")),
    (
        "set_time_condition",
        lambda c: c.set_time_condition(
            name="HBhours_kitchen",
            routing_match=f"account:{LINE}",
            routing_nomatch="sys:busy",
            starthour="8",
            startminute="0",
            endhour="18",
            endminute="0",
            weekdaystart="mon",
            weekdayend="fri",
        ),
    ),
    ("get_time_conditions", lambda c: c.get_time_conditions()),
    ("del_time_condition", lambda c: c.del_time_condition("5003")),
    (
        "create_voicemail",
        lambda c: c.create_voicemail(digits="5001", name="Kitchen", password="1234"),
    ),
    ("get_voicemails", lambda c: c.get_voicemails()),
    ("get_cdr", lambda c: c.get_cdr(**DATES)),
    ("get_reseller_cdr", lambda c: c.get_reseller_cdr("100001", **DATES)),
    ("get_reseller_balance", lambda c: c.get_reseller_balance("100001")),
    ("get_ring_groups", lambda c: c.get_ring_groups()),
    ("get_ivrs", lambda c: c.get_ivrs()),
    ("get_forwardings", lambda c: c.get_forwardings()),
    ("get_call_huntings", lambda c: c.get_call_huntings()),
    ("get_queues", lambda c: c.get_queues()),
    ("get_disas", lambda c: c.get_disas()),
    ("get_sip_uris", lambda c: c.get_sip_uris()),
    ("del_sub_account", lambda c: c.del_sub_account("5001")),
]


def _client_methods() -> set[str]:
    return {
        n
        for n, f in vars(VoipMsClient).items()
        if not n.startswith("_") and callable(f) and n != "close"
    }


def _sent_method_names() -> set[str]:
    """Every VoIP.ms method name the client sends (``self._call("…")``)."""
    tree = ast.parse(Path(inspect.getfile(client_module)).read_text())
    return {
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "_call"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    }


def test_no_client_method_without_a_handler() -> None:
    sent = _sent_method_names()
    assert len(sent) >= 40
    assert sent - set(OPERATIONS) == set()


def test_every_client_method_is_exercised() -> None:
    assert {name for name, _ in CALLS} == _client_methods()


def _world() -> VoipMsWorld:
    world = voipms_world("fresh-account")
    world.known_clients.add("100001")
    world.balances["100001"] = "12.34"
    world.add_call(callerid="3035550100", destination=DID, client="100001")
    return world


def _result(value: object) -> object:
    return value.model_dump() if isinstance(value, BaseModel) else value


async def _run(client: VoipMsClient) -> list[tuple[str, object]]:
    results: list[tuple[str, object]] = []
    for name, call in CALLS:
        try:
            results.append((name, _result(await call(client))))
        except VoipMsError as exc:
            results.append((name, f"error:{exc.status}"))
    await client.close()
    return results


async def test_every_method_answers_the_same_both_ways(tmp_path) -> None:
    in_process = await _run(voipms_client(_world()))
    assert all(not str(r).startswith("error:") for _, r in in_process), in_process

    server = MockServer(VOIPMS_MOCK, scenario="fresh-account", state_dir=tmp_path)
    server.engine.replace_world(_world())
    with running_server(server) as origin:
        set_api_origin(origin)
        over_http = await _run(VoipMsClient("operator@example.com", "pw"))
    assert over_http == in_process
