import uuid

from sqlmodel import Session

from app.clients.voipms import VoipMsClient
from app.encryption import decrypt
from app.models.wizard import AccountNotConnectedError
from app.repositories.voipms_account import VoipmsAccountRepository

# Placeholder user_id until auth is implemented (CD-001, CD-008)
PLACEHOLDER_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


def get_voipms_client(session: Session, user_id: uuid.UUID) -> VoipMsClient:
    """Build a VoipMsClient from the user's stored DB credentials."""
    repo = VoipmsAccountRepository(session)
    account = repo.get_by_user(user_id)
    if account is None:
        raise AccountNotConnectedError()
    password = decrypt(account.encrypted_api_password)
    return VoipMsClient(account.api_username, password)
