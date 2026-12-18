from unittest.mock import AsyncMock

import pytest

from app.models.parental_controls import NotConfiguredError
from app.models.remediation import MaxExpiryOutcome
from app.repositories.protocols import ProviderLookupError, RemediationRepository
from app.services.remediation import RemediationService


class FakeRemediationRepository(RemediationRepository):
    def __init__(self, current="3600", outcome=None, error=None):
        self._current = current
        self._outcome = outcome
        self._error = error
        self.closed = False
        self.ensure_calls: list[tuple[str, str]] = []

    async def get_max_expiry(self, sub_account: str) -> str:
        if self._error is not None:
            raise self._error
        return self._current

    async def ensure_max_expiry(self, sub_account: str, target: str):
        self.ensure_calls.append((sub_account, target))
        if self._error is not None:
            raise self._error
        return self._outcome

    async def close(self) -> None:
        self.closed = True


def _outcome(**kw) -> MaxExpiryOutcome:
    base = {"previous": "3600", "changed": True, "verified": True, "actual": "120"}
    base.update(kw)
    return MaxExpiryOutcome(**base)


class TestCheckRegistrationInterval:
    @pytest.mark.asyncio
    async def test_needs_fix_when_value_too_high(self):
        service = RemediationService(repo=FakeRemediationRepository(current="3600"))
        result = await service.check_registration_interval(sub_account="100000_VoIP")
        assert result.current_value == "3600"
        assert result.needs_fix is True

    @pytest.mark.asyncio
    async def test_no_fix_needed_when_correct(self):
        service = RemediationService(repo=FakeRemediationRepository(current="120"))
        result = await service.check_registration_interval(sub_account="100000_VoIP")
        assert result.current_value == "120"
        assert result.needs_fix is False

    @pytest.mark.asyncio
    async def test_raises_when_no_sub_account(self):
        service = RemediationService(repo=FakeRemediationRepository())
        with pytest.raises(ValueError, match="Sub-account is required"):
            await service.check_registration_interval()


class TestFixRegistrationInterval:
    @pytest.mark.asyncio
    async def test_updates_when_value_too_high(self):
        repo = FakeRemediationRepository(
            outcome=_outcome(previous="3600", changed=True, verified=True)
        )
        service = RemediationService(repo=repo)
        result = await service.fix_registration_interval(sub_account="100000_VoIP")

        assert result.success is True
        assert result.previous_value == "3600"
        assert result.new_value == "120"
        assert "updated" in result.detail
        assert repo.ensure_calls == [("100000_VoIP", "120")]

    @pytest.mark.asyncio
    async def test_skips_when_already_correct(self):
        repo = FakeRemediationRepository(
            outcome=_outcome(previous="120", changed=False, verified=True, actual="120")
        )
        service = RemediationService(repo=repo)
        result = await service.fix_registration_interval(sub_account="100000_VoIP")

        assert result.success is True
        assert result.previous_value == "120"
        assert result.new_value == "120"
        assert "already" in result.detail

    @pytest.mark.asyncio
    async def test_verification_mismatch_returns_not_success(self):
        repo = FakeRemediationRepository(
            outcome=_outcome(
                previous="3600", changed=True, verified=False, actual="3600"
            )
        )
        service = RemediationService(repo=repo)
        result = await service.fix_registration_interval(sub_account="100000_VoIP")

        assert result.success is False
        assert "still 3600" in result.detail

    @pytest.mark.asyncio
    async def test_verification_empty_accounts_returns_not_success(self):
        # actual=None distinguishes the "could not retrieve" failure from a
        # value mismatch — the two detail strings must stay distinct.
        repo = FakeRemediationRepository(
            outcome=_outcome(previous="3600", changed=True, verified=False, actual=None)
        )
        service = RemediationService(repo=repo)
        result = await service.fix_registration_interval(sub_account="100000_VoIP")

        assert result.success is False
        assert "could not retrieve" in result.detail

    @pytest.mark.asyncio
    async def test_raises_when_no_sub_account(self):
        service = RemediationService(repo=FakeRemediationRepository())
        with pytest.raises(ValueError, match="Sub-account is required"):
            await service.fix_registration_interval()

    @pytest.mark.asyncio
    async def test_propagates_provider_errors(self):
        repo = FakeRemediationRepository(error=ProviderLookupError("upstream"))
        service = RemediationService(repo=repo)
        with pytest.raises(ProviderLookupError):
            await service.fix_registration_interval(sub_account="100000_VoIP")


class TestSyncParentalControls:
    def _pc(self, sync_side_effect=None) -> AsyncMock:
        pc = AsyncMock()
        pc.sync_config = AsyncMock(side_effect=sync_side_effect)
        return pc

    @pytest.mark.asyncio
    async def test_success(self):
        service = RemediationService(pc_service=self._pc())
        result = await service.sync_parental_controls(did="5551234567")
        assert result.success is True
        assert "re-synced" in result.detail

    @pytest.mark.asyncio
    async def test_not_configured(self):
        service = RemediationService(
            pc_service=self._pc(sync_side_effect=NotConfiguredError("nope"))
        )
        result = await service.sync_parental_controls(did="5551234567")
        assert result.success is False
        assert "not configured" in result.detail

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind", ["timeout", "unreachable", "upstream"])
    async def test_provider_errors_become_failure_result(self, kind):
        # The (now provider-scoped) ParentalControlsService raises
        # ProviderLookupError; remediation converts it to a failure result.
        service = RemediationService(
            pc_service=self._pc(sync_side_effect=ProviderLookupError(kind))
        )
        result = await service.sync_parental_controls(did="5551234567")
        assert result.success is False
        assert "Unable to sync" in result.detail

    @pytest.mark.asyncio
    async def test_a_line_the_provider_no_longer_lists_is_a_failure_result(self):
        # Sync reads the line's settings to re-assert the lock (D7); a line
        # the provider no longer lists raises ValueError, not a 500.
        service = RemediationService(
            pc_service=self._pc(sync_side_effect=ValueError("not found"))
        )
        result = await service.sync_parental_controls(did="5551234567")
        assert result.success is False
        assert "Unable to sync" in result.detail

    @pytest.mark.asyncio
    async def test_no_pc_service_returns_session_required(self):
        service = RemediationService()
        result = await service.sync_parental_controls(did="5551234567")
        assert result.success is False
        assert "Database session required" in result.detail


@pytest.mark.asyncio
async def test_close_closes_provided_collaborators():
    repo = FakeRemediationRepository()
    pc = AsyncMock()
    service = RemediationService(repo=repo, pc_service=pc)
    await service.close()
    assert repo.closed is True
    pc.close.assert_awaited_once()
