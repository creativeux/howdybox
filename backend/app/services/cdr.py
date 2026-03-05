import asyncio
from datetime import date, timedelta

from app.clients.voipms import VoipMsClient
from app.models.cdr import CallDirection, CallDisposition, CallLogResponse
from app.repositories.cdr import CDRRepository


class CDRService:
    def __init__(self) -> None:
        self._client = VoipMsClient()
        self._repo = CDRRepository()

    async def get_call_log(
        self,
        date_from: str | None = None,
        date_to: str | None = None,
        timezone: int = 0,
        disposition_filter: CallDisposition | None = None,
    ) -> CallLogResponse:
        today = date.today()
        if date_from is None:
            date_from = (today - timedelta(days=7)).isoformat()
        if date_to is None:
            date_to = today.isoformat()

        incoming_raw, outgoing_raw = await asyncio.gather(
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
            ),
        )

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
