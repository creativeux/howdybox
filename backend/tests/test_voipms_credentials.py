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


def test_delegated_payload_is_byte_identical_across_calls_and_equal_scopes():
    """S5 compares stored payloads byte for byte, so the builder must be
    deterministic: same inputs → same bytes, whatever instance."""
    from app.repositories.voipms.credentials import delegated_credentials_payload
    from app.repositories.voipms.scope import DidFees, VoipMsScope

    def scope() -> VoipMsScope:
        return VoipMsScope(
            client_id="555",
            package_id="1",
            did_fees=DidFees(monthly="1.00", setup="0.00", minute="0.01"),
        )

    first = delegated_credentials_payload("test", scope())
    assert delegated_credentials_payload("test", scope()) == first
    assert delegated_credentials_payload("test", scope()) == first
    s = scope()
    assert delegated_credentials_payload("test", s) == (
        delegated_credentials_payload("test", s)
    )
