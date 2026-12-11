"""VoIP.ms request transport (WS6) — a public, semver-stable contract.

The security-sensitive request path, extracted from ``VoipMsClient`` so an
extension that needs a provider method the core does not wrap builds on the
same code instead of copying it:

- credential injection (``api_username`` / ``api_password``) and the base URL;
- the ``httpx`` client lifecycle (one client per transport, ``close()`` once);
- credential-free error conversion: ``httpx.HTTPStatusError`` stringifies the
  full request URL, which carries the API password in its query string, so
  every failure is converted at the source into a ``VoipMsError`` whose text
  names no URL and no credential, with the httpx exception never chained;
- the WS7 classification of a sent request whose outcome is unknown
  (``VoipMsIndeterminateError``).

``VoipMsClient`` composes a transport; behaviour is unchanged from when this
code lived in the client.

**For extension authors:** an ``httpx`` exception raised by the underlying
client carries ``exc.request``, whose URL includes ``api_password``. Every
error this transport raises has been stripped of it (pre-send failures are
re-raised as the same ``httpx`` type with no ``request``), but never log
``exc.request`` / its URL from an ``httpx`` error you obtain any other way
(e.g. your own ``httpx`` client or event hooks).
"""

import logging
import time
from enum import StrEnum
from typing import Any

import httpx

from app.clients.log_redaction import install_http_log_redaction
from app.local_origin import is_local_mock_origin

# The request URL carries api_password: never let httpx/httpcore log it, in
# any process that uses this transport (not only one that imported app.main).
install_http_log_redaction()

logger = logging.getLogger(__name__)

# One INFO line per API call, for measuring VoIP.ms reliability over time:
#   voipms_call method=<name> outcome=<outcome> duration_ms=<n>
# ``outcome`` is ``success``, VoIP.ms's status code (e.g. ``invalid_did``),
# ``indeterminate:<reason>`` (timeout, connection_lost, empty_body, ...) or
# ``not_sent:<httpx error type>``. Never parameters, messages or credentials.
# A dedicated logger so it can be filtered or silenced on its own.
metrics_logger = logging.getLogger("app.metrics.voipms")

BASE_URL = "https://voip.ms/api/v1/rest.php"
API_PATH = "/api/v1/rest.php"

# A provider mock's origin (``PROVIDER_MOCK``), or None for VoIP.ms itself.
# Set only through ``set_api_origin``, which accepts local addresses only;
# ``api_url`` checks it again before every call, so a value that reached here
# some other way can never carry real credentials off the machine.
_api_origin: str | None = None

DEFAULT_TIMEOUT_SECONDS = 30.0


class ApiOriginRefusedError(ValueError):
    """A provider mock origin that is not a local address."""


def set_api_origin(origin: str) -> None:
    """Send every call to a provider mock at ``origin`` (local only)."""
    if not is_local_mock_origin(origin):
        raise ApiOriginRefusedError(
            "A VoIP.ms mock must be on this machine or its compose network"
        )
    global _api_origin
    _api_origin = origin.rstrip("/")


def reset_api_origin() -> None:
    """Send calls to VoIP.ms again (tests)."""
    global _api_origin
    _api_origin = None


def api_url() -> str:
    """Where calls go now: VoIP.ms, or a local provider mock.

    Reads ``BASE_URL`` when no mock is set, so a test that replaces the module
    constant still controls it.
    """
    if _api_origin is None:
        return BASE_URL
    if not is_local_mock_origin(_api_origin):
        raise ApiOriginRefusedError("Refusing to send to a non-local VoIP.ms mock")
    return f"{_api_origin}{API_PATH}"


class VoipMsError(Exception):
    def __init__(self, status: str, message: str = ""):
        self.status = status
        self.message = message
        # The API method that failed, stamped by ``VoipMsTransport.call`` for
        # diagnostics. Never carries parameters or credentials.
        self.method = ""
        super().__init__(f"VoIP.ms API error: {status} {message}".strip())


class IndeterminateReason(StrEnum):
    """Why the outcome of a sent request is unknown."""

    TIMEOUT = "timeout"
    CONNECTION_LOST = "connection_lost"
    EMPTY_BODY = "empty_body"
    INVALID_BODY = "invalid_body"
    SERVER_ERROR = "server_error"


