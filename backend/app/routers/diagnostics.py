import logging

import httpx
from fastapi import APIRouter, HTTPException

from app.clients.voipms import VoipMsError
from app.models.diagnostics import DiagnosticsResponse
from app.services.diagnostics import DiagnosticsService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/diagnostics", response_model=DiagnosticsResponse)
async def get_diagnostics(
    account: str | None = None,
) -> DiagnosticsResponse:
    if account is not None and not account.strip():
        raise HTTPException(400, detail="Account parameter cannot be empty")

    service = DiagnosticsService()
    try:
        return await service.run_diagnostics(account=account)
    except VoipMsError as exc:
        raise HTTPException(502, detail="Unable to retrieve diagnostics") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504, detail="Diagnostics request timed out. Please try again."
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    except Exception as exc:
        logger.error("Unexpected error fetching diagnostics: %s", exc)
        raise HTTPException(
            500, detail="An unexpected error occurred. Please try again."
        ) from exc
    finally:
        await service.close()
