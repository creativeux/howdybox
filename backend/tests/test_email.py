"""Outgoing email: SMTP settings, the SMTP client and the sender seam.
Nothing here talks to a real server."""

import smtplib
import uuid
from unittest.mock import MagicMock, patch

import pytest

from app import email as email_seam
from app.clients.smtp import SmtpEmailSender
from app.config import Settings, settings
from app.email import (
    EmailSenderRegistrationError,
    active_email_sender,
    email_available,
    register_email_sender,
    send_notice,
)
from app.models.email import EmailDeliveryError, Notice, OutgoingEmail, SmtpTls

MESSAGE = OutgoingEmail(to="alice@example.com", subject="Hello", body="Hi there")


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "testing": True,
        "_env_file": None,
        "smtp_host": "smtp.example.com",
        "smtp_from": "HowdyBox <howdybox@example.com>",
        "smtp_username": "mailer",
        "smtp_password": "s3cret-value",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


class TestSettings:
    def test_off_by_default(self, monkeypatch):
        for name in ("SMTP_HOST", "SMTP_FROM", "SMTP_PASSWORD", "SMTP_TLS"):
            monkeypatch.delenv(name, raising=False)
        s = Settings(testing=True, _env_file=None)
        assert s.smtp_configured is False
        assert s.smtp_tls is SmtpTls.STARTTLS
        assert s.smtp_port == 587

    def test_from_environment(self, monkeypatch):
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("SMTP_FROM", "howdybox@example.com")
        monkeypatch.setenv("SMTP_PORT", "465")
        monkeypatch.setenv("SMTP_TLS", "ssl")
        monkeypatch.setenv("SMTP_PASSWORD", "s3cret-value")
        s = Settings(testing=True, _env_file=None)
        assert s.smtp_configured is True
        assert s.smtp_port == 465
        assert s.smtp_tls is SmtpTls.SSL
        assert s.smtp_password.get_secret_value() == "s3cret-value"

    def test_password_never_in_repr(self):
        s = _settings()
        assert "s3cret-value" not in repr(s)
        assert "s3cret-value" not in str(s.model_dump())

    @pytest.mark.parametrize(
        "credentials",
        [{"smtp_username": "mailer"}, {"smtp_password": "s3cret-value"}],
    )
    def test_plain_text_credentials_refused_at_startup(self, credentials):
        values = {"smtp_username": "", "smtp_password": "", **credentials}
        with pytest.raises(ValueError, match="plain text"):
            _settings(smtp_tls="none", **values)

    def test_plain_relay_without_credentials_is_fine(self):
        s = _settings(smtp_tls="none", smtp_username="", smtp_password="")
        assert s.smtp_tls is SmtpTls.NONE

    def test_invalid_tls_mode_fails(self, monkeypatch):
        monkeypatch.setenv("SMTP_TLS", "maybe")
        with pytest.raises(ValueError):
            Settings(testing=True, _env_file=None)


