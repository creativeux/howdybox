"""VoIP.ms DID-routing helpers — provider-scoped translation, shared by repositories.

Lives in the repository layer because it speaks VoIP.ms (routing strings, time
conditions, ``VoipMsClient``); services consume it downward, never the reverse.
"""

import logging

import httpx

from app.clients.voipms import VoipMsClient, VoipMsError

logger = logging.getLogger(__name__)


def extract_sub_account_from_routing(routing: str) -> str | None:
    """Extract a sub-account name from a VoIP.ms routing string.

    Returns the sub-account (e.g. ``"100000_VoIP"``) when routing is
    ``"account:100000_VoIP"``, otherwise ``None``.
    """
    if routing.startswith("account:"):
        return routing.removeprefix("account:")
    return None


async def resolve_did_to_sub_account(client: VoipMsClient, did: str) -> str | None:
    """Resolve a DID to its routed sub-account, following time conditions.

    Returns the sub-account name or ``None`` if it cannot be determined.
    Only catches network/API errors; programming errors propagate.
    """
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
            tc_result = await client.get_time_conditions()
            tc_id = routing.removeprefix("tc:")
            for tc in tc_result.timeconditions or []:
                if tc.timecondition == tc_id:
                    for branch in (tc.routing_match, tc.routing_nomatch):
                        acct = extract_sub_account_from_routing(branch)
                        if acct:
                            return acct
    except (httpx.HTTPError, VoipMsError):
        logger.warning("Failed to resolve DID %s to sub-account", did, exc_info=True)
    return None
