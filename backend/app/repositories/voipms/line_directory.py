"""VoIP.ms line-directory repository — provider-scoped translator.

Owns the VoIP.ms client for listing the account's DIDs and voicemail boxes, and
converts those provider responses into HowdyBox selection options. Implements
``LineDirectoryRepository``.
"""

from app.clients.voipms import VoipMsClient
from app.models.parental_controls import DIDOption, ProviderLine, VoicemailOption
from app.repositories.protocols import (
    LineDirectoryRepository,
    ProviderLookupError,
)
from app.repositories.voipms.errors import classify_provider_error
from app.repositories.voipms.models.diagnostics import VoipMsDIDsInfoResponse
from app.repositories.voipms.routing import extract_sub_account_from_routing


class VoipMsLineDirectoryRepository(LineDirectoryRepository):
    """Implements ``LineDirectoryRepository`` against VoIP.ms."""

    def __init__(self, client: VoipMsClient, *, owns_client: bool = True) -> None:
        self._client = client
        # False when a BoundProvider owns the client (it closes it once).
        self._owns_client = owns_client

    async def close(self) -> None:
        if self._owns_client:
            await self._client.close()

    async def _dids_info(self) -> VoipMsDIDsInfoResponse:
        try:
            return await self._client.get_dids_info()
        except Exception as exc:
            kind = classify_provider_error(exc)
            if kind is not None:
                raise ProviderLookupError(kind) from exc
            raise

    async def list_dids(self) -> list[DIDOption]:
        resp = await self._dids_info()
        return [DIDOption(did=d.did, description=d.description) for d in resp.dids]

    async def list_lines(self) -> list[ProviderLine]:
        resp = await self._dids_info()
        return [
            ProviderLine(
                did=d.did,
                description=d.description,
                sub_account=extract_sub_account_from_routing(d.routing or "") or "",
            )
            for d in resp.dids
        ]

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
