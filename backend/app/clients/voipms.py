import logging
from typing import Any

import httpx

from app.config import settings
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

logger = logging.getLogger(__name__)

BASE_URL = "https://voip.ms/api/v1/rest.php"


class VoipMsError(Exception):
    def __init__(self, status: str, message: str = ""):
        self.status = status
        self.message = message
        super().__init__(f"VoIP.ms API error: {status} {message}".strip())


class VoipMsClient:
    def __init__(
        self,
        username: str = "",
        password: str = "",
    ):
        self._username = username or settings.voipms_username
        self._password = password or settings.voipms_password
        self._http = httpx.AsyncClient(timeout=30.0)

    async def _call(self, method: str, **params: str) -> dict[str, Any]:
        params_with_auth = {
            "api_username": self._username,
            "api_password": self._password,
            "method": method,
            **params,
        }
        response = await self._http.get(BASE_URL, params=params_with_auth)
        response.raise_for_status()
        data = response.json()
        if data.get("status") != "success":
            raise VoipMsError(
                status=data.get("status", "unknown"),
                message=data.get("message", ""),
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

    async def close(self) -> None:
        await self._http.aclose()
