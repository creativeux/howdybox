import asyncio
import logging
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from app.clients.voipms import VoipMsClient
from app.config import settings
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
from app.repositories.snapshot import SnapshotRepository

logger = logging.getLogger(__name__)

CRITICAL_SECTIONS = {"did_config", "sub_account_config", "registration"}


def _collect_raw(
    raw: dict[str, Any],
    key: str,
    result: BaseModel | BaseException,
) -> None:
    """Store a successful result in raw_data. Mark exceptions."""
    if isinstance(result, BaseException):
        logger.warning("Raw data collection failed for %s: %s", key, result)
        raw[key] = {"_error": str(result)}
        return
    raw[key] = result.model_dump()


class SnapshotService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._client = VoipMsClient()
        self._repo = SnapshotRepository()

    async def close(self) -> None:
        await self._client.close()

    def _build_pc_context(self, did: str) -> dict[str, Any] | None:
        """Build parental controls context dict for anomaly checks."""
        if not did:
            return None
        try:
            pc_repo = ParentalControlsRepository(self._session)
            controls = pc_repo.get_controls(did)
            if controls is None or not controls.enabled:
                return None
            contacts = pc_repo.get_contacts(did)
            schedules = pc_repo.get_schedules(did)
            return {
                "enabled": controls.enabled,
                "voicemail_id": controls.voicemail_id,
                "sub_account_id": controls.sub_account_id,
                "allow_all_callers": controls.allow_all_callers,
                "after_hours_action": controls.after_hours_action.value,
                "contacts": [
                    {
                        "phone_number": c.phone_number,
                        "voipms_filtering_id": c.voipms_filtering_id,
                    }
                    for c in contacts
                ],
                "schedules": [
                    {
                        "schedule_type": s.schedule_type.value,
                        "voipms_tc_id": s.voipms_tc_id,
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

    async def capture(
        self, account: str | None = None
    ) -> AsyncGenerator[SnapshotProgress | SnapshotReport, None]:
        sub_account = account or settings.voipms_sub_account

        snapshot_row = DiagnosticSnapshot(
            sub_account=sub_account,
            status=SnapshotStatus.COLLECTING,
        )
        self._session.add(snapshot_row)
        await asyncio.to_thread(self._session.commit)
        await asyncio.to_thread(self._session.refresh, snapshot_row)

        try:
            raw_data: dict[str, Any] = {}

            # Phase 1: DID & Sub-account
            yield SnapshotProgress(
                phase=SnapshotPhase.DID_CONFIG,
                message="Collecting DID configuration...",
                phase_number=1,
                total_phases=4,
            )
            phase1 = await asyncio.gather(
                self._client.get_dids_info(),
                self._client.get_sub_accounts(account=sub_account),
                self._client.get_registration_status(account=sub_account),
                self._client.get_servers_info(),
                return_exceptions=True,
            )
            did_info = phase1[0]
            sub_accounts = phase1[1]
            registration = phase1[2]
            servers = phase1[3]

            _collect_raw(raw_data, "getDIDsInfo", did_info)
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
            phase2 = await asyncio.gather(
                self._client.get_cdr(
                    date_from=date_from,
                    date_to=date_to,
                    timezone=0,
                    calltype="incoming",
                ),
                self._client.get_cdr(
                    date_from=date_from,
                    date_to=date_to,
                    timezone=0,
                ),
                return_exceptions=True,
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
            phase3 = await asyncio.gather(
                self._client.get_balance_advanced(),
                return_exceptions=True,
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
            phase4 = await asyncio.gather(
                self._client.get_caller_id_filtering(account=sub_account),
                self._client.get_time_conditions(account=sub_account),
                self._client.get_ring_groups(),
                self._client.get_ivrs(),
                self._client.get_forwardings(),
                self._client.get_voicemails(),
                self._client.get_call_huntings(),
                self._client.get_queues(),
                self._client.get_disas(),
                self._client.get_sip_uris(),
                return_exceptions=True,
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
            )

            did = self._repo.extract_did(did_info, sub_account)

            # Build parental controls context for anomaly checks
            pc_context = self._build_pc_context(did)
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

    def list_snapshots(self) -> list[SnapshotSummary]:
        statement = select(DiagnosticSnapshot).order_by(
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

    def get_report(self, snapshot_id: str) -> SnapshotReport | None:
        snapshot = self._session.get(DiagnosticSnapshot, snapshot_id)
        if snapshot is None:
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
