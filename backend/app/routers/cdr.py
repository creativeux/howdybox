import logging
import re
import uuid
from datetime import date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from app.db import get_session
from app.dependencies import get_current_account_id, get_provider
from app.models.cdr import CallDisposition, CallLogResponse, CallReason
from app.providers.base import ProviderAccessUnavailableError
from app.repositories.protocols import CallLookupError
from app.services.cdr import CDRService
from app.services.contacts import ContactDirectoryService
from app.services.phones import PhoneSettingsService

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


def _validate_timezone(value: str) -> None:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise HTTPException(400, detail="Invalid timezone") from exc


@router.get("/api/calls", response_model=CallLogResponse)
async def get_calls(
    date_from: str | None = None,
    date_to: str | None = None,
    disposition: CallDisposition | None = None,
    reason: CallReason | None = None,
    did: str | None = None,
    timezone: str | None = None,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> CallLogResponse:
    """The call log. ``date_from`` and ``date_to`` are inclusive days: days in
    ``timezone`` (an IANA name, the phone's zone) when it is given, otherwise
    the provider's days as before."""
    if date_from is not None:
        _validate_date(date_from, "date_from")
    if date_to is not None:
        _validate_date(date_to, "date_to")

    if timezone is not None:
        _validate_timezone(timezone)

    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(400, detail="Start date must be before end date")

    provider = get_provider(session, account_id, did)
    # Contacts and the caller list are scoped to a line (DID); without one
    # there's nothing to match against, so skip the lookups (and no call is
    # labelled as kept out by the list).
    contact_names: dict[str, str] = {}
    caller_list_enforced = False
    line: str | None = None
    if did:
        directory = ContactDirectoryService(session, account_id)
        contact_names = directory.contact_name_map(did)
        caller_list_enforced = directory.caller_list_enforced(did)
        line = PhoneSettingsService(session, account_id).known_line(did)
    service = CDRService(provider.cdr())
    try:
        return await service.get_call_log(
            date_from=date_from,
            date_to=date_to,
            disposition_filter=disposition,
            reason_filter=reason,
            did=did,
            contact_names=contact_names,
            timezone=timezone,
            caller_list_enforced=caller_list_enforced,
            line=line,
        )
    except CallLookupError as exc:
        if exc.kind == "timeout":
            raise HTTPException(
                504, detail="Call history request timed out. Please try again."
            ) from exc
        if exc.kind == "unreachable":
            logger.error("Phone service unreachable while fetching call log")
            raise HTTPException(
                502,
                detail="Unable to reach phone service. Please try again later.",
            ) from exc
        raise HTTPException(  # upstream
            502, detail="Unable to retrieve call history"
        ) from exc
    except ProviderAccessUnavailableError:
        raise  # app-level 503 (WS6: e.g. the provider rejected the scope)
    except Exception as exc:
        logger.error("Unexpected error fetching call log: %s", exc)
        raise HTTPException(
            500, detail="An unexpected error occurred. Please try again."
        ) from exc
    finally:
        await service.close()
        await provider.close()
