"""VoIP.ms DID-routing helpers — provider-scoped translation, shared by repositories.

Lives in the repository layer because it speaks VoIP.ms (routing strings, time
conditions, ``VoipMsClient``); services consume it downward, never the reverse.
"""

import logging

import httpx

from app.clients.voipms import VoipMsError
from app.repositories.voipms.models.diagnostics import VoipMsTimeCondition
from app.repositories.voipms.scope import VoipMsAccess

logger = logging.getLogger(__name__)


def extract_sub_account_from_routing(routing: str) -> str | None:
    """Extract a sub-account name from a VoIP.ms routing string.

    Returns the sub-account (e.g. ``"100000_VoIP"``) when routing is
    ``"account:100000_VoIP"``, otherwise ``None``.
    """
    if routing.startswith("account:"):
        return routing.removeprefix("account:")
    return None


async def owned_time_conditions(access: VoipMsAccess) -> list[VoipMsTimeCondition]:
    """The time conditions this household may use for routing resolution.

    Under ``SHARED`` tenancy (scoped access) ``getTimeConditions`` cannot be
    scoped at the provider (an unknown ``client`` parameter is silently ignored
    — it fails open), so the whole list is read and every condition whose id
    HowdyBox has not stored for the account is discarded before use. The
    unfiltered list is held for this call only: never returned, never logged.

    Under ``DEDICATED`` tenancy (``access.scope is None``) the whole provider
    account is the household's, so every condition is returned unfiltered — a
    condition made in the provider portal, or one whose stored id has drifted,
    still resolves. Provider failures propagate.
    """
    resp = await access.client.get_time_conditions()
    conditions = resp.timeconditions or []
    if access.scope is None:
        return list(conditions)
    owned = access.owned.time_conditions()
    return [tc for tc in conditions if tc.timecondition in owned]


async def resolve_did_to_sub_account(access: VoipMsAccess, did: str) -> str | None:
    """Resolve a DID to its routed sub-account, following time conditions.

    Under ``SHARED`` tenancy only time conditions stored for the account are
    followed; a condition the routing names but HowdyBox did not store (drift,
    or made by hand at the provider) is unknown — the DID then resolves to
    ``None``. Under ``DEDICATED`` tenancy every condition on the account is
    followed (see ``owned_time_conditions``).

    Returns the sub-account name or ``None`` if it cannot be determined.
    Only catches network/API errors; programming errors propagate.
    """
    client = access.client
    try:
        info = await client.get_dids_info(did=did)
        if not info.dids:
            return None
        routing = info.dids[0].routing
        acct = extract_sub_account_from_routing(routing)
        if acct:
            return acct
        # Follow time condition branches
        if routing.startswith("tc:"):
            tc_id = routing.removeprefix("tc:")
            for tc in await owned_time_conditions(access):
                if tc.timecondition == tc_id:
                    for branch in (tc.routing_match, tc.routing_nomatch):
                        acct = extract_sub_account_from_routing(branch)
                        if acct:
                            return acct
    except (httpx.HTTPError, VoipMsError) as exc:
        # Never the number (a family's phone number is personal data); the
        # error type is enough to tell an outage from a refusal.
        logger.warning(
            "Failed to resolve a number to its sub-account (%s)", type(exc).__name__
        )
    return None
