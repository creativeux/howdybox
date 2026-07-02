import uuid

import jwt as pyjwt
from fastapi import Depends, HTTPException, status
from sqlmodel import Session, select
from starlette.requests import Request

from app.clients.voipms import VoipMsClient
from app.db import get_session
from app.jwt import decode_access_token
from app.models.account import AccountMembership
from app.models.provider import Provider
from app.models.wizard import AccountNotConnectedError, Phone
from app.repositories.provider_account import ProviderAccountRepository
from app.repositories.voipms.credentials import VoipMsCredentials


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
    """Build a VoipMsClient from the account's stored DB credentials.

    For accounts with multiple VoIP.ms credential sets, returns the first one.
    Use get_voipms_client_for_phone() when you need the client for a specific phone.
    """
    pa = ProviderAccountRepository(session).get(account_id, Provider.VOIPMS)
    if pa is None:
        raise AccountNotConnectedError()
    creds = VoipMsCredentials.from_provider_account(pa)
    return VoipMsClient(creds.api_username, creds.api_password)


def get_voipms_client_for_phone(
    session: Session,
    did: str,
    account_id: uuid.UUID,
) -> VoipMsClient:
    """Build a VoipMsClient from the phone's linked VoIP.ms credentials."""
    phone = session.exec(
        select(Phone).where(Phone.did == did, Phone.account_id == account_id)
    ).first()
    if phone and phone.provider_account_id:
        pa = ProviderAccountRepository(session).get_by_id(phone.provider_account_id)
        if pa is not None:
            creds = VoipMsCredentials.from_provider_account(pa)
            return VoipMsClient(creds.api_username, creds.api_password)
    # Fallback to account-level lookup (legacy phones without FK)
    return get_voipms_client(session, account_id)
