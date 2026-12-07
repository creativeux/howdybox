"""Outgoing email (extension seam): who sends core's emails.

Core sends email only for password-reset links, and only when a sender is
available. Off by default:

- An extension may supply its own sender from ``register(app)``::

      register_email_sender(MySender())

  It wins over SMTP. One sender per deployment; a second registration raises.
- Otherwise, when ``SMTP_HOST`` and ``SMTP_FROM`` are set, core uses its SMTP
  client (``app.clients.smtp``).
- Otherwise there is no sender: ``email_available()`` is false, and features
  that need email say so instead of offering it.

A sender must never log the recipient, the content or its credentials, and
raises ``app.models.email.EmailDeliveryError`` when it cannot deliver.
"""

from typing import Protocol, runtime_checkable

from app import config
from app.clients.smtp import SmtpEmailSender
from app.models.email import OutgoingEmail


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
