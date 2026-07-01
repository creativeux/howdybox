"""VoIP.ms line-directory repository — provider-scoped translator.

Owns the VoIP.ms client for listing the account's DIDs and voicemail boxes, and
converts those provider responses into HowdyBox selection options. Implements
``LineDirectoryRepository``.
"""

from app.clients.voipms import VoipMsClient
from app.models.parental_controls import DIDOption, VoicemailOption
from app.repositories.protocols import (
    LineDirectoryRepository,
    ProviderLookupError,
    classify_provider_error,
)


class VoipMsLineDirectoryRepository(LineDirectoryRepository):
    """Implements ``LineDirectoryRepository`` against VoIP.ms."""

    def __init__(self, client: VoipMsClient) -> None:
        self._client = client

    async def close(self) -> None:
        await self._client.close()

    async def list_dids(self) -> list[DIDOption]:
        try:
            resp = await self._client.get_dids_info()
        except Exception as exc:
            kind = classify_provider_error(exc)
            if kind is not None:
                raise ProviderLookupError(kind) from exc
            raise
        return [DIDOption(did=d.did, description=d.description) for d in resp.dids]

    async def list_voicemails(self) -> list[VoicemailOption]:
        try:
            resp = await self._client.get_voicemails()
        except Exception as exc:
            kind = classify_provider_error(exc)
            if kind is not None:
                raise ProviderLookupError(kind) from exc
            raise
        return [
            VoicemailOption(mailbox=v.mailbox, name=v.name) for v in resp.voicemails
        ]
