import logging
from typing import Any

import httpx

from app.clients.voipms_transport import (
    BASE_URL,
    DEFAULT_TIMEOUT_SECONDS,
    IndeterminateReason,
    VoipMsError,
    VoipMsIndeterminateError,
    VoipMsTransport,
)
from app.repositories.voipms.models.balance import (
    VoipMsBalanceResponse,
    VoipMsResellerBalanceResponse,
)
from app.repositories.voipms.models.cdr import VoipMsCDRResponse
from app.repositories.voipms.models.diagnostics import (
    VoipMsBalanceAdvancedResponse,
    VoipMsCallerIDFilteringResponse,
    VoipMsCallHuntingsResponse,
    VoipMsDIDsInfoResponse,
    VoipMsDISAsResponse,
    VoipMsForwardingsResponse,
    VoipMsIVRsResponse,
    VoipMsQueuesResponse,
    VoipMsRegistrationStatusResponse,
    VoipMsRingGroupsResponse,
    VoipMsServersInfoResponse,
    VoipMsSIPURIsResponse,
    VoipMsSubAccountsResponse,
    VoipMsTimeConditionsResponse,
    VoipMsVoicemailsResponse,
)
from app.repositories.voipms.models.parental_controls import (
    VoipMsCreateVoicemailResponse,
    VoipMsSetFilteringResponse,
    VoipMsSetSubAccountResponse,
    VoipMsSetTimeConditionResponse,
)
from app.repositories.voipms.models.wizard import (
    VoipMsAvailableDIDsResponse,
    VoipMsCreateSubAccountResponse,
    VoipMsE911AddressTypesResponse,
    VoipMsE911InfoResponse,
    VoipMsE911ProvisionResponse,
    VoipMsE911ValidateResponse,
    VoipMsIPResponse,
    VoipMsOrderDIDResponse,
    VoipMsProvincesResponse,
    VoipMsRateCentersResponse,
    VoipMsStatesResponse,
)

logger = logging.getLogger(__name__)

__all__ = [
    "BASE_URL",
    "IndeterminateReason",
    "VoipMsClient",
    "VoipMsError",
    "VoipMsIndeterminateError",
    "VoipMsTransport",
    "is_provider_connection_lost",
    "is_provider_timeout",
]


def is_provider_connection_lost(exc: BaseException) -> bool:
    """True for a request whose connection dropped after it was sent. Reads
    keep reporting this as a network failure ("unreachable"), as they did
    before the transport classified it as indeterminate."""
    return (
        isinstance(exc, VoipMsIndeterminateError)
        and exc.reason == IndeterminateReason.CONNECTION_LOST
    )


def is_provider_timeout(exc: BaseException) -> bool:
    """True for a provider request that timed out, whether raised raw by httpx
    or classified by the transport as an indeterminate timeout."""
    if isinstance(exc, httpx.TimeoutException):
        return True
    return (
        isinstance(exc, VoipMsIndeterminateError)
        and exc.reason == IndeterminateReason.TIMEOUT
    )