class VoipMsIndeterminateError(VoipMsError):
    """The request was sent; whether it applied is unknown.

    Raised for a timeout or connection loss after the request was sent, an
    empty or non-JSON body, and HTTP 5xx. Subclasses ``VoipMsError`` so every
    existing failure path still catches it; writes that create or buy
    something resolve it by reading provider state (see the repositories).
    """

    def __init__(self, reason: IndeterminateReason, status: str, message: str):
        self.reason = reason
        super().__init__(status=status, message=message)


def _credential_free(exc: httpx.RequestError) -> httpx.RequestError:
    """The same httpx error type with a fixed message and no ``request``."""
    return type(exc)(f"VoIP.ms request failed before sending ({type(exc).__name__})")


class VoipMsTransport:
    """Authenticated GET requests to the VoIP.ms REST endpoint.

    ``call(method, **params)`` returns the decoded success payload or raises
    ``VoipMsError`` / ``VoipMsIndeterminateError`` (pre-send connect and pool
    failures propagate as raw httpx errors: the request never left).
    """

    def __init__(
        self,
        username: str,
        password: str,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """``http_transport`` replaces the network below httpx (default: the
        real network). A local mock or a test supplies one; the request,
        classification and redaction paths above it are unchanged."""
        self._username = username
        self._password = password
        self._http = httpx.AsyncClient(timeout=timeout, transport=http_transport)

    def __repr__(self) -> str:
        # Never render the credentials.
        return "VoipMsTransport()"

    async def call(self, method: str, **params: str) -> dict[str, Any]:
        started = time.perf_counter()
        outcome = "success"
        try:
            return await self._call(method, **params)
        except VoipMsIndeterminateError as exc:
            outcome = f"indeterminate:{exc.reason.value}"
            if not exc.method:
                exc.method = method
            raise
        except VoipMsError as exc:
            outcome = exc.status or "unknown"
            if not exc.method:
                exc.method = method
            raise
        except httpx.RequestError as exc:
            outcome = f"not_sent:{type(exc).__name__}"
            raise
        except Exception as exc:
            outcome = f"error:{type(exc).__name__}"
            raise
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000)
            metrics_logger.info(
                "voipms_call method=%s outcome=%s duration_ms=%d",
                method,
                outcome,
                duration_ms,
            )

    async def _call(self, method: str, **params: str) -> dict[str, Any]:
        params_with_auth = {
            "api_username": self._username,
            "api_password": self._password,
            "method": method,
            **params,
        }
        url = api_url()  # before anything is sent: a refusal sends nothing
        try:
            response = await self._http.get(url, params=params_with_auth)
        except (httpx.ReadTimeout, httpx.WriteTimeout):
            raise VoipMsIndeterminateError(
                IndeterminateReason.TIMEOUT,
                status="timeout",
                message="VoIP.ms request timed out",
            ) from None
        except (httpx.ReadError, httpx.WriteError, httpx.RemoteProtocolError):
            raise VoipMsIndeterminateError(
                IndeterminateReason.CONNECTION_LOST,
                status="connection_lost",
                message="Connection to VoIP.ms lost",
            ) from None
        except httpx.RequestError as exc:
            # Never sent (connect/pool timeout, connect error, …): a definite
            # failure, classified downstream by its httpx type — unchanged.
            # Re-raised as the same type *without* its ``request``, whose URL
            # carries the API password, and without chaining the original.
            raise _credential_free(exc) from None
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            # HTTPStatusError stringifies the full request URL, which carries
            # api_username/api_password in the query string. Convert it to a
            # credential-free domain error at the source so nothing downstream
            # logs the URL. `from None` drops the chained httpx exception.
            code = exc.response.status_code
            message = f"VoIP.ms returned HTTP {code}"
            if code >= 500:
                # An edge 5xx can front a write that did apply.
                raise VoipMsIndeterminateError(
                    IndeterminateReason.SERVER_ERROR,
                    status="http_error",
                    message=message,
                ) from None
            raise VoipMsError(status="http_error", message=message) from None
        if not response.content.strip():
            raise VoipMsIndeterminateError(
                IndeterminateReason.EMPTY_BODY,
                status="invalid_response",
                message="VoIP.ms returned an empty response",
            )
        try:
            data = response.json()
        except ValueError:
            raise VoipMsIndeterminateError(
                IndeterminateReason.INVALID_BODY,
                status="invalid_response",
                message="VoIP.ms returned a non-JSON response",
            ) from None
        if not isinstance(data, dict):
            raise VoipMsIndeterminateError(
                IndeterminateReason.INVALID_BODY,
                status="invalid_response",
                message="VoIP.ms returned an unexpected response",
            )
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

    async def close(self) -> None:
        await self._http.aclose()
