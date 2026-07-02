import uuid

import pytest
from cryptography.fernet import Fernet

from app.models.provider import Provider, ProviderAccount
from app.repositories.voipms.credentials import VoipMsCredentials


@pytest.fixture(autouse=True)
def _encryption(monkeypatch):
    key = Fernet.generate_key().decode()
    from app.config import Settings

    monkeypatch.setattr(
        "app.encryption.settings", Settings(encryption_key=key, testing=True)
    )
    import app.encryption as enc

    enc._get_fernet.cache_clear()
    yield
    enc._get_fernet.cache_clear()


def test_round_trip():
    creds = VoipMsCredentials(api_username="me@example.com", api_password="s3cr3t!")
    blob = creds.to_encrypted()

    pa = ProviderAccount(
        account_id=uuid.uuid4(),
        provider=Provider.VOIPMS,
        encrypted_credentials=blob,
    )
    restored = VoipMsCredentials.from_provider_account(pa)
    assert restored == creds


def test_blob_is_encrypted_not_plaintext():
    creds = VoipMsCredentials(api_username="me@example.com", api_password="s3cr3t!")
    blob = creds.to_encrypted()
    # The password must not be readable without decryption.
    assert "s3cr3t!" not in blob
    assert "me@example.com" not in blob
