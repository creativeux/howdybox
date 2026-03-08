from app.clients.voipms import VoipMsClient
from app.models.parental_controls import DIDOption, VoicemailOption


class AccountService:
    def __init__(self, client: VoipMsClient) -> None:
        self._client = client

    async def close(self) -> None:
        await self._client.close()

    async def list_dids(self) -> list[DIDOption]:
        resp = await self._client.get_dids_info()
        return [DIDOption(did=d.did, description=d.description) for d in resp.dids]

    async def list_voicemails(self) -> list[VoicemailOption]:
        resp = await self._client.get_voicemails()
        return [
            VoicemailOption(mailbox=v.mailbox, name=v.name) for v in resp.voicemails
        ]
