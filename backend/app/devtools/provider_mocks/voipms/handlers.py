"""What each VoIP.ms method does to and answers from a ``VoipMsWorld``.

One handler per VoIP.ms method name the core client sends. Handlers answer in
VoIP.ms's own JSON shape (the payload beside ``status: success``) or raise
``ProviderStatus`` with the error code VoIP.ms uses.

They keep the provider facts the tests rely on, including the unsafe ones:
``getDIDsInfo client=``, ``getSubAccounts account=<client>``,
``getResellerCDR client=`` and ``getResellerBalance client=`` scope; but
``getTimeConditions`` and ``getCallerIDFiltering`` **ignore** a ``client``
filter and return the whole account (fail open), and ``getVoicemails`` lists
every mailbox. A request naming an unknown client is ``invalid_client``.
Writes keyed by an identifier fail on an unknown one (``invalid_*``), ordering
a number already in the account is ``did_not_available``, and
``setTimeCondition`` with an id updates rather than creates, as the real API
does, so a test cannot pass by acting on an object that does not exist.
"""

from collections.abc import Callable, Mapping
from dataclasses import asdict

from pydantic import JsonValue

from app.devtools.provider_mocks import Operation, ProviderRequest, World
from app.devtools.provider_mocks.faults import OperationKind
from app.devtools.provider_mocks.outcome import Payload, ProviderStatus
from app.devtools.provider_mocks.voipms.world import (
    E911_FIELDS,
    MAIN_ACCOUNT,
    CallerIdFilter,
    Did,
    Mailbox,
    SubAccount,
    TimeCondition,
    VoipMsWorld,
)


class Params:
    """A call's parameters as the strings VoIP.ms received."""

    def __init__(self, raw: Mapping[str, JsonValue]) -> None:
        self._raw = {k: str(v) for k, v in raw.items() if v is not None}

    def get(self, key: str) -> str | None:
        return self._raw.get(key)

    def get_or(self, key: str, default: str) -> str:
        return self._raw.get(key, default)

    def require(self, key: str) -> str:
        value = self._raw.get(key)
        if value is None:
            raise ProviderStatus(f"missing_{key}")
        return value

    def without(self, *keys: str) -> dict[str, str]:
        return {k: v for k, v in self._raw.items() if k not in keys}


VoipMsHandler = Callable[[VoipMsWorld, Params], Payload]


def _check_client(world: VoipMsWorld, client: str | None) -> None:
    if client is not None and client not in world.known_clients:
        raise ProviderStatus("invalid_client", "Invalid client")


# --- reads --------------------------------------------------------------------


def get_balance(world: VoipMsWorld, p: Params) -> Payload:
    return {"balance": {"current_balance": world.operator_balance}}


def get_reseller_balance(world: VoipMsWorld, p: Params) -> Payload:
    client = p.require("client")
    _check_client(world, client)
    return {
        "balance": {
            "current_balance": world.balances.get(client, "0.00"),
            "calls_total": "3",
            "time_total": "00:04:00",
        }
    }


def _cdr(
    world: VoipMsWorld, client: str | None, calltype: str | None, account: str | None
) -> Payload:
    rows = [
        r
        for r in world.cdrs
        if (client is None or r.client == client)
        and (calltype is None or r.direction == calltype)
        and (account is None or r.account == account)
    ]
    if not rows:
        raise ProviderStatus("no_cdr")
    return {
        "cdr": [
            {
                "date": r.date,
                "callerid": r.callerid,
                "destination": r.destination,
                "description": "",
                "account": r.account,
                "disposition": "ANSWERED",
                "duration": "00:00:30",
                "seconds": "30",
                "rate": "0.01",
                "total": "0.01",
                "uniqueid": r.uniqueid,
            }
            for r in rows
        ]
    }


def get_cdr(world: VoipMsWorld, p: Params) -> Payload:
    return _cdr(world, None, p.get("calltype"), p.get("account"))


def get_reseller_cdr(world: VoipMsWorld, p: Params) -> Payload:
    client = p.require("client")
    _check_client(world, client)
    return _cdr(world, client, p.get("calltype"), p.get("account"))


