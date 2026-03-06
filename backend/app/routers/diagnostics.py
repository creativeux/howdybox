import asyncio
import json
import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlmodel import Session

from app.clients.voipms import VoipMsError
from app.db import get_session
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
    session: Session = Depends(get_session),
) -> DiagnosticsResponse:
    if account is not None and not account.strip():
        raise HTTPException(400, detail="Account parameter cannot be empty")

    service = DiagnosticsService(session=session)
    try:
        return await service.run_diagnostics(account=account)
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
    except Exception as exc:
        logger.error("Unexpected error fetching diagnostics: %s", exc, exc_info=True)
        raise HTTPException(
            500, detail="An unexpected error occurred. Please try again."
        ) from exc
    finally:
        await service.close()


@router.get("/api/diagnostics/snapshot")
async def capture_snapshot(
    account: str | None = None,
    session: Session = Depends(get_session),
) -> StreamingResponse:
    """SSE endpoint: streams progress events, then the complete report."""
    if account is not None and not account.strip():
        raise HTTPException(400, detail="Account parameter cannot be empty")

    service = SnapshotService(session)

    async def event_stream():  # type: ignore[no-untyped-def]
        try:
            async for event in service.capture(account=account):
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
) -> RegistrationIntervalStatus:
    if account is not None and not account.strip():
        raise HTTPException(400, detail="Account parameter cannot be empty")

    service = RemediationService()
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
    except Exception as exc:
        logger.error(
            "Unexpected error checking registration interval: %s",
            exc,
            exc_info=True,
        )
        raise HTTPException(
            500, detail="An unexpected error occurred. Please try again."
        ) from exc
    finally:
        await service.close()


@router.post(
    "/api/diagnostics/remediate/registration-interval",
    response_model=RemediationResult,
)
async def fix_registration_interval(
    account: str | None = None,
) -> RemediationResult:
    if account is not None and not account.strip():
        raise HTTPException(400, detail="Account parameter cannot be empty")

    service = RemediationService()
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
    except Exception as exc:
        logger.error("Unexpected error during remediation: %s", exc, exc_info=True)
        raise HTTPException(
            500, detail="An unexpected error occurred. Please try again."
        ) from exc
    finally:
        await service.close()


@router.post(
    "/api/diagnostics/remediate/parental-controls-sync",
    response_model=RemediationResult,
)
async def sync_parental_controls(
    did: str,
    session: Session = Depends(get_session),
) -> RemediationResult:
    if not did.strip():
        raise HTTPException(400, detail="DID parameter cannot be empty")

    service = RemediationService(session=session)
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
    except Exception as exc:
        logger.error(
            "Unexpected error syncing parental controls: %s", exc, exc_info=True
        )
        raise HTTPException(
            500, detail="An unexpected error occurred. Please try again."
        ) from exc
    finally:
        await service.close()


@router.get(
    "/api/diagnostics/snapshots",
    response_model=list[SnapshotSummary],
)
async def list_snapshots(
    session: Session = Depends(get_session),
) -> list[SnapshotSummary]:
    try:
        service = SnapshotService(session)
        return service.list_snapshots()
    except Exception as exc:
        logger.error("Failed to list snapshots: %s", exc, exc_info=True)
        raise HTTPException(500, detail="Unable to load snapshot history") from exc


@router.get(
    "/api/diagnostics/snapshots/{snapshot_id}",
    response_model=SnapshotReport,
)
async def get_snapshot(
    snapshot_id: str,
    session: Session = Depends(get_session),
) -> SnapshotReport:
    try:
        service = SnapshotService(session)
        report = service.get_report(snapshot_id)
        if report is None:
            raise HTTPException(404, detail="Snapshot not found")
        return report
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to load snapshot %s: %s", snapshot_id, exc, exc_info=True)
        raise HTTPException(500, detail="Unable to load snapshot report") from exc
