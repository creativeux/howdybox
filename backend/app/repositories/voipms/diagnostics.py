"""VoIP.ms diagnostics repository — provider-scoped translator.

The ``VoipMsDiagnosticsRepository`` owns the VoIP.ms client: it resolves a DID to
its sub-account, gathers the registration/sub-account/DID-routing/servers calls,
and assembles a HowdyBox ``LineDiagnostics`` domain model. It is best-effort by
contract — a partial provider failure degrades the affected field (e.g.
registration ``UNKNOWN``) rather than raising, preserving the live behavior.

Translation is done by the pure module functions below (like ``build_pop_map``),
which the repository orchestrates. The parental-controls summary reads only
HowdyBox tables, so it lives with the diagnostics service (WS8a).

WS6: scoped (``SHARED`` tenancy), routing through a time condition is resolved
only against the time conditions stored for the account; unscoped
(``DEDICATED``), every condition on the account is followed. Scoped, a check
with no resolved sub-account lists the household's own sub-accounts
(``getSubAccounts account=<client_id>``), never the whole provider account.
"""

import asyncio
import logging

import httpx

from app.clients.voipms import VoipMsError
from app.models.diagnostics import (
    DIDRoutingInfo,
    LineDiagnostics,
    RegistrationStatus,
    RoutingMode,
    RoutingTargetKind,
    SipRegistration,
    SubAccountStatus,
)
from app.repositories.protocols import DiagnosticsRepository
from app.repositories.voipms import reference_data
from app.repositories.voipms.models.diagnostics import (
    VoipMsDIDsInfoResponse,
    VoipMsRegistrationStatusResponse,
    VoipMsServersInfoResponse,
    VoipMsSubAccountsResponse,
    VoipMsTimeCondition,
)
from app.repositories.voipms.routing import (
    owned_time_conditions,
    resolve_did_to_sub_account,
)
from app.repositories.voipms.scope import VoipMsAccess

logger = logging.getLogger(__name__)


# --- Provider translation (pure functions the repository orchestrates) --------


def build_pop_map(raw: VoipMsServersInfoResponse) -> dict[str, str]:
    """Build a mapping of POP ID → server hostname."""
    return {
        s.server_pop: s.server_hostname
        for s in raw.servers
        if s.server_pop and s.server_hostname
    }


def to_sip_registrations(
    raw: VoipMsRegistrationStatusResponse,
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
            if _resolves_to_sub_account(
                tc.routing_match,
                sub_account,
                time_conditions,
                _depth + 1,
            ):
                return True
            return _resolves_to_sub_account(
                tc.routing_nomatch,
                sub_account,
                time_conditions,
                _depth + 1,
            )
    return False


def _derive_routing_mode(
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


def routing_target_kind(routing: str) -> RoutingTargetKind:
    """Classify a VoIP.ms routing string (``account:``/``tc:``/``vm:``/other)."""
    if routing.startswith("account:"):
        return RoutingTargetKind.SUB_ACCOUNT
    if routing.startswith("tc:"):
        return RoutingTargetKind.TIME_CONDITION
    if routing.startswith("vm:"):
        return RoutingTargetKind.VOICEMAIL
    if routing == "sys:busy":
        return RoutingTargetKind.BUSY
    return RoutingTargetKind.OTHER


def to_did_routing(
    raw: VoipMsDIDsInfoResponse,
    sub_account: str,
    pop_map: dict[str, str] | None = None,
    time_conditions: list[VoipMsTimeCondition] | None = None,
) -> DIDRoutingInfo | None:
    if not raw.dids:
        return None
    did_info = raw.dids[0]
    routing = did_info.routing
    routes_to = _resolves_to_sub_account(routing, sub_account, time_conditions)
    routing_mode = _derive_routing_mode(routing, sub_account, routes_to)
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


class VoipMsDiagnosticsRepository(DiagnosticsRepository):
    """Implements ``DiagnosticsRepository`` against VoIP.ms."""

    def __init__(self, access: VoipMsAccess, *, owns_client: bool = True) -> None:
        self._access = access
        self._client = access.client
        # False when a BoundProvider owns the client (it closes it once).
        self._owns_client = owns_client

    async def close(self) -> None:
        if self._owns_client:
            await self._client.close()

    async def _did_info(self, did: str | None) -> VoipMsDIDsInfoResponse:
        # Without a DID the listing's first number is checked; scoped, that
        # listing is the household's own numbers only.
        client_id = self._access.client_id
        if did is None and client_id is not None:
            return await self._client.get_dids_info(client=client_id)
        return await self._client.get_dids_info(did=did)

    async def fetch_line_diagnostics(
        self, *, account: str | None, did: str | None
    ) -> LineDiagnostics:
        # When a DID is specified, resolve it to the correct sub-account first
        if did and not account:
            resolved = await resolve_did_to_sub_account(self._access, did)
            if resolved:
                account = resolved

        # Empty string fetches all sub-accounts from VoIP.ms — acceptable
        # degraded behavior when neither account param nor DID resolution
        # provides a specific sub-account.
        sub_account = account or ""

        # Scoped with nothing resolved: list the household's own sub-accounts
        # (by reseller client), never every household's.
        sub_accounts_key = sub_account or self._access.client_id or ""

        results = await asyncio.gather(
            self._client.get_registration_status(sub_account),
            self._client.get_sub_accounts(sub_accounts_key),
            self._did_info(did),
            reference_data.servers(self._client),
            return_exceptions=True,
        )

        reg_result, sub_result, did_result, servers_result = results

        # Build POP ID → hostname map
        pop_map: dict[str, str] = {}
        if isinstance(servers_result, BaseException):
            logger.warning("Servers info check failed: %s", servers_result)
        else:
            pop_map = build_pop_map(servers_result)

        # SIP Registrations
        if isinstance(reg_result, BaseException):
            logger.warning("Registration check failed: %s", reg_result)
            sip_registrations = [SipRegistration(status=RegistrationStatus.UNKNOWN)]
        else:
            sip_registrations = to_sip_registrations(reg_result)

        # Sub-account
        sub_account_status: SubAccountStatus | None = None
        if isinstance(sub_result, BaseException):
            logger.warning("Sub-account check failed: %s", sub_result)
        else:
            sub_account_status = to_sub_account_status(sub_result, sub_account, pop_map)

        # DID routing
        did_routing: DIDRoutingInfo | None = None
        if isinstance(did_result, BaseException):
            logger.warning("DID routing check failed: %s", did_result)
        else:
            # NOTE: Only checks the first DID.
            # Multi-DID support is a future enhancement.
            did_routing = to_did_routing(did_result, sub_account, pop_map)

            # If routed via time condition, fetch TCs and re-evaluate
            if did_routing and did_routing.routing_target.startswith("tc:"):
                try:
                    did_routing = to_did_routing(
                        did_result,
                        sub_account,
                        pop_map,
                        await owned_time_conditions(self._access),
                    )
                except (VoipMsError, httpx.HTTPError, httpx.TimeoutException):
                    logger.warning(
                        "Time conditions fetch failed; "
                        "routes_to_sub_account may be inaccurate",
                        exc_info=True,
                    )

        return LineDiagnostics(
            sip_registrations=sip_registrations,
            sub_account=sub_account_status,
            did_routing=did_routing,
            routing_target_kind=(
                routing_target_kind(did_routing.routing_target)
                if did_routing is not None
                else None
            ),
        )
