import asyncio
import logging
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from app.clients.voipms import VoipMsClient, is_provider_timeout
from app.models.snapshot import (
    AnomalyFlag,
    DiagnosticSnapshot,
    SnapshotData,
    SnapshotPhase,
    SnapshotProgress,
    SnapshotReport,
    SnapshotStatus,
    SnapshotSummary,
)
from app.repositories.parental_controls import ParentalControlsRepository
from app.repositories.voipms.routing import extract_sub_account_from_routing
from app.repositories.voipms.snapshot import (
    SnapshotRepository,
    friendly_collection_error,
)
from app.services.call_policy import build_policy

logger = logging.getLogger(__name__)

CRITICAL_SECTIONS = {"did_config", "sub_account_config", "registration"}

# VoIP.ms is frequently slow, so diagnostic reads time out intermittently. Every
# call the snapshot makes is an idempotent read, so each one retries on timeout
# in isolation rather than letting one slow section (e.g. getDISAs) surface an
# error while its siblings proceed.
_MAX_READ_ATTEMPTS = 3


def _collect_raw(
    raw: dict[str, Any],
    key: str,
    result: BaseModel | BaseException,
) -> None:
    """Store a successful result in raw_data. Mark exceptions."""
    if isinstance(result, BaseException):
        logger.warning("Raw data collection failed for %s: %s", key, result)
        raw[key] = {"_error": friendly_collection_error(result)}
        return
    raw[key] = result.model_dump()


