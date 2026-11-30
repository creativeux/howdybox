import logging

from fastapi import APIRouter, Depends
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, text

from app.config import settings
from app.db import get_session
from app.models.health import HealthResponse
from app.providers.registry import get_adapter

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

    # Unauthenticated reachability of the deployment's provider (no account).
    reachable = await get_adapter(settings.provider).ping()
    provider_status = "reachable" if reachable else "unavailable"

    return HealthResponse(
        status="ok",
        database=db_status,
        provider=provider_status,
        voipms=provider_status,
    )
