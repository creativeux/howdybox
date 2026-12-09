"""A recording fake of one VoIP.ms account holding several households (WS6).

``VoipMsWorld`` is the provider's state: numbers, sub-accounts, mailboxes,
time conditions, filters, call records and ledgers, each tagged with the
reseller client it belongs to. ``FakeVoipMs`` stands in for ``VoipMsClient``
(same method names and response models) over a world and records every call
as ``(method, params)`` in ``world.calls``.

It mirrors the provider facts the spec relies on, including the unsafe ones:
``getDIDsInfo client=``, ``getSubAccounts account=<client>``,
``getResellerCDR client=`` and ``getResellerBalance client=`` scope; but
``getTimeConditions`` and ``getCallerIDFiltering`` **ignore** a ``client``
filter and return the whole account (fail open), and ``getVoicemails`` lists
every mailbox. A request naming an unknown client is ``invalid_client``.
Writes keyed by an identifier fail on an unknown one (``invalid_*``), ordering
a number already in the account is ``did_not_available``, and
``setTimeCondition`` with an id updates rather than creates — as the real API
does — so a test cannot pass by acting on an object that does not exist.
"""

import itertools
from dataclasses import dataclass, field

from app.clients.voipms import VoipMsError
from app.repositories.voipms.models.balance import (
    VoipMsBalanceResponse,
    VoipMsResellerBalanceResponse,
)
from app.repositories.voipms.models.cdr import VoipMsCDREntry, VoipMsCDRResponse
from app.repositories.voipms.models.diagnostics import (
    VoipMsCallerIDFilter,
    VoipMsCallerIDFilteringResponse,
    VoipMsDIDInfo,
    VoipMsDIDsInfoResponse,
    VoipMsRegistrationStatusResponse,
    VoipMsServerInfo,
    VoipMsServersInfoResponse,
    VoipMsSubAccount,
    VoipMsSubAccountsResponse,
    VoipMsTimeCondition,
    VoipMsTimeConditionsResponse,
    VoipMsVoicemail,
    VoipMsVoicemailsResponse,
)
from app.repositories.voipms.models.parental_controls import (
    VoipMsCreateVoicemailResponse,
    VoipMsSetFilteringResponse,
    VoipMsSetSubAccountResponse,
    VoipMsSetTimeConditionResponse,
)
from app.repositories.voipms.models.wizard import (
    VoipMsAvailableDID,
    VoipMsAvailableDIDsResponse,
    VoipMsCreateSubAccountResponse,
    VoipMsE911AddressType,
    VoipMsE911AddressTypesResponse,
    VoipMsE911Info,
    VoipMsE911InfoResponse,
    VoipMsE911ProvisionResponse,
    VoipMsE911ValidateResponse,
    VoipMsIPResponse,
    VoipMsOrderDIDResponse,
    VoipMsProvincesResponse,
    VoipMsRateCenter,
    VoipMsRateCentersResponse,
    VoipMsState,
    VoipMsStatesResponse,
)

MAIN_ACCOUNT = "100000"

Call = tuple[str, dict[str, str]]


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
class VoipMsWorld:
    known_clients: set[str] = field(default_factory=set)
    dids: list[Did] = field(default_factory=list)
    sub_accounts: list[SubAccount] = field(default_factory=list)
    mailboxes: list[Mailbox] = field(default_factory=list)
    time_conditions: list[VoipMsTimeCondition] = field(default_factory=list)
    filters: list[VoipMsCallerIDFilter] = field(default_factory=list)
    cdrs: list[Cdr] = field(default_factory=list)
    # The 911 address on file per number, as the fields it was sent with.
    e911: dict[str, dict[str, str]] = field(default_factory=dict)
    balances: dict[str, str] = field(default_factory=dict)
    operator_balance: str = "999.00"
    calls: list[Call] = field(default_factory=list)
    _ids: itertools.count = field(default_factory=lambda: itertools.count(5000))

    def next_id(self) -> str:
        return str(next(self._ids))

    def methods(self) -> list[str]:
        return [m for m, _ in self.calls]

    def client_for_sub_account(self, account: str) -> str:
        for sub in self.sub_accounts:
            if sub.account == account:
                return sub.client
        return ""


