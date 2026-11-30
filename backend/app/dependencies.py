import logging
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
from app.models.wizard import AccountNotConnectedError, PhoneNotOwnedError
from app.repositories.phone import PhoneRepository
from app.repositories.provider_account import ProviderAccountRepository
from app.repositories.voipms.credentials import VoipMsCredentials

logger = logging.getLogger(__name__)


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


def get_voipms_provider_account_id(
    session: Session, account_id: uuid.UUID
) -> uuid.UUID:
    """Id of the provider account ``get_voipms_client`` builds its client from."""
    pa = ProviderAccountRepository(session).get(account_id, Provider.VOIPMS)
    if pa is None:
        raise AccountNotConnectedError()
    return pa.id


def get_voipms_client_for_phone(
    session: Session,
    did: str,
    account_id: uuid.UUID,
) -> VoipMsClient:
    """Build a VoipMsClient for a phone the account owns.

    Raises ``PhoneNotOwnedError`` (→ 404) when ``did`` has no ``phone`` row for
    ``account_id``. There is no fallback for unowned DIDs: under shared provider
    tenancy the provider would happily act on another household's number.
    """
    phone = PhoneRepository(session).get_by_did(did, account_id)
    if phone is None:
        logger.debug("Phone ownership check failed for DID %s", did)
        raise PhoneNotOwnedError(did)
    if phone.provider_account_id:
        pa = ProviderAccountRepository(session).get_by_id(phone.provider_account_id)
        if pa is not None:
            creds = VoipMsCredentials.from_provider_account(pa)
            return VoipMsClient(creds.api_username, creds.api_password)
    # Account-level credentials, for owned legacy phones without the FK.
    return get_voipms_client(session, account_id)


def require_owned_sub_account(
    session: Session,
    sub_account: str,
    account_id: uuid.UUID,
) -> None:
    """Own-check a request-supplied provider sub-account before any provider call.

    The value must match ``sub_account_name`` or ``sub_account_id`` of a
    ``phone`` row owned by ``account_id``; otherwise ``PhoneNotOwnedError``
    (→ the same 404 as an unowned DID). See
    ``product-knowledge/standards/extension-architecture.md``.
    """
    if PhoneRepository(session).get_by_sub_account(sub_account, account_id) is None:
        logger.debug("Sub-account ownership check failed for %s", sub_account)
        raise PhoneNotOwnedError(sub_account)
