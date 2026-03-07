import asyncio
import logging
from datetime import UTC, datetime

import httpx
from sqlmodel import Session

from app.clients.voipms import VoipMsClient, VoipMsError
from app.config import settings
from app.models.diagnostics import (
    DiagnosticsResponse,
    DIDRoutingInfo,
    ParentalControlsSummary,
    RegistrationStatus,
    RoutingMode,
    SipRegistration,
    SubAccountStatus,
)
from app.repositories.diagnostics import DiagnosticsRepository, build_pop_map
from app.repositories.parental_controls import ParentalControlsRepository

logger = logging.getLogger(__name__)


class DiagnosticsService:
    def __init__(self, session: Session | None = None) -> None:
        self._client = VoipMsClient()
        self._repo = DiagnosticsRepository()
        self._pc_repo = ParentalControlsRepository(session) if session else None

    async def close(self) -> None:
        await self._client.close()

    def _get_parental_controls_summary(
        self, did: str
    ) -> ParentalControlsSummary | None:
        """Query parental controls DB for summary info. Returns None if
        no DB session or controls not configured.
        """
        if self._pc_repo is None:
            return None
        controls = self._pc_repo.get_controls(did)
        if controls is None:
            return None
        contacts = self._pc_repo.get_contacts(did)
        schedules = self._pc_repo.get_schedules(did)
        return self._repo.to_parental_controls_summary(controls, contacts, schedules)

    def _extract_sub_account_from_routing(self, routing: str) -> str | None:
        """Extract sub-account name from a DID routing string."""
        if routing.startswith("account:"):
            return routing.removeprefix("account:")
        return None

    async def _resolve_did_sub_account(self, did: str) -> str | None:
        """Resolve a DID to its routed sub-account, following time conditions."""
        try:
            info = await self._client.get_dids_info(did=did)
            if not info.dids:
                return None
            routing = info.dids[0].routing
            acct = self._extract_sub_account_from_routing(routing)
            if acct:
                return acct
            # Follow time condition branches
            if routing.startswith("tc:"):
                tc_result = await self._client.get_time_conditions()
                tc_id = routing.removeprefix("tc:")
                for tc in tc_result.timeconditions or []:
                    if tc.timecondition == tc_id:
                        for branch in (tc.routing_match, tc.routing_nomatch):
                            acct = self._extract_sub_account_from_routing(branch)
                            if acct:
                                return acct
        except Exception:
            logger.warning("Failed to resolve DID %s to sub-account", did)
        return None

    async def run_diagnostics(
        self, account: str | None = None, did: str | None = None
    ) -> DiagnosticsResponse:
        # When a DID is specified, resolve it to the correct sub-account first
        if did and not account:
            resolved = await self._resolve_did_sub_account(did)
            if resolved:
                account = resolved

        sub_account = account or settings.voipms_sub_account

        results = await asyncio.gather(
            self._client.get_registration_status(sub_account),
            self._client.get_sub_accounts(sub_account),
            self._client.get_dids_info(did=did),
            self._client.get_servers_info(),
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
        sip_registrations: list[SipRegistration] = []
        if isinstance(reg_result, BaseException):
            logger.warning("Registration check failed: %s", reg_result)
            sip_registrations = [SipRegistration(status=RegistrationStatus.UNKNOWN)]
        else:
            sip_registrations = self._repo.to_sip_registrations(reg_result)

        # Sub-account
        sub_account_status: SubAccountStatus | None = None
        if isinstance(sub_result, BaseException):
            logger.warning("Sub-account check failed: %s", sub_result)
        else:
            sub_account_status = self._repo.to_sub_account_status(
                sub_result, sub_account, pop_map
            )

        # DID routing
        did_routing: DIDRoutingInfo | None = None
        if isinstance(did_result, BaseException):
            logger.warning("DID routing check failed: %s", did_result)
        else:
            # NOTE: Only checks the first DID.
            # Multi-DID support is a future enhancement.
            did_routing = self._repo.to_did_routing(did_result, sub_account, pop_map)

            # If routed via time condition, fetch TCs and re-evaluate
            if did_routing and did_routing.routing_target.startswith("tc:"):
                try:
                    tc_result = await self._client.get_time_conditions()
                    did_routing = self._repo.to_did_routing(
                        did_result,
                        sub_account,
                        pop_map,
                        tc_result.timeconditions,
                    )
                except (VoipMsError, httpx.HTTPError, httpx.TimeoutException):
                    logger.warning(
                        "Time conditions fetch failed; "
                        "routes_to_sub_account may be inaccurate",
                        exc_info=True,
                    )

        # Query parental controls for context and FILTERED_ONLY detection
        pc_summary: ParentalControlsSummary | None = None
        if did_routing is not None:
            pc_summary = self._get_parental_controls_summary(did_routing.did)
            if (
                pc_summary is not None
                and pc_summary.enabled
                and did_routing.routing_mode == RoutingMode.UNREACHABLE
                and did_routing.routing_target.startswith("vm:")
                and pc_summary.contact_count > 0
            ):
                did_routing.routing_mode = RoutingMode.FILTERED_ONLY
                did_routing.routes_to_sub_account = True

        # is_active means "the primary DID routes to this sub-account"
        if sub_account_status is not None:
            sub_account_status.is_active = (
                did_routing is not None and did_routing.routes_to_sub_account
            )

        return DiagnosticsResponse(
            sip_registrations=sip_registrations,
            sub_account=sub_account_status,
            did_routing=did_routing,
            parental_controls=pc_summary,
            checked_at=datetime.now(UTC),
        )
