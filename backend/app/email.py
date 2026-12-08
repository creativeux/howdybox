"""Outgoing email (extension seam): who sends core's emails.

Core sends email for password resets, email confirmation and account
notices (a reset link was made, a password was changed), and only when a
sender is available. Off by default:

- An extension may supply its own sender from ``register(app)``::

      register_email_sender(MySender())

  It wins over SMTP. One sender per deployment; a second registration raises.
- Otherwise, when ``SMTP_HOST`` and ``SMTP_FROM`` are set, core uses its SMTP
  client (``app.clients.smtp``).
- Otherwise there is no sender: ``email_available()`` is false, and features
  that need email say so instead of offering it.

A sender must never log the recipient, the content or its credentials, and
raises ``app.models.email.EmailDeliveryError`` when it cannot deliver.

Each email also names its ``template`` and carries a ``template_model`` (see
``app.models.email``), so a registered sender can render its own design, for
example with its provider's stored templates. SMTP sends the plain text.
"""

import logging
from datetime import timedelta
from typing import Protocol, runtime_checkable

from app import config
from app.clients.smtp import SmtpEmailSender
from app.models.email import EmailDeliveryError, Notice, OutgoingEmail

logger = logging.getLogger(__name__)

PRODUCT_NAME = "HowdyBox"


def site_url() -> str:
    """The family app's address (``FRONTEND_URL``), without a trailing slash."""
    return config.settings.frontend_url.rstrip("/")


def template_model(**values: str) -> dict[str, str]:
    """A template model: the values every template gets, then ``values``."""
    return {"product_name": PRODUCT_NAME, "site_url": site_url(), **values}


def duration_words(ttl: timedelta) -> str:
    """How long a link works, in words: "1 hour", "24 hours"."""
    hours = int(ttl.total_seconds() // 3600)
    return "1 hour" if hours == 1 else f"{hours} hours"


@runtime_checkable
class EmailSender(Protocol):
    """Delivers one email, or raises ``EmailDeliveryError``."""

    def send(self, email: OutgoingEmail) -> None: ...


class EmailSenderRegistrationError(ValueError):
    """A sender could not be registered (not a sender, or a second one)."""


_registered: list[EmailSender] = []


def register_email_sender(sender: EmailSender) -> None:
    """Use ``sender`` for every email this deployment sends (startup only)."""
    if not isinstance(sender, EmailSender):
        msg = f"{type(sender).__name__} is not an email sender (needs send())"
        raise EmailSenderRegistrationError(msg)
    if _registered:
        msg = "An email sender is already registered"
        raise EmailSenderRegistrationError(msg)
    _registered.append(sender)


def reset_email_sender() -> None:
    """Forget the registered sender (tests)."""
    _registered.clear()


def active_email_sender() -> EmailSender | None:
    """The registered sender, else SMTP when configured, else ``None``."""
    if _registered:
        return _registered[0]
    if config.settings.smtp_configured:
        return SmtpEmailSender(config.settings)
    return None


def email_available() -> bool:
    """Whether this deployment can send email."""
    return active_email_sender() is not None


def send_notice(notice: Notice) -> None:
    """Send one queued notice with the active sender, if there is one.

    Never raises: built to run as a background task after a response. Logs
    the notice kind, the user id and an exception type only.
    """
    sender = active_email_sender()
    if sender is None:
        return
    try:
        sender.send(notice.email)
    except EmailDeliveryError as exc:
        cause = type(exc.__cause__).__name__ if exc.__cause__ else "unknown"
        # SMTP's numeric reply code tells an operator why (a refused sender,
        # a bad login, a suppressed recipient) without the reply's text,
        # which can echo the address.
        code = getattr(exc.__cause__, "smtp_code", None)
        logger.warning(
            "Email not delivered (kind=%s, user id=%s, cause=%s, smtp code=%s)",
            notice.kind,
            notice.user_id,
            cause,
            code if isinstance(code, int) else "none",
        )
        return
    except Exception as exc:  # a background task has no caller to raise to
        logger.error(
            "Email failed (kind=%s, user id=%s, %s)",
            notice.kind,
            notice.user_id,
            type(exc).__name__,
        )
        return
    logger.info("Email sent (kind=%s, user id=%s)", notice.kind, notice.user_id)
