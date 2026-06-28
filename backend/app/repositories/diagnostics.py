import logging
from datetime import datetime

from app.models.diagnostics import (
    DIDRoutingInfo,
    ParentalControlsSummary,
    RegistrationStatus,
    RoutingMode,
    ScheduleSummary,
    SipRegistration,
    SubAccountStatus,
    VoipMsDIDsInfoResponse,
    VoipMsRegistrationStatusResponse,
    VoipMsServersInfoResponse,
    VoipMsSubAccountsResponse,
    VoipMsTimeCondition,
)
from app.models.parental_controls import AllowedContact, ParentalControls, PhoneSchedule
from app.schedule_timezone import resolve_zone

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

    def _derive_routing_mode(
        self,
        routing: str,
        sub_account: str,
        routes_to: bool,
    ) -> RoutingMode:
        """Derive the routing mode from routing target and resolution result."""
        if routing == f"account:{sub_account}":
            return RoutingMode.DIRECT
        if routes_to and routing.startswith("tc:"):
            return RoutingMode.TIME_CONDITIONED
        if routes_to:
            return RoutingMode.DIRECT
        return RoutingMode.UNREACHABLE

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
        routing_mode = self._derive_routing_mode(routing, sub_account, routes_to)
        pop_server: str | None = None
        if did_info.pop:
            if pop_map:
                pop_server = pop_map.get(did_info.pop, did_info.pop)
            else:
                pop_server = did_info.pop
        return DIDRoutingInfo(
            did=did_info.did,
            routing_target=routing,
            routing_mode=routing_mode,
            routes_to_sub_account=routes_to,
            pop_server=pop_server,
            failover_busy=did_info.failover_busy,
            failover_unreachable=did_info.failover_unreachable,
            failover_noanswer=did_info.failover_noanswer,
            dialtime=did_info.dialtime,
        )

    def _is_in_active_window(
        self,
        schedules: list[PhoneSchedule],
        tz_name: str,
        now: datetime | None = None,
    ) -> bool:
        """Check if the current time falls within any schedule window.

        Schedule times are naive local times in the phone line's own timezone
        (``tz_name``), so "now" is evaluated in that zone — not server time
        (which on a UTC host is wrong) and not VoIP.ms's Eastern clock.
        Overnight windows (start > end) are supported.
        """
        if not schedules:
            return True  # No schedules = always active
        if now is None:
            now = datetime.now(resolve_zone(tz_name))
        current_time = now.time()
        weekday = now.weekday()  # 0=Mon, 6=Sun
        is_weekend = weekday >= 5

        for sched in schedules:
            stype = str(sched.schedule_type)
            if stype == "weekday" and is_weekend:
                continue
            if stype == "weekend" and not is_weekend:
                continue
            if sched.active_start <= sched.active_end:
                if sched.active_start <= current_time < sched.active_end:
                    return True
            # Overnight window (e.g. 20:00–07:00): active across midnight.
            elif current_time >= sched.active_start or current_time < sched.active_end:
                return True
        return False

    def to_parental_controls_summary(
        self,
        controls: ParentalControls,
        contacts: list[AllowedContact],
        schedules: list[PhoneSchedule],
    ) -> ParentalControlsSummary:
        return ParentalControlsSummary(
            enabled=controls.enabled,
            allow_all_callers=controls.allow_all_callers,
            contact_count=len(contacts),
            schedules=[
                ScheduleSummary(
                    schedule_type=s.schedule_type,
                    active_start=s.active_start.strftime("%H:%M"),
                    active_end=s.active_end.strftime("%H:%M"),
                )
                for s in schedules
            ],
            after_hours_action=controls.after_hours_action,
            in_active_window=self._is_in_active_window(schedules, controls.timezone),
        )
