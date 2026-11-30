import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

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
from app.repositories.protocols import WizardProviderRepository
from app.repositories.provider_account import ProviderAccountRepository
from app.services.provisioning import active_strategy
from app.services.wizard import WizardService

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
    adapter binds the row under the deployment's provider tenancy (the active
    provisioning strategy's): under ``SHARED`` tenancy it confines access to
    the household's slice of the provider account or raises
    ``ProviderAccessUnavailableError`` (WS6). Callers never see that scope.
    The caller closes the returned ``BoundProvider`` (once) when done.
    """
    tenancy = active_strategy().provider_tenancy
    provider_accounts = ProviderAccountRepository(session)
    if did:
        phone = PhoneRepository(session).get_by_did(did, account_id)
        if phone is None:
            logger.debug("Phone ownership check failed for DID %s", did)
            raise PhoneNotOwnedError(did)
        if phone.provider_account_id:
            pa = provider_accounts.get_by_id(phone.provider_account_id)
            if pa is not None:
                return get_adapter(pa.provider).bind(session, pa, tenancy=tenancy)
    pa = provider_accounts.get(account_id, settings.provider)
    if pa is None:
        raise AccountNotConnectedError()
    return get_adapter(pa.provider).bind(session, pa, tenancy=tenancy)


def require_owned_sub_account(
    session: Session,
    sub_account: str,
    account_id: uuid.UUID,
) -> None:
    """Own-check a request-supplied provider sub-account before any provider call.

    The value must match the ``sub_account_name`` (the line name, never the
    numeric id) of a ``phone`` row owned by ``account_id``; otherwise
    ``PhoneNotOwnedError`` (→ the same 404 as an unowned DID). See
    ``product-knowledge/standards/extension-architecture.md``.
    """
    if PhoneRepository(session).get_by_sub_account(sub_account, account_id) is None:
        logger.debug("Sub-account ownership check failed for %s", sub_account)
        raise PhoneNotOwnedError(sub_account)


@asynccontextmanager
async def open_wizard_service(session: Session) -> AsyncIterator[WizardService]:
    """A ``WizardService`` for one request, with its provider access closed after.

    The public way to obtain the wizard service outside core's wizard router —
    e.g. a provisioning strategy's own endpoint calling
    ``complete_account_connection``. Composition only: the deployment's adapter
    (``Settings.provider``), the active provisioning strategy, and one
    ``BoundProvider`` built lazily from the account's row on first provider use
    (most steps never reach the provider) and closed once on exit.

    No HTTP mapping happens here: the service's domain errors propagate
    unchanged (provider-neutral types such as ``NoActiveSessionError``,
    ``InvalidCredentialsError``, ``ProviderLookupError``; app-level handlers
    already map ``ProviderAccountNotOwnedError`` → 404,
    ``ProviderAccessUnavailableError`` → 503,
    ``PurchaseNotAuthorizedError`` → 402). The caller maps the rest.
    """
    bound: list[BoundProvider] = []

    def provisioning(account_id: uuid.UUID) -> WizardProviderRepository:
        if not bound:
            bound.append(get_provider(session, account_id))
        return bound[0].provisioning()

    service = WizardService(
        session,
        provider_factory=provisioning,
        adapter=get_adapter(settings.provider),
    )
    try:
        yield service
    finally:
        await service.close()
        for provider in bound:
            await provider.close()
