"""VoIP.ms account snapshot source (WS8a).

Part of the documented snapshot exemption: it wraps today's raw-capture
``SnapshotService`` (which drives ``SnapshotRepository`` over the raw client) and
translates VoIP.ms / transport failures into the provider-neutral
``SnapshotCaptureError`` carrying the same user-facing text the snapshot stream
has always reported. Importing the snapshot service from here is part of that
exemption; no other adapter module imports a service.
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator

import httpx
from sqlmodel import Session

from app.clients.voipms import (
    VoipMsClient,
    VoipMsError,
    is_provider_connection_lost,
    is_provider_timeout,
)
from app.models.snapshot import SnapshotProgress, SnapshotReport
from app.providers.base import AccountSnapshotSource, SnapshotCaptureError
from app.services.snapshot import SnapshotService

logger = logging.getLogger(__name__)


def snapshot_failure_message(exc: BaseException) -> str | None:
    """The stream's message for a provider failure; ``None`` if not one."""
    if is_provider_timeout(exc):
        logger.error("Snapshot capture timed out: %s", exc, exc_info=True)
        return "Phone service timed out"
    if isinstance(exc, VoipMsError) and not is_provider_connection_lost(exc):
        logger.error("Snapshot capture failed: %s", exc, exc_info=True)
        return "Phone service returned an error"
    if isinstance(exc, httpx.HTTPError) or is_provider_connection_lost(exc):
        logger.error("Snapshot capture connection failure: %s", exc, exc_info=True)
        return "Unable to reach phone service"
    return None


class VoipMsSnapshotSource(AccountSnapshotSource):
    """Raw capture of one VoIP.ms account over the bound request's client."""

    def __init__(self, session: Session, client: VoipMsClient) -> None:
        self._session = session
        self._client = client

    async def capture(
        self,
        *,
        account: str | None,
        did: str | None,
        user_id: uuid.UUID | None,
        account_id: uuid.UUID | None,
    ) -> AsyncIterator[SnapshotProgress | SnapshotReport]:
        # The BoundProvider owns (and closes) the client.
        service = SnapshotService(self._session, self._client, owns_client=False)
        try:
            async for event in service.capture(
                account=account, did=did, user_id=user_id, account_id=account_id
            ):
                yield event
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            message = snapshot_failure_message(exc)
            if message is None:
                raise
            raise SnapshotCaptureError(message) from exc
        finally:
            await service.close()
