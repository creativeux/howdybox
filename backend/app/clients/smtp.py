"""SMTP client: delivers one plain-text email (core's built-in sender).

Built from ``Settings`` (``SMTP_*``). Credentials are read only to log in;
nothing here logs, and a failure is raised as ``EmailDeliveryError`` with no
server reply attached, because SMTP replies can echo the recipient.
"""

import smtplib
import ssl
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from app.config import Settings
from app.models.email import EmailDeliveryError, OutgoingEmail, SmtpTls

SMTP_TIMEOUT_SECONDS = 15


class SmtpEmailSender:
    """Sends email through the SMTP server named by the ``SMTP_*`` settings."""

    def __init__(self, settings: Settings) -> None:
        self._host = settings.smtp_host.strip()
        self._port = settings.smtp_port
        self._username = settings.smtp_username
        self._password = settings.smtp_password
        self._from = settings.smtp_from.strip()
        self._tls = settings.smtp_tls

    def _connect(self) -> smtplib.SMTP:
        if self._tls is SmtpTls.SSL:
            return smtplib.SMTP_SSL(
                self._host,
                self._port,
                timeout=SMTP_TIMEOUT_SECONDS,
                context=ssl.create_default_context(),
            )
        smtp = smtplib.SMTP(self._host, self._port, timeout=SMTP_TIMEOUT_SECONDS)
        if self._tls is SmtpTls.STARTTLS:
            try:
                smtp.starttls(context=ssl.create_default_context())
            except BaseException:
                # Not yet inside ``with``: close the socket here.
                smtp.close()
                raise
        return smtp

    def _message_id_domain(self) -> str | None:
        address = parseaddr(self._from)[1]
        try:
            return Address(addr_spec=address).domain or None
        except (ValueError, IndexError):
            return None

    def send(self, email: OutgoingEmail) -> None:
        message = EmailMessage()
        message["From"] = self._from
        message["To"] = email.to
        message["Subject"] = email.subject
        # Mail without these is scored as likely spam; smtplib adds neither.
        message["Date"] = formatdate(usegmt=True)
        message["Message-ID"] = make_msgid(domain=self._message_id_domain())
        message.set_content(email.body)
        try:
            with self._connect() as smtp:
                if self._username:
                    smtp.login(self._username, self._password.get_secret_value())
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError) as exc:
            # The cause keeps the exception type for the server log; callers
            # log the type only, never its text.
            raise EmailDeliveryError() from exc
