"""Generic provider-account credentials repository (DB persistence).

Provider-agnostic: it deals only in the opaque ``encrypted_credentials`` blob and
``provider_native_id``, keyed by ``(account_id, provider)``. Per-provider field
mapping lives in credential value objects (e.g.
``repositories/voipms/credentials.py``). Not a client-owning translator, so it
stays at the top level of ``repositories/``.
"""

import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.models.provider import ProviderAccount


class ProviderAccountRepository:
    def __init__(self, session: Session):
        self._session = session

    def get(self, account_id: uuid.UUID, provider: str) -> ProviderAccount | None:
        """First provider account for the household (households may have more
        than one — no unique constraint, mirroring the legacy behavior)."""
        stmt = select(ProviderAccount).where(
            ProviderAccount.account_id == account_id,
            ProviderAccount.provider == provider,
        )
        return self._session.exec(stmt).first()

    def get_by_id(self, provider_account_id: uuid.UUID) -> ProviderAccount | None:
        return self._session.get(ProviderAccount, provider_account_id)

    def list_by_account(self, account_id: uuid.UUID) -> list[ProviderAccount]:
        stmt = select(ProviderAccount).where(ProviderAccount.account_id == account_id)
        return list(self._session.exec(stmt).all())

    def create(
        self,
        account_id: uuid.UUID,
        provider: str,
        *,
        encrypted_credentials: str,
        provider_native_id: str = "",
    ) -> ProviderAccount:
        pa = ProviderAccount(
            account_id=account_id,
            provider=provider,
            provider_native_id=provider_native_id,
            encrypted_credentials=encrypted_credentials,
        )
        self._session.add(pa)
        self._session.flush()
        return pa

    def update_credentials(
        self,
        account_id: uuid.UUID,
        provider: str,
        encrypted_credentials: str,
    ) -> ProviderAccount:
        pa = self.get(account_id, provider)
        if pa is None:
            msg = f"No {provider} account for account {account_id}"
            raise ValueError(msg)
        pa.encrypted_credentials = encrypted_credentials
        pa.updated_at = datetime.now(UTC)
        self._session.add(pa)
        self._session.flush()
        return pa

    def list_for_account(
        self, account_id: uuid.UUID, provider: str
    ) -> list[ProviderAccount]:
        """Every row for ``(account_id, provider)``, oldest first.

        Use this, not ``get``, when more than one row would be an error: there
        is no unique constraint on the pair, and ``get`` returns an unordered
        ``.first()``."""
        stmt = (
            select(ProviderAccount)
            .where(
                ProviderAccount.account_id == account_id,
                ProviderAccount.provider == provider,
            )
            .order_by(ProviderAccount.created_at, ProviderAccount.id)
        )
        return list(self._session.exec(stmt).all())
