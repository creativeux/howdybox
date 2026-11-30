import logging
import uuid
from datetime import UTC, datetime

from sqlmodel import Session

from app.models.diagnostics import (
    DiagnosticsResponse,
    ParentalControlsSummary,
    RoutingMode,
)
from app.repositories.parental_controls import ParentalControlsRepository
from app.repositories.protocols import DiagnosticsRepository
from app.repositories.voipms.diagnostics import build_parental_controls_summary

logger = logging.getLogger(__name__)


class DiagnosticsService:
    """HowdyBox-centric diagnostics. Depends on a ``DiagnosticsRepository`` for
    provider data and on the DB parental-controls repository for context."""

    def __init__(
        self,
        repo: DiagnosticsRepository,
        session: Session | None = None,
        account_id: uuid.UUID | None = None,
    ) -> None:
        self._repo = repo
        self._pc_repo: ParentalControlsRepository | None = None
        if session is not None:
            # Parental-controls context is per-household; never read it unscoped.
            if account_id is None:
                msg = "account_id is required when a session is provided"
                raise ValueError(msg)
            self._pc_repo = ParentalControlsRepository(session, account_id)

    async def close(self) -> None:
        await self._repo.close()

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
        return build_parental_controls_summary(controls, contacts, schedules)

    async def run_diagnostics(
        self, account: str | None = None, did: str | None = None
    ) -> DiagnosticsResponse:
        line = await self._repo.fetch_line_diagnostics(account=account, did=did)
        sub_account_status = line.sub_account
        did_routing = line.did_routing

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
            sip_registrations=line.sip_registrations,
            sub_account=sub_account_status,
            did_routing=did_routing,
            parental_controls=pc_summary,
            checked_at=datetime.now(UTC),
        )
