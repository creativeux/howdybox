import asyncio
import json
import logging
import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.clients.voipms import VoipMsError
from app.db import get_session
from app.dependencies import (
    get_current_account_id,
    get_current_user_id,
    get_voipms_client,
    get_voipms_client_for_phone,
)
from app.models.diagnostics import DiagnosticsResponse
from app.models.remediation import RegistrationIntervalStatus, RemediationResult
from app.models.snapshot import (
    SnapshotProgress,
    SnapshotReport,
    SnapshotSummary,
)
from app.services.diagnostics import DiagnosticsService
from app.services.remediation import RemediationService
from app.services.snapshot import SnapshotService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/diagnostics", response_model=DiagnosticsResponse)
async def get_diagnostics(
    account: str | None = None,
    did: str | None = None,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> DiagnosticsResponse:
    if account is not None and not account.strip():
        raise HTTPException(400, detail="Account parameter cannot be empty")

    client = (
        get_voipms_client_for_phone(session, did, account_id)
        if did
        else get_voipms_client(session, account_id)
    )
    service = DiagnosticsService(client, session=session)
    try:
        return await service.run_diagnostics(account=account, did=did)
    except VoipMsError as exc:
        raise HTTPException(502, detail="Unable to retrieve diagnostics") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504, detail="Diagnostics request timed out. Please try again."
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc, exc_info=True)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await service.close()


@router.get("/api/diagnostics/snapshot")
async def capture_snapshot(
    account: str | None = None,
    did: str | None = None,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> StreamingResponse:
    """SSE endpoint: streams progress events, then the complete report."""
    if account is not None and not account.strip():
        raise HTTPException(400, detail="Account parameter cannot be empty")
    if did is not None and not did.strip():
        raise HTTPException(400, detail="DID parameter cannot be empty")

    client = (
        get_voipms_client_for_phone(session, did, account_id)
        if did
        else get_voipms_client(session, account_id)
    )
    service = SnapshotService(session, client)

    async def event_stream():  # type: ignore[no-untyped-def]
        try:
            async for event in service.capture(
                account=account, did=did, user_id=user_id, account_id=account_id
            ):
                if isinstance(event, SnapshotProgress):
                    yield (f"event: progress\ndata: {event.model_dump_json()}\n\n")
                else:
                    yield (f"event: complete\ndata: {event.model_dump_json()}\n\n")
        except asyncio.CancelledError:
            raise
        except VoipMsError as exc:
            logger.error("Snapshot capture failed: %s", exc, exc_info=True)
            error_data = json.dumps({"detail": "Phone service returned an error"})
            yield f"event: error\ndata: {error_data}\n\n"
        except httpx.TimeoutException as exc:
            logger.error("Snapshot capture timed out: %s", exc, exc_info=True)
            error_data = json.dumps({"detail": "Phone service timed out"})
            yield f"event: error\ndata: {error_data}\n\n"
        except httpx.HTTPError as exc:
            logger.error("Snapshot capture connection failure: %s", exc, exc_info=True)
            error_data = json.dumps({"detail": "Unable to reach phone service"})
            yield f"event: error\ndata: {error_data}\n\n"
        except Exception as exc:
            logger.error("Snapshot capture failed: %s", exc, exc_info=True)
            error_data = json.dumps({"detail": "Unable to complete diagnostic"})
            yield f"event: error\ndata: {error_data}\n\n"
        finally:
            await service.close()

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get(
    "/api/diagnostics/remediate/registration-interval/status",
    response_model=RegistrationIntervalStatus,
)
async def check_registration_interval(
    account: str | None = None,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> RegistrationIntervalStatus:
    if account is not None and not account.strip():
        raise HTTPException(400, detail="Account parameter cannot be empty")

    client = get_voipms_client(session, account_id)
    service = RemediationService(client)
    try:
        return await service.check_registration_interval(sub_account=account)
    except VoipMsError as exc:
        raise HTTPException(
            502, detail="Unable to check registration interval"
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(504, detail="Request timed out. Please try again.") from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc, exc_info=True)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    finally:
        await service.close()


@router.post(
    "/api/diagnostics/remediate/registration-interval",
    response_model=RemediationResult,
)
async def fix_registration_interval(
    account: str | None = None,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> RemediationResult:
    if account is not None and not account.strip():
        raise HTTPException(400, detail="Account parameter cannot be empty")

    client = get_voipms_client(session, account_id)
    service = RemediationService(client)
    try:
        return await service.fix_registration_interval(sub_account=account)
    except VoipMsError as exc:
        logger.error("VoIP.ms API error during remediation: %s", exc, exc_info=True)
        raise HTTPException(
            502, detail="Unable to update registration interval"
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(504, detail="Request timed out. Please try again.") from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc, exc_info=True)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    finally:
        await service.close()


@router.post(
    "/api/diagnostics/remediate/parental-controls-sync",
    response_model=RemediationResult,
)
async def sync_parental_controls(
    did: str,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> RemediationResult:
    if not did.strip():
        raise HTTPException(400, detail="DID parameter cannot be empty")

    client = get_voipms_client_for_phone(session, did, account_id)
    service = RemediationService(client, session=session)
    try:
        return await service.sync_parental_controls(did=did)
    except VoipMsError as exc:
        raise HTTPException(502, detail="Unable to sync parental controls") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(504, detail="Request timed out. Please try again.") from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc, exc_info=True)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await service.close()


@router.get(
    "/api/diagnostics/snapshots",
    response_model=list[SnapshotSummary],
)
async def list_snapshots(
    did: str | None = None,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> list[SnapshotSummary]:
    try:
        service = SnapshotService(session)
        return service.list_snapshots(did=did, account_id=account_id)
    except SQLAlchemyError as exc:
        logger.error("Failed to list snapshots: %s", exc, exc_info=True)
        raise HTTPException(500, detail="Unable to load snapshot history") from exc


@router.get(
    "/api/diagnostics/snapshots/{snapshot_id}",
    response_model=SnapshotReport,
)
async def get_snapshot(
    snapshot_id: uuid.UUID,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> SnapshotReport:
    try:
        service = SnapshotService(session)
        report = service.get_report(str(snapshot_id), account_id=account_id)
        if report is None:
            raise HTTPException(404, detail="Snapshot not found")
        return report
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        logger.error("Failed to load snapshot %s: %s", snapshot_id, exc, exc_info=True)
        raise HTTPException(500, detail="Unable to load snapshot report") from exc