class SnapshotService:
    def __init__(
        self,
        session: Session,
        client: VoipMsClient | None = None,
        *,
        owns_client: bool = True,
    ) -> None:
        self._session = session
        self._client = client
        # False when the VoIP.ms BoundProvider owns the client (WS8a).
        self._owns_client = owns_client
        self._repo = SnapshotRepository()

    async def close(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.close()

    def _build_pc_context(
        self, did: str | None, account_id: uuid.UUID | None
    ) -> dict[str, Any] | None:
        """Build parental controls context dict for anomaly checks.

        Scoped to ``account_id``; without one there is no tenant to read for,
        so no context is built.
        """
        if not did or account_id is None:
            return None
        try:
            pc_repo = ParentalControlsRepository(self._session, account_id)
            controls = pc_repo.get_controls(did)
            if controls is None or not controls.enabled:
                return None
            contacts = pc_repo.get_contacts(did)
            schedules = pc_repo.get_schedules(did)
            return {
                # What the drift check plans from (§10); the rest is for the
                # other checks.
                "policy": build_policy(controls, contacts, schedules),
                "window_refs": {s.schedule_type: s.provider_ref for s in schedules},
                "enabled": controls.enabled,
                "voicemail_id": controls.voicemail_id,
                "sub_account_id": controls.sub_account_id,
                "allow_all_callers": controls.allow_all_callers,
                "after_hours_action": str(controls.after_hours_action),
                "timezone": controls.timezone,
                "contacts": [
                    {
                        "phone_number": c.phone_number,
                        "provider_ref": c.provider_ref,
                    }
                    for c in contacts
                ],
                "schedules": [
                    {
                        "schedule_type": str(s.schedule_type),
                        "provider_ref": s.provider_ref,
                        "active_start": s.active_start.strftime("%H:%M"),
                        "active_end": s.active_end.strftime("%H:%M"),
                    }
                    for s in schedules
                ],
            }
        except SQLAlchemyError:
            logger.error(
                "Failed to load parental controls context for DID %s",
                did,
                exc_info=True,
            )
            return {"_error": "Failed to load parental controls from database"}

    async def _resolve_sub_account(self, did_info: Any, did: str | None) -> str | None:
        """Extract the sub-account from a DID's routing field.

        Returns the sub-account string if routing is ``account:<sub>``,
        or None if it cannot be determined.  Follows ``tc:`` (time
        condition) chains so that DIDs routed through schedules still
        resolve correctly.
        """
        if isinstance(did_info, BaseException) or not hasattr(did_info, "dids"):
            return None
        dids = did_info.dids
        target = None
        if did:
            target = next((d for d in dids if d.did == did), None)
        if target is None and dids:
            target = dids[0]
        if target is None:
            return None
        routing = target.routing or ""
        acct = extract_sub_account_from_routing(routing)
        if acct:
            return acct
        # Follow time condition branches
        if routing.startswith("tc:") and self._client is not None:
            client = self._client
            try:
                tc_result = await self._retry_on_timeout(
                    lambda: client.get_time_conditions()
                )
                tc_id = routing.removeprefix("tc:")
                for tc in tc_result.timeconditions or []:
                    if tc.timecondition == tc_id:
                        for branch in (tc.routing_match, tc.routing_nomatch):
                            acct = extract_sub_account_from_routing(branch)
                            if acct:
                                return acct
            except Exception:
                logger.warning(
                    "Failed to follow tc:%s for sub-account resolution",
                    routing.removeprefix("tc:"),
                    exc_info=True,
                )
        return None

    async def _retry_on_timeout[T](self, factory: Callable[[], Awaitable[T]]) -> T:
        """Await a VoIP.ms read, retrying on timeout up to _MAX_READ_ATTEMPTS.

        Only a timeout (raw ``httpx.TimeoutException`` or the transport's
        indeterminate timeout) is retried, and only idempotent reads are ever
        passed here, so a retry can never double-apply a mutation. Other errors
        propagate on the first attempt unchanged.
        """
        for attempt in range(1, _MAX_READ_ATTEMPTS + 1):
            try:
                return await factory()
            except Exception as exc:
                if not is_provider_timeout(exc) or attempt == _MAX_READ_ATTEMPTS:
                    raise
                logger.warning(
                    "VoIP.ms read timed out (attempt %d/%d); retrying",
                    attempt,
                    _MAX_READ_ATTEMPTS,
                )
        raise AssertionError("unreachable")  # loop either returns or raises

    async def _gather_reads(
        self, *factories: Callable[[], Awaitable[Any]]
    ) -> list[Any]:
        """gather() diagnostic reads, retrying each on timeout, never raising."""
        return await asyncio.gather(
            *(self._retry_on_timeout(f) for f in factories),
            return_exceptions=True,
        )

    async def capture(
        self,
        account: str | None = None,
        did: str | None = None,
        user_id: uuid.UUID | None = None,
        account_id: uuid.UUID | None = None,
    ) -> AsyncGenerator[SnapshotProgress | SnapshotReport, None]:
        if self._client is None:
            raise RuntimeError("VoipMsClient required for capture()")
        client = self._client

        # Empty string is an acceptable initial default — the snapshot
        # resolves the correct sub-account from DID routing in phase 1a.
        default_sub = account or ""

        snapshot_row = DiagnosticSnapshot(
            account_id=account_id,
            user_id=user_id,
            sub_account=default_sub,
            status=SnapshotStatus.COLLECTING,
        )
        self._session.add(snapshot_row)
        await asyncio.to_thread(self._session.commit)
        await asyncio.to_thread(self._session.refresh, snapshot_row)

        try:
            raw_data: dict[str, Any] = {}

            # Phase 1a: Fetch DID info first to resolve sub-account
            yield SnapshotProgress(
                phase=SnapshotPhase.DID_CONFIG,
                message="Collecting DID configuration...",
                phase_number=1,
                total_phases=4,
            )
            did_info_result = await self._gather_reads(
                lambda: client.get_dids_info(did=did),
            )
            did_info = did_info_result[0]
            _collect_raw(raw_data, "getDIDsInfo", did_info)

            # Resolve the correct sub-account from DID routing
            if account is None:
                resolved = await self._resolve_sub_account(did_info, did)
                sub_account = resolved or default_sub
            else:
                sub_account = default_sub

            # Update the snapshot row with the resolved sub-account
            if sub_account != snapshot_row.sub_account:
                snapshot_row.sub_account = sub_account
                self._session.add(snapshot_row)
                await asyncio.to_thread(self._session.commit)

            # Phase 1b: Sub-account, registration, servers (now with
            # correct sub-account)
            phase1b = await self._gather_reads(
                lambda: client.get_sub_accounts(account=sub_account),
                lambda: client.get_registration_status(account=sub_account),
                lambda: client.get_servers_info(),
            )
            sub_accounts = phase1b[0]
            registration = phase1b[1]
            servers = phase1b[2]

            _collect_raw(raw_data, "getSubAccounts", sub_accounts)
            _collect_raw(raw_data, "getRegistrationStatus", registration)
            _collect_raw(raw_data, "getServersInfo", servers)

            # Phase 2: Call Records
            yield SnapshotProgress(
                phase=SnapshotPhase.CALL_RECORDS,
                message="Collecting call records (48h)...",
                phase_number=2,
                total_phases=4,
            )
            today = date.today()
            date_from = (today - timedelta(days=2)).isoformat()
            date_to = today.isoformat()
            phase2 = await self._gather_reads(
                lambda: client.get_cdr(
                    date_from=date_from,
                    date_to=date_to,
                    timezone=0,
                    calltype="incoming",
                ),
                lambda: client.get_cdr(
                    date_from=date_from,
                    date_to=date_to,
                    timezone=0,
                ),
            )
            cdr_inbound = phase2[0]
            cdr_all = phase2[1]

            _collect_raw(raw_data, "getCDR_inbound", cdr_inbound)
            _collect_raw(raw_data, "getCDR_all", cdr_all)

            # Phase 3: Account Health
            yield SnapshotProgress(
                phase=SnapshotPhase.ACCOUNT_HEALTH,
                message="Checking account health...",
                phase_number=3,
                total_phases=4,
            )
            phase3 = await self._gather_reads(
                lambda: client.get_balance_advanced(),
            )
            balance = phase3[0]

            _collect_raw(raw_data, "getBalance", balance)

            # Phase 4: Routing Configuration
            yield SnapshotProgress(
                phase=SnapshotPhase.ROUTING_CONFIG,
                message="Collecting routing configuration...",
                phase_number=4,
                total_phases=4,
            )
            phase4 = await self._gather_reads(
                lambda: client.get_caller_id_filtering(account=sub_account),
                lambda: client.get_time_conditions(account=sub_account),
                lambda: client.get_ring_groups(),
                lambda: client.get_ivrs(),
                lambda: client.get_forwardings(),
                lambda: client.get_voicemails(),
                lambda: client.get_call_huntings(),
                lambda: client.get_queues(),
                lambda: client.get_disas(),
                lambda: client.get_sip_uris(),
            )
            caller_id_filters = phase4[0]
            time_conditions = phase4[1]
            ring_groups = phase4[2]
            ivrs = phase4[3]
            forwardings = phase4[4]
            voicemails = phase4[5]
            call_huntings = phase4[6]
            queues = phase4[7]
            disas = phase4[8]
            sip_uris = phase4[9]

            _collect_raw(raw_data, "getCallerIDFiltering", caller_id_filters)
            _collect_raw(raw_data, "getTimeConditions", time_conditions)
            _collect_raw(raw_data, "getRingGroups", ring_groups)
            _collect_raw(raw_data, "getIVRs", ivrs)
            _collect_raw(raw_data, "getForwardings", forwardings)
            _collect_raw(raw_data, "getVoicemails", voicemails)
            _collect_raw(raw_data, "getCallHuntings", call_huntings)
            _collect_raw(raw_data, "getQueues", queues)
            _collect_raw(raw_data, "getDISAs", disas)
            _collect_raw(raw_data, "getSIPURIs", sip_uris)

            snapshot_data, collection_errors = self._repo.build_snapshot_data(
                did_info=did_info,
                sub_accounts=sub_accounts,
                registration=registration,
                servers=servers,
                cdr_inbound=cdr_inbound,
                cdr_all=cdr_all,
                balance=balance,
                caller_id_filters=caller_id_filters,
                time_conditions=time_conditions,
                ring_groups=ring_groups,
                ivrs=ivrs,
                forwardings=forwardings,
                voicemails=voicemails,
                call_huntings=call_huntings,
                queues=queues,
                disas=disas,
                sip_uris=sip_uris,
                did=did,
            )

            did = did or self._repo.extract_did(did_info, sub_account)

            # Build parental controls context for anomaly checks
            pc_context = self._build_pc_context(did, account_id)
            anomalies = self._repo.compute_anomalies(snapshot_data, pc_context)

            # Mark FAILED if all critical sections failed
            if CRITICAL_SECTIONS.issubset(collection_errors.keys()):
                snapshot_row.status = SnapshotStatus.FAILED
                snapshot_row.error = "All critical data collections failed"
            else:
                snapshot_row.status = SnapshotStatus.COMPLETE

            snapshot_row.did = did
            snapshot_row.snapshot_data = snapshot_data.model_dump()
            snapshot_row.raw_data = raw_data
            snapshot_row.anomaly_flags = [a.model_dump() for a in anomalies]
            snapshot_row.collection_errors = collection_errors
            self._session.add(snapshot_row)
            await asyncio.to_thread(self._session.commit)
            await asyncio.to_thread(self._session.refresh, snapshot_row)

            yield SnapshotReport(
                id=snapshot_row.id,
                created_at=snapshot_row.created_at,
                status=snapshot_row.status,
                did=did,
                sub_account=sub_account,
                snapshot_data=snapshot_data,
                raw_data=raw_data,
                anomalies=anomalies,
                collection_errors=collection_errors,
            )

        except Exception as exc:
            try:
                snapshot_row.status = SnapshotStatus.FAILED
                snapshot_row.error = str(exc)[:500]
                self._session.add(snapshot_row)
                await asyncio.to_thread(self._session.commit)
            except Exception as db_exc:
                logger.error(
                    "Failed to record snapshot failure in DB: %s (original error: %s)",
                    db_exc,
                    exc,
                    exc_info=True,
                )
            raise

    def list_snapshots(
        self,
        did: str | None = None,
        account_id: uuid.UUID | None = None,
    ) -> list[SnapshotSummary]:
        if not did:
            return []
        statement = select(DiagnosticSnapshot).where(DiagnosticSnapshot.did == did)
        if account_id is not None:
            statement = statement.where(DiagnosticSnapshot.account_id == account_id)
        statement = statement.order_by(
            DiagnosticSnapshot.created_at.desc()  # type: ignore[union-attr]
        )
        snapshots = self._session.exec(statement).all()
        return [
            SnapshotSummary(
                id=s.id,
                created_at=s.created_at,
                status=s.status,
                did=s.did,
                sub_account=s.sub_account,
                anomaly_count=len(s.anomaly_flags),
                collection_error_count=len(s.collection_errors),
            )
            for s in snapshots
        ]

    def get_report(
        self,
        snapshot_id: str,
        account_id: uuid.UUID | None = None,
    ) -> SnapshotReport | None:
        snapshot = self._session.get(DiagnosticSnapshot, snapshot_id)
        if snapshot is None:
            return None
        if account_id is not None and snapshot.account_id != account_id:
            return None
        return SnapshotReport(
            id=snapshot.id,
            created_at=snapshot.created_at,
            status=snapshot.status,
            did=snapshot.did,
            sub_account=snapshot.sub_account,
            snapshot_data=SnapshotData(**snapshot.snapshot_data),
            raw_data=snapshot.raw_data,
            anomalies=[AnomalyFlag(**f) for f in snapshot.anomaly_flags],
            collection_errors=snapshot.collection_errors,
            error=snapshot.error,
        )
