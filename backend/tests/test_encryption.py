import pytest
from cryptography.fernet import Fernet

from app.encryption import _get_fernet, decrypt, encrypt


@pytest.fixture(autouse=True)
def _set_encryption_key(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("ENCRYPTION_KEY", key)
    from app.config import Settings

    monkeypatch.setattr("app.encryption.settings", Settings())
    _get_fernet.cache_clear()


def test_encrypt_decrypt_roundtrip():
    plaintext = "MySecretPassword123!"
    ciphertext = encrypt(plaintext)
    assert ciphertext != plaintext
    assert decrypt(ciphertext) == plaintext


def test_different_plaintexts_produce_different_ciphertexts():
    a = encrypt("password_a")
    b = encrypt("password_b")
    assert a != b


def test_empty_string():
    ciphertext = encrypt("")
    assert decrypt(ciphertext) == ""


def test_invalid_key_raises(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("ENCRYPTION_KEY", "not-a-valid-fernet-key")
    monkeypatch.setattr("app.encryption.settings", Settings())
    _get_fernet.cache_clear()

    with pytest.raises((ValueError, Exception)):
        encrypt("test")