def _str_params(**params: object) -> dict[str, str]:
    return {k: str(v) for k, v in params.items() if v is not None}


class FakeVoipMs:
    """Stands in for ``VoipMsClient`` over a ``VoipMsWorld``."""

    def __init__(self, world: VoipMsWorld, username: str = "", password: str = ""):
        self.world = world
        self.closed = 0

    def _record(self, method: str, **params: object) -> None:
        self.world.calls.append((method, _str_params(**params)))

    def _check_client(self, client: str | None) -> None:
        if client is not None and client not in self.world.known_clients:
            raise VoipMsError("invalid_client", "Invalid client")

    async def close(self) -> None:
        self.closed += 1

    # --- reads -----------------------------------------------------------------

    async def get_balance(self) -> VoipMsBalanceResponse:
        self._record("getBalance")
        return VoipMsBalanceResponse(
            status="success",
            balance={"current_balance": self.world.operator_balance},
        )

    async def get_reseller_balance(self, client: str) -> VoipMsResellerBalanceResponse:
        self._record("getResellerBalance", client=client)
        self._check_client(client)
        return VoipMsResellerBalanceResponse(
            status="success",
            balance={
                "current_balance": self.world.balances.get(client, "0.00"),
                "calls_total": "3",
                "time_total": "00:04:00",
            },
        )

    def _cdr(self, client: str | None, calltype: str | None, account: str | None):
        rows = [
            r
            for r in self.world.cdrs
            if (client is None or r.client == client)
            and (calltype is None or r.direction == calltype)
            and (account is None or r.account == account)
        ]
        if not rows:
            raise VoipMsError("no_cdr")
        return VoipMsCDRResponse(
            status="success",
            cdr=[
                VoipMsCDREntry(
                    date=r.date,
                    callerid=r.callerid,
                    destination=r.destination,
                    description="",
                    account=r.account,
                    disposition="ANSWERED",
                    duration="00:00:30",
                    seconds=30,
                    rate="0.01",
                    total="0.01",
                    uniqueid=r.uniqueid,
                )
                for r in rows
            ],
        )

    async def get_cdr(
        self,
        date_from: str,
        date_to: str,
        timezone: int,
        calltype: str | None = None,
        account: str | None = None,
    ) -> VoipMsCDRResponse:
        self._record("getCDR", timezone=timezone, calltype=calltype, account=account)
        try:
            return self._cdr(None, calltype, account)
        except VoipMsError:
            return VoipMsCDRResponse(status="no_cdr", cdr=[])

    async def get_reseller_cdr(
        self,
        client: str,
        date_from: str,
        date_to: str,
        timezone: int,
        calltype: str | None = None,
        account: str | None = None,
    ) -> VoipMsCDRResponse:
        self._record(
            "getResellerCDR",
            client=client,
            timezone=timezone,
            calltype=calltype,
            account=account,
        )
        self._check_client(client)
        try:
            return self._cdr(client, calltype, account)
        except VoipMsError:
            return VoipMsCDRResponse(status="no_cdr", cdr=[])

    async def get_registration_status(
        self, account: str
    ) -> VoipMsRegistrationStatusResponse:
        self._record("getRegistrationStatus", account=account)
        return VoipMsRegistrationStatusResponse(status="success", registered="no")

    async def get_sub_accounts(
        self, account: str | None = None
    ) -> VoipMsSubAccountsResponse:
        self._record("getSubAccounts", account=account)
        subs = self.world.sub_accounts
        empty = "no_account"
        if account:
            if account in self.world.known_clients:
                subs = [s for s in subs if s.client == account]
                # The live answer for a reseller client with none (2026-12-03).
                empty = "no_subaccount"
            else:
                subs = [s for s in subs if s.account == account]
        if not subs:
            raise VoipMsError(empty)
        return VoipMsSubAccountsResponse(
            status="success",
            accounts=[
                VoipMsSubAccount(
                    id=s.id,
                    account=s.account,
                    username=s.account.split("_", 1)[-1],
                    callerid_number=s.callerid_number,
                    max_expiry=s.max_expiry,
                    # getSubAccounts reports a line's reseller fields.
                    **{
                        k: v
                        for k, v in (
                            ("reseller_client", s.client),
                            ("reseller_package", s.package),
                            ("reseller_nextbilling", s.nextbilling),
                        )
                        if v
                    },
                )
                for s in subs
            ],
        )

    async def get_servers_info(
        self, server_pop: str | None = None
    ) -> VoipMsServersInfoResponse:
        self._record("getServersInfo", server_pop=server_pop)
        return VoipMsServersInfoResponse(
            status="success",
            servers=[
                VoipMsServerInfo(
                    server_name="Denver",
                    server_hostname="denver.voip.ms",
                    server_pop="5",
                    server_country="USA",
                    server_recommended="yes",
                )
            ],
        )

    async def get_dids_info(
        self, did: str | None = None, client: str | None = None
    ) -> VoipMsDIDsInfoResponse:
        self._record("getDIDsInfo", did=did, client=client)
        self._check_client(client)
        rows = self.world.dids
        if client is not None:
            rows = [d for d in rows if d.client == client]
        if did is not None:
            rows = [d for d in rows if d.did == did]
            if not rows:
                raise VoipMsError("invalid_did")
        return VoipMsDIDsInfoResponse(
            status="success",
            dids=[VoipMsDIDInfo(did=d.did, routing=d.routing, pop="5") for d in rows],
        )

    async def get_caller_id_filtering(
        self, account: str | None = None, did: str | None = None
    ) -> VoipMsCallerIDFilteringResponse:
        self._record("getCallerIDFiltering", account=account, did=did)
        rows = [f for f in self.world.filters if did is None or f.did == did]
        if not rows:
            return VoipMsCallerIDFilteringResponse(status="no_filter")
        return VoipMsCallerIDFilteringResponse(status="success", filtering=rows)

    async def get_time_conditions(
        self, account: str | None = None
    ) -> VoipMsTimeConditionsResponse:
        # The real API has no client filter: the whole account, always.
        self._record("getTimeConditions", account=account)
        if not self.world.time_conditions:
            return VoipMsTimeConditionsResponse(status="no_timecondition")
        return VoipMsTimeConditionsResponse(
            status="success", timeconditions=list(self.world.time_conditions)
        )

    async def get_voicemails(self) -> VoipMsVoicemailsResponse:
        self._record("getVoicemails")
        if not self.world.mailboxes:
            return VoipMsVoicemailsResponse(status="no_voicemail")
        return VoipMsVoicemailsResponse(
            status="success",
            voicemails=[
                VoipMsVoicemail(mailbox=m.mailbox, name=m.name)
                for m in self.world.mailboxes
            ],
        )

    # --- writes ----------------------------------------------------------------

    async def set_sub_account(self, **params: str) -> VoipMsSetSubAccountResponse:
        self._record("setSubAccount", **params)
        return VoipMsSetSubAccountResponse(status="success")

    async def set_caller_id_filtering(
        self,
        callerid: str,
        did: str,
        routing: str,
        note: str = "",
        filtering: str | None = None,
    ) -> VoipMsSetFilteringResponse:
        self._record(
            "setCallerIDFiltering", callerid=callerid, did=did, routing=routing
        )
        if filtering is not None:
            for i, f in enumerate(self.world.filters):
                if f.filtering == filtering:
                    self.world.filters[i] = f.model_copy(update={"routing": routing})
                    return VoipMsSetFilteringResponse(
                        status="success", filtering=filtering
                    )
            raise VoipMsError("invalid_filter")
        fid = self.world.next_id()
        self.world.filters.append(
            VoipMsCallerIDFilter(
                filtering=fid, callerid=callerid, did=did, routing=routing
            )
        )
        return VoipMsSetFilteringResponse(status="success", filtering=fid)

    async def del_caller_id_filtering(self, filtering: str) -> None:
        self._record("delCallerIDFiltering", filtering=filtering)
        if not any(f.filtering == filtering for f in self.world.filters):
            raise VoipMsError("invalid_filtering")
        self.world.filters = [f for f in self.world.filters if f.filtering != filtering]

    async def set_time_condition(self, **params: str) -> VoipMsSetTimeConditionResponse:
        # Assumed provider behaviour (not yet verified live; see the WS8b spec,
        # live checks): with ``timecondition`` it updates that condition in place
        # (unknown id → ``invalid_timecondition``); without, it creates one.
        self._record("setTimeCondition", **params)
        tc_id = params.get("timecondition") or ""
        if tc_id:
            if not any(tc.timecondition == tc_id for tc in self.world.time_conditions):
                raise VoipMsError("invalid_timecondition")
            self.world.time_conditions = [
                tc for tc in self.world.time_conditions if tc.timecondition != tc_id
            ]
        else:
            tc_id = self.world.next_id()
        self.world.time_conditions.append(
            VoipMsTimeCondition(
                timecondition=tc_id,
                **{k: v for k, v in params.items() if k != "timecondition"},
            )
        )
        return VoipMsSetTimeConditionResponse(status="success", timecondition=tc_id)

    async def del_time_condition(self, timecondition: str) -> None:
        self._record("delTimeCondition", timecondition=timecondition)
        self.world.time_conditions = [
            tc for tc in self.world.time_conditions if tc.timecondition != timecondition
        ]

    async def set_did_routing(self, did: str, routing: str) -> None:
        self._record("setDIDRouting", did=did, routing=routing)
        if not any(d.did == did for d in self.world.dids):
            raise VoipMsError("invalid_did")
        for d in self.world.dids:
            if d.did == did:
                d.routing = routing

    async def create_voicemail(
        self, digits: str, name: str, password: str, email: str = ""
    ) -> VoipMsCreateVoicemailResponse:
        self._record("createVoicemail", digits=digits, name=name)
        if any(m.mailbox == digits for m in self.world.mailboxes):
            raise VoipMsError("used_number", "You already have a record with this")
        self.world.mailboxes.append(Mailbox(mailbox=digits, name=name))
        return VoipMsCreateVoicemailResponse(status="success")

    # --- wizard ----------------------------------------------------------------

    async def get_ip(self) -> VoipMsIPResponse:
        self._record("getIP")
        return VoipMsIPResponse(status="success", ip="203.0.113.9")

    async def get_states(self) -> VoipMsStatesResponse:
        self._record("getStates")
        return VoipMsStatesResponse(
            status="success", states=[VoipMsState(state="CO", description="COLORADO")]
        )

    async def get_provinces(self) -> VoipMsProvincesResponse:
        self._record("getProvinces")
        return VoipMsProvincesResponse(status="success", provinces=[])

    async def get_rate_centers_usa(self, state: str) -> VoipMsRateCentersResponse:
        self._record("getRateCentersUSA", state=state)
        return VoipMsRateCentersResponse(
            status="success",
            ratecenters=[VoipMsRateCenter(ratecenter="DENVER", available="yes")],
        )

    async def get_rate_centers_can(self, province: str) -> VoipMsRateCentersResponse:
        self._record("getRateCentersCAN", province=province)
        return VoipMsRateCentersResponse(status="success", ratecenters=[])

    async def get_dids_usa(
        self, state: str, ratecenter: str | None = None
    ) -> VoipMsAvailableDIDsResponse:
        self._record("getDIDsUSA", state=state, ratecenter=ratecenter)
        return VoipMsAvailableDIDsResponse(
            status="success",
            dids=[
                VoipMsAvailableDID(
                    did="7205550199",
                    ratecenter="DENVER",
                    state="CO",
                    perminute_monthly="0.85",
                    perminute_minute="0.01",
                    perminute_setup="0.00",
                    flat_monthly="4.25",
                    flat_minute="0.00",
                    flat_setup="0.00",
                    sms=1,
                )
            ],
        )

    async def get_dids_can(
        self, province: str, ratecenter: str | None = None
    ) -> VoipMsAvailableDIDsResponse:
        self._record("getDIDsCAN", province=province, ratecenter=ratecenter)
        return VoipMsAvailableDIDsResponse(status="success", dids=[])

    async def order_did(
        self,
        did: str,
        routing: str,
        pop: str,
        dialtime: int,
        cnam: int,
        billing_type: int,
        test: bool = False,
        account: str | None = None,
        monthly: str | None = None,
        setup: str | None = None,
        minute: str | None = None,
    ) -> VoipMsOrderDIDResponse:
        self._record(
            "orderDID",
            did=did,
            routing=routing,
            pop=pop,
            billing_type=billing_type,
            account=account,
            monthly=monthly,
            setup=setup,
            minute=minute,
        )
        if any(d.did == did for d in self.world.dids):
            # Already in the provider account (any household's): not for sale.
            raise VoipMsError("did_not_available")
        client = self.world.client_for_sub_account(account) if account else ""
        self.world.dids.append(Did(did=did, routing=routing, client=client))
        return VoipMsOrderDIDResponse(status="success", did=did)

    async def create_sub_account(self, **params: str) -> VoipMsCreateSubAccountResponse:
        self._record("createSubAccount", **params)
        client = params.get("reseller_client", "")
        if client:
            self._check_client(client)
        name = f"{MAIN_ACCOUNT}_{params['username']}"
        if any(s.account == name for s in self.world.sub_accounts):
            raise VoipMsError("used_username")
        sub = SubAccount(
            id=self.world.next_id(),
            account=name,
            client=client,
            package=params.get("reseller_package", ""),
            nextbilling=params.get("reseller_nextbilling", ""),
        )
        self.world.sub_accounts.append(sub)
        return VoipMsCreateSubAccountResponse(
            status="success", id=sub.id, account=sub.account
        )

    async def del_sub_account(self, id: str) -> None:
        self._record("delSubAccount", id=id)
        if not any(s.id == id for s in self.world.sub_accounts):
            raise VoipMsError("invalid_id")
        self.world.sub_accounts = [s for s in self.world.sub_accounts if s.id != id]

    async def e911_address_types(self) -> VoipMsE911AddressTypesResponse:
        self._record("e911AddressTypes")
        return VoipMsE911AddressTypesResponse(
            status="success",
            types=[VoipMsE911AddressType(value="APT", description="APARTMENT")],
        )

    async def e911_validate(self, did: str, **addr: str) -> VoipMsE911ValidateResponse:
        self._record("e911Validate", did=did)
        return VoipMsE911ValidateResponse(status="success")

    async def e911_provision(
        self, did: str, **addr: str
    ) -> VoipMsE911ProvisionResponse:
        self._record("e911Provision", did=did)
        self.world.e911[did] = dict(addr)
        return VoipMsE911ProvisionResponse(status="success")

    async def e911_update(self, did: str, **addr: str) -> VoipMsE911ProvisionResponse:
        self._record("e911Update", did=did)
        if did not in self.world.e911:
            raise VoipMsError("e911_disable")
        # A field that is sent replaces the one on file (a blank one clears
        # it); a field left out is kept. ASSUMED of the real API, not observed.
        self.world.e911[did] = {**self.world.e911[did], **addr}
        return VoipMsE911ProvisionResponse(status="success")

    async def e911_info(self, did: str) -> VoipMsE911InfoResponse:
        self._record("e911Info", did=did)
        on_file = self.world.e911.get(did)
        if on_file is None:
            # The real API's answer for a number with no 911 service.
            raise VoipMsError("e911_disable")
        fields = {k: v for k, v in on_file.items() if k in VoipMsE911Info.model_fields}
        return VoipMsE911InfoResponse(
            status="success", info=[VoipMsE911Info(**{**fields, "did": did})]
        )
