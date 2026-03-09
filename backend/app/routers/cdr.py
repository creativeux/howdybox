import logging
import re
import uuid
from datetime import date

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from app.clients.voipms import VoipMsError
from app.db import get_session
from app.dependencies import (
    get_current_account_id,
    get_voipms_client,
    get_voipms_client_for_phone,
)
from app.models.cdr import CallDisposition, CallLogResponse
from app.services.cdr import CDRService

logger = logging.getLogger(__name__)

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
    did: str | None = None,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> CallLogResponse:
    if date_from is not None:
        _validate_date(date_from, "date_from")
    if date_to is not None:
        _validate_date(date_to, "date_to")

    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(400, detail="Start date must be before end date")

    if not (-12 <= timezone <= 13):
        raise HTTPException(400, detail="Timezone offset must be between -12 and 13")

    client = (
        get_voipms_client_for_phone(session, did, account_id)
        if did
        else get_voipms_client(session, account_id)
    )
    service = CDRService(client)
    try:
        return await service.get_call_log(
            date_from=date_from,
            date_to=date_to,
            timezone=timezone,
            disposition_filter=disposition,
            did=did,
        )
    except VoipMsError as exc:
        raise HTTPException(502, detail="Unable to retrieve call history") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504, detail="Call history request timed out. Please try again."
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    except Exception as exc:
        logger.error("Unexpected error fetching call log: %s", exc)
        raise HTTPException(
            500, detail="An unexpected error occurred. Please try again."
        ) from exc
    finally:
        await service.close()
