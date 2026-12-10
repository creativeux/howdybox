"""What a mocked call produces, independent of how it travels.

A handler answers with a payload (``Reply``) or a provider error status
(``StatusError``, raised as ``ProviderStatus``). A fault can replace that
answer with something only the wire can carry: an HTTP status, an empty or
unreadable body, no answer at all (``Hang``) or a connection cut mid-answer
(``Drop``). Both front ends (in-process, HTTP) turn every outcome into the
same failure the provider's real client sees.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import JsonValue

Payload = Mapping[str, JsonValue]


class ProviderStatus(Exception):
    """Raised by a handler for a provider error status (e.g. ``invalid_did``)."""

    def __init__(self, status: str, message: str = "") -> None:
        super().__init__(status)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class Reply:
    payload: Payload


@dataclass(frozen=True)
class StatusError:
    status: str
    message: str = ""


@dataclass(frozen=True)
class HttpStatus:
    code: int


@dataclass(frozen=True)
class EmptyBody:
    pass


@dataclass(frozen=True)
class InvalidJson:
    pass


@dataclass(frozen=True)
class Hang:
    """No answer: the client's own timeout decides what happens."""


@dataclass(frozen=True)
class Drop:
    """The connection is cut part-way through the answer."""


ConnectionFault = Hang | Drop
Outcome = Reply | StatusError | HttpStatus | EmptyBody | InvalidJson | Hang | Drop

INVALID_JSON_BODY = b"<html><body>Service temporarily unavailable</body></html>"


@dataclass(frozen=True)
class RawResponse:
    status_code: int
    body: bytes
    media_type: str = "application/json"


def outcome_label(outcome: Outcome) -> str:
    """A short, value-free name for logs and the call log."""
    match outcome:
        case Reply():
            return "success"
        case StatusError(status=status):
            return status
        case HttpStatus(code=code):
            return f"http_{code}"
        case EmptyBody():
            return "empty"
        case InvalidJson():
            return "invalid_json"
        case Hang():
            return "hang"
        case Drop():
            return "drop"
