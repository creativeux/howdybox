from cryptography.fernet import Fernet

from app.config import settings


def encrypt(plaintext: str) -> str:
    """Encrypt a string using Fernet symmetric encryption."""
    f = Fernet(settings.encryption_key.encode())
    return f.encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    """Decrypt a Fernet-encrypted string."""
    f = Fernet(settings.encryption_key.encode())
    return f.decrypt(ciphertext.encode()).decode()
