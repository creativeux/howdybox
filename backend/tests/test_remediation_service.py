from unittest.mock import AsyncMock, patch

import pytest

from app.services.remediation import RemediationService


def _make_service() -> RemediationService:
    with patch.object(RemediationService, "__init__", lambda self: None):
        service = RemediationService()
        service._client = AsyncMock()
        from app.repositories.remediation import RemediationRepository

        service._repo = RemediationRepository()
        return service


_SAMPLE_CONFIG = {
    "id": "123456",
    "account": "100000_VoIP",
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


class TestFixRegistrationInterval:
    @pytest.mark.asyncio
    async def test_updates_when_value_too_high(self):
        service = _make_service()

        async def fake_call(method: str, **params: str) -> dict:
            if method == "getSubAccounts":
                return {"status": "success", "accounts": [_SAMPLE_CONFIG]}
            if method == "setSubAccount":
                return {"status": "success"}
            msg = f"Unexpected: {method}"
            raise ValueError(msg)

        service._client.call = AsyncMock(side_effect=fake_call)

        result = await service.fix_registration_interval(sub_account="100000_VoIP")

        assert result.success is True
        assert result.previous_value == "3600"
        assert result.new_value == "120"
        assert "updated" in result.detail

    @pytest.mark.asyncio
    async def test_skips_when_already_correct(self):
        service = _make_service()
        config = {**_SAMPLE_CONFIG, "max_expiry": "120"}

        async def fake_call(method: str, **params: str) -> dict:
            if method == "getSubAccounts":
                return {"status": "success", "accounts": [config]}
            msg = f"Unexpected: {method}"
            raise ValueError(msg)

        service._client.call = AsyncMock(side_effect=fake_call)

        result = await service.fix_registration_interval(sub_account="100000_VoIP")

        assert result.success is True
        assert result.previous_value == "120"
        assert result.new_value == "120"
        assert "already" in result.detail

        # Should NOT have called setSubAccount
        calls = [c.args[0] for c in service._client.call.call_args_list]
        assert "setSubAccount" not in calls

    @pytest.mark.asyncio
    async def test_uses_default_sub_account(self):
        service = _make_service()

        async def fake_call(method: str, **params: str) -> dict:
            if method == "getSubAccounts":
                return {"status": "success", "accounts": [_SAMPLE_CONFIG]}
            if method == "setSubAccount":
                return {"status": "success"}
            msg = f"Unexpected: {method}"
            raise ValueError(msg)

        service._client.call = AsyncMock(side_effect=fake_call)

        with patch("app.services.remediation.settings") as mock_settings:
            mock_settings.voipms_sub_account = "default_sub"
            result = await service.fix_registration_interval()

        assert result.success is True
        # Verify getSubAccounts was called with default
        first_call = service._client.call.call_args_list[0]
        assert first_call.kwargs["account"] == "default_sub"

    @pytest.mark.asyncio
    async def test_propagates_api_errors(self):
        service = _make_service()
        from app.clients.voipms import VoipMsError

        service._client.call = AsyncMock(side_effect=VoipMsError("invalid_account"))

        with pytest.raises(VoipMsError):
            await service.fix_registration_interval(sub_account="100000_VoIP")


class TestCheckRegistrationInterval:
    @pytest.mark.asyncio
    async def test_needs_fix_when_value_too_high(self):
        service = _make_service()

        async def fake_call(method: str, **params: str) -> dict:
            if method == "getSubAccounts":
                return {"status": "success", "accounts": [_SAMPLE_CONFIG]}
            msg = f"Unexpected: {method}"
            raise ValueError(msg)

        service._client.call = AsyncMock(side_effect=fake_call)

        result = await service.check_registration_interval(sub_account="100000_VoIP")

        assert result.current_value == "3600"
        assert result.needs_fix is True

    @pytest.mark.asyncio
    async def test_no_fix_needed_when_correct(self):
        service = _make_service()
        config = {**_SAMPLE_CONFIG, "max_expiry": "120"}

        async def fake_call(method: str, **params: str) -> dict:
            if method == "getSubAccounts":
                return {"status": "success", "accounts": [config]}
            msg = f"Unexpected: {method}"
            raise ValueError(msg)

        service._client.call = AsyncMock(side_effect=fake_call)

        result = await service.check_registration_interval(sub_account="100000_VoIP")

        assert result.current_value == "120"
        assert result.needs_fix is False
