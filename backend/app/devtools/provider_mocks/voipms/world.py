"""One VoIP.ms account's state, as the mock holds it.

The account can hold several households (reseller clients): numbers,
sub-accounts, mailboxes, time conditions, filters, call records and ledgers
are each tagged with the client they belong to. The behaviour over it is in
``handlers.py``; the test suite and the mock server share both.
"""

import itertools
from dataclasses import dataclass, field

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
    package: str = ""  # reseller_package, reported only when set
    nextbilling: str = ""  # reseller_nextbilling, reported only when set


@dataclass
class Mailbox:
    mailbox: str
    name: str = "Voicemail"


@dataclass
class Cdr:
    uniqueid: str
    client: str
    direction: str  # "incoming" | "outgoing"
    destination: str
    callerid: str
    account: str = ""
    date: str = "2026-07-15 14:00:00"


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
