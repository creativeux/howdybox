import logging

import httpx

# NOTE (transitional): the registration-interval concern below is fully
# provider-free (it goes through RemediationRepository). The parental-controls
# re-sync path still catches raw VoIP.ms exceptions because it delegates to the
# not-yet-converted ParentalControlsService (Wave 3), which raises them directly.
# When parental controls is converted, sync_config will raise ProviderLookupError
# and these raw imports drop.
from app.clients.voipms import VoipMsError
from app.models.parental_controls import NotConfiguredError
from app.models.remediation import (
    MaxExpiryOutcome,
    RegistrationIntervalStatus,
    RemediationResult,
)
from app.repositories.protocols import ProviderLookupError, RemediationRepository
from app.services.parental_controls import ParentalControlsService

logger = logging.getLogger(__name__)

TARGET_MAX_EXPIRY = "120"


class RemediationService:
    """HowdyBox-centric remediation. Depends on a ``RemediationRepository`` for
    provider reads/writes and (for the parental-controls re-sync) on an injected
    ``ParentalControlsService`` — never on a client directly."""

    def __init__(
        self,
        repo: RemediationRepository | None = None,
        pc_service: ParentalControlsService | None = None,
    ) -> None:
        self._repo = repo
        self._pc_service = pc_service

    async def close(self) -> None:
        if self._repo is not None:
            await self._repo.close()
        if self._pc_service is not None:
            await self._pc_service.close()

    async def check_registration_interval(
        self, sub_account: str | None = None
    ) -> RegistrationIntervalStatus:
        """Check current max_expiry without modifying anything."""
        if not sub_account:
            raise ValueError("Sub-account is required for registration interval check")
        if self._repo is None:
            raise ValueError("Remediation repository required")
        current = await self._repo.get_max_expiry(sub_account)
        return RegistrationIntervalStatus(
            current_value=current,
            needs_fix=current != TARGET_MAX_EXPIRY,
        )

    async def fix_registration_interval(
        self, sub_account: str | None = None
    ) -> RemediationResult:
        """Set max_expiry to 120s for NAT stability."""
        if not sub_account:
            raise ValueError("Sub-account is required for registration interval fix")
        if self._repo is None:
            raise ValueError("Remediation repository required")

        outcome = await self._repo.ensure_max_expiry(sub_account, TARGET_MAX_EXPIRY)
        return self._to_result(outcome)

    def _to_result(self, outcome: MaxExpiryOutcome) -> RemediationResult:
        if not outcome.changed:
            return RemediationResult(
                action="fix_registration_interval",
                success=True,
                previous_value=outcome.previous,
                new_value=TARGET_MAX_EXPIRY,
                detail="Registration interval is already set to 120s",
            )
        if not outcome.verified:
            if outcome.actual is None:
                detail = (
                    "Verification failed: could not retrieve sub-account after update"
                )
            else:
                detail = (
                    "Verification failed: max_expiry is still "
                    f"{outcome.actual} after update"
                )
            return RemediationResult(
                action="fix_registration_interval",
                success=False,
                previous_value=outcome.previous,
                new_value=TARGET_MAX_EXPIRY,
                detail=detail,
            )
        return RemediationResult(
            action="fix_registration_interval",
            success=True,
            previous_value=outcome.previous,
            new_value=TARGET_MAX_EXPIRY,
            detail=(
                f"Registration interval updated from {outcome.previous}s "
                f"to {TARGET_MAX_EXPIRY}s"
            ),
        )

    async def sync_parental_controls(self, did: str) -> RemediationResult:
        """Re-push parental controls configuration to VoIP.ms."""
        if self._pc_service is None:
            return RemediationResult(
                action="sync_parental_controls",
                success=False,
                previous_value="",
                new_value="",
                detail="Database session required for parental controls sync",
            )
        try:
            await self._pc_service.sync_config(did)
            return RemediationResult(
                action="sync_parental_controls",
                success=True,
                previous_value="",
                new_value="",
                detail=(
                    f"Parental controls configuration re-synced to VoIP.ms "
                    f"for DID {did}"
                ),
            )
        except NotConfiguredError:
            return RemediationResult(
                action="sync_parental_controls",
                success=False,
                previous_value="",
                new_value="",
                detail="Parental controls not configured for this phone",
            )
        except (ProviderLookupError, VoipMsError, httpx.HTTPError) as exc:
            logger.error(
                "Failed to sync parental controls for DID %s: %s",
                did,
                exc,
                exc_info=True,
            )
            return RemediationResult(
                action="sync_parental_controls",
                success=False,
                previous_value="",
                new_value="",
                detail="Unable to sync phone restrictions with VoIP.ms",
            )
