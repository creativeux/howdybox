import asyncio
import logging
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel
from sqlmodel import Session, select

from app.clients.voipms import VoipMsClient, VoipMsError
from app.config import settings
from app.models.cdr import VoipMsCDRResponse
from app.models.diagnostics import (
    VoipMsBalanceAdvancedResponse,
    VoipMsCallerIDFilteringResponse,
    VoipMsDIDsInfoResponse,
    VoipMsForwardingsResponse,
    VoipMsIVRsResponse,
    VoipMsRegistrationStatusResponse,
    VoipMsRingGroupsResponse,
    VoipMsServersInfoResponse,
    VoipMsSubAccountsResponse,
    VoipMsTimeConditionsResponse,
    VoipMsVoicemailsResponse,
)
from app.models.snapshot import (
    AnomalyFlag,
    DiagnosticSnapshot,
    SnapshotPhase,
    SnapshotProgress,
    SnapshotReport,
    SnapshotStatus,
    SnapshotSummary,
)
from app.repositories.snapshot import SnapshotRepository

logger = logging.getLogger(__name__)


def _parse(
    raw_responses: dict[str, Any],
    key: str,
    result: Any,
    model_cls: type[BaseModel],
) -> Any:
    """Store raw dict and parse into Pydantic. Pass through exceptions."""
    if isinstance(result, BaseException):
        return result
    raw_responses[key] = result
    return model_cls(**result)


async def _call_with_empty_fallback(
    client: VoipMsClient,
    method: str,
    empty_statuses: set[str],
    **params: str,
) -> dict[str, Any]:
    """Call a VoIP.ms API method, returning an empty-list response
    for expected 'no data' statuses instead of raising."""
    try:
        return await client.call(method, **params)
    except VoipMsError as exc:
        if exc.status in empty_statuses:
            return {"status": exc.status}
        raise


