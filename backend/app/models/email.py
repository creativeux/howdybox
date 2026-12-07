"""Outgoing email: settings vocabulary and the message a sender delivers."""

from enum import StrEnum

from pydantic import BaseModel


class SmtpTls(StrEnum):
    """How the SMTP connection is secured (env ``SMTP_TLS``)."""

    STARTTLS = "starttls"
    SSL = "ssl"
    NONE = "none"


class OutgoingEmail(BaseModel):
    """A plain-text email for one recipient."""

    to: str
    subject: str
    body: str


class EmailDeliveryError(Exception):
    """An email could not be sent. The message never carries the recipient,
    the content or the server's reply (which can echo either)."""

    def __init__(self) -> None:
        super().__init__("Email could not be sent")
