from unittest.mock import AsyncMock

import pytest

from app.repositories.remediation import RemediationRepository

_SAMPLE_CONFIG = {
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


def _mock_client(
    get_response: dict | None = None,
    set_response: dict | None = None,
) -> AsyncMock:
    client = AsyncMock()

    async def fake_call(method: str, **params: str) -> dict:
        if method == "getSubAccounts":
            return get_response or {
                "status": "success",
                "accounts": [_SAMPLE_CONFIG],
            }
        if method == "setSubAccount":
            return set_response or {"status": "success"}
        msg = f"Unexpected method: {method}"
        raise ValueError(msg)

    client.call = AsyncMock(side_effect=fake_call)
    return client


class TestGetSubAccountConfig:
    @pytest.mark.asyncio
    async def test_returns_first_account(self):
        client = _mock_client()
        repo = RemediationRepository()
        config = await repo.get_sub_account_config(client, "100000_VoIP")

        assert config["id"] == "123456"
        assert config["max_expiry"] == "3600"
        client.call.assert_awaited_once_with("getSubAccounts", account="100000_VoIP")

    @pytest.mark.asyncio
    async def test_raises_when_no_accounts(self):
        client = _mock_client(get_response={"status": "success", "accounts": []})
        repo = RemediationRepository()

        with pytest.raises(ValueError, match="not found"):
            await repo.get_sub_account_config(client, "missing_sub")


class TestSetSubAccountMaxExpiry:
    @pytest.mark.asyncio
    async def test_passes_through_config_and_overrides_max_expiry(self):
        client = _mock_client()
        repo = RemediationRepository()

        result = await repo.set_sub_account_max_expiry(client, _SAMPLE_CONFIG, "120")

        assert result.success is True
        assert result.action == "fix_registration_interval"
        assert result.previous_value == "3600"
        assert result.new_value == "120"

        call_args = client.call.call_args_list[-1]
        assert call_args.args[0] == "setSubAccount"
        kwargs = call_args.kwargs
        assert kwargs["id"] == "123456"
        assert kwargs["password"] == "9977"
        assert kwargs["max_expiry"] == "120"
        assert kwargs["auth_type"] == "1"
        assert kwargs["nat"] == "route"
        assert kwargs["allowed_codecs"] == "ulaw;g729"

    @pytest.mark.asyncio
    async def test_excludes_read_only_fields(self):
        client = _mock_client()
        repo = RemediationRepository()

        await repo.set_sub_account_max_expiry(client, _SAMPLE_CONFIG, "120")

        kwargs = client.call.call_args_list[-1].kwargs
        assert "account" not in kwargs
        assert "username" not in kwargs

    @pytest.mark.asyncio
    async def test_records_previous_value(self):
        client = _mock_client()
        repo = RemediationRepository()
        config = {**_SAMPLE_CONFIG, "max_expiry": "600"}

        result = await repo.set_sub_account_max_expiry(client, config, "120")

        assert result.previous_value == "600"
        assert result.new_value == "120"

    @pytest.mark.asyncio
    async def test_handles_missing_max_expiry(self):
        client = _mock_client()
        repo = RemediationRepository()
        config = {k: v for k, v in _SAMPLE_CONFIG.items() if k != "max_expiry"}

        result = await repo.set_sub_account_max_expiry(client, config, "120")

        assert result.previous_value == "unknown"
