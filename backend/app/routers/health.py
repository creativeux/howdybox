import logging

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, text

from app.clients.voipms import VoipMsClient, VoipMsError
from app.db import get_session
from app.models.health import HealthResponse

logger = logging.getLogger(__name__)

router = APIRouter()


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

    client = VoipMsClient()
    try:
        await client.get_servers_info()
        voipms_status = "connected"
    except (VoipMsError, httpx.HTTPError, httpx.TimeoutException):
        logger.warning("VoIP.ms health check failed", exc_info=True)
        voipms_status = "unavailable"
    finally:
        await client.close()

    return HealthResponse(status="ok", database=db_status, voipms=voipms_status)
