import httpx

from app.config import settings
from app.models.balance import VoipMsBalanceResponse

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
        if data.get("status") != "success":
            raise VoipMsError(
                status=data.get("status", "unknown"),
                message=data.get("message", ""),
            )
        return data

    async def get_balance(self) -> VoipMsBalanceResponse:
        data = await self._call("getBalance")
        return VoipMsBalanceResponse(**data)

    async def close(self) -> None:
        await self._http.aclose()
