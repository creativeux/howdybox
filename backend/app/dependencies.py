import logging
import uuid

import jwt as pyjwt
from fastapi import Depends, HTTPException, status
from sqlmodel import Session, select
from starlette.requests import Request

from app.config import settings
from app.db import get_session
from app.jwt import decode_access_token
from app.models.account import AccountMembership
from app.models.wizard import AccountNotConnectedError, PhoneNotOwnedError
from app.providers.base import BoundProvider
from app.providers.registry import get_adapter
from app.repositories.phone import PhoneRepository
from app.repositories.provider_account import ProviderAccountRepository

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


def get_provider(
    session: Session,
    account_id: uuid.UUID,
    did: str | None = None,
) -> BoundProvider:
    """The single place a ``provider_account`` row becomes provider access.

    With a ``did``: the account must own it — ``PhoneNotOwnedError`` (→ 404)
    otherwise, before any provider client exists. There is no fallback for
    unowned DIDs: under shared provider tenancy the provider would happily act
    on another household's number. The phone's own provider account is used;
    owned legacy phones without that link use the account-level row.

    Without a ``did`` (or with an empty one): the account's row for
    ``Settings.provider``; ``AccountNotConnectedError`` (→ 403) if none.

    The row's ``provider`` slug selects the adapter; an unregistered slug
    raises ``ProviderAccessUnavailableError`` (→ 503), never a default. The
    caller closes the returned ``BoundProvider`` (once) when done.
    """
    provider_accounts = ProviderAccountRepository(session)
    if did:
        phone = PhoneRepository(session).get_by_did(did, account_id)
        if phone is None:
            logger.debug("Phone ownership check failed for DID %s", did)
            raise PhoneNotOwnedError(did)
        if phone.provider_account_id:
            pa = provider_accounts.get_by_id(phone.provider_account_id)
            if pa is not None:
                return get_adapter(pa.provider).bind(session, pa)
    pa = provider_accounts.get(account_id, settings.provider)
    if pa is None:
        raise AccountNotConnectedError()
    return get_adapter(pa.provider).bind(session, pa)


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
