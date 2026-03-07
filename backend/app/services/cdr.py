import asyncio
import logging
from datetime import date, timedelta

from app.clients.voipms import VoipMsClient
from app.models.cdr import CallDirection, CallDisposition, CallLogResponse
from app.repositories.cdr import CDRRepository

logger = logging.getLogger(__name__)


class CDRService:
    def __init__(self) -> None:
        self._client = VoipMsClient()
        self._repo = CDRRepository()

    async def close(self) -> None:
        await self._client.close()

    async def _resolve_did_to_account(self, did: str) -> str | None:
        """Resolve a DID (phone number) to its sub-account name via routing."""
        try:
            info = await self._client.get_dids_info(did)
            if info.dids:
                routing = info.dids[0].routing
                if routing.startswith("account:"):
                    return routing.removeprefix("account:")
                # Time condition routing — check match/nomatch branches
                if routing.startswith("tc:"):
                    tc_result = await self._client.get_time_conditions()
                    tc_id = routing.removeprefix("tc:")
                    for tc in tc_result.timeconditions or []:
                        if tc.timecondition == tc_id:
                            for branch in (tc.routing_match, tc.routing_nomatch):
                                if branch.startswith("account:"):
                                    return branch.removeprefix("account:")
        except Exception:
            logger.warning("Failed to resolve DID %s to sub-account", did)
        return None

    async def get_call_log(
        self,
        date_from: str | None = None,
        date_to: str | None = None,
        timezone: int = 0,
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
            account = await self._resolve_did_to_account(did)

        # Incoming calls: VoIP.ms doesn't associate them with a sub-account,
        # so we fetch all incoming and filter by destination (the DID) in code.
        # Outgoing calls: filter by sub-account at the API level.
        results = await asyncio.gather(
            self._client.get_cdr(
                date_from=date_from,
                date_to=date_to,
                timezone=timezone,
                calltype="incoming",
            ),
            self._client.get_cdr(
                date_from=date_from,
                date_to=date_to,
                timezone=timezone,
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
            incoming_raw.cdr = [e for e in incoming_raw.cdr if e.destination == did]

        incoming = self._repo.to_domain(incoming_raw, CallDirection.INCOMING)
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
