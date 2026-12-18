import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.db import get_session
from app.dependencies import (
    get_current_account_id,
    get_current_user_id,
    get_provider,
    require_owned_sub_account,
)
from app.line_credentials import refuse_if_withheld, visible_diagnostics
from app.models.diagnostics import DiagnosticsResponse
from app.models.remediation import RegistrationIntervalStatus, RemediationResult
from app.models.snapshot import (
    SnapshotProgress,
    SnapshotReport,
    SnapshotSummary,
)
from app.providers.base import SnapshotCaptureError
from app.repositories.protocols import ProviderLookupError
from app.services.diagnostics import DiagnosticsService
from app.services.parental_controls import ParentalControlsService
from app.services.phones import PhoneSettingsService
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
    if account is not None:
        require_owned_sub_account(session, account, account_id)
    elif did:
        # The line setup recorded: the number's routing names none while the
        # caller list sends unknown callers to voicemail or busy.
        account = PhoneSettingsService(session, account_id).known_line(did)

    provider = get_provider(session, account_id, did)
    service = DiagnosticsService(
        provider.diagnostics(), session=session, account_id=account_id
    )
    # run_diagnostics degrades gracefully on partial provider failure (see the
    # repository's gather) and does not raise provider errors, so no provider
    # exception mapping is needed here.
    try:
        return visible_diagnostics(
            await service.run_diagnostics(account=account, did=did)
        )
    finally:
        await service.close()
        await provider.close()


@router.get("/api/diagnostics/snapshot")
async def capture_snapshot(
    account: str | None = None,
    did: str | None = None,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> StreamingResponse:
    """SSE endpoint: streams progress events, then the complete report."""
    refuse_if_withheld()
    if account is not None and not account.strip():
        raise HTTPException(400, detail="Account parameter cannot be empty")
    if did is not None and not did.strip():
        raise HTTPException(400, detail="DID parameter cannot be empty")
    if account is not None:
        require_owned_sub_account(session, account, account_id)
    elif did:
        # As for the quick check: the routing may name no line.
        account = PhoneSettingsService(session, account_id).known_line(did)

    provider = get_provider(session, account_id, did)
    try:
        # CapabilityUnavailableError (→ 409) before any provider call.
        source = provider.account_snapshot()
    except Exception:
        await provider.close()
        raise

    async def event_stream():  # type: ignore[no-untyped-def]
        try:
            async for event in source.capture(
                account=account, did=did, user_id=user_id, account_id=account_id
            ):
                if isinstance(event, SnapshotProgress):
                    yield (f"event: progress\ndata: {event.model_dump_json()}\n\n")
                else:
                    yield (f"event: complete\ndata: {event.model_dump_json()}\n\n")
        except asyncio.CancelledError:
            raise
        except SnapshotCaptureError as exc:
            # Provider failure, already logged and worded by the adapter.
            error_data = json.dumps({"detail": exc.message})
            yield f"event: error\ndata: {error_data}\n\n"
        except Exception as exc:
            logger.error("Snapshot capture failed: %s", exc, exc_info=True)
            error_data = json.dumps({"detail": "Unable to complete diagnostic"})
            yield f"event: error\ndata: {error_data}\n\n"
        finally:
            await provider.close()

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/api/diagnostics/snapshot/availability", status_code=204)
async def snapshot_availability(
    did: str | None = None,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> None:
    """Whether a snapshot capture is available, without capturing anything.

    204 when it is; the same 409 ``{"detail": "Not available on this
    deployment"}`` as the capture endpoint when it is not (e.g. scoped access
    under shared provider tenancy). No provider call is made either way. The
    snapshot page reads this when its event stream fails, because
    ``EventSource`` cannot read a non-200 response body.
    """
    refuse_if_withheld()
    if did is not None and not did.strip():
        raise HTTPException(400, detail="DID parameter cannot be empty")
    provider = get_provider(session, account_id, did)
    try:
        # CapabilityUnavailableError (→ 409); never starts a capture.
        provider.account_snapshot()
    finally:
        await provider.close()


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
    if account is not None:
        require_owned_sub_account(session, account, account_id)

    provider = get_provider(session, account_id)
    try:
        # CapabilityUnavailableError (→ 409) before any provider call.
        repo = provider.remediation()
    except Exception:
        await provider.close()
        raise
    service = RemediationService(repo=repo)
    try:
        return await service.check_registration_interval(sub_account=account)
    except ProviderLookupError as exc:
        if exc.kind == "timeout":
            raise HTTPException(
                504, detail="Request timed out. Please try again."
            ) from exc
        if exc.kind == "unreachable":
            logger.error(
                "VoIP.ms connection failure checking registration interval",
                exc_info=True,
            )
            raise HTTPException(
                502,
                detail="Unable to reach phone service. Please try again later.",
            ) from exc
        raise HTTPException(  # upstream
            502, detail="Unable to check registration interval"
        ) from exc
    except ValueError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    finally:
        await service.close()
        await provider.close()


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
    if account is not None:
        require_owned_sub_account(session, account, account_id)

    provider = get_provider(session, account_id)
    try:
        # CapabilityUnavailableError (→ 409) before any provider call.
        repo = provider.remediation()
    except Exception:
        await provider.close()
        raise
    service = RemediationService(repo=repo)
    try:
        return await service.fix_registration_interval(sub_account=account)
    except ProviderLookupError as exc:
        if exc.kind == "timeout":
            raise HTTPException(
                504, detail="Request timed out. Please try again."
            ) from exc
        if exc.kind == "unreachable":
            logger.error(
                "VoIP.ms connection failure during remediation (%s)",
                exc.detail or exc.kind,
            )
            raise HTTPException(
                502,
                detail="Unable to reach phone service. Please try again later.",
            ) from exc
        logger.error(
            "VoIP.ms API error during remediation (%s)", exc.detail or exc.kind
        )
        raise HTTPException(  # upstream
            502, detail="Unable to update registration interval"
        ) from exc
    except ValueError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    finally:
        await service.close()
        await provider.close()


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

    provider = get_provider(session, account_id, did)
    # sync_parental_controls converts provider failures into a RemediationResult
    # (success=False) itself, so no provider-error mapping is needed here.
    service = RemediationService(
        pc_service=ParentalControlsService(session, provider, account_id)
    )
    try:
        return await service.sync_parental_controls(did=did)
    finally:
        await service.close()
        await provider.close()


@router.get(
    "/api/diagnostics/snapshots",
    response_model=list[SnapshotSummary],
)
async def list_snapshots(
    did: str | None = None,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> list[SnapshotSummary]:
    # A report holds the provider's own record of the line.
    refuse_if_withheld()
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
    refuse_if_withheld()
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
