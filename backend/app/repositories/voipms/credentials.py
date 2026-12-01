"""VoIP.ms credential value objects.

Maps between the opaque ``ProviderAccount.encrypted_credentials`` blob and the
VoIP.ms-specific fields. This is the single place VoIP.ms credential field names
live — a second provider adds its own value object; the table and the generic
``ProviderAccountRepository`` never change.

WS6: the blob is a discriminated union on ``kind`` — **no schema migration**:

- ``direct`` — the household's own API username and password (self-host). A
  blob with no ``kind`` (every row written before WS6, and every row the BYO
  connect step still writes) is ``direct``; ``VoipMsCredentials`` keeps
  writing exactly the same kind-less JSON.
- ``delegated`` — **no secret**: the slug of a ``CredentialResolver``
  registered by an extension (``app/providers/credentials.py``), which returns
  the deployment credential, plus the household's ``VoipMsScope``.
"""

import json
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app.encryption import decrypt, encrypt
from app.models.provider import ProviderAccount
from app.providers.base import ProviderAccessUnavailableError
from app.repositories.voipms.scope import VoipMsScope


class VoipMsDirectCredentials(BaseModel):
    kind: Literal["direct"] = "direct"
    api_username: str
    api_password: str = Field(repr=False)


class VoipMsDelegatedCredentials(BaseModel):
    kind: Literal["delegated"]
    resolver: str  # slug registered by an extension
    scope: VoipMsScope  # this household's slice of the provider account


VoipMsStoredCredentials = Annotated[
    VoipMsDirectCredentials | VoipMsDelegatedCredentials,
    Field(discriminator="kind"),
]

_STORED: TypeAdapter[VoipMsDirectCredentials | VoipMsDelegatedCredentials] = (
    TypeAdapter(VoipMsStoredCredentials)
)


def parse_stored_credentials(
    plaintext: str,
) -> VoipMsDirectCredentials | VoipMsDelegatedCredentials:
    """Parse a decrypted blob; a blob without ``kind`` is ``direct``.

    A malformed blob raises ``ProviderAccessUnavailableError`` (generic, no
    blob content in the message).
    """
    try:
        data = json.loads(plaintext)
        if isinstance(data, dict) and "kind" not in data:
            data = {**data, "kind": "direct"}
        return _STORED.validate_python(data)
    except (ValueError, ValidationError):
        raise ProviderAccessUnavailableError(
            "voipms", reason="stored provider credentials are unreadable"
        ) from None


def load_stored_credentials(
    pa: ProviderAccount,
) -> VoipMsDirectCredentials | VoipMsDelegatedCredentials:
    """Decrypt + parse a provider account's credentials blob (either kind)."""
    return parse_stored_credentials(decrypt(pa.encrypted_credentials))


def delegated_credentials_payload(resolver: str, scope: VoipMsScope) -> str:
    """The plaintext JSON for a ``delegated`` row (encrypt before storing).

    Deterministic (a pydantic ``model_dump_json``: fixed field order, compact,
    no timestamps), so equal inputs give byte-identical output. An extension
    stores the result with
    ``ProviderConnectionService.store_external_connection``, which compares
    payloads byte for byte. Call it in the extension's own provider
    repository, never in a service (services do not import provider types).
    """
    return VoipMsDelegatedCredentials(
        kind="delegated", resolver=resolver, scope=scope
    ).model_dump_json()


@dataclass(frozen=True)
class VoipMsCredentials:
    """Direct (household-owned) VoIP.ms API credentials."""

    api_username: str
    api_password: str

    def __repr__(self) -> str:
        return f"VoipMsCredentials(api_username={self.api_username!r})"

    def to_payload(self) -> str:
        """Serialize to the plaintext JSON that is encrypted for storage.

        Kind-less on purpose: byte-identical to the pre-WS6 blob."""
        return json.dumps(
            {"api_username": self.api_username, "api_password": self.api_password}
        )

    def to_encrypted(self) -> str:
        """Serialize to a Fernet-encrypted JSON blob for storage."""
        return encrypt(self.to_payload())

    @classmethod
    def from_mapping(cls, raw: object) -> "VoipMsCredentials":
        """Validate a resolver's opaque mapping as direct credentials."""
        try:
            parsed = VoipMsDirectCredentials.model_validate(raw)
        except ValidationError:
            raise ProviderAccessUnavailableError(
                "voipms", reason="resolved provider credentials are unusable"
            ) from None
        return cls(api_username=parsed.api_username, api_password=parsed.api_password)

    @classmethod
    def from_provider_account(cls, pa: ProviderAccount) -> "VoipMsCredentials":
        """Decrypt + parse a **direct** row's credentials blob.

        A ``delegated`` row holds no credentials of its own:
        ``ProviderAccessUnavailableError``.
        """
        data = json.loads(decrypt(pa.encrypted_credentials))
        if isinstance(data, dict) and data.get("kind", "direct") != "direct":
            raise ProviderAccessUnavailableError(
                pa.provider, reason="row holds delegated credentials"
            )
        return cls(api_username=data["api_username"], api_password=data["api_password"])