def get_registration_status(world: VoipMsWorld, p: Params) -> Payload:
    p.require("account")
    return {"registered": "no", "registrations": []}


def _sub_account_json(s: SubAccount) -> dict[str, JsonValue]:
    row: dict[str, JsonValue] = {
        "id": s.id,
        "account": s.account,
        "username": s.account.split("_", 1)[-1],
        "callerid_number": s.callerid_number,
        "max_expiry": s.max_expiry,
    }
    # getSubAccounts reports a line's reseller fields when it has them.
    for key, value in (
        ("reseller_client", s.client),
        ("reseller_package", s.package),
        ("reseller_nextbilling", s.nextbilling),
    ):
        if value:
            row[key] = value
    return row


def get_sub_accounts(world: VoipMsWorld, p: Params) -> Payload:
    account = p.get("account")
    subs = world.sub_accounts
    empty = "no_account"
    if account:
        if account in world.known_clients:
            subs = [s for s in subs if s.client == account]
            # The live answer for a reseller client with none (2026-12-03).
            empty = "no_subaccount"
        else:
            subs = [s for s in subs if s.account == account]
    if not subs:
        raise ProviderStatus(empty)
    return {"accounts": [_sub_account_json(s) for s in subs]}


def get_servers_info(world: VoipMsWorld, p: Params) -> Payload:
    return {
        "servers": [
            {
                "server_name": "Denver",
                "server_hostname": "denver.voip.ms",
                "server_pop": "5",
                "server_country": "USA",
                "server_recommended": "yes",
            }
        ]
    }


def get_dids_info(world: VoipMsWorld, p: Params) -> Payload:
    client = p.get("client")
    did = p.get("did")
    _check_client(world, client)
    rows = world.dids
    if client is not None:
        rows = [d for d in rows if d.client == client]
    if did is not None:
        rows = [d for d in rows if d.did == did]
        if not rows:
            raise ProviderStatus("invalid_did")
    return {"dids": [{"did": d.did, "routing": d.routing, "pop": "5"} for d in rows]}


def get_caller_id_filtering(world: VoipMsWorld, p: Params) -> Payload:
    did = p.get("did")
    rows = [f for f in world.filters if did is None or f.did == did]
    if not rows:
        raise ProviderStatus("no_filter")
    return {"filtering": [asdict(f) for f in rows]}


def get_time_conditions(world: VoipMsWorld, p: Params) -> Payload:
    # The real API has no client filter: the whole account, always.
    if not world.time_conditions:
        raise ProviderStatus("no_timecondition")
    # VoIP.ms names the list with the singular key.
    return {"timecondition": [asdict(tc) for tc in world.time_conditions]}


def get_voicemails(world: VoipMsWorld, p: Params) -> Payload:
    if not world.mailboxes:
        raise ProviderStatus("no_voicemail")
    return {
        "voicemails": [{"mailbox": m.mailbox, "name": m.name} for m in world.mailboxes]
    }


# --- writes -------------------------------------------------------------------


def set_sub_account(world: VoipMsWorld, p: Params) -> Payload:
    return {}


def set_caller_id_filtering(world: VoipMsWorld, p: Params) -> Payload:
    routing = p.require("routing")
    existing = p.get("filter")
    if existing is not None:
        for f in world.filters:
            if f.filtering == existing:
                f.routing = routing
                return {"filtering": existing}
        raise ProviderStatus("invalid_filter")
    fid = world.next_id()
    world.filters.append(
        CallerIdFilter(
            filtering=fid,
            callerid=p.require("callerid"),
            did=p.require("did"),
            routing=routing,
            note=p.get_or("note", ""),
        )
    )
    return {"filtering": int(fid)}


def del_caller_id_filtering(world: VoipMsWorld, p: Params) -> Payload:
    filtering = p.require("filtering")
    if not any(f.filtering == filtering for f in world.filters):
        raise ProviderStatus("invalid_filtering")
    world.filters = [f for f in world.filters if f.filtering != filtering]
    return {}


