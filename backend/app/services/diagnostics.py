import logging
import uuid
from datetime import UTC, datetime

from sqlmodel import Session

from app.call_decision import in_ringing_hours
from app.models.call_policy import PolicyWindow
from app.models.diagnostics import (
    DiagnosticsResponse,
    ParentalControlsSummary,
    RoutingMode,
    RoutingTargetKind,
    ScheduleSummary,
)
from app.models.parental_controls import AllowedContact, ParentalControls, PhoneSchedule
from app.repositories.parental_controls import ParentalControlsRepository
from app.repositories.protocols import DiagnosticsRepository
from app.schedule_timezone import resolve_zone

logger = logging.getLogger(__name__)


# --- Parental-controls summary (reads HowdyBox tables only) -------------------


def _is_in_active_window(
    schedules: list[PhoneSchedule],
    tz_name: str,
    now: datetime | None = None,
) -> bool:
    """Whether the line is in ringing hours now (or at ``now``).

    The rule is ``app.call_decision.in_ringing_hours``, shared with the call
    decision, read on the line's own clock (``tz_name``): not server time and
    not VoIP.ms's Eastern clock.
    """
    if now is None:
        now = datetime.now(resolve_zone(tz_name))
    windows = [
        PolicyWindow(s.schedule_type, s.active_start, s.active_end) for s in schedules
    ]
    return in_ringing_hours(windows, tz_name, now)


def build_parental_controls_summary(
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
        in_active_window=_is_in_active_window(schedules, controls.timezone),
    )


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
                # Where unlisted callers go: voicemail or a busy signal,
                # whichever the household chose.
                and line.routing_target_kind
                in (RoutingTargetKind.VOICEMAIL, RoutingTargetKind.BUSY)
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
