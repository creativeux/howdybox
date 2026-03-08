import uuid

import jwt as pyjwt
from fastapi import HTTPException, status
from sqlmodel import Session
from starlette.requests import Request

from app.clients.voipms import VoipMsClient
from app.encryption import decrypt
from app.jwt import decode_access_token
from app.models.wizard import AccountNotConnectedError
from app.repositories.voipms_account import VoipmsAccountRepository


def get_current_user_id(request: Request) -> uuid.UUID:
    """Extract user_id from JWT stored in httpOnly cookie."""
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    try:
        payload = decode_access_token(token)
        return uuid.UUID(payload["sub"])
    except (
        pyjwt.ExpiredSignatureError,
        pyjwt.InvalidTokenError,
        KeyError,
        ValueError,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from None


def get_voipms_client(session: Session, user_id: uuid.UUID) -> VoipMsClient:
    """Build a VoipMsClient from the user's stored DB credentials."""
    repo = VoipmsAccountRepository(session)
    account = repo.get_by_user(user_id)
    if account is None:
        raise AccountNotConnectedError()
    password = decrypt(account.encrypted_api_password)
    return VoipMsClient(account.api_username, password)
