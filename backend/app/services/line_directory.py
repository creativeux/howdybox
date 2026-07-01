"""HowdyBox line-directory service.

Lists the account's lines (DIDs) and voicemail boxes for selection UIs. Depends
only on ``LineDirectoryRepository`` — no provider knowledge.
"""

from app.models.parental_controls import DIDOption, VoicemailOption
from app.repositories.protocols import LineDirectoryRepository


class LineDirectoryService:
    def __init__(self, repo: LineDirectoryRepository) -> None:
        self._repo = repo

    async def close(self) -> None:
        await self._repo.close()

    async def list_dids(self) -> list[DIDOption]:
        return await self._repo.list_dids()

    async def list_voicemails(self) -> list[VoicemailOption]:
        return await self._repo.list_voicemails()
