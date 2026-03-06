from unittest.mock import AsyncMock

import pytest

from app.models.diagnostics import VoipMsSubAccount, VoipMsSubAccountsResponse
from app.repositories.remediation import RemediationRepository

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

_SAMPLE_SUB_ACCOUNT = VoipMsSubAccount(
    **{
        k: v
        for k, v in _SAMPLE_CONFIG_FIELDS.items()
        if k in VoipMsSubAccount.model_fields
    }
)


def _mock_client(
    accounts: list[VoipMsSubAccount] | None = None,
    verify_accounts: list[VoipMsSubAccount] | None = None,
) -> AsyncMock:
    client = AsyncMock()
    initial = accounts if accounts is not None else [_SAMPLE_SUB_ACCOUNT]
    if verify_accounts is not None:
        # First call returns initial, second call returns verified
        client.get_sub_accounts.side_effect = [
            VoipMsSubAccountsResponse(status="success", accounts=initial),
            VoipMsSubAccountsResponse(status="success", accounts=verify_accounts),
        ]
    else:
        client.get_sub_accounts.return_value = VoipMsSubAccountsResponse(
            status="success",
            accounts=initial,
        )
    client.set_sub_account.return_value = {"status": "success"}
    return client


class TestGetSubAccountConfig:
    @pytest.mark.asyncio
    async def test_returns_first_account(self):
        client = _mock_client()
        repo = RemediationRepository()
        config = await repo.get_sub_account_config(client, "100000_VoIP")

        assert config["id"] == "123456"
        assert config["max_expiry"] == "3600"
        client.get_sub_accounts.assert_awaited_once_with(account="100000_VoIP")

    @pytest.mark.asyncio
    async def test_raises_when_no_accounts(self):
        client = _mock_client(accounts=[])
        repo = RemediationRepository()

        with pytest.raises(ValueError, match="not found"):
            await repo.get_sub_account_config(client, "missing_sub")


class TestSetSubAccountMaxExpiry:
    @pytest.mark.asyncio
    async def test_passes_through_config_and_overrides_max_expiry(self):
        updated_sub = VoipMsSubAccount(
            **{
                k: v
                for k, v in {**_SAMPLE_CONFIG_FIELDS, "max_expiry": "120"}.items()
                if k in VoipMsSubAccount.model_fields
            }
        )
        client = _mock_client(verify_accounts=[updated_sub])
        repo = RemediationRepository()
        config = await repo.get_sub_account_config(client, "100000_VoIP")

        result = await repo.set_sub_account_max_expiry(client, config, "120")

        assert result.success is True
        assert result.action == "fix_registration_interval"
        assert result.previous_value == "3600"
        assert result.new_value == "120"

        kwargs = client.set_sub_account.call_args.kwargs
        assert kwargs["id"] == "123456"
        assert kwargs["max_expiry"] == "120"
        assert kwargs["nat"] == "route"
        assert kwargs["allowed_codecs"] == "ulaw;g729"
        assert kwargs["device_type"] == "1"

    @pytest.mark.asyncio
    async def test_excludes_read_only_fields(self):
        updated_sub = VoipMsSubAccount(
            **{
                k: v
                for k, v in {**_SAMPLE_CONFIG_FIELDS, "max_expiry": "120"}.items()
                if k in VoipMsSubAccount.model_fields
            }
        )
        client = _mock_client(verify_accounts=[updated_sub])
        repo = RemediationRepository()
        config = await repo.get_sub_account_config(client, "100000_VoIP")

        await repo.set_sub_account_max_expiry(client, config, "120")

        kwargs = client.set_sub_account.call_args.kwargs
        assert "account" not in kwargs
        assert "username" not in kwargs

    @pytest.mark.asyncio
    async def test_records_previous_value(self):
        sub = VoipMsSubAccount(
            **{
                k: v
                for k, v in {**_SAMPLE_CONFIG_FIELDS, "max_expiry": "600"}.items()
                if k in VoipMsSubAccount.model_fields
            }
        )
        updated_sub = VoipMsSubAccount(
            **{
                k: v
                for k, v in {**_SAMPLE_CONFIG_FIELDS, "max_expiry": "120"}.items()
                if k in VoipMsSubAccount.model_fields
            }
        )
        client = _mock_client(accounts=[sub], verify_accounts=[updated_sub])
        repo = RemediationRepository()
        config = await repo.get_sub_account_config(client, "100000_VoIP")

        result = await repo.set_sub_account_max_expiry(client, config, "120")

        assert result.previous_value == "600"
        assert result.new_value == "120"

    @pytest.mark.asyncio
    async def test_handles_missing_max_expiry(self):
        updated_sub = VoipMsSubAccount(
            **{
                k: v
                for k, v in {**_SAMPLE_CONFIG_FIELDS, "max_expiry": "120"}.items()
                if k in VoipMsSubAccount.model_fields
            }
        )
        client = _mock_client(verify_accounts=[updated_sub])
        repo = RemediationRepository()
        # Get config then remove max_expiry to simulate missing field
        config = await repo.get_sub_account_config(client, "100000_VoIP")
        del config["max_expiry"]

        result = await repo.set_sub_account_max_expiry(client, config, "120")

        assert result.previous_value == "unknown"

    @pytest.mark.asyncio
    async def test_verification_failure_returns_not_success(self):
        """When read-back shows old value, result should indicate failure."""
        # Verify call returns the old value (unchanged)
        client = _mock_client(verify_accounts=[_SAMPLE_SUB_ACCOUNT])
        repo = RemediationRepository()
        config = await repo.get_sub_account_config(client, "100000_VoIP")

        result = await repo.set_sub_account_max_expiry(client, config, "120")

        assert result.success is False
        assert "still 3600" in result.detail

    @pytest.mark.asyncio
    async def test_verification_empty_accounts_returns_not_success(self):
        """When verification returns no accounts, result should indicate failure."""
        client = _mock_client(verify_accounts=[])
        repo = RemediationRepository()
        config = await repo.get_sub_account_config(client, "100000_VoIP")

        result = await repo.set_sub_account_max_expiry(client, config, "120")

        assert result.success is False
        assert "could not retrieve" in result.detail
