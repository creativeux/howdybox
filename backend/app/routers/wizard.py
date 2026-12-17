import logging
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.engine import Connection, Engine
from sqlmodel import Session
from starlette.responses import Response

from app.db import get_session
from app.dependencies import (
    get_current_account_id,
    get_current_user_id,
    open_wizard_service,
)
from app.line_credentials import (
    refuse_if_withheld,
    visible_completion,
    visible_registration,
    visible_sub_account,
)
from app.models.wizard import (
    AccountConnectionResponse,
    AccountNotConnectedError,
    ATAConfigResponse,
    AvailableNumbersResponse,
    CallerIdUnconfirmedError,
    ConfigureE911Request,
    ConnectAccountRequest,
    CreateSubAccountRequest,
    DIDNotAvailableError,
    E911AddressTypesResponse,
    E911ConfigResponse,
    E911NotActivatableError,
    E911ProvisioningError,
    E911SaveUnconfirmedError,
    InsufficientBalanceError,
    InvalidCredentialsError,
    IpNotWhitelistedError,
    LocationsResponse,
    NoActiveSessionError,
    NumberOrderResponse,
    NumberOrderState,
    PurchaseNumberRequest,
    PurchaseNumberResponse,
    RateCentersResponse,
    RegistrationStatusResponse,
    ServerIPResponse,
    ServersResponse,
    SkipE911Request,
    StartWizardRequest,
    SubAccountResponse,
    SubAccountUsernameTakenError,
    WizardCompleteResponse,
    WizardNotCancellableError,
    WizardStateError,
    WizardStatusResponse,
    WizardStep,
)
from app.repositories.protocols import ProviderLookupError
from app.services.provisioning import BYO_CREDENTIALS_SLUG, active_strategy
from app.services.wizard import WizardService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/wizard")


@asynccontextmanager
async def _wizard_service(
    session: Session,
) -> AsyncGenerator[WizardService, None]:
    # Internal to this router: the public composition
    # (``app.dependencies.open_wizard_service``) plus this router's HTTP mapping
    # of the wizard's provider errors.
    async with open_wizard_service(session) as service:
        try:
            yield service
        except InvalidCredentialsError as exc:
            raise HTTPException(
                401,
                detail=(
                    "Invalid credentials. Check your VoIP.ms API password "
                    "(this is separate from your portal login password)."
                ),
            ) from exc
        except IpNotWhitelistedError as exc:
            raise HTTPException(
                502,
                detail="Your server's IP address is not whitelisted in VoIP.ms.",
            ) from exc
        except E911NotActivatableError as exc:
            raise HTTPException(422, detail="E911 could not be activated.") from exc
        except ProviderLookupError as exc:
            if exc.kind == "timeout":
                raise HTTPException(
                    504,
                    detail="VoIP.ms request timed out. Please try again.",
                ) from exc
            if exc.kind == "unreachable":
                logger.error(
                    "VoIP.ms connection failure in wizard (%s)", exc.detail or exc.kind
                )
                raise HTTPException(
                    502,
                    detail="Unable to reach VoIP.ms. Please try again later.",
                ) from exc
            logger.error("VoIP.ms API error in wizard (%s)", exc.detail or exc.kind)
            raise HTTPException(  # upstream
                502,
                detail="A VoIP.ms error occurred. Please try again.",
            ) from exc
        except SubAccountUsernameTakenError as exc:
            # All retry attempts collided on a taken username (matches the prior
            # generic 502 for an exhausted retry).
            logger.error("Sub-account username collisions exhausted")
            raise HTTPException(
                502,
                detail="A VoIP.ms error occurred. Please try again.",
            ) from exc
        except WizardStateError as exc:
            raise HTTPException(409, detail=str(exc)) from exc


def _save_caller_id_later(
    background_tasks: BackgroundTasks,
    session: Session,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
    *,
    check_first: bool = True,
) -> None:
    """Save the caller ID once this request is answered, if that is still to
    be done. The request's own session is closed now: it would otherwise hold
    its connection until the task ends, which can take minutes."""
    bind = session.get_bind()
    session.close()
    background_tasks.add_task(
        _save_caller_id_detached, bind, user_id, account_id, check_first
    )


