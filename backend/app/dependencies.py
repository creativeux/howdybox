import uuid

import jwt as pyjwt
from fastapi import Depends, HTTPException, status
from sqlmodel import Session, select
from starlette.requests import Request

from app.clients.voipms import VoipMsClient
from app.db import get_session
from app.encryption import decrypt
from app.jwt import decode_access_token
from app.models.account import AccountMembership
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


def get_current_account_id(
    user_id: uuid.UUID = Depends(get_current_user_id),  # noqa: B008
    session: Session = Depends(get_session),  # noqa: B008
) -> uuid.UUID:
    """Resolve the authenticated user's account_id from their membership."""
    stmt = select(AccountMembership).where(AccountMembership.user_id == user_id)
    membership = session.exec(stmt).first()
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not a member of any account",
        )
    return membership.account_id


def get_voipms_client(session: Session, account_id: uuid.UUID) -> VoipMsClient:
    """Build a VoipMsClient from the account's stored DB credentials."""
    repo = VoipmsAccountRepository(session)
    account = repo.get_by_account(account_id)
    if account is None:
        raise AccountNotConnectedError()
    password = decrypt(account.encrypted_api_password)
    return VoipMsClient(account.api_username, password)
