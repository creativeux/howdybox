import logging
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session
from starlette.responses import Response

from app.clients.voipms import VoipMsError
from app.db import get_session
from app.models.wizard import (
    AccountConnectionResponse,
    AccountNotConnectedError,
    ATAConfigResponse,
    AvailableNumbersResponse,
    ConfigureE911Request,
    ConnectAccountRequest,
    CreateSubAccountRequest,
    DIDNotAvailableError,
    E911AddressTypesResponse,
    E911ConfigResponse,
    E911ProvisioningError,
    InsufficientBalanceError,
    LocationsResponse,
    NoActiveSessionError,
    PurchaseNumberRequest,
    PurchaseNumberResponse,
    RateCentersResponse,
    RegistrationStatusResponse,
    ServerIPResponse,
    ServersResponse,
    SkipE911Request,
    StartWizardRequest,
    SubAccountResponse,
    WizardCompleteResponse,
    WizardNotCancellableError,
    WizardStateError,
    WizardStatusResponse,
    WizardStep,
)
from app.services.wizard import WizardService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/wizard")

# Placeholder user_id until auth is implemented (CD-001)
PLACEHOLDER_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@asynccontextmanager
async def wizard_service(
    session: Session,
) -> AsyncGenerator[WizardService, None]:
    service = WizardService(session)
    try:
        yield service
    except VoipMsError as exc:
        logger.error(
            "VoIP.ms API error in wizard: %s",
            exc.status,
            exc_info=True,
        )
        if exc.status == "invalid_credentials":
            raise HTTPException(
                401,
                detail=(
                    "Invalid credentials. Check your VoIP.ms API password "
                    "(this is separate from your portal login password)."
                ),
            ) from exc
        if exc.status == "ip_not_enabled":
            raise HTTPException(
                502,
                detail=("Your server's IP address is not whitelisted in VoIP.ms."),
            ) from exc
        if exc.status == "no_provision":
            detail = "E911 could not be activated."
            if exc.message:
                detail = f"E911 could not be activated: {exc.message}"
            raise HTTPException(422, detail=detail) from exc
        # Do not pass raw VoIP.ms error messages to the user —
        # they may contain account identifiers or internal codes.
        if exc.message:
            logger.error("VoIP.ms error detail: %s", exc.message)
        raise HTTPException(
            502,
            detail="A VoIP.ms error occurred. Please try again.",
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504,
            detail="VoIP.ms request timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach VoIP.ms. Please try again later.",
        ) from exc
    except WizardStateError as exc:
        raise HTTPException(409, detail=str(exc)) from exc
    finally:
        await service.close()


# --- Wizard Lifecycle ---


@router.post("/start", response_model=WizardStatusResponse)
async def start_wizard(
    body: StartWizardRequest,
    session: Session = Depends(get_session),
) -> WizardStatusResponse:
    async with wizard_service(session) as service:
        return await service.start_wizard(PLACEHOLDER_USER_ID, body.path)


@router.get("/status", response_model=WizardStatusResponse)
async def get_status(
    session: Session = Depends(get_session),
) -> WizardStatusResponse:
    async with wizard_service(session) as service:
        try:
            return await service.get_status(PLACEHOLDER_USER_ID)
        except NoActiveSessionError as exc:
            raise HTTPException(
                404,
                detail="No active setup wizard. Start one at POST /api/v1/wizard/start",
            ) from exc


@router.post("/restart", response_model=WizardStatusResponse)
async def restart_wizard(
    body: StartWizardRequest,
    session: Session = Depends(get_session),
) -> WizardStatusResponse:
    async with wizard_service(session) as service:
        return await service.restart_wizard(PLACEHOLDER_USER_ID, body.path)


@router.post(
    "/complete",
    response_model=WizardCompleteResponse,
)
async def complete_wizard(
    session: Session = Depends(get_session),
) -> WizardCompleteResponse:
    async with wizard_service(session) as service:
        try:
            return await service.complete_wizard(PLACEHOLDER_USER_ID)
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc


