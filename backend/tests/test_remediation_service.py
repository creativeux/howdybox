from unittest.mock import AsyncMock, patch

import pytest

from app.models.diagnostics import VoipMsSubAccount, VoipMsSubAccountsResponse
from app.services.remediation import RemediationService

_SAMPLE_FIELDS = {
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

_SAMPLE_SUB_ACCOUNT = VoipMsSubAccount(
    **{k: v for k, v in _SAMPLE_FIELDS.items() if k in VoipMsSubAccount.model_fields}
)


def _make_service() -> RemediationService:
    with patch.object(RemediationService, "__init__", lambda self: None):
        service = RemediationService()
        service._client = AsyncMock()
        from app.repositories.remediation import RemediationRepository

        service._repo = RemediationRepository()
        return service


def _setup_client(
    service: RemediationService,
    sub: VoipMsSubAccount | None = None,
    verified_sub: VoipMsSubAccount | None = None,
):
    """Configure mock client to return typed responses.

    When verified_sub is provided, get_sub_accounts returns `sub` on
    the first call and `verified_sub` on the second (verification) call.
    """
    account = sub or _SAMPLE_SUB_ACCOUNT
    if verified_sub is not None:
        service._client.get_sub_accounts.side_effect = [
            VoipMsSubAccountsResponse(status="success", accounts=[account]),
            VoipMsSubAccountsResponse(status="success", accounts=[verified_sub]),
        ]
    else:
        service._client.get_sub_accounts.return_value = VoipMsSubAccountsResponse(
            status="success",
            accounts=[account],
        )
    service._client.set_sub_account.return_value = {"status": "success"}


class TestFixRegistrationInterval:
    @pytest.mark.asyncio
    async def test_updates_when_value_too_high(self):
        service = _make_service()
        updated_sub = VoipMsSubAccount(
            **{
                k: v
                for k, v in {**_SAMPLE_FIELDS, "max_expiry": "120"}.items()
                if k in VoipMsSubAccount.model_fields
            }
        )
        _setup_client(service, verified_sub=updated_sub)

        result = await service.fix_registration_interval(sub_account="100000_VoIP")

        assert result.success is True
        assert result.previous_value == "3600"
        assert result.new_value == "120"
        assert "updated" in result.detail

    @pytest.mark.asyncio
    async def test_skips_when_already_correct(self):
        service = _make_service()
        sub = VoipMsSubAccount(
            **{
                k: v
                for k, v in {**_SAMPLE_FIELDS, "max_expiry": "120"}.items()
                if k in VoipMsSubAccount.model_fields
            }
        )
        _setup_client(service, sub=sub)

        result = await service.fix_registration_interval(sub_account="100000_VoIP")

        assert result.success is True
        assert result.previous_value == "120"
        assert result.new_value == "120"
        assert "already" in result.detail

        # Should NOT have called set_sub_account
        service._client.set_sub_account.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_uses_default_sub_account(self):
        service = _make_service()
        updated_sub = VoipMsSubAccount(
            **{
                k: v
                for k, v in {**_SAMPLE_FIELDS, "max_expiry": "120"}.items()
                if k in VoipMsSubAccount.model_fields
            }
        )
        _setup_client(service, verified_sub=updated_sub)

        with patch("app.services.remediation.settings") as mock_settings:
            mock_settings.voipms_sub_account = "default_sub"
            result = await service.fix_registration_interval()

        assert result.success is True

    @pytest.mark.asyncio
    async def test_propagates_api_errors(self):
        service = _make_service()
        from app.clients.voipms import VoipMsError

        service._client.get_sub_accounts.side_effect = VoipMsError("invalid_account")

        with pytest.raises(VoipMsError):
            await service.fix_registration_interval(sub_account="100000_VoIP")


class TestCheckRegistrationInterval:
    @pytest.mark.asyncio
    async def test_needs_fix_when_value_too_high(self):
        service = _make_service()
        _setup_client(service)

        result = await service.check_registration_interval(sub_account="100000_VoIP")

        assert result.current_value == "3600"
        assert result.needs_fix is True

    @pytest.mark.asyncio
    async def test_no_fix_needed_when_correct(self):
        service = _make_service()
        sub = VoipMsSubAccount(
            **{
                k: v
                for k, v in {**_SAMPLE_FIELDS, "max_expiry": "120"}.items()
                if k in VoipMsSubAccount.model_fields
            }
        )
        _setup_client(service, sub=sub)

        result = await service.check_registration_interval(sub_account="100000_VoIP")

        assert result.current_value == "120"
        assert result.needs_fix is False
