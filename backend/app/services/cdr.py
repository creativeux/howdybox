import asyncio
import logging
from datetime import date, timedelta

from app.clients.voipms import VoipMsClient
from app.models.cdr import (
    CallDirection,
    CallDisposition,
    CallLogResponse,
    VoipMsCDRResponse,
)
from app.repositories.cdr import CDRRepository
from app.services.routing import resolve_did_to_sub_account

logger = logging.getLogger(__name__)


class CDRService:
    def __init__(self, client: VoipMsClient) -> None:
        self._client = client
        self._repo = CDRRepository()

    async def close(self) -> None:
        await self._client.close()

    async def get_call_log(
        self,
        date_from: str | None = None,
        date_to: str | None = None,
        disposition_filter: CallDisposition | None = None,
        did: str | None = None,
    ) -> CallLogResponse:
        today = date.today()
        if date_from is None:
            date_from = (today - timedelta(days=7)).isoformat()
        if date_to is None:
            date_to = today.isoformat()

        # Resolve DID to sub-account for VoIP.ms CDR filtering
        account: str | None = None
        if did:
            account = await resolve_did_to_sub_account(self._client, did)

        # Incoming calls: VoIP.ms doesn't associate them with a sub-account,
        # so we fetch all incoming and filter by destination (the DID) in code.
        # Outgoing calls: filter by sub-account at the API level.
        #
        # Always request timezone=0: VoIP.ms's getCDR offset is relative to GMT,
        # so timezone=0 returns UTC directly (verified live 2026-06-28). The
        # repository labels those as UTC ISO 8601; the browser handles display.
        results = await asyncio.gather(
            self._client.get_cdr(
                date_from=date_from,
                date_to=date_to,
                timezone=0,
                calltype="incoming",
            ),
            self._client.get_cdr(
                date_from=date_from,
                date_to=date_to,
                timezone=0,
                calltype="outgoing",
                account=account,
            ),
            return_exceptions=True,
        )

        errors = [r for r in results if isinstance(r, BaseException)]
        if errors:
            if len(errors) > 1:
                logger.debug("Multiple CDR fetch errors; secondary: %s", errors[1])
            raise errors[0]

        incoming_raw, outgoing_raw = results

        # Filter incoming CDR entries by DID (destination field)
        if did:
            incoming_entries = [e for e in incoming_raw.cdr if e.destination == did]
        else:
            incoming_entries = incoming_raw.cdr

        incoming = self._repo.to_domain(
            VoipMsCDRResponse(status=incoming_raw.status, cdr=incoming_entries),
            CallDirection.INCOMING,
        )
        outgoing = self._repo.to_domain(outgoing_raw, CallDirection.OUTGOING)

        all_calls = sorted(incoming + outgoing, key=lambda c: c.date, reverse=True)

        stats = self._repo.compute_stats(all_calls)

        if disposition_filter is not None:
            filtered = [c for c in all_calls if c.disposition == disposition_filter]
        else:
            filtered = all_calls

        return CallLogResponse(
            calls=filtered,
            total=len(filtered),
            stats=stats,
        )
