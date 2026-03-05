import re
from datetime import date

from fastapi import APIRouter, HTTPException

from app.clients.voipms import VoipMsError
from app.models.cdr import CallDisposition, CallLogResponse
from app.services.cdr import CDRService

router = APIRouter()

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _validate_date(value: str, label: str) -> None:
    if not DATE_RE.match(value):
        raise HTTPException(400, detail="Invalid date format. Use YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(400, detail="Invalid date format. Use YYYY-MM-DD") from exc


@router.get("/api/calls", response_model=CallLogResponse)
async def get_calls(
    date_from: str | None = None,
    date_to: str | None = None,
    timezone: int = 0,
    disposition: CallDisposition | None = None,
) -> CallLogResponse:
    if date_from is not None:
        _validate_date(date_from, "date_from")
    if date_to is not None:
        _validate_date(date_to, "date_to")

    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(400, detail="Start date must be before end date")

    if not (-12 <= timezone <= 13):
        raise HTTPException(400, detail="Timezone offset must be between -12 and 13")

    try:
        service = CDRService()
        return await service.get_call_log(
            date_from=date_from,
            date_to=date_to,
            timezone=timezone,
            disposition_filter=disposition,
        )
    except VoipMsError as exc:
        raise HTTPException(502, detail="Unable to retrieve call history") from exc
