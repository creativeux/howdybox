import json
from pathlib import Path
from typing import Annotated

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode

from app.models.edition import Edition
from app.models.email import SmtpTls
from app.models.user import RegistrationPolicy

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

_MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    database_url: str = ""
    encryption_key: str = ""

    # Auth
    jwt_secret: str = ""
    session_secret: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    facebook_client_id: str = ""
    facebook_client_secret: str = ""
    frontend_url: str = "http://localhost:5173"
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
    ]
    password_auth_enabled: bool = True
    secure_cookies: bool = True
    # Who may sign up (env ``REGISTRATION_POLICY``): "open" (default) or
    # "invitation_only" (only invited addresses; the first user of an empty
    # install can always register). Any other value fails start-up.
    registration_policy: RegistrationPolicy = RegistrationPolicy.OPEN

    # Outgoing email (off by default): password resets, email confirmation and
    # account notices.
    # Email is available when SMTP_HOST and SMTP_FROM are both set (or an
    # extension registers its own sender). The password is a SecretStr so it
    # never appears in a repr or a log line.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str = ""
    # "starttls" (default; port 587), "ssl" (implicit TLS; port 465) or "none"
    # (plain text; only for a local relay).
    smtp_tls: SmtpTls = SmtpTls.STARTTLS

    @property
    def smtp_configured(self) -> bool:
        """SMTP has the settings it needs to send: a host and a sender."""
        return bool(self.smtp_host.strip() and self.smtp_from.strip())

    # Extensions (open-core seam): slugs resolved against the
    # ``howdybox.extensions`` entry-point group. Nothing installed loads unless
    # listed here. Env ``ENABLED_EXTENSIONS``: comma-separated (``example``) or a
    # JSON list (``["example"]``). Default: none (self-host behaviour).
    enabled_extensions: Annotated[list[str], NoDecode] = []

    # Provider adapter slug (env ``PROVIDER``): the adapter used before a
    # ``provider_account`` row exists (wizard connect, ``/health``) and for
    # account-level access. Must name a registered adapter (start-up check).
    provider: str = "voipms"

    # Local development only: send one provider's API calls to a mock of it
    # (``app/devtools/provider_mocks``) instead of the real provider. Env
    # ``PROVIDER_MOCK`` is the provider's slug (``voipms``); unset, which is
    # every deployment, changes nothing. ``PROVIDER_MOCK_URL`` is the mock's
    # origin (default ``http://localhost:8100``) and must be a local address,
    # or start-up fails.
    provider_mock: str | None = None
    provider_mock_url: str | None = None

    # Provisioning strategy slug (env ``PROVISIONING_STRATEGY``): how a
    # household's provider account comes to exist. Exactly one per deployment,
    # so one provider tenancy. Must name a registered strategy (start-up check).
    provisioning_strategy: str = "byo_credentials"

    # Deployment flavour (env ``EDITION``: ``self_hosted`` | ``managed``),
    # reported by ``GET /api/v1/meta/edition``. Self-host by default.
    edition: Edition = Edition.SELF_HOSTED

    # Set to True in tests to skip secret validation
    testing: bool = False

    @field_validator("enabled_extensions", mode="before")
    @classmethod
    def _parse_enabled_extensions(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        text = value.strip()
        if text.startswith("["):
            return json.loads(text)
        return [part.strip() for part in text.split(",") if part.strip()]

    @model_validator(mode="after")
    def _no_plaintext_smtp_credentials(self) -> "Settings":
        """Refuse to send an SMTP login over an unencrypted connection.
        Checked in tests too: it is about configuration, not secrets."""
        has_credentials = bool(
            self.smtp_username or self.smtp_password.get_secret_value()
        )
        if self.smtp_tls is SmtpTls.NONE and has_credentials:
            msg = (
                "SMTP_TLS=none would send SMTP_USERNAME/SMTP_PASSWORD in plain "
                "text. Use SMTP_TLS=starttls or ssl, or remove the credentials."
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _validate_secrets(self) -> "Settings":
        if self.testing:
            return self
        _hint = (
            "Generate with: python -c "
            '"import secrets; print(secrets.token_urlsafe(48))"'
        )
        if len(self.jwt_secret) < _MIN_SECRET_LENGTH:
            msg = (
                f"JWT_SECRET must be at least {_MIN_SECRET_LENGTH} characters. {_hint}"
            )
            raise ValueError(msg)
        if len(self.session_secret) < _MIN_SECRET_LENGTH:
            msg = (
                "SESSION_SECRET must be at least "
                f"{_MIN_SECRET_LENGTH} characters. {_hint}"
            )
            raise ValueError(msg)
        return self

    model_config = {
        "env_file": str(PROJECT_ROOT / ".env"),
        "env_file_encoding": "utf-8",
    }


settings = Settings()
