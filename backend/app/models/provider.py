"""Generic provider credential storage.

A single ``provider_account`` table holds credentials for any VoIP provider,
discriminated by ``provider`` (the adapter's string slug), with each provider's
credential shape stored as an encrypted opaque blob. Adding a provider = an
adapter registered in ``app/providers/registry.py`` under a new slug — no enum
change and no schema migration.
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlmodel import Field, SQLModel
from sqlmodel.sql.sqltypes import AutoString


class Provider(StrEnum):
    """Named constants for the in-tree providers' slugs. The stored value and
    every signature are plain ``str`` (WS8a), so an adapter registered by an
    extension needs no enum value."""

    VOIPMS = "voipms"


class ProviderAccount(SQLModel, table=True):
    """Provider API credentials linked to a household (``account_id``).

    ``encrypted_credentials`` is a Fernet-encrypted JSON blob whose shape is
    provider-defined (VoIP.ms: ``{"api_username": ..., "api_password": ...}``);
    the field names live in a per-provider credential value object, not here.
    ``provider_native_id`` is the provider's own account id — an external
    identifier, not a secret, so it stays a plaintext column.
    """

    __tablename__ = "provider_account"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(index=True)
    provider: str = Field(sa_type=AutoString())
    provider_native_id: str = Field(default="")
    encrypted_credentials: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ProviderConnectionConflictError(Exception):
    """A different connection is already stored for (account_id, provider).

    Raised by ``ProviderConnectionService.store_external_connection``.
    Carries the household id and provider slug only — never a payload."""

    def __init__(self, account_id: uuid.UUID, provider: str) -> None:
        self.account_id = account_id
        self.provider = provider
        super().__init__(
            f"A different {provider!r} connection is already stored for "
            f"household {account_id}"
        )
