"""Provider credentials never reach httpx/httpcore logs, whatever their level.

Independent of import order: each test forces the loggers down to DEBUG
(as a later logging configuration could) before exercising the transport.
"""

import logging

import httpx
import pytest

from app.clients.log_redaction import (
    REDACTED,
    install_http_log_redaction,
    redact_query_strings,
)
from app.clients.voipms_transport import VoipMsTransport

SECRET = "transport-secret-api-password-xyz"


@pytest.fixture
def loud_http_loggers():
    saved = {n: logging.getLogger(n).level for n in ("httpx", "httpcore")}
    for name in saved:
        logging.getLogger(name).setLevel(logging.DEBUG)
    yield
    for name, level in saved.items():
        logging.getLogger(name).setLevel(level)


async def test_request_url_is_redacted_even_at_debug(
    loud_http_loggers, caplog: pytest.LogCaptureFixture
) -> None:
    transport = VoipMsTransport("user@example.com", SECRET)
    transport._http = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"status": "success"})
        )
    )
    with caplog.at_level(logging.DEBUG):
        await transport.call("getBalance", note=SECRET)
    http_lines = [r for r in caplog.records if r.name.startswith("httpx")]
    assert http_lines, "httpx should still log the request (redacted)"
    assert all(REDACTED in r.getMessage() for r in http_lines)
    assert SECRET not in caplog.text
    assert "api_password" not in caplog.text


def test_install_is_idempotent_and_raises_low_levels() -> None:
    logging.getLogger("httpx").setLevel(logging.DEBUG)
    install_http_log_redaction()
    install_http_log_redaction()
    httpx_logger = logging.getLogger("httpx")
    assert httpx_logger.level == logging.WARNING
    redacting = [f for f in httpx_logger.filters if "Redacting" in type(f).__name__]
    assert len(redacting) == 1


def test_install_keeps_a_stricter_level() -> None:
    logging.getLogger("httpx").setLevel(logging.ERROR)
    install_http_log_redaction()
    assert logging.getLogger("httpx").level == logging.ERROR
    logging.getLogger("httpx").setLevel(logging.WARNING)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            'HTTP Request: GET https://voip.ms/api/v1/rest.php?api_password=s&x=1 "OK"',
            'HTTP Request: GET https://voip.ms/api/v1/rest.php?[redacted] "OK"',
        ),
        ("no query here", "no query here"),
        ("a?b=1 and c?d=2", "a?[redacted] and c?[redacted]"),
    ],
)
def test_redact_query_strings(text: str, expected: str) -> None:
    assert redact_query_strings(text) == expected
