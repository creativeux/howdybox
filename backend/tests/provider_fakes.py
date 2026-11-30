"""Test helpers for WS8a provider wiring.

Routers obtain provider access through ``app.dependencies.get_provider``. Router
suites that used to patch ``get_voipms_client`` patch ``get_provider`` with
``patch_get_provider`` instead: it returns a real ``VoipMsBoundProvider`` over a
mock client, so repositories are built exactly as in production and the
client's ``close`` is observable.

``patch_get_provider`` does **not** reproduce ``get_provider``'s ownership
hard-fail (``PhoneNotOwnedError`` for an unowned DID): router suites mock the
service layer and a ``MagicMock`` session has no phone rows. Ownership is
covered against the real ``get_provider`` in ``test_tenancy_isolation.py``,
``test_provider_adapter.py`` and ``test_shared_tenancy_isolation.py``. The
bound row does belong to the requested account, as the real one does.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

from sqlmodel import Session

from app.models.provider import Provider, ProviderAccount
from app.providers.base import BoundProvider
from app.repositories.voipms.adapter import VoipMsBoundProvider
from app.repositories.voipms.scope import VoipMsAccess


def fake_provider_account(
    provider_account_id: uuid.UUID | None = None,
    account_id: uuid.UUID | None = None,
) -> ProviderAccount:
    return ProviderAccount(
        id=provider_account_id or uuid.uuid4(),
        account_id=account_id or uuid.uuid4(),
        provider=Provider.VOIPMS,
        encrypted_credentials="",
    )


def bound_provider(
    client: object | None = None,
    session: Session | None = None,
    *,
    provider_account_id: uuid.UUID | None = None,
    account_id: uuid.UUID | None = None,
) -> VoipMsBoundProvider:
    return VoipMsBoundProvider(
        session if session is not None else MagicMock(spec=Session),
        fake_provider_account(provider_account_id, account_id),
        VoipMsAccess(client if client is not None else AsyncMock()),  # type: ignore[arg-type]
    )


@contextmanager
def patch_get_provider(
    target: str,
    client: object | None = None,
    *,
    provider_account_id: uuid.UUID | None = None,
) -> Iterator[MagicMock]:
    """Patch ``<router module>.get_provider`` to bind a mock client.

    Yields the patch mock; each call returns a fresh ``VoipMsBoundProvider``
    over ``client`` (one shared ``AsyncMock`` if not given).
    """
    shared = client if client is not None else AsyncMock()

    def _bind(
        session: Session, account_id: uuid.UUID, did: str | None = None
    ) -> BoundProvider:
        return bound_provider(
            shared,
            session,
            provider_account_id=provider_account_id,
            account_id=account_id,
        )

    with patch(target, side_effect=_bind) as mock:
        yield mock
