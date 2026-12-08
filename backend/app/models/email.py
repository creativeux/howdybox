"""Outgoing email: settings vocabulary and the message a sender delivers."""

import uuid
from enum import StrEnum

from pydantic import BaseModel


class SmtpTls(StrEnum):
    """How the SMTP connection is secured (env ``SMTP_TLS``)."""

    STARTTLS = "starttls"
    SSL = "ssl"
    NONE = "none"


class EmailTemplate(StrEnum):
    """Names a kind of email, for senders that render their own (an
    extension's provider templates, say). Core's SMTP client ignores it and
    sends ``body``. The values are stable: renaming one breaks templates
    stored under the old name."""

    CONFIRM_EMAIL = "confirm-email"
    PASSWORD_RESET = "password-reset"
    SIGN_IN_METHOD = "sign-in-method"
    RESET_LINK_MADE = "reset-link-made"
    PASSWORD_CHANGED = "password-changed"


class OutgoingEmail(BaseModel):
    """An email for one recipient: a plain-text ``subject`` and ``body``,
    which every sender can deliver, and the same message as ``template`` plus
    ``template_model`` for senders that render their own.

    ``template_model`` always holds ``product_name`` and ``site_url``, then
    the template's own values (see ``EMAIL_TEMPLATE_FIELDS``). Values are
    plain strings, never markup. A link in it may carry a one-time token, so
    a sender treats the model like the body: never logged.
    """

    to: str
    subject: str
    body: str
    template: EmailTemplate | None = None
    template_model: dict[str, str] = {}


# The values each template's model carries beyond ``product_name`` and
# ``site_url``. A value may be empty where noted in its builder.
EMAIL_TEMPLATE_FIELDS: dict[EmailTemplate, frozenset[str]] = {
    EmailTemplate.CONFIRM_EMAIL: frozenset({"action_url", "expires_in"}),
    EmailTemplate.PASSWORD_RESET: frozenset({"action_url", "expires_in"}),
    EmailTemplate.SIGN_IN_METHOD: frozenset({"provider_name", "login_url"}),
    EmailTemplate.RESET_LINK_MADE: frozenset(
        {"issuer_name", "expires_in", "login_url"}
    ),
    EmailTemplate.PASSWORD_CHANGED: frozenset({"login_url"}),
}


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
