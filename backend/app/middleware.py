from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

_UNSAFE_METHODS = frozenset({"POST", "PUT", "DELETE", "PATCH"})


class CSRFHeaderMiddleware(BaseHTTPMiddleware):
    """Require ``X-Requested-With: XMLHttpRequest`` on state-changing requests.

    Browsers block cross-origin custom headers unless explicitly allowed by
    CORS, so this acts as a defense-in-depth CSRF mitigation on top of
    ``SameSite=Lax`` cookies.
    """

    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        if request.method in _UNSAFE_METHODS:
            if request.headers.get("X-Requested-With") != "XMLHttpRequest":
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Missing required X-Requested-With header"},
                )
        return await call_next(request)
