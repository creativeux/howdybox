"""Settings validation (S1: REGISTRATION_POLICY)."""

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.models.user import RegistrationPolicy


def test_invalid_registration_policy_fails_construction(monkeypatch):
    monkeypatch.setenv("REGISTRATION_POLICY", "closed")
    with pytest.raises(ValidationError):
        Settings(testing=True, _env_file=None)


@pytest.mark.parametrize("value", ["open", "invitation_only"])
def test_valid_registration_policy_from_env(monkeypatch, value):
    monkeypatch.setenv("REGISTRATION_POLICY", value)
    assert Settings(testing=True, _env_file=None).registration_policy == (
        RegistrationPolicy(value)
    )


def test_registration_policy_defaults_to_open(monkeypatch):
    monkeypatch.delenv("REGISTRATION_POLICY", raising=False)
    settings = Settings(testing=True, _env_file=None)
    assert settings.registration_policy is RegistrationPolicy.OPEN