class SnapshotService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._client = VoipMsClient()
        self._repo = SnapshotRepository()

    async def close(self) -> None:
        await self._client.close()

    async def capture(
        self, account: str | None = None
    ) -> AsyncGenerator[SnapshotProgress | SnapshotReport, None]:
        sub_account = account or settings.voipms_sub_account

        snapshot_row = DiagnosticSnapshot(
            sub_account=sub_account,
            status=SnapshotStatus.COLLECTING,
        )
        self._session.add(snapshot_row)
        self._session.commit()
        self._session.refresh(snapshot_row)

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
                self._client.call("getDIDsInfo"),
                self._client.call("getSubAccounts", account=sub_account),
                self._client.call("getRegistrationStatus", account=sub_account),
                self._client.call("getServersInfo"),
                return_exceptions=True,
            )
            did_info = _parse(
                raw_data, "getDIDsInfo", phase1[0], VoipMsDIDsInfoResponse
            )
            sub_accounts = _parse(
                raw_data,
                "getSubAccounts",
                phase1[1],
                VoipMsSubAccountsResponse,
            )
            registration = _parse(
                raw_data,
                "getRegistrationStatus",
                phase1[2],
                VoipMsRegistrationStatusResponse,
            )
            servers = _parse(
                raw_data,
                "getServersInfo",
                phase1[3],
                VoipMsServersInfoResponse,
            )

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
                _call_with_empty_fallback(
                    self._client,
                    "getCDR",
                    {"no_cdr"},
                    date_from=date_from,
                    date_to=date_to,
                    timezone="0",
                    answered="1",
                    noanswer="1",
                    busy="1",
                    failed="1",
                    calltype="incoming",
                ),
                _call_with_empty_fallback(
                    self._client,
                    "getCDR",
                    {"no_cdr"},
                    date_from=date_from,
                    date_to=date_to,
                    timezone="0",
                    answered="1",
                    noanswer="1",
                    busy="1",
                    failed="1",
                ),
                return_exceptions=True,
            )
            cdr_inbound = _parse(
                raw_data, "getCDR_inbound", phase2[0], VoipMsCDRResponse
            )
            cdr_all = _parse(raw_data, "getCDR_all", phase2[1], VoipMsCDRResponse)

            # Phase 3: Account Health
            yield SnapshotProgress(
                phase=SnapshotPhase.ACCOUNT_HEALTH,
                message="Checking account health...",
                phase_number=3,
                total_phases=4,
            )
            phase3 = await asyncio.gather(
                self._client.call("getBalance", advanced="true"),
                return_exceptions=True,
            )
            balance = _parse(
                raw_data,
                "getBalance",
                phase3[0],
                VoipMsBalanceAdvancedResponse,
            )

            # Phase 4: Routing Configuration
            yield SnapshotProgress(
                phase=SnapshotPhase.ROUTING_CONFIG,
                message="Collecting routing configuration...",
                phase_number=4,
                total_phases=4,
            )
            phase4 = await asyncio.gather(
                _call_with_empty_fallback(
                    self._client,
                    "getCallerIDFiltering",
                    {"no_filtering", "no_filter"},
                    account=sub_account,
                ),
                _call_with_empty_fallback(
                    self._client,
                    "getTimeConditions",
                    {"no_timecondition"},
                    account=sub_account,
                ),
                _call_with_empty_fallback(
                    self._client,
                    "getRingGroups",
                    {"no_ringgroup"},
                ),
                _call_with_empty_fallback(self._client, "getIVRs", {"no_ivr"}),
                _call_with_empty_fallback(
                    self._client, "getForwardings", {"no_forwarding"}
                ),
                _call_with_empty_fallback(
                    self._client, "getVoicemails", {"no_voicemail"}
                ),
                _call_with_empty_fallback(
                    self._client,
                    "getCallHuntings",
                    {"no_callhunting"},
                ),
                _call_with_empty_fallback(self._client, "getQueues", {"no_queue"}),
                _call_with_empty_fallback(self._client, "getDISAs", {"no_disa"}),
                _call_with_empty_fallback(self._client, "getSIPURIs", {"no_sipuri"}),
                return_exceptions=True,
            )
            caller_id_filters = _parse(
                raw_data,
                "getCallerIDFiltering",
                phase4[0],
                VoipMsCallerIDFilteringResponse,
            )
            time_conditions = _parse(
                raw_data,
                "getTimeConditions",
                phase4[1],
                VoipMsTimeConditionsResponse,
            )
            ring_groups = _parse(
                raw_data,
                "getRingGroups",
                phase4[2],
                VoipMsRingGroupsResponse,
            )
            ivrs = _parse(raw_data, "getIVRs", phase4[3], VoipMsIVRsResponse)
            forwardings = _parse(
                raw_data,
                "getForwardings",
                phase4[4],
                VoipMsForwardingsResponse,
            )
            voicemails = _parse(
                raw_data,
                "getVoicemails",
                phase4[5],
                VoipMsVoicemailsResponse,
            )

            def _extract_generic_list(key: str, result: Any, list_key: str) -> Any:
                if isinstance(result, BaseException):
                    return result
                raw_data[key] = result
                return result.get(list_key, [])

            call_huntings = _extract_generic_list(
                "getCallHuntings", phase4[6], "callhuntings"
            )
            queues = _extract_generic_list("getQueues", phase4[7], "queues")
            disas = _extract_generic_list("getDISAs", phase4[8], "disas")
            sip_uris = _extract_generic_list("getSIPURIs", phase4[9], "sipuris")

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
            anomalies = self._repo.compute_anomalies(snapshot_data)

            snapshot_row.status = SnapshotStatus.COMPLETE
            snapshot_row.did = did
            snapshot_row.snapshot_data = snapshot_data
            snapshot_row.raw_data = raw_data
            snapshot_row.anomaly_flags = [a.model_dump() for a in anomalies]
            snapshot_row.collection_errors = collection_errors
            self._session.add(snapshot_row)
            self._session.commit()
            self._session.refresh(snapshot_row)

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
            snapshot_row.status = SnapshotStatus.FAILED
            snapshot_row.error = str(exc)
            self._session.add(snapshot_row)
            self._session.commit()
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
            snapshot_data=snapshot.snapshot_data,
            raw_data=snapshot.raw_data,
            anomalies=[AnomalyFlag(**f) for f in snapshot.anomaly_flags],
            collection_errors=snapshot.collection_errors,
            error=snapshot.error,
        )
