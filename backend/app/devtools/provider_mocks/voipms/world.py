"""One VoIP.ms account's state, as the mock holds it.

The account can hold several households (reseller clients): numbers,
sub-accounts, mailboxes, time conditions, filters, call records and ledgers
are each tagged with the client they belong to. The behaviour over it is in
``handlers.py``; the test suite and the mock server share both.
"""

import itertools
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.devtools.provider_mocks.calllog import CallLog
from app.devtools.provider_mocks.clock import Clock, ManualClock
from app.devtools.provider_mocks.concurrency import LoopLock
from app.devtools.provider_mocks.faults import FaultEngine

MAIN_ACCOUNT = "100000"

# Never recorded: the API credentials and any password a call carries
# (createSubAccount, createVoicemail, setSubAccount).
SECRET_PARAMS = frozenset({"api_username", "api_password", "password"})

# The address fields e911Info reports.
E911_FIELDS = (
    "full_name",
    "street_number",
    "street_name",
    "address_type",
    "address_number",
    "city",
    "state",
    "zip_code",
    "country",
    "language",
    "email",
    "other_info",
)

Call = tuple[str, dict[str, str]]


class CallsView(list[Call]):
    """A snapshot of the call log. Clearing it would clear nothing: use
    ``world.clear_calls()``."""

    def clear(self) -> None:
        raise TypeError("world.calls is a snapshot; use world.clear_calls()")


@dataclass
class Did:
    did: str
    routing: str
    client: str = ""


@dataclass
class SubAccount:
    id: str
    account: str
    client: str = ""
    callerid_number: str = ""
    max_expiry: str = "3600"
    package: str = ""  # reseller_package (reported blank when unset)
    nextbilling: str = ""  # reseller_nextbilling (reported blank when unset)
    # Every other line setting as last sent (protocol, device_type,
    # lock_international, ...).
    settings: dict[str, str] = field(default_factory=dict)
    # The SIP password; getSubAccounts reports it, as VoIP.ms does.
    password: str = field(default="", repr=False)
    # When the line was created (auto-registration counts from here).
    created_at: datetime | None = None


@dataclass
class Mailbox:
    mailbox: str
    name: str = "Voicemail"


# A summer afternoon; with VoIP.ms's time base (see ``Cdr``) it is reported
# as 2026-07-15 14:00:00.
DEFAULT_CALL_TIME = datetime(2026, 7, 15, 13, 0, tzinfo=UTC)


@dataclass
class Cdr:
    """One call. ``at`` is when it really happened (UTC); ``getCDR`` reports
    it on VoIP.ms's own time base (``handlers.cdr_wire_date``)."""

    uniqueid: str
    client: str
    direction: str  # "incoming" | "outgoing"
    destination: str
    callerid: str
    account: str = ""
    at: datetime = DEFAULT_CALL_TIME
    disposition: str = "ANSWERED"  # ANSWERED | NOANSWER | BUSY | FAILED
    seconds: int = 30
    # VoIP.ms's routing narrative, one step per line (may be empty).
    call_logs: str = ""


@dataclass
class TimeCondition:
    timecondition: str = ""
    name: str = ""
    routing_match: str = ""
    routing_nomatch: str = ""
    starthour: str = ""
    startminute: str = ""
    endhour: str = ""
    endminute: str = ""
    weekdaystart: str = ""
    weekdayend: str = ""


@dataclass
class CallerIdFilter:
    filtering: str = ""
    callerid: str = ""
    did: str = ""
    routing: str = ""
    note: str = ""


@dataclass
class Account:
    """The API user. An empty ``username`` accepts any credentials."""

    username: str = ""
    password: str = field(default="", repr=False)
    ip_whitelisted: bool = True
    ip: str = "203.0.113.9"  # TEST-NET-3: the address VoIP.ms sees


@dataclass
class Registration:
    registered: bool = False
    server_name: str = ""
    register_ip: str = ""


@dataclass
class NumberForSale:
    did: str  # 555 numbers only
    monthly: str = "0.85"
    setup: str = "0.00"
    minute: str = "0.01"


@dataclass
class Inventory:
    """What can be bought. ``rate_centers`` by state or province code;
    ``numbers`` by ``"<code>/<rate centre>"``."""

    rate_centers: dict[str, list[str]] = field(default_factory=dict)
    numbers: dict[str, list[NumberForSale]] = field(default_factory=dict)
    # Codes that are Canadian provinces (getProvinces / *CAN); the rest are US.
    provinces: set[str] = field(default_factory=set)


