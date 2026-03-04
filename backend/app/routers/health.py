from fastapi import APIRouter, Depends
from sqlmodel import Session, text

from app.db import get_session
from app.models.health import HealthResponse

router = APIRouter()


@router.get("/api/health", response_model=HealthResponse)
def health_check(session: Session = Depends(get_session)) -> HealthResponse:
    try:
        session.exec(text("SELECT 1"))
        db_status = "connected"
    except Exception:
        db_status = "unavailable"
    return HealthResponse(status="ok", database=db_status)