# --- Cancel ---


@router.post("/cancel", status_code=204)
async def cancel_wizard(
    session: Session = Depends(get_session),
) -> Response:
    async with wizard_service(session) as service:
        try:
            await service.cancel_wizard(PLACEHOLDER_USER_ID)
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc
        except WizardNotCancellableError as exc:
            raise HTTPException(
                409,
                detail=str(exc),
            ) from exc
    return Response(status_code=204)


# --- Step 2: Account Connection ---


@router.get("/server-ip", response_model=ServerIPResponse)
async def get_server_ip(
    session: Session = Depends(get_session),
) -> ServerIPResponse:
    async with wizard_service(session) as service:
        return await service.get_server_ip()


@router.post(
    "/connect-account",
    response_model=AccountConnectionResponse,
)
async def connect_account(
    body: ConnectAccountRequest,
    session: Session = Depends(get_session),
) -> AccountConnectionResponse:
    if not body.api_username or not body.api_password:
        raise HTTPException(
            400,
            detail="VoIP.ms email and API password are required",
        )
    async with wizard_service(session) as service:
        try:
            return await service.connect_account(
                PLACEHOLDER_USER_ID,
                body.api_username,
                body.api_password,
            )
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc


@router.post(
    "/connect-account/continue",
    response_model=WizardStatusResponse,
)
async def continue_account_step(
    session: Session = Depends(get_session),
) -> WizardStatusResponse:
    async with wizard_service(session) as service:
        try:
            return await service.continue_account_step(PLACEHOLDER_USER_ID)
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc
        except AccountNotConnectedError as exc:
            raise HTTPException(401, detail=str(exc)) from exc


# --- Step 3: Hardware Guide ---


@router.post(
    "/hardware-complete",
    response_model=WizardStatusResponse,
)
async def hardware_complete(
    session: Session = Depends(get_session),
) -> WizardStatusResponse:
    async with wizard_service(session) as service:
        try:
            return await service.mark_step_complete(
                PLACEHOLDER_USER_ID,
                WizardStep.HARDWARE_GUIDE,
            )
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc


# --- Step 4: DID Purchase ---


@router.get("/locations", response_model=LocationsResponse)
async def get_locations(
    country: str = Query(pattern=r"^(US|CA)$"),
    session: Session = Depends(get_session),
) -> LocationsResponse:
    async with wizard_service(session) as service:
        try:
            return await service.get_locations(PLACEHOLDER_USER_ID, country)
        except AccountNotConnectedError as exc:
            raise HTTPException(401, detail=str(exc)) from exc


@router.get(
    "/rate-centers",
    response_model=RateCentersResponse,
)
async def get_rate_centers(
    country: str = Query(pattern=r"^(US|CA)$"),
    location: str = Query(min_length=1),
    session: Session = Depends(get_session),
) -> RateCentersResponse:
    async with wizard_service(session) as service:
        try:
            return await service.get_rate_centers(
                PLACEHOLDER_USER_ID, country, location
            )
        except AccountNotConnectedError as exc:
            raise HTTPException(401, detail=str(exc)) from exc


@router.get(
    "/available-numbers",
    response_model=AvailableNumbersResponse,
)
async def get_available_numbers(
    country: str = Query(pattern=r"^(US|CA)$"),
    location: str = Query(min_length=1),
    rate_center: str = Query(min_length=1),
    session: Session = Depends(get_session),
) -> AvailableNumbersResponse:
    async with wizard_service(session) as service:
        try:
            return await service.get_available_numbers(
                PLACEHOLDER_USER_ID,
                country,
                location,
                rate_center,
            )
        except AccountNotConnectedError as exc:
            raise HTTPException(401, detail=str(exc)) from exc


