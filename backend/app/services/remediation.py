import logging

import httpx
from sqlmodel import Session

from app.clients.voipms import VoipMsClient, VoipMsError
from app.models.parental_controls import NotConfiguredError
from app.models.remediation import RegistrationIntervalStatus, RemediationResult
from app.repositories.remediation import RemediationRepository
from app.services.parental_controls import ParentalControlsService

logger = logging.getLogger(__name__)

TARGET_MAX_EXPIRY = "120"


class RemediationService:
    def __init__(self, client: VoipMsClient, session: Session | None = None) -> None:
        self._client = client
        self._repo = RemediationRepository()
        self._session = session

    async def close(self) -> None:
        await self._client.close()

    async def fix_registration_interval(
        self, sub_account: str | None = None
    ) -> RemediationResult:
        """Set max_expiry to 120s for NAT stability."""
        if not sub_account:
            raise ValueError("Sub-account is required for registration interval fix")

        config = await self._repo.get_sub_account_config(self._client, sub_account)

        current = str(config.get("max_expiry", ""))
        if current == TARGET_MAX_EXPIRY:
            return RemediationResult(
                action="fix_registration_interval",
                success=True,
                previous_value=current,
                new_value=TARGET_MAX_EXPIRY,
                detail="Registration interval is already set to 120s",
            )

        return await self._repo.set_sub_account_max_expiry(
            self._client, config, TARGET_MAX_EXPIRY
        )

    async def check_registration_interval(
        self, sub_account: str | None = None
    ) -> RegistrationIntervalStatus:
        """Check current max_expiry without modifying anything."""
        if not sub_account:
            raise ValueError("Sub-account is required for registration interval check")
        config = await self._repo.get_sub_account_config(self._client, sub_account)
        current = str(config.get("max_expiry", ""))
        return RegistrationIntervalStatus(
            current_value=current,
            needs_fix=current != TARGET_MAX_EXPIRY,
        )

    async def sync_parental_controls(self, did: str) -> RemediationResult:
        """Re-push parental controls configuration to VoIP.ms."""
        if self._session is None:
            return RemediationResult(
                action="sync_parental_controls",
                success=False,
                detail="Database session required for parental controls sync",
            )
        pc_service = ParentalControlsService(self._session, self._client)
        try:
            await pc_service.sync_config(did)
            return RemediationResult(
                action="sync_parental_controls",
                success=True,
                detail=(
                    f"Parental controls configuration re-synced to VoIP.ms "
                    f"for DID {did}"
                ),
            )
        except NotConfiguredError:
            return RemediationResult(
                action="sync_parental_controls",
                success=False,
                detail="Parental controls not configured for this phone",
            )
        except (VoipMsError, httpx.HTTPError, httpx.TimeoutException) as exc:
            logger.error(
                "Failed to sync parental controls for DID %s: %s",
                did,
                exc,
                exc_info=True,
            )
            return RemediationResult(
                action="sync_parental_controls",
                success=False,
                detail="Unable to sync phone restrictions with VoIP.ms",
            )
        finally:
            await pc_service.close()
