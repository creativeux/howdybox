import logging

from app.clients.voipms import VoipMsClient
from app.config import settings
from app.models.remediation import RegistrationIntervalStatus, RemediationResult
from app.repositories.remediation import RemediationRepository

logger = logging.getLogger(__name__)

TARGET_MAX_EXPIRY = "120"


class RemediationService:
    def __init__(self) -> None:
        self._client = VoipMsClient()
        self._repo = RemediationRepository()

    async def close(self) -> None:
        await self._client.close()

    async def fix_registration_interval(
        self, sub_account: str | None = None
    ) -> RemediationResult:
        """Set max_expiry to 120s for NAT stability."""
        account = sub_account or settings.voipms_sub_account

        config = await self._repo.get_sub_account_config(self._client, account)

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
        account = sub_account or settings.voipms_sub_account
        config = await self._repo.get_sub_account_config(self._client, account)
        current = str(config.get("max_expiry", ""))
        return RegistrationIntervalStatus(
            current_value=current,
            needs_fix=current != TARGET_MAX_EXPIRY,
        )