@router.post(
    "/purchase-number",
    response_model=PurchaseNumberResponse,
)
async def purchase_number(
    body: PurchaseNumberRequest,
    session: Session = Depends(get_session),
) -> PurchaseNumberResponse:
    async with wizard_service(session) as service:
        try:
            return await service.purchase_number(
                PLACEHOLDER_USER_ID,
                body.did,
                body.billing_type,
                body.friendly_name,
            )
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc
        except InsufficientBalanceError as exc:
            raise HTTPException(
                402,
                detail={
                    "message": (
                        f"Insufficient balance. Your balance is ${exc.balance}. "
                        f"You need at least ${exc.required}."
                    ),
                    "balance": exc.balance,
                    "required": exc.required,
                    "portal_url": "https://voip.ms/m/funds.php",
                },
            ) from exc
        except DIDNotAvailableError as exc:
            raise HTTPException(
                409,
                detail=(
                    "That number is no longer available."
                    " Please select a different number."
                ),
            ) from exc


# --- Step 5: Sub-Account ---


@router.get("/servers", response_model=ServersResponse)
async def get_servers(
    session: Session = Depends(get_session),
) -> ServersResponse:
    async with wizard_service(session) as service:
        try:
            return await service.get_servers(PLACEHOLDER_USER_ID)
        except AccountNotConnectedError as exc:
            raise HTTPException(401, detail=str(exc)) from exc


@router.post(
    "/create-sub-account",
    response_model=SubAccountResponse,
)
async def create_sub_account(
    body: CreateSubAccountRequest,
    session: Session = Depends(get_session),
) -> SubAccountResponse:
    async with wizard_service(session) as service:
        try:
            return await service.create_sub_account(
                PLACEHOLDER_USER_ID,
                body.username,
                body.pop_server,
            )
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc


# --- Step 6: ATA Config ---


@router.get("/ata-config", response_model=ATAConfigResponse)
async def get_ata_config(
    session: Session = Depends(get_session),
) -> ATAConfigResponse:
    async with wizard_service(session) as service:
        try:
            return await service.get_ata_config(PLACEHOLDER_USER_ID)
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc


@router.post(
    "/ata-complete",
    response_model=WizardStatusResponse,
)
async def ata_complete(
    session: Session = Depends(get_session),
) -> WizardStatusResponse:
    async with wizard_service(session) as service:
        try:
            return await service.mark_step_complete(
                PLACEHOLDER_USER_ID,
                WizardStep.ATA_CONFIG,
            )
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc


# --- Step 7: E911 ---


@router.get("/e911-address-types", response_model=E911AddressTypesResponse)
async def get_e911_address_types(
    session: Session = Depends(get_session),
) -> E911AddressTypesResponse:
    async with wizard_service(session) as service:
        try:
            return await service.get_e911_address_types(PLACEHOLDER_USER_ID)
        except AccountNotConnectedError as exc:
            raise HTTPException(401, detail=str(exc)) from exc


@router.post(
    "/configure-e911",
    response_model=E911ConfigResponse,
)
async def configure_e911(
    body: ConfigureE911Request,
    session: Session = Depends(get_session),
) -> E911ConfigResponse:
    async with wizard_service(session) as service:
        try:
            return await service.configure_e911(
                PLACEHOLDER_USER_ID,
                body,
            )
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc
        except E911ProvisioningError as exc:
            raise HTTPException(
                502,
                detail=str(exc),
            ) from exc


@router.post(
    "/skip-e911",
    response_model=WizardStatusResponse,
)
async def skip_e911(
    body: SkipE911Request,
    session: Session = Depends(get_session),
) -> WizardStatusResponse:
    if not body.acknowledged:
        raise HTTPException(
            400,
            detail="You must acknowledge the safety warning to skip E911 configuration",
        )
    async with wizard_service(session) as service:
        try:
            return await service.skip_e911(PLACEHOLDER_USER_ID)
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc


# --- Step 8: Test Call ---


@router.get(
    "/registration-status",
    response_model=RegistrationStatusResponse,
)
async def get_registration_status(
    session: Session = Depends(get_session),
) -> RegistrationStatusResponse:
    async with wizard_service(session) as service:
        try:
            return await service.get_registration_status(PLACEHOLDER_USER_ID)
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc
