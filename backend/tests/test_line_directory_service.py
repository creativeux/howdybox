import pytest

from app.models.parental_controls import DIDOption, VoicemailOption
from app.repositories.protocols import LineDirectoryRepository
from app.services.line_directory import LineDirectoryService


class FakeLineDirectoryRepository(LineDirectoryRepository):
    def __init__(self, dids=None, voicemails=None):
        self._dids = dids or []
        self._voicemails = voicemails or []
        self.closed = False

    async def list_dids(self) -> list[DIDOption]:
        return self._dids

    async def list_voicemails(self) -> list[VoicemailOption]:
        return self._voicemails

    async def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_list_dids_delegates():
    dids = [DIDOption(did="7205551234", description="Kitchen")]
    service = LineDirectoryService(FakeLineDirectoryRepository(dids=dids))
    assert await service.list_dids() == dids


@pytest.mark.asyncio
async def test_list_voicemails_delegates():
    vms = [VoicemailOption(mailbox="101", name="Kids")]
    service = LineDirectoryService(FakeLineDirectoryRepository(voicemails=vms))
    assert await service.list_voicemails() == vms


@pytest.mark.asyncio
async def test_close_delegates_to_repo():
    repo = FakeLineDirectoryRepository()
    service = LineDirectoryService(repo)
    await service.close()
    assert repo.closed is True
