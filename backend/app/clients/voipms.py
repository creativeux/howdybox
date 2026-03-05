import logging

import httpx

from app.config import settings
from app.models.balance import VoipMsBalanceResponse
from app.models.cdr import VoipMsCDRResponse
from app.models.diagnostics import (
    VoipMsDIDsInfoResponse,
    VoipMsRegistrationStatusResponse,
    VoipMsServersInfoResponse,
    VoipMsSubAccountsResponse,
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

    async def _call(self, method: str, **params: str) -> dict:
        params_with_auth = {
            "api_username": self._username,
            "api_password": self._password,
            "method": method,
            **params,
        }
        response = await self._http.get(BASE_URL, params=params_with_auth)
        response.raise_for_status()
        data = response.json()
        logger.debug("VoIP.ms %s response keys: %s", method, list(data.keys()))
        for key, val in data.items():
            if key == "status":
                continue
            if isinstance(val, list) and val:
                logger.debug(
                    "VoIP.ms %s[%s][0] keys: %s", method, key, list(val[0].keys())
                )
            elif isinstance(val, dict):
                logger.debug("VoIP.ms %s[%s] keys: %s", method, key, list(val.keys()))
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

    async def get_servers_info(self) -> VoipMsServersInfoResponse:
        data = await self._call("getServersInfo")
        return VoipMsServersInfoResponse(**data)

    async def get_dids_info(self, did: str | None = None) -> VoipMsDIDsInfoResponse:
        params: dict[str, str] = {}
        if did is not None:
            params["did"] = did
        data = await self._call("getDIDsInfo", **params)
        return VoipMsDIDsInfoResponse(**data)

    async def close(self) -> None:
        await self._http.aclose()
