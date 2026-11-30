from unittest.mock import AsyncMock

import httpx
import pytest

from app.clients.voipms import VoipMsClient, VoipMsError
from app.repositories.protocols import LineDirectoryRepository, ProviderLookupError
from app.repositories.voipms.line_directory import VoipMsLineDirectoryRepository
from app.repositories.voipms.models.diagnostics import (
    VoipMsDIDInfo,
    VoipMsDIDsInfoResponse,
    VoipMsVoicemail,
    VoipMsVoicemailsResponse,
)
from app.repositories.voipms.scope import VoipMsAccess


def _repo() -> tuple[VoipMsLineDirectoryRepository, AsyncMock]:
    client = AsyncMock(spec=VoipMsClient)
    return VoipMsLineDirectoryRepository(VoipMsAccess(client)), client


def test_conforms_to_protocol():
    assert issubclass(VoipMsLineDirectoryRepository, LineDirectoryRepository)


@pytest.mark.asyncio
async def test_list_dids_maps_options():
    repo, client = _repo()
    client.get_dids_info = AsyncMock(
        return_value=VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(did="7205551234", description="Kitchen"),
                VoipMsDIDInfo(did="7205555678", description="Playroom"),
            ],
        )
    )
    result = await repo.list_dids()
    assert [(d.did, d.description) for d in result] == [
        ("7205551234", "Kitchen"),
        ("7205555678", "Playroom"),
    ]


@pytest.mark.asyncio
async def test_list_voicemails_maps_options():
    repo, client = _repo()
    client.get_voicemails = AsyncMock(
        return_value=VoipMsVoicemailsResponse(
            status="success",
            voicemails=[VoipMsVoicemail(mailbox="101", name="Kids")],
        )
    )
    result = await repo.list_voicemails()
    assert [(v.mailbox, v.name) for v in result] == [("101", "Kids")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc,kind",
    [
        (httpx.TimeoutException("slow"), "timeout"),
        (VoipMsError("api error"), "upstream"),
        (httpx.ConnectError("down"), "unreachable"),
    ],
)
async def test_list_dids_translates_provider_errors(exc, kind):
    repo, client = _repo()
    client.get_dids_info = AsyncMock(side_effect=exc)
    with pytest.raises(ProviderLookupError) as excinfo:
        await repo.list_dids()
    assert excinfo.value.kind == kind


@pytest.mark.asyncio
async def test_list_voicemails_translates_provider_errors():
    repo, client = _repo()
    client.get_voicemails = AsyncMock(side_effect=VoipMsError("boom"))
    with pytest.raises(ProviderLookupError) as excinfo:
        await repo.list_voicemails()
    assert excinfo.value.kind == "upstream"


@pytest.mark.asyncio
async def test_close_delegates_to_client():
    repo, client = _repo()
    await repo.close()
    client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_list_lines_derives_sub_account_from_routing():
    repo, client = _repo()
    client.get_dids_info = AsyncMock(
        return_value=VoipMsDIDsInfoResponse(
            status="success",
            dids=[
                VoipMsDIDInfo(
                    did="7205551234", description="Kitchen", routing="account:1_kid"
                ),
                VoipMsDIDInfo(did="7205555678", description="Fax", routing="tc:9"),
            ],
        )
    )
    result = await repo.list_lines()
    assert [(d.did, d.description, d.sub_account) for d in result] == [
        ("7205551234", "Kitchen", "1_kid"),
        ("7205555678", "Fax", ""),
    ]