class VoipMsClient:
    """Raw VoIP.ms API coverage over a ``VoipMsTransport`` (no logic)."""

    def __init__(
        self,
        username: str,
        password: str,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ):
        self._transport = VoipMsTransport(
            username, password, timeout=timeout, http_transport=http_transport
        )

    @property
    def _http(self) -> httpx.AsyncClient:
        # The transport's httpx client (tests patch its ``get``).
        return self._transport._http

    async def _call(self, method: str, **params: str) -> dict[str, Any]:
        return await self._transport.call(method, **params)

    async def get_balance(self) -> VoipMsBalanceResponse:
        data = await self._call("getBalance")
        return VoipMsBalanceResponse(**data)

    async def get_cdr(
        self,
        date_from: str,
        date_to: str,
        timezone: int,
        calltype: str | None = None,
        account: str | None = None,
    ) -> VoipMsCDRResponse:
        params: dict[str, str] = {
            "date_from": date_from,
            "date_to": date_to,
            "timezone": str(timezone),
            "answered": "1",
            "noanswer": "1",
            "busy": "1",
            "failed": "1",
        }
        if calltype is not None:
            params["calltype"] = calltype
        if account is not None:
            params["account"] = account
        try:
            data = await self._call("getCDR", **params)
        except VoipMsError as exc:
            if exc.status == "no_cdr":
                return VoipMsCDRResponse(status="no_cdr", cdr=[])
            raise
        return VoipMsCDRResponse(**data)

    async def get_reseller_cdr(
        self,
        client: str,
        date_from: str,
        date_to: str,
        timezone: int,
        calltype: str | None = None,
        account: str | None = None,
    ) -> VoipMsCDRResponse:
        """getResellerCDR: getCDR's parameters plus the reseller ``client``."""
        params: dict[str, str] = {
            "client": client,
            "date_from": date_from,
            "date_to": date_to,
            "timezone": str(timezone),
            "answered": "1",
            "noanswer": "1",
            "busy": "1",
            "failed": "1",
        }
        if calltype is not None:
            params["calltype"] = calltype
        if account is not None:
            params["account"] = account
        try:
            data = await self._call("getResellerCDR", **params)
        except VoipMsError as exc:
            # A reseller client with no sub-accounts yet (a household still
            # in setup) has no calls either; VoIP.ms says so as
            # ``no_subaccount`` (seen live 2026-12-07).
            if exc.status in ("no_cdr", "no_subaccount") and not isinstance(
                exc, VoipMsIndeterminateError
            ):
                return VoipMsCDRResponse(status=exc.status, cdr=[])
            raise
        return VoipMsCDRResponse(**data)

    async def get_reseller_balance(self, client: str) -> VoipMsResellerBalanceResponse:
        data = await self._call("getResellerBalance", client=client)
        return VoipMsResellerBalanceResponse(**data)

    async def get_registration_status(
        self, account: str
    ) -> VoipMsRegistrationStatusResponse:
        data = await self._call("getRegistrationStatus", account=account)
        return VoipMsRegistrationStatusResponse(**data)

    async def get_sub_accounts(
        self, account: str | None = None
    ) -> VoipMsSubAccountsResponse:
        params: dict[str, str] = {}
        if account is not None:
            params["account"] = account
        data = await self._call("getSubAccounts", **params)
        return VoipMsSubAccountsResponse(**data)

    async def get_servers_info(
        self, server_pop: str | None = None
    ) -> VoipMsServersInfoResponse:
        params: dict[str, str] = {}
        if server_pop is not None:
            params["server_pop"] = server_pop
        data = await self._call("getServersInfo", **params)
        return VoipMsServersInfoResponse(**data)

    async def get_dids_info(
        self, did: str | None = None, client: str | None = None
    ) -> VoipMsDIDsInfoResponse:
        params: dict[str, str] = {}
        if client is not None:
            params["client"] = client
        if did is not None:
            params["did"] = did
        try:
            data = await self._call("getDIDsInfo", **params)
        except VoipMsError as exc:
            # Listing every number (no ``did``): VoIP.ms answers an empty
            # listing with ``no_did`` (a reseller client with no numbers yet,
            # seen live 2026-12-07). A lookup of one number keeps the error,
            # which callers read as "that number is not here".
            if (
                did is None
                and exc.status == "no_did"
                and not isinstance(exc, VoipMsIndeterminateError)
            ):
                return VoipMsDIDsInfoResponse(status="no_did", dids=[])
            raise
        return VoipMsDIDsInfoResponse(**data)

    async def get_balance_advanced(self) -> VoipMsBalanceAdvancedResponse:
        data = await self._call("getBalance", advanced="true")
        return VoipMsBalanceAdvancedResponse(**data)

    async def get_caller_id_filtering(
        self, account: str | None = None, did: str | None = None
    ) -> VoipMsCallerIDFilteringResponse:
        params: dict[str, str] = {}
        if account:
            params["account"] = account
        if did:
            params["did"] = did
        try:
            data = await self._call("getCallerIDFiltering", **params)
        except VoipMsError as exc:
            if exc.status in ("no_filtering", "no_filter"):
                return VoipMsCallerIDFilteringResponse(status=exc.status)
            raise
        return VoipMsCallerIDFilteringResponse(**data)

    async def get_time_conditions(
        self, account: str | None = None
    ) -> VoipMsTimeConditionsResponse:
        params: dict[str, str] = {}
        if account:
            params["account"] = account
        try:
            data = await self._call("getTimeConditions", **params)
        except VoipMsError as exc:
            if exc.status == "no_timecondition":
                return VoipMsTimeConditionsResponse(status="no_timecondition")
            raise
        return VoipMsTimeConditionsResponse(**data)

    async def get_voicemails(self) -> VoipMsVoicemailsResponse:
        try:
            data = await self._call("getVoicemails")
        except VoipMsError as exc:
            if exc.status == "no_voicemail":
                return VoipMsVoicemailsResponse(status="no_voicemail")
            raise
        return VoipMsVoicemailsResponse(**data)

    async def get_ring_groups(self) -> VoipMsRingGroupsResponse:
        try:
            data = await self._call("getRingGroups")
        except VoipMsError as exc:
            if exc.status == "no_ringgroup":
                return VoipMsRingGroupsResponse(status="no_ringgroup")
            raise
        return VoipMsRingGroupsResponse(**data)

    async def get_ivrs(self) -> VoipMsIVRsResponse:
        try:
            data = await self._call("getIVRs")
        except VoipMsError as exc:
            if exc.status == "no_ivr":
                return VoipMsIVRsResponse(status="no_ivr")
            raise
        return VoipMsIVRsResponse(**data)

    async def get_forwardings(self) -> VoipMsForwardingsResponse:
        try:
            data = await self._call("getForwardings")
        except VoipMsError as exc:
            if exc.status == "no_forwarding":
                return VoipMsForwardingsResponse(status="no_forwarding")
            raise
        return VoipMsForwardingsResponse(**data)

    async def set_sub_account(self, **params: str) -> VoipMsSetSubAccountResponse:
        data = await self._call("setSubAccount", **params)
        return VoipMsSetSubAccountResponse(**data)

    async def get_call_huntings(self) -> VoipMsCallHuntingsResponse:
        try:
            data = await self._call("getCallHuntings")
        except VoipMsError as exc:
            if exc.status == "no_callhunting":
                return VoipMsCallHuntingsResponse(status="no_callhunting")
            raise
        return VoipMsCallHuntingsResponse(**data)

    async def get_queues(self) -> VoipMsQueuesResponse:
        try:
            data = await self._call("getQueues")
        except VoipMsError as exc:
            if exc.status == "no_queue":
                return VoipMsQueuesResponse(status="no_queue")
            raise
        return VoipMsQueuesResponse(**data)

    async def get_disas(self) -> VoipMsDISAsResponse:
        try:
            data = await self._call("getDISAs")
        except VoipMsError as exc:
            if exc.status == "no_disa":
                return VoipMsDISAsResponse(status="no_disa")
            raise
        return VoipMsDISAsResponse(**data)

    async def get_sip_uris(self) -> VoipMsSIPURIsResponse:
        try:
            data = await self._call("getSIPURIs")
        except VoipMsError as exc:
            if exc.status == "no_sipuri":
                return VoipMsSIPURIsResponse(status="no_sipuri")
            raise
        return VoipMsSIPURIsResponse(**data)

    # --- Parental controls write methods ---

    async def set_caller_id_filtering(
        self,
        callerid: str,
        did: str,
        routing: str,
        note: str = "",
        filtering: str | None = None,
    ) -> VoipMsSetFilteringResponse:
        """Create a filter, or with ``filtering`` change that one in place
        (the API's ``filter`` parameter; an unknown id is ``invalid_filter``
        and creates nothing, observed 2026-12-06)."""
        params: dict[str, str] = {
            "callerid": callerid,
            "did": did,
            "routing": routing,
            "note": note,
        }
        if filtering is not None:
            params["filter"] = filtering
        data = await self._call("setCallerIDFiltering", **params)
        return VoipMsSetFilteringResponse(**data)

    async def del_caller_id_filtering(self, filtering: str) -> None:
        await self._call("delCallerIDFiltering", filtering=filtering)

    async def set_time_condition(
        self,
        name: str,
        routing_match: str,
        routing_nomatch: str,
        starthour: str,
        startminute: str,
        endhour: str,
        endminute: str,
        weekdaystart: str,
        weekdayend: str,
        timecondition: str | None = None,
    ) -> VoipMsSetTimeConditionResponse:
        params: dict[str, str] = {
            "name": name,
            "routing_match": routing_match,
            "routing_nomatch": routing_nomatch,
            "starthour": starthour,
            "startminute": startminute,
            "endhour": endhour,
            "endminute": endminute,
            "weekdaystart": weekdaystart,
            "weekdayend": weekdayend,
        }
        if timecondition is not None:
            params["timecondition"] = timecondition
        data = await self._call("setTimeCondition", **params)
        return VoipMsSetTimeConditionResponse(**data)

    async def del_time_condition(self, timecondition: str) -> None:
        try:
            await self._call("delTimeCondition", timecondition=timecondition)
        except VoipMsError as exc:
            if exc.status == "invalid_timecondition":
                logger.warning(
                    "Time condition %s already deleted (possible config drift)",
                    timecondition,
                )
                return
            raise

    async def set_did_routing(self, did: str, routing: str) -> None:
        await self._call("setDIDRouting", did=did, routing=routing)

    async def create_voicemail(
        self,
        digits: str,
        name: str,
        password: str,
        email: str = "",
    ) -> VoipMsCreateVoicemailResponse:
        params: dict[str, str] = {
            "digits": digits,
            "name": name,
            "password": password,
        }
        if email:
            params["email"] = email
        data = await self._call("createVoicemail", **params)
        return VoipMsCreateVoicemailResponse(**data)

    # --- Wizard methods ---

    async def get_ip(self) -> VoipMsIPResponse:
        """Get our server's public IP."""
        data = await self._call("getIP")
        return VoipMsIPResponse(**data)

    async def get_states(self) -> VoipMsStatesResponse:
        data = await self._call("getStates")
        return VoipMsStatesResponse(**data)

    async def get_provinces(self) -> VoipMsProvincesResponse:
        data = await self._call("getProvinces")
        return VoipMsProvincesResponse(**data)

    async def get_rate_centers_usa(self, state: str) -> VoipMsRateCentersResponse:
        data = await self._call("getRateCentersUSA", state=state)
        return VoipMsRateCentersResponse(**data)

    async def get_rate_centers_can(self, province: str) -> VoipMsRateCentersResponse:
        data = await self._call("getRateCentersCAN", province=province)
        return VoipMsRateCentersResponse(**data)

    async def get_dids_usa(
        self,
        state: str,
        ratecenter: str | None = None,
    ) -> VoipMsAvailableDIDsResponse:
        params: dict[str, str] = {"state": state}
        if ratecenter is not None:
            params["ratecenter"] = ratecenter
        data = await self._call("getDIDsUSA", **params)
        return VoipMsAvailableDIDsResponse(**data)

    async def get_dids_can(
        self,
        province: str,
        ratecenter: str | None = None,
    ) -> VoipMsAvailableDIDsResponse:
        params: dict[str, str] = {"province": province}
        if ratecenter is not None:
            params["ratecenter"] = ratecenter
        data = await self._call("getDIDsCAN", **params)
        return VoipMsAvailableDIDsResponse(**data)

    async def order_did(
        self,
        did: str,
        routing: str,
        pop: str,
        dialtime: int,
        cnam: int,
        billing_type: int,
        test: bool = False,
        account: str | None = None,
        monthly: str | None = None,
        setup: str | None = None,
        minute: str | None = None,
    ) -> VoipMsOrderDIDResponse:
        """orderDID. ``account`` (a reseller sub-account) with ``monthly`` /
        ``setup`` / ``minute`` also connects the number to that sub-account's
        reseller client in the same call."""
        params: dict[str, str] = {
            "did": did,
            "routing": routing,
            "pop": pop,
            "dialtime": str(dialtime),
            "cnam": str(cnam),
            "billing_type": str(billing_type),
        }
        if test:
            params["test"] = "1"
        if account is not None:
            params["account"] = account
        if monthly is not None:
            params["monthly"] = monthly
        if setup is not None:
            params["setup"] = setup
        if minute is not None:
            params["minute"] = minute
        data = await self._call("orderDID", **params)
        return VoipMsOrderDIDResponse(**data)

    async def create_sub_account(
        self,
        username: str,
        protocol: str,
        auth_type: str,
        password: str,
        device_type: str,
        lock_international: str,
        international_route: str,
        music_on_hold: str,
        allowed_codecs: str,
        dtmf_mode: str,
        nat: str,
        canada_routing: str | None = None,
        description: str | None = None,
        reseller_client: str | None = None,
        reseller_package: str | None = None,
        reseller_nextbilling: str | None = None,
    ) -> VoipMsCreateSubAccountResponse:
        params: dict[str, str] = {
            "username": username,
            "protocol": protocol,
            "auth_type": auth_type,
            "password": password,
            "device_type": device_type,
            "lock_international": lock_international,
            "international_route": international_route,
            "music_on_hold": music_on_hold,
            "allowed_codecs": allowed_codecs,
            "dtmf_mode": dtmf_mode,
            "nat": nat,
        }
        if canada_routing is not None:
            params["canada_routing"] = canada_routing
        if description is not None:
            params["description"] = description
        if reseller_client is not None:
            params["reseller_client"] = reseller_client
        if reseller_package is not None:
            params["reseller_package"] = reseller_package
        if reseller_nextbilling is not None:
            params["reseller_nextbilling"] = reseller_nextbilling
        data = await self._call("createSubAccount", **params)
        return VoipMsCreateSubAccountResponse(**data)

    async def del_sub_account(self, id: str) -> None:
        """Delete a sub-account by ID."""
        await self._call("delSubAccount", id=id)

    async def e911_address_types(self) -> VoipMsE911AddressTypesResponse:
        data = await self._call("e911AddressTypes")
        return VoipMsE911AddressTypesResponse(**data)

    async def e911_validate(
        self, did: str, **address_params: str
    ) -> VoipMsE911ValidateResponse:
        data = await self._call("e911Validate", did=did, **address_params)
        return VoipMsE911ValidateResponse(**data)

    async def e911_provision(
        self, did: str, **address_params: str
    ) -> VoipMsE911ProvisionResponse:
        data = await self._call("e911Provision", did=did, **address_params)
        return VoipMsE911ProvisionResponse(**data)

    async def e911_update(
        self, did: str, **address_params: str
    ) -> VoipMsE911ProvisionResponse:
        data = await self._call("e911Update", did=did, **address_params)
        return VoipMsE911ProvisionResponse(**data)

    async def e911_info(self, did: str) -> VoipMsE911InfoResponse:
        data = await self._call("e911Info", did=did)
        return VoipMsE911InfoResponse(**data)

    async def close(self) -> None:
        await self._transport.close()
