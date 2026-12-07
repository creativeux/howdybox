"""VoIP.ms CDR repository — the provider-scoped translator for call records.

Owns the VoIP.ms client for call-detail lookups and converts VoIP.ms's response
shapes into HowdyBox domain models (``CallRecord``), including timezone
normalization. Implements the provider-agnostic ``CdrRepository`` protocol.

Scoped (WS6, shared tenancy): both directions come from ``getResellerCDR
client=<client_id>`` (the household's calls only) and go through the same
destination filter and the same timestamp normalization as ``getCDR``.
"""

import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import cast
from zoneinfo import ZoneInfo

import httpx

from app.clients.voipms import (
    VoipMsError,
    is_provider_connection_lost,
    is_provider_timeout,
)
from app.duration import format_duration
from app.models.cdr import CallDirection, CallDisposition, CallReason, CallRecord
from app.repositories.protocols import CallLookupError, CdrRepository
from app.repositories.voipms.errors import raise_if_scope_rejected
from app.repositories.voipms.models.cdr import VoipMsCDREntry, VoipMsCDRResponse
from app.repositories.voipms.routing import resolve_did_to_sub_account
from app.repositories.voipms.scope import VoipMsAccess

logger = logging.getLogger(__name__)

DISPOSITION_MAP: dict[str, CallDisposition] = {
    "ANSWERED": CallDisposition.ANSWERED,
    "NOANSWER": CallDisposition.MISSED,
    "BUSY": CallDisposition.BUSY,
    "FAILED": CallDisposition.FAILED,
}

# VoIP.ms sends the incoming caller id in SIP form: ``"Display Name" <number>``.
_CALLERID_BRACKET_RE = re.compile(r"<([^>]*)>")


def _caller_number(callerid: str) -> str:
    """Extract the dialable number from a raw VoIP.ms caller id.

    Prefer the ``<number>`` inside the SIP angle brackets, because the display
    name may itself contain digits (e.g. ``"+13035550199" <3035550199>`` —
    naively stripping non-digits would concatenate both). Falls back to the
    digits of the whole string, then to the stripped original when there are no
    digits at all (e.g. an anonymous caller), so nothing is silently dropped.
    """
    match = _CALLERID_BRACKET_RE.search(callerid)
    source = match.group(1) if match else callerid
    return re.sub(r"\D", "", source) or callerid.strip()


# --- CDR timestamp normalization (VoIP.ms-specific translation) ---------------
#
# VoIP.ms does not document what the getCDR ``timezone`` offset is relative to
# (just "offset -12..13", no stated base, no DST mention). We request
# ``timezone=0`` and empirically — verified end-to-end against a controlled call
# (2026-06-28, summer): a call truly placed at 18:02:59 UTC came back as
# ``19:02:59`` — ``timezone=0`` is true UTC PLUS the US-Eastern DST amount:
#   * EDT (summer): timezone=0 == UTC+1
#   * EST (winter): timezone=0 == UTC
# That matches VoIP.ms's one documented DST commitment — "all VoIP.ms servers are
# set to Eastern Standard Time and follow USA/Canada daylight saving" (wiki:
# Time Conditions): their GMT/0 base over-adds the Eastern DST delta in summer.
# So we recover true UTC by subtracting the US-Eastern DST offset in effect on
# the call's date (transitions follow US dates — NOT Europe/London, which would
# differ by an hour during the ~3 weeks/year US and UK DST disagree).
#
# getResellerCDR (scoped call history, WS6) is routed through the same
# normalization. WHETHER IT SHARES getCDR's QUIRK IS UNVERIFIED: a controlled
# live call plus a future-dated-row check against a real shared account is
# required before shared tenancy is used in production (spec WS6 "Call-history
# timestamps"; tracked in the spec's tasks.md). Do not infer it from a relative
# "N minutes ago" reading.
_US_EASTERN = ZoneInfo("America/New_York")
_CDR_DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def _cdr_datetime_to_utc(raw_date: str) -> str:
    """Convert a VoIP.ms getCDR datetime (requested at timezone=0) to UTC ISO 8601.

    Returns the input unchanged if it can't be parsed, so one malformed record
    never breaks the whole call log.
    """
    try:
        naive = datetime.strptime(raw_date, _CDR_DATETIME_FORMAT)
    except ValueError:
        logger.warning("Unparseable CDR date '%s'; passing through", raw_date)
        return raw_date
    # The naive value is within 1h of true UTC, so reading US-Eastern DST off it
    # (treated as UTC) is correct except within ~1h of a DST transition.
    approx = naive.replace(tzinfo=UTC)
    dst_overadd = approx.astimezone(_US_EASTERN).dst() or timedelta(0)
    return (approx - dst_overadd).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_seconds(entry: VoipMsCDREntry) -> int:
    # Pydantic guarantees entry.seconds is int; guard only against negative values.
    if entry.seconds < 0:
        logger.warning(
            "Negative seconds for CDR %s, defaulting to 0",
            entry.uniqueid,
        )
        return 0
    return entry.seconds


