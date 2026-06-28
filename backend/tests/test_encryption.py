import pytest
from cryptography.fernet import Fernet, InvalidToken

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


def test_tampered_ciphertext_rejected():
    """A modified ciphertext must fail authentication, not decrypt silently."""
    ciphertext = encrypt("MySecretPassword123!")
    # Flip a character mid-token (inside the IV/ciphertext/HMAC body) to
    # simulate tampering. Avoid the trailing base64 padding, where some low
    # bits are discarded on decode and a flip can round-trip unchanged.
    mid = len(ciphertext) // 2
    flipped = "A" if ciphertext[mid] != "A" else "B"
    tampered = ciphertext[:mid] + flipped + ciphertext[mid + 1 :]
    assert tampered != ciphertext

    with pytest.raises(InvalidToken):
        decrypt(tampered)


def test_ciphertext_from_different_key_rejected():
    """Ciphertext encrypted under another key must not decrypt under ours."""
    foreign = Fernet(Fernet.generate_key()).encrypt(b"secret").decode()

    with pytest.raises(InvalidToken):
        decrypt(foreign)


def test_invalid_key_raises(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("ENCRYPTION_KEY", "not-a-valid-fernet-key")
    monkeypatch.setattr("app.encryption.settings", Settings())
    _get_fernet.cache_clear()

    with pytest.raises((ValueError, Exception)):
        encrypt("test")
