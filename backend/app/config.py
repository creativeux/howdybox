from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings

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
    secure_cookies: bool = False

    # Set to True in tests to skip secret validation
    testing: bool = False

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
