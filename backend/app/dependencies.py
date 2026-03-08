import uuid

import jwt as pyjwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlmodel import Session

from app.clients.voipms import VoipMsClient
from app.encryption import decrypt
from app.jwt import decode_access_token
from app.models.wizard import AccountNotConnectedError
from app.repositories.voipms_account import VoipmsAccountRepository

security = HTTPBearer()


def get_current_user_id(
    credentials: HTTPAuthorizationCredentials = Depends(security),  # noqa: B008
) -> uuid.UUID:
    """Extract user_id from JWT. Replaces the old PLACEHOLDER_USER_ID."""
    try:
        payload = decode_access_token(credentials.credentials)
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
            headers={"WWW-Authenticate": "Bearer"},
        ) from None


def get_voipms_client(session: Session, user_id: uuid.UUID) -> VoipMsClient:
    """Build a VoipMsClient from the user's stored DB credentials."""
    repo = VoipmsAccountRepository(session)
    account = repo.get_by_user(user_id)
    if account is None:
        raise AccountNotConnectedError()
    password = decrypt(account.encrypted_api_password)
    return VoipMsClient(account.api_username, password)
