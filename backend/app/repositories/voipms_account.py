import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.models.wizard import VoipmsAccount


class VoipmsAccountRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_by_user(self, user_id: uuid.UUID) -> VoipmsAccount | None:
        stmt = select(VoipmsAccount).where(VoipmsAccount.user_id == user_id)
        return self._session.exec(stmt).first()

    def create(
        self,
        user_id: uuid.UUID,
        api_username: str,
        encrypted_password: str,
    ) -> VoipmsAccount:
        account = VoipmsAccount(
            user_id=user_id,
            api_username=api_username,
            encrypted_api_password=encrypted_password,
        )
        self._session.add(account)
        self._session.flush()
        return account

    def update_credentials(
        self,
        user_id: uuid.UUID,
        api_username: str,
        encrypted_password: str,
    ) -> VoipmsAccount:
        account = self.get_by_user(user_id)
        if account is None:
            msg = f"No VoIP.ms account for user {user_id}"
            raise ValueError(msg)
        account.api_username = api_username
        account.encrypted_api_password = encrypted_password
        account.updated_at = datetime.now(UTC)
        self._session.add(account)
        self._session.flush()
        return account
