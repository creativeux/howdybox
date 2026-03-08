import logging

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, text

from app.db import get_session
from app.models.health import HealthResponse

logger = logging.getLogger(__name__)

router = APIRouter()

VOIPMS_API_URL = "https://voip.ms/api/v1/rest.php"


@router.get("/api/health", response_model=HealthResponse)
async def health_check(
    session: Session = Depends(get_session),
) -> HealthResponse:
    try:
        session.exec(text("SELECT 1"))
        db_status = "connected"
    except SQLAlchemyError:
        logger.warning("Database health check failed", exc_info=True)
        db_status = "unavailable"

    try:
        async with httpx.AsyncClient(timeout=5.0) as http:
            resp = await http.head(VOIPMS_API_URL)
            resp.raise_for_status()
        voipms_status = "reachable"
    except (httpx.HTTPError, httpx.TimeoutException):
        logger.warning("VoIP.ms reachability check failed", exc_info=True)
        voipms_status = "unavailable"

    return HealthResponse(status="ok", database=db_status, voipms=voipms_status)
