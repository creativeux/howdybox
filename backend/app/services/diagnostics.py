import asyncio
import logging
from datetime import UTC, datetime

from app.clients.voipms import VoipMsClient
from app.config import settings
from app.models.diagnostics import (
    DiagnosticsResponse,
    DIDRoutingInfo,
    RegistrationStatus,
    SipRegistration,
    SubAccountStatus,
)
from app.repositories.diagnostics import DiagnosticsRepository, build_pop_map

logger = logging.getLogger(__name__)


class DiagnosticsService:
    def __init__(self) -> None:
        self._client = VoipMsClient()
        self._repo = DiagnosticsRepository()

    async def close(self) -> None:
        await self._client.close()

    async def run_diagnostics(self, account: str | None = None) -> DiagnosticsResponse:
        sub_account = account or settings.voipms_sub_account

        results = await asyncio.gather(
            self._client.get_registration_status(sub_account),
            self._client.get_sub_accounts(sub_account),
            self._client.get_dids_info(),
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
                except Exception:
                    logger.warning(
                        "Time conditions fetch failed; "
                        "routes_to_sub_account may be inaccurate",
                        exc_info=True,
                    )

        # is_active means "the primary DID routes to this sub-account"
        if sub_account_status is not None:
            sub_account_status.is_active = (
                did_routing is not None and did_routing.routes_to_sub_account
            )

        return DiagnosticsResponse(
            sip_registrations=sip_registrations,
            sub_account=sub_account_status,
            did_routing=did_routing,
            checked_at=datetime.now(UTC),
        )
