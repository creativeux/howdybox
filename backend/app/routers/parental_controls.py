import logging
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlmodel import Session

from app.db import get_session
from app.dependencies import (
    get_current_account_id,
    get_provider,
)
from app.models.parental_controls import (
    SUPPORTED_TIMEZONES,
    AddContactRequest,
    AlreadyDisabledError,
    AlreadyEnabledError,
    ContactListResponse,
    ContactResponse,
    ControlsStatusResponse,
    DIDOption,
    DuplicateContactError,
    EnableControlsRequest,
    MultipleVoicemailsError,
    NotConfiguredError,
    ScheduleResponse,
    SetAfterHoursActionRequest,
    SetAllowAllCallersRequest,
    SetContactEmergencyRequest,
    SetLockInternationalRequest,
    SetSchedulesRequest,
    SetTimezoneRequest,
    TimezoneOption,
    UnknownVoicemailError,
    VoicemailOption,
)
from app.repositories.protocols import ProviderLookupError
from app.services.line_directory import LineDirectoryService
from app.services.parental_controls import (
    ParentalControlsService,
    ScheduleWrapsMidnightError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/phones/{did}")
account_router = APIRouter(prefix="/api/v1/account")


@asynccontextmanager
async def parental_controls_service(
    session: Session,
    account_id: uuid.UUID,
    did: str = "",
) -> AsyncGenerator[ParentalControlsService, None]:
    """Yield a ParentalControlsService, handling common VoIP.ms errors."""
    provider = get_provider(session, account_id, did)
    service = ParentalControlsService(session, provider.parental_controls(), account_id)
    try:
        yield service
    except ScheduleWrapsMidnightError as exc:
        # Any change that rebuilds the ringing hours can meet this (turning
        # controls back on, switching who can call), not only saving hours.
        raise HTTPException(400, detail=str(exc)) from exc
    except ProviderLookupError as exc:
        if exc.kind == "timeout":
            logger.warning(
                "VoIP.ms timed out configuring phone restrictions (%s)",
                exc.detail or exc.kind,
            )
            raise HTTPException(
                504,
                detail="Phone service request timed out. Please try again.",
            ) from exc
        if exc.kind == "unreachable":
            logger.error(
                "VoIP.ms connection failure configuring phone restrictions (%s)",
                exc.detail or exc.kind,
            )
            raise HTTPException(
                502,
                detail="Unable to reach phone service. Please try again later.",
            ) from exc
        logger.error(
            "VoIP.ms API error configuring phone restrictions (%s)",
            exc.detail or exc.kind,
        )
        raise HTTPException(  # upstream
            502, detail="Unable to configure phone restrictions"
        ) from exc
    finally:
        await service.close()
        await provider.close()


@asynccontextmanager
async def line_directory_service(
    session: Session,
    account_id: uuid.UUID,
) -> AsyncGenerator[LineDirectoryService, None]:
    """Yield a LineDirectoryService, mapping provider read failures to HTTP.

    The listing uses the account's own provider credentials, so listed DIDs
    with no ``phone`` row are adopted for this account (see the service).
    """
    provider = get_provider(session, account_id)
    service = LineDirectoryService(
        provider.line_directory(),
        session=session,
        account_id=account_id,
        provider_account_id=provider.provider_account_id,
    )
    try:
        yield service
    except ProviderLookupError as exc:
        if exc.kind == "timeout":
            raise HTTPException(
                504,
                detail="Phone service request timed out. Please try again.",
            ) from exc
        if exc.kind == "unreachable":
            logger.error(
                "VoIP.ms connection failure while listing account directory (%s)",
                exc.detail or exc.kind,
            )
            raise HTTPException(
                502,
                detail="Unable to reach phone service. Please try again later.",
            ) from exc
        logger.error(
            "VoIP.ms API error while listing account directory (%s)",
            exc.detail or exc.kind,
        )
        raise HTTPException(  # upstream
            502, detail="Unable to retrieve account information"
        ) from exc
    finally:
        await service.close()
        await provider.close()


@router.get("/controls", response_model=ControlsStatusResponse)
async def get_controls(
    did: str = Path(pattern=r"^\d{10,15}$"),
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ControlsStatusResponse:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            return await service.get_status(did)
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc


@router.post(
    "/controls/enable",
    response_model=ControlsStatusResponse,
)
async def enable_controls(
    did: str = Path(pattern=r"^\d{10,15}$"),
    *,
    body: EnableControlsRequest,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ControlsStatusResponse:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            return await service.enable_controls(
                did=did,
                voicemail_id=body.voicemail_id,
                timezone=body.timezone,
            )
        except AlreadyEnabledError as exc:
            raise HTTPException(409, detail=str(exc)) from exc
        except UnknownVoicemailError as exc:
            raise HTTPException(400, detail="Voicemail box not found") from exc
        except MultipleVoicemailsError as exc:
            raise HTTPException(
                400,
                detail={
                    "message": str(exc),
                    "voicemails": [v.model_dump() for v in exc.voicemails],
                },
            ) from exc


@router.post(
    "/controls/disable",
    response_model=ControlsStatusResponse,
)
async def disable_controls(
    did: str = Path(pattern=r"^\d{10,15}$"),
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ControlsStatusResponse:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            return await service.disable_controls(did)
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc
        except AlreadyDisabledError as exc:
            raise HTTPException(409, detail=str(exc)) from exc


@router.put(
    "/controls/after-hours",
    response_model=ControlsStatusResponse,
)
async def set_after_hours_action(
    did: str = Path(pattern=r"^\d{10,15}$"),
    *,
    body: SetAfterHoursActionRequest,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ControlsStatusResponse:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            return await service.set_after_hours_action(
                did=did,
                action=body.after_hours_action,
            )
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc


@router.put(
    "/controls/allow-all",
    response_model=ControlsStatusResponse,
)
async def set_allow_all_callers(
    did: str = Path(pattern=r"^\d{10,15}$"),
    *,
    body: SetAllowAllCallersRequest,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ControlsStatusResponse:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            return await service.set_allow_all_callers(
                did=did,
                allow_all=body.allow_all_callers,
            )
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc


@router.put(
    "/controls/lock-international",
    response_model=ControlsStatusResponse,
)
async def set_lock_international(
    did: str = Path(pattern=r"^\d{10,15}$"),
    *,
    body: SetLockInternationalRequest,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ControlsStatusResponse:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            return await service.set_lock_international(
                did=did,
                lock_international=body.lock_international,
            )
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc


@router.get("/timezones", response_model=list[TimezoneOption])
async def get_timezones(
    did: str = Path(pattern=r"^\d{10,15}$"),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> list[TimezoneOption]:
    # Static curated list; no VoIP.ms call needed.
    return SUPPORTED_TIMEZONES


@router.put("/timezone", response_model=ControlsStatusResponse)
async def set_timezone(
    did: str = Path(pattern=r"^\d{10,15}$"),
    *,
    body: SetTimezoneRequest,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ControlsStatusResponse:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            return await service.set_timezone(did=did, timezone=body.timezone)
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, detail=str(exc)) from exc


@router.get("/contacts", response_model=ContactListResponse)
async def get_contacts(
    did: str = Path(pattern=r"^\d{10,15}$"),
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ContactListResponse:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            return await service.get_contacts(did)
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc


@router.post(
    "/contacts",
    response_model=ContactResponse,
    status_code=201,
)
async def add_contact(
    did: str = Path(pattern=r"^\d{10,15}$"),
    *,
    body: AddContactRequest,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ContactResponse:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            return await service.add_contact(
                did=did,
                phone_number=body.phone_number,
                display_name=body.display_name,
                emergency=body.emergency,
            )
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc
        except DuplicateContactError as exc:
            raise HTTPException(409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, detail=str(exc)) from exc


@router.put(
    "/contacts/{contact_id}/emergency",
    response_model=ContactResponse,
)
async def set_contact_emergency(
    did: str = Path(pattern=r"^\d{10,15}$"),
    *,
    contact_id: str,
    body: SetContactEmergencyRequest,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ContactResponse:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            return await service.set_contact_emergency(
                did=did,
                contact_id=contact_id,
                emergency=body.emergency,
            )
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(404, detail="Contact not found") from exc


@router.delete("/contacts/{contact_id}", status_code=204)
async def delete_contact(
    did: str = Path(pattern=r"^\d{10,15}$"),
    *,
    contact_id: str,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> None:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            await service.remove_contact(did, contact_id)
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(404, detail="Contact not found") from exc


@router.put(
    "/schedule",
    response_model=list[ScheduleResponse],
)
async def set_schedule(
    did: str = Path(pattern=r"^\d{10,15}$"),
    *,
    body: SetSchedulesRequest,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> list[ScheduleResponse]:
    if len(body.schedules) > 2:
        raise HTTPException(400, detail="Maximum 2 schedules allowed")

    async with parental_controls_service(session, account_id, did) as service:
        try:
            return await service.set_schedules(did, body.schedules)
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, detail=str(exc)) from exc


@router.delete("/schedule", status_code=204)
async def delete_schedule(
    did: str = Path(pattern=r"^\d{10,15}$"),
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> None:
    async with parental_controls_service(session, account_id, did) as service:
        try:
            await service.remove_schedules(did)
        except NotConfiguredError as exc:
            raise HTTPException(404, detail=str(exc)) from exc


# --- Account-level endpoints ---


@account_router.get("/dids", response_model=list[DIDOption])
async def list_dids(
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> list[DIDOption]:
    async with line_directory_service(session, account_id) as service:
        return await service.list_dids()


@account_router.get("/voicemails", response_model=list[VoicemailOption])
async def list_voicemails(
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> list[VoicemailOption]:
    async with line_directory_service(session, account_id) as service:
        return await service.list_voicemails()
