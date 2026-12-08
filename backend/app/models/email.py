"""Outgoing email: settings vocabulary and the message a sender delivers."""

import uuid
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


class Notice(BaseModel):
    """An email about one person's account, queued by a service and sent
    after its transaction commits. ``kind`` and ``user_id`` are what may be
    logged about it; the address and content never are."""

    email: OutgoingEmail
    user_id: uuid.UUID
    kind: str


class EmailDeliveryError(Exception):
    """An email could not be sent. The message never carries the recipient,
    the content or the server's reply (which can echo either)."""

    def __init__(self) -> None:
        super().__init__("Email could not be sent")
