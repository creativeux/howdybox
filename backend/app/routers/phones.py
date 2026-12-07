"""A phone's own settings: its name and what its adapter needs."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlmodel import Session

from app.db import get_session
from app.dependencies import get_current_account_id
from app.models.wizard import (
    ATAConfigResponse,
    PhoneSettingsNotAvailableError,
    RenamePhoneRequest,
)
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
