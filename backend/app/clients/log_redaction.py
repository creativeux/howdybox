"""Keep provider credentials out of ``httpx`` / ``httpcore`` logs.

VoIP.ms takes every parameter in the query string, including
``api_password``. ``httpx`` logs each request URL at INFO
(``HTTP Request: GET <url> …``) and ``httpcore`` logs connection details at
DEBUG.

Setting those loggers to WARNING (as ``app.main`` does) is not enough on its
own: it happens only in a process that imports ``app.main``, and any later
logging configuration can lower the level again. So this module, installed
when ``app.clients.voipms_transport`` is imported:

1. raises ``httpx`` and ``httpcore`` to WARNING if they are lower, and
2. adds a filter to those loggers, and to httpcore's child loggers (a parent
   logger's filters do not see records created on a child), that removes
   every query string from each record, whatever level is set later.
"""

import logging
import re

_QUERY = re.compile(r"\?[^\s\"'<>]*")
REDACTED = "?[redacted]"

_LOGGERS = (
    "httpx",
    "httpcore",
    "httpcore.connection",
    "httpcore.http11",
    "httpcore.http2",
    "httpcore.proxy",
)
_QUIET = ("httpx", "httpcore")


def redact_query_strings(text: str) -> str:
    """``text`` with every URL query string replaced by ``?[redacted]``."""
    return _QUERY.sub(REDACTED, text)


class QueryStringRedactingFilter(logging.Filter):
    """Render the record, drop every query string, keep the record."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # a broken format: keep none of its arguments
            message = str(record.msg)
        record.msg = redact_query_strings(message)
        record.args = None
        return True


_FILTER = QueryStringRedactingFilter()


def install_http_log_redaction() -> None:
    """Quieten and filter the ``httpx`` / ``httpcore`` loggers. Idempotent."""
    for name in _QUIET:
        logger = logging.getLogger(name)
        if logger.level < logging.WARNING:
            logger.setLevel(logging.WARNING)
    for name in _LOGGERS:
        logger = logging.getLogger(name)
        if _FILTER not in logger.filters:
            logger.addFilter(_FILTER)