def _map_disposition(raw: str) -> CallDisposition:
    # VoIP.ms has sent both "NOANSWER" and "NO ANSWER"; compare without
    # spaces, underscores or hyphens.
    key = re.sub(r"[\s_-]+", "", raw).upper()
    mapped = DISPOSITION_MAP.get(key)
    if mapped is None:
        logger.warning("Unknown CDR disposition '%s', defaulting to FAILED", raw)
        return CallDisposition.FAILED
    return mapped


_TIME_CONDITION_STEP = "Routing to Time condition:"
_CONTACT_FILTER_STEP = "Caller ID custom filtering applied"
_OUTSIDE_HOURS = "Time condition did not match"
# Every time condition this app creates is named ``HB<kind>_<number>``.
_OUR_TIME_CONDITIONS = "HB"


def _read_routing(call_logs: str) -> tuple[bool, bool, CallReason | None]:
    """Read an incoming call's routing narrative.

    Returns ``(picked_up, sent_to_voicemail, reason)``. The narrative is one
    step per line, e.g. ``Routing to sub-account: …``, ``Status is
    'Answered'``, ``Failover due to 'Unreachable' status``, ``Time condition
    did not match``, ``Routing to voicemail: …`` (observed 2026-12-06). Lines
    it does not recognize are ignored, so an unfamiliar narrative yields no
    reason rather than a wrong one.
    """
    lines = [line.strip() for line in call_logs.splitlines()]
    picked_up = "Status is 'Answered'" in lines
    to_voicemail = any(
        line.startswith(("Routing to voicemail", "Failover to Voicemail"))
        for line in lines
    )
    if picked_up:
        return True, False, None
    offered_to_phone = any(line.startswith("Routing to sub-account") for line in lines)
    if offered_to_phone:
        # It was offered to the phone and nobody picked up. The failover
        # status cannot say why: a call that rang the phone until the caller
        # hung up was logged ``Channel not available`` and failed over as
        # ``Unreachable``, as for a phone that is offline (observed
        # 2026-12-07). Whether the phone is connected comes from its
        # registration.
        return False, to_voicemail, None
    # Only the hours this app set count: a time condition someone made at the
    # provider says nothing about the household's ringing hours.
    ours = False
    timed = False
    last_verdict = ""
    for line in lines:
        if line.startswith(_TIME_CONDITION_STEP):
            timed = True
            name = line.removeprefix(_TIME_CONDITION_STEP).strip()
            ours = name.startswith(_OUR_TIME_CONDITIONS)
        elif ours and line in ("Time condition matched", _OUTSIDE_HOURS):
            last_verdict = line
    if last_verdict == _OUTSIDE_HOURS:
        return False, to_voicemail, CallReason.AFTER_HOURS
    # Sent straight to voicemail: no contact's filter matched the caller and
    # no hours were consulted. That is how this app routes a number when only
    # listed callers may ring. INFERRED from the routing this app sets up; no
    # such call had been observed when this was written (2026-12-06).
    filtered = any(line.startswith(_CONTACT_FILTER_STEP) for line in lines)
    if to_voicemail and not timed and not filtered:
        return False, True, CallReason.NOT_ON_LIST
    return False, to_voicemail, None


def _classify_error(exc: BaseException) -> CallLookupError | None:
    """Translate a provider failure into a HowdyBox ``CallLookupError``.

    Returns ``None`` for non-provider errors, which should propagate unchanged
    (and surface as a generic 500 at the router).
    """
    raise_if_scope_rejected(exc)
    if is_provider_timeout(exc):
        return CallLookupError("timeout")
    if is_provider_connection_lost(exc):
        return CallLookupError("unreachable")
    if isinstance(exc, VoipMsError):
        return CallLookupError("upstream")
    if isinstance(exc, httpx.HTTPError):
        return CallLookupError("unreachable")
    return None