class TestSmtpSender:
    @patch("app.clients.smtp.smtplib.SMTP")
    def test_starttls_login_and_send(self, smtp_cls):
        smtp = smtp_cls.return_value
        SmtpEmailSender(_settings()).send(MESSAGE)
        smtp_cls.assert_called_once()
        assert smtp_cls.call_args.args == ("smtp.example.com", 587)
        smtp.starttls.assert_called_once()
        smtp.__enter__.return_value.login.assert_called_once_with(
            "mailer", "s3cret-value"
        )
        sent = smtp.__enter__.return_value.send_message.call_args.args[0]
        assert sent["To"] == "alice@example.com"
        assert sent["From"] == "HowdyBox <howdybox@example.com>"
        assert sent["Subject"] == "Hello"
        assert sent.get_content().strip() == "Hi there"
        # Spam filters score mail without these; smtplib adds neither.
        assert sent["Date"]
        assert sent["Message-ID"].endswith("@example.com>")

    @patch("app.clients.smtp.smtplib.SMTP")
    def test_starttls_failure_closes_the_socket(self, smtp_cls):
        smtp = smtp_cls.return_value
        smtp.starttls.side_effect = smtplib.SMTPException("bad certificate")
        with pytest.raises(EmailDeliveryError):
            SmtpEmailSender(_settings()).send(MESSAGE)
        smtp.close.assert_called_once()

    @patch("app.clients.smtp.smtplib.SMTP_SSL")
    def test_implicit_tls(self, smtp_ssl_cls):
        SmtpEmailSender(_settings(smtp_tls="ssl", smtp_port=465)).send(MESSAGE)
        assert smtp_ssl_cls.call_args.args == ("smtp.example.com", 465)

    @patch("app.clients.smtp.smtplib.SMTP")
    def test_plain_relay_without_login(self, smtp_cls):
        smtp = smtp_cls.return_value
        SmtpEmailSender(
            _settings(smtp_tls="none", smtp_username="", smtp_password="")
        ).send(MESSAGE)
        smtp.starttls.assert_not_called()
        smtp.__enter__.return_value.login.assert_not_called()

    @patch("app.clients.smtp.smtplib.SMTP")
    def test_failure_is_a_domain_error_without_detail(self, smtp_cls):
        smtp_cls.return_value.__enter__.return_value.send_message.side_effect = (
            smtplib.SMTPRecipientsRefused({"alice@example.com": (550, b"no")})
        )
        with pytest.raises(EmailDeliveryError) as exc:
            SmtpEmailSender(_settings()).send(MESSAGE)
        assert "alice" not in str(exc.value)

    @patch("app.clients.smtp.smtplib.SMTP", side_effect=OSError("unreachable"))
    def test_connection_failure(self, _smtp_cls):
        with pytest.raises(EmailDeliveryError):
            SmtpEmailSender(_settings()).send(MESSAGE)


class _Sender:
    def send(self, email: OutgoingEmail) -> None:
        pass


class _RefusingSender:
    """Fails the way the SMTP client does when the server refuses."""

    def send(self, email: OutgoingEmail) -> None:
        try:
            raise smtplib.SMTPSenderRefused(
                550, b"sender signature not confirmed", "howdybox@example.com"
            )
        except smtplib.SMTPException as exc:
            raise EmailDeliveryError() from exc


class TestSendNotice:
    def test_logs_the_reply_code_but_not_the_reply(self, caplog):
        register_email_sender(_RefusingSender())
        notice = Notice(email=MESSAGE, user_id=uuid.uuid4(), kind="password_reset")
        with caplog.at_level("WARNING"):
            send_notice(notice)
        assert "cause=SMTPSenderRefused" in caplog.text
        assert "smtp code=550" in caplog.text
        assert "signature" not in caplog.text
        assert "example.com" not in caplog.text


class TestSenderSeam:
    def test_no_sender_by_default(self, monkeypatch):
        monkeypatch.setattr(settings, "smtp_host", "")
        monkeypatch.setattr(settings, "smtp_from", "")
        assert active_email_sender() is None
        assert email_available() is False

    def test_smtp_when_configured(self, monkeypatch):
        monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
        monkeypatch.setattr(settings, "smtp_from", "howdybox@example.com")
        assert isinstance(active_email_sender(), SmtpEmailSender)

    def test_registered_sender_wins(self, monkeypatch):
        monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
        monkeypatch.setattr(settings, "smtp_from", "howdybox@example.com")
        sender = _Sender()
        register_email_sender(sender)
        assert active_email_sender() is sender

    def test_one_sender_only(self):
        register_email_sender(_Sender())
        with pytest.raises(EmailSenderRegistrationError):
            register_email_sender(_Sender())

    def test_rejects_a_non_sender(self):
        with pytest.raises(EmailSenderRegistrationError):
            register_email_sender(MagicMock(spec=[]))  # type: ignore[arg-type]

    def test_reset_clears(self):
        register_email_sender(_Sender())
        email_seam.reset_email_sender()
        register_email_sender(_Sender())
