"""A phone's own settings: its name and what its adapter needs."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlmodel import Session

from app.db import get_session
from app.dependencies import get_current_account_id, get_provider
from app.models.wizard import (
    ATAConfigResponse,
    ConfigureE911Request,
    E911AddressRejectedError,
    E911ProvisioningError,
    E911StatusResponse,
    PhoneSettingsNotAvailableError,
    RenamePhoneRequest,
)
from app.repositories.protocols import ProviderLookupError
from app.services.e911 import E911Service
from app.services.phones import PhoneSettingsService

router = APIRouter(prefix="/api/v1/phones/{did}", tags=["phones"])

_DID = Path(pattern=r"^\d{10,15}$")


@router.patch("", status_code=204)
def rename_phone(
    body: RenamePhoneRequest,
    did: str = _DID,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> None:
    PhoneSettingsService(session, account_id).rename(did, body.friendly_name)


@router.get("/adapter-settings", response_model=ATAConfigResponse)
def get_adapter_settings(
    response: Response,
    did: str = _DID,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> ATAConfigResponse:
    # A credential: no browser or proxy cache may keep it.
    response.headers["Cache-Control"] = "no-store"
    try:
        return PhoneSettingsService(session, account_id).adapter_settings(did)
    except PhoneSettingsNotAvailableError as exc:
        raise HTTPException(
            404, detail="No adapter settings are stored for this phone."
        ) from exc


@router.get("/e911", response_model=E911StatusResponse)
async def get_e911(
    did: str = _DID,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> E911StatusResponse:
    """Whether the phone has a 911 address, and the address if so."""
    provider = get_provider(session, account_id, did)
    service = E911Service(session, account_id, provider.provisioning())
    try:
        return await service.get(did)
    except ProviderLookupError as exc:
        # Provider detail is in the logs; the response stays generic.
        raise HTTPException(
            502, detail="Unable to reach phone service. Please try again later."
        ) from exc
    finally:
        await provider.close()


@router.put("/e911", response_model=E911StatusResponse)
async def set_e911(
    body: ConfigureE911Request,
    did: str = _DID,
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> E911StatusResponse:
    """Set or replace the phone's 911 address."""
    provider = get_provider(session, account_id, did)
    service = E911Service(session, account_id, provider.provisioning())
    try:
        return await service.set(did, body)
    except E911AddressRejectedError as exc:
        raise HTTPException(
            422,
            detail="That address wasn't accepted as a 911 location. "
            "Check it and try again.",
        ) from exc
    except E911ProvisioningError as exc:
        raise HTTPException(
            502,
            detail="The address checked out but couldn't be saved. Please try again.",
        ) from exc
    except ProviderLookupError as exc:
        raise HTTPException(
            502, detail="Unable to reach phone service. Please try again later."
        ) from exc
    finally:
        await provider.close()
