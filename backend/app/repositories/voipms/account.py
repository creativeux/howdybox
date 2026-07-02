"""VoIP.ms account credentials — DB persistence (not a client-owning translator).

Lives under ``repositories/voipms/`` because it is VoIP.ms-specific (it stores
VoIP.ms API credentials), but unlike the translators here it owns a DB ``Session``,
not a ``VoipMsClient``, and implements no provider ABC.
"""

import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.models.wizard import VoipmsAccount


class VoipmsAccountRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_by_account(self, account_id: uuid.UUID) -> VoipmsAccount | None:
        stmt = select(VoipmsAccount).where(VoipmsAccount.account_id == account_id)
        return self._session.exec(stmt).first()

    def create(
        self,
        account_id: uuid.UUID,
        api_username: str,
        encrypted_password: str,
    ) -> VoipmsAccount:
        account = VoipmsAccount(
            account_id=account_id,
            api_username=api_username,
            encrypted_api_password=encrypted_password,
        )
        self._session.add(account)
        self._session.flush()
        return account

    def update_credentials(
        self,
        account_id: uuid.UUID,
        api_username: str,
        encrypted_password: str,
    ) -> VoipmsAccount:
        account = self.get_by_account(account_id)
        if account is None:
            msg = f"No VoIP.ms account for account {account_id}"
            raise ValueError(msg)
        account.api_username = api_username
        account.encrypted_api_password = encrypted_password
        account.updated_at = datetime.now(UTC)
        self._session.add(account)
        self._session.flush()
        return account
