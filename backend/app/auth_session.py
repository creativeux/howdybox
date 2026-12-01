"""Issue a session: the response core's own login returns (extension seam S3).

``session_response`` is the one way to build a session response. Core's
``/auth/register``, ``/auth/login``, ``/auth/token`` and ``/auth/refresh`` use
it, and an extension that signs a person up itself (``AuthService
.register_member``) returns it too, so nobody sets auth cookies by hand.
"""

import uuid

from fastapi.responses import JSONResponse

from app.cookie import set_auth_cookie, set_refresh_cookie
from app.jwt import ACCESS_TOKEN_EXPIRE_MINUTES, create_access_token
from app.models.user import TokenResponse


def session_response(user_id: uuid.UUID, refresh_token: str) -> JSONResponse:
    """The JSON body and httpOnly cookies core's own login returns: creates
    the access token for user_id and sets both cookies."""
    body = TokenResponse(expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    response = JSONResponse(content=body.model_dump())
    set_auth_cookie(response, create_access_token(user_id))
    set_refresh_cookie(response, refresh_token)
    return response