def default_inventory() -> Inventory:
    return Inventory(
        rate_centers={"CO": ["DENVER"]},
        numbers={"CO/DENVER": [NumberForSale("7205550199")]},
    )


@dataclass
class Server:
    server_pop: str
    server_name: str
    server_hostname: str
    server_country: str = "USA"


def default_servers() -> list[Server]:
    return [Server("5", "Denver", "denver.voip.ms")]


# The address a registered adapter reports (TEST-NET-3).
DEFAULT_REGISTER_IP = "203.0.113.10"


@dataclass
class VoipMsWorld:
    known_clients: set[str] = field(default_factory=set)
    dids: list[Did] = field(default_factory=list)
    sub_accounts: list[SubAccount] = field(default_factory=list)
    mailboxes: list[Mailbox] = field(default_factory=list)
    time_conditions: list[TimeCondition] = field(default_factory=list)
    filters: list[CallerIdFilter] = field(default_factory=list)
    cdrs: list[Cdr] = field(default_factory=list)
    # The 911 address on file per number, as the fields it was sent with.
    e911: dict[str, dict[str, str]] = field(default_factory=dict)
    balances: dict[str, str] = field(default_factory=dict)
    operator_balance: str = "999.00"
    account: Account = field(default_factory=Account)
    inventory: Inventory = field(default_factory=default_inventory)
    servers: list[Server] = field(default_factory=default_servers)
    # By sub-account name. A line with no entry is not registered, unless
    # ``auto_register_after`` seconds have passed since it was created.
    registrations: dict[str, Registration] = field(default_factory=dict)
    auto_register_after: float | None = None
    # e911Validate refuses every address with this status (a scenario).
    e911_refusal: str | None = None
    faults: FaultEngine = field(default_factory=FaultEngine)
    call_log: CallLog = field(default_factory=lambda: CallLog(SECRET_PARAMS))
    # A world built in a test never really waits: latency advances this
    # clock. The server (``VoipMsMock.new_world``) uses real time.
    clock: Clock = field(default_factory=ManualClock)
    lock: LoopLock = field(default_factory=LoopLock)
    _ids: itertools.count = field(default_factory=lambda: itertools.count(5000))

    def next_id(self) -> str:
        return str(next(self._ids))

    @property
    def calls(self) -> CallsView:
        """Every call so far as ``(method, params)``, secrets removed."""
        return CallsView(
            (e.operation, {k: str(v) for k, v in e.params.items()})
            for e in self.call_log.entries
        )

    def methods(self) -> list[str]:
        return self.call_log.operations()

    def clear_calls(self) -> None:
        self.call_log.clear()

    def client_for_sub_account(self, account: str) -> str:
        for sub in self.sub_accounts:
            if sub.account == account:
                return sub.client
        return ""

    # --- world actions (tests call them; the server's events in PR 3) -------

    def register_line(
        self,
        account: str,
        *,
        server_name: str = "",
        register_ip: str = DEFAULT_REGISTER_IP,
    ) -> None:
        name = server_name or (self.servers[0].server_name if self.servers else "")
        self.registrations[account] = Registration(True, name, register_ip)

    def unregister_line(self, account: str) -> None:
        self.registrations[account] = Registration(False)

    def registration_of(self, account: str) -> Registration:
        """The line's registration now (auto-registration included)."""
        explicit = self.registrations.get(account)
        if explicit is not None:
            return explicit
        sub = next((s for s in self.sub_accounts if s.account == account), None)
        if (
            sub is not None
            and sub.created_at is not None
            and self.auto_register_after is not None
            and self.clock.now()
            >= sub.created_at + timedelta(seconds=self.auto_register_after)
        ):
            name = self.servers[0].server_name if self.servers else ""
            return Registration(True, name, DEFAULT_REGISTER_IP)
        return Registration(False)

    def add_call(
        self,
        *,
        callerid: str,
        destination: str,
        direction: str = "incoming",
        disposition: str = "ANSWERED",
        seconds: int = 30,
        at: datetime | None = None,
        account: str = "",
        client: str = "",
    ) -> Cdr:
        cdr = Cdr(
            uniqueid=self.next_id(),
            client=client,
            direction=direction,
            destination=destination,
            callerid=callerid,
            account=account,
            at=at or self.clock.now(),
            disposition=disposition,
            seconds=seconds,
        )
        self.cdrs.append(cdr)
        return cdr
