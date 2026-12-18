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
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import JsonValue

from app.devtools.provider_mocks import Operation, ProviderRequest, World
from app.devtools.provider_mocks.faults import OperationKind
from app.devtools.provider_mocks.outcome import Payload, ProviderStatus
from app.devtools.provider_mocks.voipms.world import (
    E911_FIELDS,
    MAIN_ACCOUNT,
    CallerIdFilter,
    Cdr,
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
    if p.get("advanced") != "true":
        return {"balance": {"current_balance": world.operator_balance}}
    # "Today" is VoIP.ms's day, in US Eastern (as its call records are).
    today = world.clock.now().astimezone(_US_EASTERN).date()
    todays = [c for c in world.cdrs if c.at.astimezone(_US_EASTERN).date() == today]
    # VoIP.ms's own mix of types (recorded 2026-12-10): spent_total a
    # float, spent_today and time_today ints, time_total a string.
    return {
        "balance": {
            "current_balance": world.operator_balance,
            "spent_total": 0.0,
            "calls_total": len(world.cdrs),
            "time_total": _hms(sum(c.seconds for c in world.cdrs)),
            "spent_today": 0,
            "calls_today": len(todays),
            "time_today": sum(c.seconds for c in todays),
        }
    }


def _hms(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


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


_US_EASTERN = ZoneInfo("America/New_York")
_CDR_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
# getCDR's disposition switches: a call is listed when its kind is asked for.
_DISPOSITION_SWITCH = {
    "ANSWERED": "answered",
    "NOANSWER": "noanswer",
    "BUSY": "busy",
    "FAILED": "failed",
}


def cdr_wire_date(at: datetime, timezone: int) -> datetime:
    """A call's time as getCDR reports it at ``timezone``.

    VoIP.ms's offsets are not relative to UTC: ``timezone=0`` is UTC plus the
    US-Eastern daylight-saving amount in effect (UTC+1 in summer, UTC in
    winter), seen live in 2026-06 (``repositories/voipms/cdr.py``). The mock
    reproduces it, so the app's correction is exercised.
    """
    utc = at.astimezone(UTC)
    dst = utc.astimezone(_US_EASTERN).dst() or timedelta(0)
    return (utc + dst + timedelta(hours=timezone)).replace(tzinfo=None)


def _date_param(p: Params, key: str) -> date:
    raw = p.require(key)
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        # Recorded live 2026-12-10 (with a message).
        raise ProviderStatus("invalid_date", f"Invalid {key}") from None


def _cdr(world: VoipMsWorld, client: str | None, p: Params) -> Payload:
    date_from = _date_param(p, "date_from")
    date_to = _date_param(p, "date_to")
    try:
        timezone = int(p.get_or("timezone", "0"))
    except ValueError:
        raise ProviderStatus("invalid_timezone") from None
    calltype = p.get("calltype")
    account = p.get("account")
    wanted = {k for k, switch in _DISPOSITION_SWITCH.items() if p.get(switch) == "1"}

    def listed(r: Cdr) -> bool:
        local = cdr_wire_date(r.at, timezone).date()
        return (
            (client is None or r.client == client)
            and (calltype is None or r.direction == calltype)
            and (account is None or r.account == account)
            and date_from <= local <= date_to
            and r.disposition in wanted
        )

    rows = sorted((r for r in world.cdrs if listed(r)), key=lambda r: r.at)
    if not rows:
        raise ProviderStatus("no_cdr")
    return {
        "cdr": [
            {
                "date": cdr_wire_date(r.at, timezone).strftime(_CDR_DATE_FORMAT),
                "callerid": r.callerid,
                "destination": r.destination,
                "description": "",
                "account": r.account,
                "disposition": r.disposition,
                "duration": _hms(r.seconds),
                "seconds": str(r.seconds),
                "rate": "0.01",
                "total": "0.01",
                "uniqueid": r.uniqueid,
                "call_logs": r.call_logs,
                "destination_type": "",
                "ip": "",
                "useragent": "",
            }
            for r in reversed(rows)  # newest first, as VoIP.ms lists them
        ]
    }


def get_cdr(world: VoipMsWorld, p: Params) -> Payload:
    return _cdr(world, None, p)


def get_reseller_cdr(world: VoipMsWorld, p: Params) -> Payload:
    client = p.require("client")
    _check_client(world, client)
    return _cdr(world, client, p)


def get_registration_status(world: VoipMsWorld, p: Params) -> Payload:
    reg = world.registration_of(p.require("account"))
    if not reg.registered:
        # As recorded 2026-12-10: no ``registrations`` key at all.
        return {"registered": "no", "from_server_pop": 0, "rerouted": 0}
    server = next((s for s in world.servers if s.server_name == reg.server_name), None)
    expiry = world.clock.now() + timedelta(seconds=120)
    return {
        "registered": "yes",
        "from_server_pop": 0,
        "rerouted": 0,
        "registrations": [
            {
                "server_name": reg.server_name,
                "server_shortname": reg.server_name.lower(),
                "server_hostname": server.server_hostname if server else "",
                "server_ip": "",
                "server_country": server.server_country if server else "",
                "server_pop": server.server_pop if server else "",
                "register_ip": reg.register_ip,
                "register_port": "5060",
                "register_next": expiry.strftime(_CDR_DATE_FORMAT),
                "register_expiry": expiry.strftime(_CDR_DATE_FORMAT),
                "register_protocol": "SIP",
                "register_transport": "UDP",
                "register_useragent": "Mock ATA",
            }
        ],
    }


# Every other field getSubAccounts reports (recorded 2026-12-10), with
# VoIP.ms's types: two are numbers.
_SUB_ACCOUNT_DEFAULTS: dict[str, JsonValue] = {
    **dict.fromkeys(
        (
            "allow225 allowed_codecs auth_type call_pickup_behavior canada_routing"
            " default_e911 description device_type dialing_mode dtmf_mode"
            " enable_internal_cnam enable_ip_restriction enable_pop_restriction"
            " internal_dialtime internal_extension internal_extension_location"
            " internal_voicemail international_route ip ip_restriction language"
            " lock_international music_on_hold nat parking_lot password"
            " pop_restriction protocol record_calls rtp_hold_timeout rtp_timeout"
            " tfcarrier transcription_email transcription_locale"
            " transcription_redaction transcription_sentiment"
            " transcription_start_delay transcription_summary"
        ).split(),
        "",
    ),
    "sip_traffic": 0,
    "transcribe": 0,
}


def _sub_account_json(s: SubAccount) -> dict[str, JsonValue]:
    row: dict[str, JsonValue] = {
        **_SUB_ACCOUNT_DEFAULTS,
        **s.settings,
        "id": s.id,
        "account": s.account,
        "username": s.account.split("_", 1)[-1],
        "callerid_number": s.callerid_number,
        "max_expiry": s.max_expiry,
    }
    # Every line reports its reseller fields, blank when it has none
    # (counted live 2026-12-10: all lines carry the keys).
    row["reseller_client"] = s.client
    row["reseller_package"] = s.package
    row["reseller_nextbilling"] = s.nextbilling
    if s.password:
        row["password"] = s.password  # VoIP.ms reports it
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
    pop = p.get("server_pop")
    servers = [s for s in world.servers if pop is None or s.server_pop == pop]
    if pop is not None and not servers:
        raise ProviderStatus("invalid_server_pop")
    return {
        "servers": [
            {
                "server_name": s.server_name,
                "server_shortname": s.server_name.lower(),
                "server_hostname": s.server_hostname,
                "server_ip": "",
                "server_country": s.server_country,
                "server_pop": s.server_pop,
                "server_recommended": "yes" if i == 0 else "no",
            }
            for i, s in enumerate(servers)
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
    if not rows:
        # An empty listing is an error status (seen live 2026-12-07).
        raise ProviderStatus("no_did")
    return {
        "dids": [{**_DID_DEFAULTS, "did": d.did, "routing": d.routing} for d in rows]
    }


# Every other field getDIDsInfo reports (recorded 2026-12-10), with
# VoIP.ms's types.
_DID_DEFAULTS: dict[str, JsonValue] = {
    **dict.fromkeys(
        (
            "billing_type callerid_prefix cnam description dialtime e911"
            " failover_busy failover_noanswer failover_unreachable"
            " inbound_dialing_mode next_billing note order_date port_out_pin"
            " record_calls reseller_account reseller_minute reseller_monthly"
            " reseller_next_billing reseller_setup smpp_pass smpp_url smpp_user"
            " sms_email sms_enabled sms_forward sms_sipaccount sms_url_callback"
            " transcribe transcription_email transcription_locale"
            " transcription_redaction transcription_sentiment"
            " transcription_start_delay transcription_summary voicemail"
            " voicemail_threshold webhook"
        ).split(),
        "",
    ),
    "pop": "5",
    **dict.fromkeys(
        (
            "dialmode mms_available smpp_enabled sms_available sms_email_enabled"
            " sms_forward_enabled sms_sipaccount_enabled sms_url_callback_enabled"
            " sms_url_callback_retry webhook_enabled"
        ).split(),
        0,
    ),
}


def get_caller_id_filtering(world: VoipMsWorld, p: Params) -> Payload:
    did = p.get("did")
    rows = [f for f in world.filters if did is None or f.did == did]
    if not rows:
        raise ProviderStatus("no_filter")
    failover = dict.fromkeys(
        ("failover_busy", "failover_noanswer", "failover_unreachable"), ""
    )
    return {"filtering": [{**failover, **asdict(f)} for f in rows]}


def get_time_conditions(world: VoipMsWorld, p: Params) -> Payload:
    # The real API has no client filter: the whole account, always.
    if not world.time_conditions:
        raise ProviderStatus("no_timecondition")
    # VoIP.ms names the list with the singular key.
    return {"timecondition": [asdict(tc) for tc in world.time_conditions]}


def _none(status: str) -> Callable[[VoipMsWorld, Params], Payload]:
    """A diagnostics listing the app reads but never creates: VoIP.ms answers
    an account with none of them with this status."""

    def handler(world: VoipMsWorld, p: Params) -> Payload:
        raise ProviderStatus(status)

    return handler


def get_voicemails(world: VoipMsWorld, p: Params) -> Payload:
    if not world.mailboxes:
        raise ProviderStatus("no_voicemail")
    return {
        "voicemails": [{"mailbox": m.mailbox, "name": m.name} for m in world.mailboxes]
    }


# --- writes -------------------------------------------------------------------


# Parameters a line's reported settings never echo.
_NOT_A_SETTING = frozenset(
    {"id", "username", "password", "account", "callerid_number", "max_expiry"}
    | {"reseller_client", "reseller_package", "reseller_nextbilling"}
)


def _apply_line_fields(world: VoipMsWorld, sub: SubAccount, p: Params) -> None:
    for key, value in p.without(*_NOT_A_SETTING).items():
        sub.settings[key] = value
    if (callerid := p.get("callerid_number")) is not None:
        sub.callerid_number = callerid
    if (password := p.get("password")) is not None:
        sub.password = password
    if (expiry := p.get("max_expiry")) is not None:
        sub.max_expiry = expiry
    if (package := p.get("reseller_package")) is not None:
        sub.package = package
    if (nextbilling := p.get("reseller_nextbilling")) is not None:
        sub.nextbilling = nextbilling


def set_sub_account(world: VoipMsWorld, p: Params) -> Payload:
    # Applies the fields it is given (the real API replaces every setting;
    # the app always sends them all).
    sub_id = p.require("id")
    sub = next((s for s in world.sub_accounts if s.id == sub_id), None)
    if sub is None:
        raise ProviderStatus("invalid_id")
    if (client := p.get("reseller_client")) is not None:
        # Blank (a line on no client, sent back as read) is no client.
        if client:
            _check_client(world, client)
        sub.client = client
    _apply_line_fields(world, sub, p)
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
    callerid, did = p.require("callerid"), p.require("did")
    if any(f.callerid == callerid and f.did == did for f in world.filters):
        # VoIP.ms keeps one filter per number per DID.
        raise ProviderStatus("used_filter")
    fid = world.next_id()
    world.filters.append(
        CallerIdFilter(
            filtering=fid,
            callerid=callerid,
            did=did,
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
    return {"ip": world.account.ip}


_REGION_NAMES = {
    "CO": "COLORADO",
    "CA": "CALIFORNIA",
    "NY": "NEW YORK",
    "TX": "TEXAS",
    "ON": "ONTARIO",
    "QC": "QUEBEC",
    "BC": "BRITISH COLUMBIA",
}


def _regions(world: VoipMsWorld, *, canada: bool) -> list[str]:
    codes = world.inventory.rate_centers
    return sorted(c for c in codes if (c in world.inventory.provinces) == canada)


def get_states(world: VoipMsWorld, p: Params) -> Payload:
    return {
        "states": [
            {"state": c, "description": _REGION_NAMES.get(c, c)}
            for c in _regions(world, canada=False)
        ]
    }


def get_provinces(world: VoipMsWorld, p: Params) -> Payload:
    return {
        "provinces": [
            {"province": c, "description": _REGION_NAMES.get(c, c)}
            for c in _regions(world, canada=True)
        ]
    }


def _rate_centers(world: VoipMsWorld, code: str, *, canada: bool) -> Payload:
    if code not in _regions(world, canada=canada):
        raise ProviderStatus("invalid_province" if canada else "invalid_state")
    return {
        "ratecenters": [
            {
                "ratecenter": rc,
                # Whether the centre takes orders; an empty one still lists.
                "available": "yes",
            }
            for rc in world.inventory.rate_centers[code]
        ]
    }


def get_rate_centers_usa(world: VoipMsWorld, p: Params) -> Payload:
    return _rate_centers(world, p.require("state"), canada=False)


def get_rate_centers_can(world: VoipMsWorld, p: Params) -> Payload:
    return _rate_centers(world, p.require("province"), canada=True)


def _numbers(world: VoipMsWorld, p: Params, *, canada: bool) -> Payload:
    key = "province" if canada else "state"
    code = p.require(key)
    if code not in _regions(world, canada=canada):
        raise ProviderStatus(f"invalid_{key}")
    centers = world.inventory.rate_centers[code]
    wanted = p.get("ratecenter")
    owned = {d.did for d in world.dids}
    rows: list[JsonValue] = []
    for rc in [wanted] if wanted is not None else centers:
        # An unknown rate centre is not an error: nothing is for sale there.
        for n in world.inventory.numbers.get(f"{code}/{rc}", []):
            if n.did in owned:
                continue  # bought: no longer for sale
            rows.append(
                {
                    "did": n.did,
                    "ratecenter": rc,
                    key: code,
                    f"{key}_description": _REGION_NAMES.get(code, code),
                    "has_port_out_pin": 0,
                    "mms": 1,
                    "perminute_monthly": n.monthly,
                    "perminute_minute": n.minute,
                    "perminute_setup": n.setup,
                    "flat_monthly": "4.25",
                    "flat_minute": "0.00",
                    "flat_setup": n.setup,
                    "sms": 1,
                }
            )
    if not rows:
        # Nothing for sale: success with no ``dids`` key (recorded 2026-12-10).
        return {}
    return {"dids": rows}


def get_dids_usa(world: VoipMsWorld, p: Params) -> Payload:
    return _numbers(world, p, canada=False)


def get_dids_can(world: VoipMsWorld, p: Params) -> Payload:
    return _numbers(world, p, canada=True)


def order_did(world: VoipMsWorld, p: Params) -> Payload:
    did = p.require("did")
    routing = p.require("routing")
    if any(d.did == did for d in world.dids):
        # Already in the provider account (any household's): not for sale.
        raise ProviderStatus("did_not_available")
    account = p.get("account")
    client = world.client_for_sub_account(account) if account else ""
    world.dids.append(
        Did(
            did=did,
            routing=routing,
            client=client,
            pop=p.get_or("pop", ""),
            billing_type=p.get_or("billing_type", ""),
        )
    )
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
        created_at=world.clock.now(),
    )
    _apply_line_fields(world, sub, p)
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
    # ``value`` and ``description`` are the same word (docs/voipms reference).
    words = ("Apartment", "Building", "Suite", "Unit")
    return {"types": [{"value": w, "description": w} for w in words]}


def e911_validate(world: VoipMsWorld, p: Params) -> Payload:
    p.require("did")
    if world.e911_refusal is not None:
        raise ProviderStatus(world.e911_refusal)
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
    # Every address field, blank when not on file (documented reply).
    fields = {k: on_file.get(k, "") for k in E911_FIELDS}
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
    ("getRingGroups", _READ, _none("no_ringgroup")),
    ("getIVRs", _READ, _none("no_ivr")),
    ("getForwardings", _READ, _none("no_forwarding")),
    ("getCallHuntings", _READ, _none("no_callhunting")),
    ("getQueues", _READ, _none("no_queue")),
    ("getDISAs", _READ, _none("no_disa")),
    ("getSIPURIs", _READ, _none("no_sipuri")),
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
