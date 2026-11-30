from unittest.mock import AsyncMock

import httpx
import pytest

from app.clients.voipms import VoipMsClient, VoipMsError
from app.repositories.protocols import ProviderLookupError, RemediationRepository
from app.repositories.voipms.models.diagnostics import (
    VoipMsSubAccount,
    VoipMsSubAccountsResponse,
)
from app.repositories.voipms.remediation import VoipMsRemediationRepository
from app.repositories.voipms.scope import VoipMsAccess

_SAMPLE_CONFIG_FIELDS = {
    "id": "123456",
    "password": "9977",
    "account": "100000_VoIP",
    "username": "100000_VoIP",
    "auth_type": "1",
    "device_type": "1",
    "lock_international": "1",
    "international_route": "0",
    "music_on_hold": "default",
    "allowed_codecs": "ulaw;g729",
    "dtmf_mode": "auto",
    "nat": "route",
    "max_expiry": "3600",
}


def _sub(**overrides) -> VoipMsSubAccount:
    fields = {**_SAMPLE_CONFIG_FIELDS, **overrides}
    return VoipMsSubAccount(
        **{k: v for k, v in fields.items() if k in VoipMsSubAccount.model_fields}
    )


_SAMPLE_SUB_ACCOUNT = _sub()


def _repo(
    accounts: list[VoipMsSubAccount] | None = None,
    verify_accounts: list[VoipMsSubAccount] | None = None,
) -> tuple[VoipMsRemediationRepository, AsyncMock]:
    client = AsyncMock(spec=VoipMsClient)
    initial = accounts if accounts is not None else [_SAMPLE_SUB_ACCOUNT]
    if verify_accounts is not None:
        client.get_sub_accounts = AsyncMock(
            side_effect=[
                VoipMsSubAccountsResponse(status="success", accounts=initial),
                VoipMsSubAccountsResponse(status="success", accounts=verify_accounts),
            ]
        )
    else:
        client.get_sub_accounts = AsyncMock(
            return_value=VoipMsSubAccountsResponse(status="success", accounts=initial)
        )
    client.set_sub_account = AsyncMock(return_value={"status": "success"})
    return VoipMsRemediationRepository(VoipMsAccess(client)), client


def test_conforms_to_protocol():
    assert issubclass(VoipMsRemediationRepository, RemediationRepository)


class TestGetMaxExpiry:
    @pytest.mark.asyncio
    async def test_returns_current_value(self):
        repo, client = _repo()
        assert await repo.get_max_expiry("100000_VoIP") == "3600"
        client.get_sub_accounts.assert_awaited_once_with(account="100000_VoIP")

    @pytest.mark.asyncio
    async def test_raises_value_error_when_unknown(self):
        repo, _ = _repo(accounts=[])
        with pytest.raises(ValueError, match="not found"):
            await repo.get_max_expiry("missing_sub")

    @pytest.mark.asyncio
    async def test_translates_provider_error(self):
        repo, client = _repo()
        client.get_sub_accounts = AsyncMock(side_effect=VoipMsError("boom"))
        with pytest.raises(ProviderLookupError) as excinfo:
            await repo.get_max_expiry("100000_VoIP")
        assert excinfo.value.kind == "upstream"


class TestEnsureMaxExpiry:
    @pytest.mark.asyncio
    async def test_no_write_when_already_at_target(self):
        repo, client = _repo(accounts=[_sub(max_expiry="120")])
        outcome = await repo.ensure_max_expiry("100000_VoIP", "120")

        assert outcome.changed is False
        assert outcome.verified is True
        assert outcome.previous == "120"
        client.set_sub_account.assert_not_called()
        client.get_sub_accounts.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_updates_and_verifies(self):
        repo, client = _repo(verify_accounts=[_sub(max_expiry="120")])
        outcome = await repo.ensure_max_expiry("100000_VoIP", "120")

        assert outcome.changed is True
        assert outcome.verified is True
        assert outcome.previous == "3600"
        assert outcome.actual == "120"

        kwargs = client.set_sub_account.call_args.kwargs
        assert kwargs["id"] == "123456"
        assert kwargs["max_expiry"] == "120"
        assert kwargs["nat"] == "route"
        # read-only fields excluded
        assert "account" not in kwargs
        assert "username" not in kwargs

    @pytest.mark.asyncio
    async def test_records_previous_value(self):
        repo, _ = _repo(
            accounts=[_sub(max_expiry="600")],
            verify_accounts=[_sub(max_expiry="120")],
        )
        outcome = await repo.ensure_max_expiry("100000_VoIP", "120")
        assert outcome.previous == "600"

    @pytest.mark.asyncio
    async def test_verify_mismatch_not_verified(self):
        # read-back still shows the old value
        repo, _ = _repo(verify_accounts=[_SAMPLE_SUB_ACCOUNT])
        outcome = await repo.ensure_max_expiry("100000_VoIP", "120")

        assert outcome.changed is True
        assert outcome.verified is False
        assert outcome.actual == "3600"

    @pytest.mark.asyncio
    async def test_verify_empty_accounts_not_verified(self):
        repo, _ = _repo(verify_accounts=[])
        outcome = await repo.ensure_max_expiry("100000_VoIP", "120")

        assert outcome.changed is True
        assert outcome.verified is False
        assert outcome.actual is None

    @pytest.mark.asyncio
    async def test_raises_value_error_when_unknown(self):
        repo, _ = _repo(accounts=[])
        with pytest.raises(ValueError, match="not found"):
            await repo.ensure_max_expiry("missing_sub", "120")

    @pytest.mark.asyncio
    async def test_translates_provider_error_on_set(self):
        repo, client = _repo()
        client.set_sub_account = AsyncMock(side_effect=httpx.ConnectError("down"))
        with pytest.raises(ProviderLookupError) as excinfo:
            await repo.ensure_max_expiry("100000_VoIP", "120")
        assert excinfo.value.kind == "unreachable"


@pytest.mark.asyncio
async def test_close_delegates_to_client():
    repo, client = _repo()
    await repo.close()
    client.close.assert_awaited_once()
