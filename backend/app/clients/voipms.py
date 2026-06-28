import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.models.balance import VoipMsBalanceResponse
from app.models.cdr import VoipMsCDRResponse
from app.models.diagnostics import (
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
from app.models.parental_controls import (
    VoipMsCreateVoicemailResponse,
    VoipMsSetFilteringResponse,
    VoipMsSetSubAccountResponse,
    VoipMsSetTimeConditionResponse,
)
from app.models.voipms_wizard import (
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

BASE_URL = "https://voip.ms/api/v1/rest.php"


# --- CDR timestamp normalization (VoIP.ms-provider-specific) ------------------
#
# This is the single home for "how VoIP.ms represents call times". The domain
# contract is that ``CallRecord.date`` is always UTC ISO-8601; each provider's
# adapter is responsible for converting ITS source timezone to UTC. A future CDR
# provider declares its own normalization here-equivalent and nothing else in the
# app needs to change.
#
# VoIP.ms does not document what the getCDR ``timezone`` offset is relative to
# (it's just "offset -12..13", no stated base, no DST mention). We request
# ``timezone=0`` and empirically — verified end-to-end against a controlled call
# (2026-06-28, summer): a call truly placed at 18:02:59 UTC came back as
# ``19:02:59`` — ``timezone=0`` is true UTC PLUS the US-Eastern DST amount:
#   * EDT (summer): timezone=0 == UTC+1
#   * EST (winter): timezone=0 == UTC
# That matches VoIP.ms's one documented DST commitment — "all VoIP.ms servers are
# set to Eastern Standard Time and follow USA/Canada daylight saving" (wiki:
# Time Conditions): their GMT/0 base over-adds the Eastern DST delta in summer.
# So we recover true UTC by subtracting the US-Eastern DST offset in effect on
# the call's date (transitions follow US dates, which is why this is NOT modeled
# as Europe/London — that would differ by an hour during the ~3 transition weeks
# where US and UK DST disagree).
_US_EASTERN = ZoneInfo("America/New_York")
_CDR_DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def cdr_datetime_to_utc(raw_date: str) -> str:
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


class VoipMsError(Exception):
    def __init__(self, status: str, message: str = ""):
        self.status = status
        self.message = message
        super().__init__(f"VoIP.ms API error: {status} {message}".strip())


class VoipMsClient:
    def __init__(
        self,
        username: str,
        password: str,
    ):
        self._username = username
        self._password = password
        self._http = httpx.AsyncClient(timeout=30.0)

    async def _call(self, method: str, **params: str) -> dict[str, Any]:
        params_with_auth = {
            "api_username": self._username,
            "api_password": self._password,
            "method": method,
            **params,
        }
        response = await self._http.get(BASE_URL, params=params_with_auth)
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            # HTTPStatusError stringifies the full request URL, which carries
            # api_username/api_password in the query string. Convert it to a
            # credential-free domain error at the source so nothing downstream
            # logs the URL. `from None` drops the chained httpx exception.
            raise VoipMsError(
                status="http_error",
                message=f"VoIP.ms returned HTTP {exc.response.status_code}",
            ) from None
        data = response.json()
        if data.get("status") != "success":
            # VoIP.ms may return error details in message, description, or both
            parts = [
                data.get("message", ""),
                data.get("description", ""),
            ]
            message = " — ".join(p for p in parts if p)
            # Log only the status code, never the full response (it can carry
            # sub-account names, DIDs, and voicemail emails).
            logger.debug(
                "VoIP.ms API returned non-success status: %s", data.get("status")
            )
            raise VoipMsError(
                status=data.get("status", "unknown"),
                message=message,
            )
        return data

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

    async def get_dids_info(self, did: str | None = None) -> VoipMsDIDsInfoResponse:
        params: dict[str, str] = {}
        if did is not None:
            params["did"] = did
        data = await self._call("getDIDsInfo", **params)
        return VoipMsDIDsInfoResponse(**data)

    async def get_balance_advanced(self) -> VoipMsBalanceAdvancedResponse:
        data = await self._call("getBalance", advanced="true")
        return VoipMsBalanceAdvancedResponse(**data)

    async def get_caller_id_filtering(
        self, account: str
    ) -> VoipMsCallerIDFilteringResponse:
        try:
            data = await self._call("getCallerIDFiltering", account=account)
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
    ) -> VoipMsSetFilteringResponse:
        data = await self._call(
            "setCallerIDFiltering",
            callerid=callerid,
            did=did,
            routing=routing,
            note=note,
        )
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
    ) -> VoipMsOrderDIDResponse:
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

    async def e911_info(self, did: str) -> VoipMsE911InfoResponse:
        data = await self._call("e911Info", did=did)
        return VoipMsE911InfoResponse(**data)

    async def close(self) -> None:
        await self._http.aclose()
