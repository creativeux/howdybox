import logging

from app.models.diagnostics import (
    DIDRoutingInfo,
    RegistrationStatus,
    SipRegistration,
    SubAccountStatus,
    VoipMsDIDsInfoResponse,
    VoipMsRegistrationStatusResponse,
    VoipMsServersInfoResponse,
    VoipMsSubAccountsResponse,
    VoipMsTimeCondition,
)

logger = logging.getLogger(__name__)


def build_pop_map(raw: VoipMsServersInfoResponse) -> dict[str, str]:
    """Build a mapping of POP ID → server hostname."""
    return {
        s.server_pop: s.server_hostname
        for s in raw.servers
        if s.server_pop and s.server_hostname
    }


class DiagnosticsRepository:
    def to_sip_registrations(
        self, raw: VoipMsRegistrationStatusResponse
    ) -> list[SipRegistration]:
        if raw.registered == "yes" and raw.registrations:
            return [
                SipRegistration(
                    status=RegistrationStatus.REGISTERED,
                    server_name=entry.server_name or None,
                    register_ip=entry.register_ip or None,
                )
                for entry in raw.registrations
            ]
        return [SipRegistration(status=RegistrationStatus.NOT_REGISTERED)]

    def to_sub_account_status(
        self,
        raw: VoipMsSubAccountsResponse,
        account: str,
        pop_map: dict[str, str] | None = None,
    ) -> SubAccountStatus | None:
        for acct in raw.accounts:
            if acct.account == account or acct.username == account:
                pop_servers: list[str] = []
                if acct.enable_pop_restriction == "1" and acct.pop_restriction:
                    pop_ids = [
                        p.strip() for p in acct.pop_restriction.split(",") if p.strip()
                    ]
                    if pop_map:
                        pop_servers = [pop_map.get(pid, pid) for pid in pop_ids]
                    else:
                        pop_servers = pop_ids
                return SubAccountStatus(
                    account=acct.account or acct.username,
                    description=acct.description,
                    is_active=False,
                    pop_servers=pop_servers,
                    nat=acct.nat,
                    allowed_codecs=acct.allowed_codecs,
                    internal_dialtime=acct.internal_dialtime,
                    callerid_number=acct.callerid_number,
                )
        logger.warning(
            "Sub-account '%s' not found in %d accounts",
            account,
            len(raw.accounts),
        )
        return None

    def _resolves_to_sub_account(
        self,
        routing: str,
        sub_account: str,
        time_conditions: list[VoipMsTimeCondition] | None = None,
        _depth: int = 0,
    ) -> bool:
        """Follow routing chains (including time conditions) to check
        if the routing ultimately reaches the given sub-account.
        """
        if _depth >= 5:
            return False
        if routing == f"account:{sub_account}":
            return True
        if not routing.startswith("tc:") or not time_conditions:
            return False
        tc_id = routing[3:]
        for tc in time_conditions:
            if tc.timecondition == tc_id:
                if self._resolves_to_sub_account(
                    tc.routing_match,
                    sub_account,
                    time_conditions,
                    _depth + 1,
                ):
                    return True
                return self._resolves_to_sub_account(
                    tc.routing_nomatch,
                    sub_account,
                    time_conditions,
                    _depth + 1,
                )
        return False

    def to_did_routing(
        self,
        raw: VoipMsDIDsInfoResponse,
        sub_account: str,
        pop_map: dict[str, str] | None = None,
        time_conditions: list[VoipMsTimeCondition] | None = None,
    ) -> DIDRoutingInfo | None:
        if not raw.dids:
            return None
        did_info = raw.dids[0]
        routing = did_info.routing
        routes_to = self._resolves_to_sub_account(routing, sub_account, time_conditions)
        pop_server: str | None = None
        if did_info.pop:
            if pop_map:
                pop_server = pop_map.get(did_info.pop, did_info.pop)
            else:
                pop_server = did_info.pop
        return DIDRoutingInfo(
            did=did_info.did,
            routing_target=routing,
            routes_to_sub_account=routes_to,
            pop_server=pop_server,
            failover_busy=did_info.failover_busy,
            failover_unreachable=did_info.failover_unreachable,
            failover_noanswer=did_info.failover_noanswer,
            dialtime=did_info.dialtime,
        )
