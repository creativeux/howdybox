"""VoIP.ms credential value object.

Maps between the opaque ``ProviderAccount.encrypted_credentials`` blob and the
VoIP.ms-specific fields. This is the single place VoIP.ms credential field names
live — a second provider adds its own value object; the table and the generic
``ProviderAccountRepository`` never change.
"""

import json
from dataclasses import dataclass

from app.encryption import decrypt, encrypt
from app.models.provider import ProviderAccount


@dataclass(frozen=True)
class VoipMsCredentials:
    api_username: str
    api_password: str

    def to_payload(self) -> str:
        """Serialize to the plaintext JSON that is encrypted for storage."""
        return json.dumps(
            {"api_username": self.api_username, "api_password": self.api_password}
        )

    def to_encrypted(self) -> str:
        """Serialize to a Fernet-encrypted JSON blob for storage."""
        return encrypt(self.to_payload())

    @classmethod
    def from_provider_account(cls, pa: ProviderAccount) -> "VoipMsCredentials":
        """Decrypt + parse a provider account's credentials blob."""
        data = json.loads(decrypt(pa.encrypted_credentials))
        return cls(api_username=data["api_username"], api_password=data["api_password"])