def set_time_condition(world: VoipMsWorld, p: Params) -> Payload:
    # Assumed provider behaviour (not yet verified live; see the WS8b spec,
    # live checks): with ``timecondition`` it updates that condition in place
    # (unknown id → ``invalid_timecondition``); without, it creates one.
    tc_id = p.get_or("timecondition", "")
    if tc_id:
        if not any(tc.timecondition == tc_id for tc in world.time_conditions):
            raise ProviderStatus("invalid_timecondition")
        world.time_conditions = [
            tc for tc in world.time_conditions if tc.timecondition != tc_id
        ]
    else:
        tc_id = world.next_id()
    fields = {
        k: v
        for k, v in p.without("timecondition").items()
        if k in TimeCondition.__dataclass_fields__
    }
    world.time_conditions.append(TimeCondition(timecondition=tc_id, **fields))
    return {"timecondition": int(tc_id)}


def del_time_condition(world: VoipMsWorld, p: Params) -> Payload:
    tc_id = p.require("timecondition")
    world.time_conditions = [
        tc for tc in world.time_conditions if tc.timecondition != tc_id
    ]
    return {}


def set_did_routing(world: VoipMsWorld, p: Params) -> Payload:
    did = p.require("did")
    routing = p.require("routing")
    matches = [d for d in world.dids if d.did == did]
    if not matches:
        raise ProviderStatus("invalid_did")
    for d in matches:
        d.routing = routing
    return {}


def create_voicemail(world: VoipMsWorld, p: Params) -> Payload:
    digits = p.require("digits")
    if any(m.mailbox == digits for m in world.mailboxes):
        raise ProviderStatus("used_number", "You already have a record with this")
    world.mailboxes.append(Mailbox(mailbox=digits, name=p.get_or("name", "")))
    return {}


# --- wizard -------------------------------------------------------------------


def get_ip(world: VoipMsWorld, p: Params) -> Payload:
    return {"ip": "203.0.113.9"}  # TEST-NET-3


def get_states(world: VoipMsWorld, p: Params) -> Payload:
    return {"states": [{"state": "CO", "description": "COLORADO"}]}


def get_provinces(world: VoipMsWorld, p: Params) -> Payload:
    return {"provinces": []}


def get_rate_centers_usa(world: VoipMsWorld, p: Params) -> Payload:
    p.require("state")
    return {"ratecenters": [{"ratecenter": "DENVER", "available": "yes"}]}


def get_rate_centers_can(world: VoipMsWorld, p: Params) -> Payload:
    p.require("province")
    return {"ratecenters": []}


def get_dids_usa(world: VoipMsWorld, p: Params) -> Payload:
    p.require("state")
    return {
        "dids": [
            {
                "did": "7205550199",
                "ratecenter": "DENVER",
                "state": "CO",
                "perminute_monthly": "0.85",
                "perminute_minute": "0.01",
                "perminute_setup": "0.00",
                "flat_monthly": "4.25",
                "flat_minute": "0.00",
                "flat_setup": "0.00",
                "sms": 1,
            }
        ]
    }


def get_dids_can(world: VoipMsWorld, p: Params) -> Payload:
    p.require("province")
    return {"dids": []}


def order_did(world: VoipMsWorld, p: Params) -> Payload:
    did = p.require("did")
    routing = p.require("routing")
    if any(d.did == did for d in world.dids):
        # Already in the provider account (any household's): not for sale.
        raise ProviderStatus("did_not_available")
    account = p.get("account")
    client = world.client_for_sub_account(account) if account else ""
    world.dids.append(Did(did=did, routing=routing, client=client))
    return {"did": did}


def create_sub_account(world: VoipMsWorld, p: Params) -> Payload:
    client = p.get_or("reseller_client", "")
    if client:
        _check_client(world, client)
    name = f"{MAIN_ACCOUNT}_{p.require('username')}"
    if any(s.account == name for s in world.sub_accounts):
        raise ProviderStatus("used_username")
    sub = SubAccount(
        id=world.next_id(),
        account=name,
        client=client,
        package=p.get_or("reseller_package", ""),
        nextbilling=p.get_or("reseller_nextbilling", ""),
    )
    world.sub_accounts.append(sub)
    # VoIP.ms answers the new id as a number.
    return {"id": int(sub.id), "account": sub.account}


