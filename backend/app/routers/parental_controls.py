import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from app.clients.voipms import VoipMsClient, VoipMsError
from app.db import get_session
from app.models.parental_controls import (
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
    SetLockInternationalRequest,
    SetSchedulesRequest,
    VoicemailOption,
)
from app.services.parental_controls import (
    ParentalControlsService,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/phones/{did}")
account_router = APIRouter(prefix="/api/v1/account")


@router.get("/controls", response_model=ControlsStatusResponse)
async def get_controls(
    did: str,
    session: Session = Depends(get_session),
) -> ControlsStatusResponse:
    service = ParentalControlsService(session)
    try:
        return await service.get_status(did)
    except NotConfiguredError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    finally:
        await service.close()


@router.post(
    "/controls/enable",
    response_model=ControlsStatusResponse,
)
async def enable_controls(
    did: str,
    body: EnableControlsRequest,
    session: Session = Depends(get_session),
) -> ControlsStatusResponse:
    service = ParentalControlsService(session)
    try:
        return await service.enable_controls(
            did=did,
            voicemail_id=body.voicemail_id,
        )
    except AlreadyEnabledError as exc:
        raise HTTPException(409, detail=str(exc)) from exc
    except MultipleVoicemailsError as exc:
        raise HTTPException(
            400,
            detail={
                "message": str(exc),
                "voicemails": exc.voicemails,
            },
        ) from exc
    except VoipMsError as exc:
        logger.error("VoIP.ms error enabling controls: %s", exc.status)
        raise HTTPException(
            502,
            detail="Unable to configure phone restrictions",
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="Phone service request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await service.close()


@router.post(
    "/controls/disable",
    response_model=ControlsStatusResponse,
)
async def disable_controls(
    did: str,
    session: Session = Depends(get_session),
) -> ControlsStatusResponse:
    service = ParentalControlsService(session)
    try:
        return await service.disable_controls(did)
    except NotConfiguredError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except AlreadyDisabledError as exc:
        raise HTTPException(409, detail=str(exc)) from exc
    except VoipMsError as exc:
        logger.error("VoIP.ms error disabling controls: %s", exc.status)
        raise HTTPException(
            502,
            detail="Unable to update phone restrictions",
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="Phone service request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await service.close()


@router.put(
    "/controls/after-hours",
    response_model=ControlsStatusResponse,
)
async def set_after_hours_action(
    did: str,
    body: SetAfterHoursActionRequest,
    session: Session = Depends(get_session),
) -> ControlsStatusResponse:
    service = ParentalControlsService(session)
    try:
        return await service.set_after_hours_action(
            did=did,
            action=body.after_hours_action,
        )
    except NotConfiguredError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except VoipMsError as exc:
        logger.error("VoIP.ms error setting after-hours action: %s", exc.status)
        raise HTTPException(
            502,
            detail="Unable to update after-hours setting",
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="Phone service request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await service.close()


@router.put(
    "/controls/allow-all",
    response_model=ControlsStatusResponse,
)
async def set_allow_all_callers(
    did: str,
    body: SetAllowAllCallersRequest,
    session: Session = Depends(get_session),
) -> ControlsStatusResponse:
    service = ParentalControlsService(session)
    try:
        return await service.set_allow_all_callers(
            did=did,
            allow_all=body.allow_all_callers,
        )
    except NotConfiguredError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except VoipMsError as exc:
        logger.error("VoIP.ms error setting allow-all callers: %s", exc.status)
        raise HTTPException(
            502,
            detail="Unable to update caller restriction setting",
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="Phone service request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await service.close()


@router.put(
    "/controls/lock-international",
    response_model=ControlsStatusResponse,
)
async def set_lock_international(
    did: str,
    body: SetLockInternationalRequest,
    session: Session = Depends(get_session),
) -> ControlsStatusResponse:
    service = ParentalControlsService(session)
    try:
        return await service.set_lock_international(
            did=did,
            lock_international=body.lock_international,
        )
    except NotConfiguredError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except VoipMsError as exc:
        logger.error("VoIP.ms error setting lock-international: %s", exc.status)
        raise HTTPException(
            502,
            detail="Unable to update international calling setting",
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="Phone service request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await service.close()


@router.get("/contacts", response_model=ContactListResponse)
async def get_contacts(
    did: str,
    session: Session = Depends(get_session),
) -> ContactListResponse:
    service = ParentalControlsService(session)
    try:
        return await service.get_contacts(did)
    except NotConfiguredError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    finally:
        await service.close()


@router.post(
    "/contacts",
    response_model=ContactResponse,
    status_code=201,
)
async def add_contact(
    did: str,
    body: AddContactRequest,
    session: Session = Depends(get_session),
) -> ContactResponse:
    if not body.phone_number or not body.phone_number.strip():
        raise HTTPException(400, detail="A valid phone number is required")
    if not body.display_name or len(body.display_name) > 100:
        raise HTTPException(
            400,
            detail="Display name must be between 1 and 100 characters",
        )

    service = ParentalControlsService(session)
    try:
        return await service.add_contact(
            did=did,
            phone_number=body.phone_number,
            display_name=body.display_name,
        )
    except NotConfiguredError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except DuplicateContactError as exc:
        raise HTTPException(409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    except VoipMsError as exc:
        logger.error("VoIP.ms error adding contact: %s", exc.status)
        raise HTTPException(
            502,
            detail="Unable to add contact to phone restrictions",
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="Phone service request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await service.close()


@router.delete("/contacts/{contact_id}", status_code=204)
async def delete_contact(
    did: str,
    contact_id: str,
    session: Session = Depends(get_session),
) -> None:
    service = ParentalControlsService(session)
    try:
        await service.remove_contact(did, contact_id)
    except NotConfiguredError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(404, detail="Contact not found") from exc
    except VoipMsError as exc:
        logger.error("VoIP.ms error removing contact: %s", exc.status)
        raise HTTPException(
            502,
            detail="Unable to remove contact from phone restrictions",
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="Phone service request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await service.close()


@router.put(
    "/schedule",
    response_model=list[ScheduleResponse],
)
async def set_schedule(
    did: str,
    body: SetSchedulesRequest,
    session: Session = Depends(get_session),
) -> list[ScheduleResponse]:
    if len(body.schedules) > 2:
        raise HTTPException(400, detail="Maximum 2 schedules allowed")

    service = ParentalControlsService(session)
    try:
        return await service.set_schedules(did, body.schedules)
    except NotConfiguredError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    except VoipMsError as exc:
        logger.error("VoIP.ms error setting schedule: %s", exc.status)
        raise HTTPException(
            502,
            detail="Unable to update phone schedule",
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="Phone service request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await service.close()


@router.delete("/schedule", status_code=204)
async def delete_schedule(
    did: str,
    session: Session = Depends(get_session),
) -> None:
    service = ParentalControlsService(session)
    try:
        await service.remove_schedules(did)
    except NotConfiguredError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except VoipMsError as exc:
        logger.error("VoIP.ms error removing schedule: %s", exc.status)
        raise HTTPException(
            502,
            detail="Unable to update phone schedule",
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="Phone service request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await service.close()


# --- Account-level endpoints ---


@account_router.get("/dids", response_model=list[DIDOption])
async def list_dids() -> list[DIDOption]:
    client = VoipMsClient()
    try:
        resp = await client.get_dids_info()
        return [DIDOption(did=d.did, description=d.description) for d in resp.dids]
    except VoipMsError as exc:
        logger.error("VoIP.ms error listing DIDs: %s", exc.status)
        raise HTTPException(502, detail="Unable to retrieve phone numbers") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="Phone service request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await client.close()


@account_router.get("/voicemails", response_model=list[VoicemailOption])
async def list_voicemails() -> list[VoicemailOption]:
    client = VoipMsClient()
    try:
        resp = await client.get_voicemails()
        return [
            VoicemailOption(mailbox=v.mailbox, name=v.name) for v in resp.voicemails
        ]
    except VoipMsError as exc:
        logger.error("VoIP.ms error listing voicemails: %s", exc.status)
        raise HTTPException(502, detail="Unable to retrieve voicemails") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="Phone service request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    finally:
        await client.close()