async def _save_caller_id_detached(
    bind: Engine | Connection,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
    check_first: bool,
) -> None:
    """``save_caller_id`` in its own database session. Never raises: the next
    step tries again, and finishing setup needs it done."""
    try:
        with Session(bind) as session:
            async with open_wizard_service(session) as service:
                await service.save_caller_id(
                    user_id, account_id, check_first=check_first
                )
    except Exception as exc:  # a background task has no caller to raise to
        logger.warning(
            "Caller ID not saved yet (%s); the next setup step tries again",
            type(exc).__name__,
        )


def _require_manual_credentials() -> None:
    """The connect-account endpoints are the ``byo_credentials`` strategy's
    surface; under any other strategy they do not exist (409)."""
    if active_strategy().slug != BYO_CREDENTIALS_SLUG:
        raise HTTPException(
            409, detail="This deployment does not use manual credentials"
        )


# --- Wizard Lifecycle ---


@router.post("/start", response_model=WizardStatusResponse)
async def start_wizard(
    body: StartWizardRequest,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> WizardStatusResponse:
    async with _wizard_service(session) as service:
        return await service.start_wizard(user_id, account_id, body.path)


@router.get("/status", response_model=WizardStatusResponse)
async def get_status(
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> WizardStatusResponse:
    async with _wizard_service(session) as service:
        try:
            return await service.get_status(user_id, account_id)
        except NoActiveSessionError as exc:
            raise HTTPException(
                404,
                detail="No active setup wizard. Start one at POST /api/v1/wizard/start",
            ) from exc


@router.post("/restart", response_model=WizardStatusResponse)
async def restart_wizard(
    body: StartWizardRequest,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> WizardStatusResponse:
    async with _wizard_service(session) as service:
        return await service.restart_wizard(user_id, account_id, body.path)


@router.post(
    "/complete",
    response_model=WizardCompleteResponse,
)
async def complete_wizard(
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> WizardCompleteResponse:
    async with _wizard_service(session) as service:
        try:
            return visible_completion(
                await service.complete_wizard(user_id, account_id)
            )
        except CallerIdUnconfirmedError as exc:
            raise HTTPException(502, detail=str(exc)) from exc
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc


# --- Cancel ---


@router.post("/cancel", status_code=204)
async def cancel_wizard(
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> Response:
    async with _wizard_service(session) as service:
        try:
            await service.cancel_wizard(user_id, account_id)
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
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> ServerIPResponse:
    async with _wizard_service(session) as service:
        return await service.get_server_ip()


@router.post(
    "/connect-account",
    response_model=AccountConnectionResponse,
)
async def connect_account(
    body: ConnectAccountRequest,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> AccountConnectionResponse:
    _require_manual_credentials()
    if not body.api_username or not body.api_password:
        raise HTTPException(
            400,
            detail="VoIP.ms email and API password are required",
        )
    async with _wizard_service(session) as service:
        try:
            return await service.connect_account(
                user_id,
                account_id,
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
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> WizardStatusResponse:
    _require_manual_credentials()
    async with _wizard_service(session) as service:
        try:
            return await service.continue_account_step(user_id, account_id)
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
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> WizardStatusResponse:
    async with _wizard_service(session) as service:
        try:
            return await service.mark_step_complete(
                user_id,
                account_id,
                WizardStep.HARDWARE_GUIDE,
            )
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc


# --- Step 4: DID Purchase ---


@router.get("/locations", response_model=LocationsResponse)
async def get_locations(
    country: str = Query(pattern=r"^(US|CA)$"),
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> LocationsResponse:
    async with _wizard_service(session) as service:
        try:
            return await service.get_locations(account_id, country)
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
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> RateCentersResponse:
    async with _wizard_service(session) as service:
        try:
            return await service.get_rate_centers(account_id, country, location)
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
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> AvailableNumbersResponse:
    async with _wizard_service(session) as service:
        try:
            return await service.get_available_numbers(
                account_id,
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
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> PurchaseNumberResponse:
    async with _wizard_service(session) as service:
        try:
            bought = await service.purchase_number(
                user_id,
                account_id,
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
    _save_caller_id_later(
        background_tasks, session, user_id, account_id, check_first=False
    )
    return bought


@router.post("/confirm-number-order", response_model=NumberOrderResponse)
async def confirm_number_order(
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> NumberOrderResponse:
    """Look for the number of an order whose answer never came, and record it
    if it was bought. Orders nothing, so a client may repeat it."""
    async with _wizard_service(session) as service:
        try:
            state = await service.confirm_number_order(user_id, account_id)
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc
        except DIDNotAvailableError:
            state = NumberOrderState.NONE  # the number is someone else's
    if state == NumberOrderState.BOUGHT:
        _save_caller_id_later(
            background_tasks, session, user_id, account_id, check_first=False
        )
    return NumberOrderResponse(state=state)


# --- Step 5: Sub-Account ---


@router.get("/servers", response_model=ServersResponse)
async def get_servers(
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ServersResponse:
    async with _wizard_service(session) as service:
        try:
            return await service.get_servers(account_id)
        except AccountNotConnectedError as exc:
            raise HTTPException(401, detail=str(exc)) from exc


@router.post(
    "/create-sub-account",
    response_model=SubAccountResponse,
)
async def create_sub_account(
    body: CreateSubAccountRequest,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> SubAccountResponse:
    async with _wizard_service(session) as service:
        try:
            return visible_sub_account(
                await service.create_sub_account(
                    user_id,
                    account_id,
                    body.username,
                    body.pop_server,
                    friendly_name=body.friendly_name,
                )
            )
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc


# --- Step 6: ATA Config ---


@router.get("/ata-config", response_model=ATAConfigResponse)
async def get_ata_config(
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ATAConfigResponse:
    refuse_if_withheld()
    async with _wizard_service(session) as service:
        try:
            return await service.get_ata_config(user_id, account_id)
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc


@router.post(
    "/ata-complete",
    response_model=WizardStatusResponse,
)
async def ata_complete(
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> WizardStatusResponse:
    async with _wizard_service(session) as service:
        try:
            answer = await service.mark_step_complete(
                user_id,
                account_id,
                WizardStep.ATA_CONFIG,
            )
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc
    _save_caller_id_later(background_tasks, session, user_id, account_id)
    return answer


# --- Step 7: E911 ---


@router.get("/e911-address-types", response_model=E911AddressTypesResponse)
async def get_e911_address_types(
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> E911AddressTypesResponse:
    async with _wizard_service(session) as service:
        try:
            return await service.get_e911_address_types(account_id)
        except AccountNotConnectedError as exc:
            raise HTTPException(401, detail=str(exc)) from exc


@router.post(
    "/configure-e911",
    response_model=E911ConfigResponse,
)
async def configure_e911(
    body: ConfigureE911Request,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> E911ConfigResponse:
    async with _wizard_service(session) as service:
        try:
            answer = await service.configure_e911(
                user_id,
                account_id,
                body,
            )
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc
        except E911SaveUnconfirmedError as exc:
            # 504, as in Settings: "we do not know whether it saved", which
            # the person can safely answer by trying again.
            raise HTTPException(
                504,
                detail="We couldn't confirm whether the address was saved. "
                "Try again: it won't be charged twice.",
            ) from exc
        except E911ProvisioningError as exc:
            raise HTTPException(
                502,
                detail="The address checked out but couldn't be saved. "
                "Please try again.",
            ) from exc
    _save_caller_id_later(background_tasks, session, user_id, account_id)
    return answer


@router.post(
    "/skip-e911",
    response_model=WizardStatusResponse,
)
async def skip_e911(
    body: SkipE911Request,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> WizardStatusResponse:
    if not body.acknowledged:
        raise HTTPException(
            400,
            detail="You must acknowledge the safety warning to skip E911 configuration",
        )
    async with _wizard_service(session) as service:
        try:
            answer = await service.skip_e911(user_id, account_id)
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc
    _save_caller_id_later(background_tasks, session, user_id, account_id)
    return answer


# --- Step 8: Test Call ---


@router.get(
    "/registration-status",
    response_model=RegistrationStatusResponse,
)
async def get_registration_status(
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> RegistrationStatusResponse:
    async with _wizard_service(session) as service:
        try:
            return visible_registration(
                await service.get_registration_status(user_id, account_id)
            )
        except NoActiveSessionError as exc:
            raise HTTPException(404, detail="No active setup wizard") from exc