class VoipMsCdrRepository(CdrRepository):
    """Implements ``CdrRepository`` against VoIP.ms."""

    def __init__(self, access: VoipMsAccess, *, owns_client: bool = True) -> None:
        self._access = access
        self._client = access.client
        # False when a BoundProvider owns the client (it closes it once).
        self._owns_client = owns_client

    async def close(self) -> None:
        if self._owns_client:
            await self._client.close()

    async def fetch_calls(
        self,
        *,
        date_from: str,
        date_to: str,
        did: str | None,
        line: str | None = None,
    ) -> list[CallRecord]:
        # The DID's VoIP.ms sub-account, for outgoing filtering: the one
        # HowdyBox recorded, else worked out from the routing (which names none
        # while the number routes to voicemail or busy). Incoming calls aren't
        # tied to a sub-account in VoIP.ms, so they're fetched whole and
        # filtered by destination below.
        account = line
        if account is None and did:
            account = await resolve_did_to_sub_account(self._access, did)

        # Always request timezone=0 so the source zone is fixed and known; the
        # value is then normalized to true UTC (see _cdr_datetime_to_utc).
        client_id = self._access.client_id
        if client_id is None:
            calls = (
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
            )
        else:
            calls = (
                self._client.get_reseller_cdr(
                    client=client_id,
                    date_from=date_from,
                    date_to=date_to,
                    timezone=0,
                    calltype="incoming",
                ),
                self._client.get_reseller_cdr(
                    client=client_id,
                    date_from=date_from,
                    date_to=date_to,
                    timezone=0,
                    calltype="outgoing",
                    account=account,
                ),
            )
        results = await asyncio.gather(*calls, return_exceptions=True)

        errors = [r for r in results if isinstance(r, BaseException)]
        if errors:
            primary = errors[0]
            # Provider failure detail belongs in logs only, never in the HTTP
            # response (the router keeps responses generic).
            logger.warning("CDR fetch failed: %s", primary)
            if len(errors) > 1:
                logger.debug("Multiple CDR fetch errors; secondary: %s", errors[1])
            classified = _classify_error(primary)
            if classified is not None:
                raise classified from primary
            raise primary

        # The error filter above guarantees both results are responses, not
        # exceptions; cast to narrow for the type checker (no runtime effect, so
        # unaffected by `python -O`, unlike a bare assert).
        incoming_raw = cast(VoipMsCDRResponse, results[0])
        outgoing_raw = cast(VoipMsCDRResponse, results[1])

        if did:
            incoming = [e for e in incoming_raw.cdr if e.destination == did]
        else:
            incoming = incoming_raw.cdr

        return [self._to_record(e, CallDirection.INCOMING) for e in incoming] + [
            self._to_record(e, CallDirection.OUTGOING) for e in outgoing_raw.cdr
        ]

    def _to_record(self, entry: VoipMsCDREntry, direction: CallDirection) -> CallRecord:
        seconds = _safe_seconds(entry)
        # Incoming: the other party is in the (SIP-formatted) caller id — extract
        # the bare number so display and top-caller grouping are consistent. The
        # raw string is preserved in ``caller_id`` for the CNAM-name fallback.
        phone_number = (
            _caller_number(entry.callerid)
            if direction == CallDirection.INCOMING
            else entry.destination
        )
        disposition = _map_disposition(entry.disposition)
        sent_to_voicemail = False
        reason: CallReason | None = None
        if direction == CallDirection.INCOMING and entry.call_logs:
            picked_up, routed_to_voicemail, reason = _read_routing(entry.call_logs)
            # The routing log names voicemail whenever the call was passed on
            # to it, even if the caller had already hung up. Voicemail only
            # took the call when the provider counts it as answered: a caller
            # gone first leaves NO ANSWER and no time (checked on three
            # months of calls, 2026-12-07). Nobody in the house picked up a
            # call voicemail took, so for the household it was missed.
            if (
                disposition == CallDisposition.ANSWERED
                and routed_to_voicemail
                and not picked_up
            ):
                sent_to_voicemail = True
                disposition = CallDisposition.MISSED
        return CallRecord(
            id=entry.uniqueid,
            date=_cdr_datetime_to_utc(entry.date),
            direction=direction,
            phone_number=phone_number,
            caller_id=entry.callerid.strip(),
            contact_name=None,
            disposition=disposition,
            duration_seconds=seconds,
            duration_display=format_duration(seconds),
            sent_to_voicemail=sent_to_voicemail,
            reason=reason,
        )