def del_sub_account(world: VoipMsWorld, p: Params) -> Payload:
    sub_id = p.require("id")
    if not any(s.id == sub_id for s in world.sub_accounts):
        raise ProviderStatus("invalid_id")
    world.sub_accounts = [s for s in world.sub_accounts if s.id != sub_id]
    return {}


def e911_address_types(world: VoipMsWorld, p: Params) -> Payload:
    return {"types": [{"value": "APT", "description": "APARTMENT"}]}


def e911_validate(world: VoipMsWorld, p: Params) -> Payload:
    p.require("did")
    return {}


def e911_provision(world: VoipMsWorld, p: Params) -> Payload:
    world.e911[p.require("did")] = p.without("did")
    return {}


def e911_update(world: VoipMsWorld, p: Params) -> Payload:
    did = p.require("did")
    if did not in world.e911:
        raise ProviderStatus("e911_disable")
    # A field that is sent replaces the one on file (a blank one clears it);
    # a field left out is kept. ASSUMED of the real API, not observed.
    world.e911[did] = {**world.e911[did], **p.without("did")}
    return {}


def e911_info(world: VoipMsWorld, p: Params) -> Payload:
    did = p.require("did")
    on_file = world.e911.get(did)
    if on_file is None:
        # The real API's answer for a number with no 911 service.
        raise ProviderStatus("e911_disable")
    fields = {k: v for k, v in on_file.items() if k in E911_FIELDS}
    return {"info": [{**fields, "did": did}]}


# --- the table ------------------------------------------------------------------

_READ = OperationKind.READ
_WRITE = OperationKind.WRITE

_TABLE: tuple[tuple[str, OperationKind, VoipMsHandler], ...] = (
    ("getBalance", _READ, get_balance),
    ("getResellerBalance", _READ, get_reseller_balance),
    ("getCDR", _READ, get_cdr),
    ("getResellerCDR", _READ, get_reseller_cdr),
    ("getRegistrationStatus", _READ, get_registration_status),
    ("getSubAccounts", _READ, get_sub_accounts),
    ("getServersInfo", _READ, get_servers_info),
    ("getDIDsInfo", _READ, get_dids_info),
    ("getCallerIDFiltering", _READ, get_caller_id_filtering),
    ("getTimeConditions", _READ, get_time_conditions),
    ("getVoicemails", _READ, get_voicemails),
    ("setSubAccount", _WRITE, set_sub_account),
    ("setCallerIDFiltering", _WRITE, set_caller_id_filtering),
    ("delCallerIDFiltering", _WRITE, del_caller_id_filtering),
    ("setTimeCondition", _WRITE, set_time_condition),
    ("delTimeCondition", _WRITE, del_time_condition),
    ("setDIDRouting", _WRITE, set_did_routing),
    ("createVoicemail", _WRITE, create_voicemail),
    ("getIP", _READ, get_ip),
    ("getStates", _READ, get_states),
    ("getProvinces", _READ, get_provinces),
    ("getRateCentersUSA", _READ, get_rate_centers_usa),
    ("getRateCentersCAN", _READ, get_rate_centers_can),
    ("getDIDsUSA", _READ, get_dids_usa),
    ("getDIDsCAN", _READ, get_dids_can),
    ("orderDID", _WRITE, order_did),
    ("createSubAccount", _WRITE, create_sub_account),
    ("delSubAccount", _WRITE, del_sub_account),
    ("e911AddressTypes", _READ, e911_address_types),
    ("e911Validate", _READ, e911_validate),
    ("e911Provision", _WRITE, e911_provision),
    ("e911Update", _WRITE, e911_update),
    ("e911Info", _READ, e911_info),
)


def _adapt(fn: VoipMsHandler) -> Callable[[World, ProviderRequest], Payload]:
    def handler(world: World, request: ProviderRequest) -> Payload:
        if not isinstance(world, VoipMsWorld):
            raise TypeError("the VoIP.ms mock serves a VoipMsWorld")
        return fn(world, Params(request.params))

    return handler


OPERATIONS: Mapping[str, Operation] = {
    name: Operation(name, kind, _adapt(fn)) for name, kind, fn in _TABLE
}
