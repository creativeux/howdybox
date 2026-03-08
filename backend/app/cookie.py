from starlette.responses import Response

from app.config import settings
from app.jwt import ACCESS_TOKEN_EXPIRE_HOURS

COOKIE_NAME = "access_token"
_MAX_AGE = ACCESS_TOKEN_EXPIRE_HOURS * 3600


def set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies,
        path="/",
        max_age=_MAX_AGE,
    )


def clear_auth_cookie(response: Response) -> None:
    response.delete_cookie(
        key=COOKIE_NAME,
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies,
        path="/",
    )
