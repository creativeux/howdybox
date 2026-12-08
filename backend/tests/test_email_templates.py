"""Every core email names its template and carries that template's values.

A sender that renders its own design (an extension's provider templates)
relies on these names and keys; the plain-text body must say the same thing.
"""

import pytest

from app.config import settings
from app.models.email import EMAIL_TEMPLATE_FIELDS, EmailTemplate, OutgoingEmail
from app.models.user import SignInMethod
from app.services import email_confirmation, password_reset

SITE = "https://howdybox.example.com"
LINK = f"{SITE}/reset-password#token=abc123"
TO = "alice@example.com"


@pytest.fixture(autouse=True)
def _site(monkeypatch):
    monkeypatch.setattr(settings, "frontend_url", SITE + "/")


def _emails() -> dict[EmailTemplate, OutgoingEmail]:
    return {
        EmailTemplate.CONFIRM_EMAIL: email_confirmation._confirmation_email(TO, LINK),
        EmailTemplate.PASSWORD_RESET: password_reset._reset_email(TO, LINK),
        EmailTemplate.SIGN_IN_METHOD: password_reset._provider_sign_in_email(
            TO, [SignInMethod.GOOGLE]
        ),
        EmailTemplate.RESET_LINK_MADE: password_reset._link_made_email(TO, "Sam"),
        EmailTemplate.PASSWORD_CHANGED: password_reset._password_changed_email(TO),
    }


def test_every_template_has_an_email():
    assert set(_emails()) == set(EmailTemplate)
    assert set(EMAIL_TEMPLATE_FIELDS) == set(EmailTemplate)


@pytest.mark.parametrize("template", list(EmailTemplate))
def test_email_names_its_template_and_exact_values(template):
    email = _emails()[template]
    assert email.template is template
    expected = {"product_name", "site_url"} | EMAIL_TEMPLATE_FIELDS[template]
    assert set(email.template_model) == expected
    assert email.template_model["product_name"] == "HowdyBox"
    assert email.template_model["site_url"] == SITE


@pytest.mark.parametrize("template", list(EmailTemplate))
def test_model_values_match_the_plain_text(template):
    email = _emails()[template]
    for key in ("action_url", "login_url", "provider_name", "issuer_name"):
        value = email.template_model.get(key)
        if value:
            assert value in email.body, key


def test_link_lifetimes():
    emails = _emails()
    assert emails[EmailTemplate.PASSWORD_RESET].template_model["expires_in"] == (
        "1 hour"
    )
    assert emails[EmailTemplate.CONFIRM_EMAIL].template_model["expires_in"] == (
        "24 hours"
    )
    assert emails[EmailTemplate.RESET_LINK_MADE].template_model["expires_in"] == (
        "24 hours"
    )


def test_unknown_issuer_is_empty_not_missing():
    email = password_reset._link_made_email(TO, None)
    assert email.template_model["issuer_name"] == ""
    assert "Someone acting for your household" in email.body


def test_login_url_has_no_double_slash():
    email = _emails()[EmailTemplate.PASSWORD_CHANGED]
    assert email.template_model["login_url"] == f"{SITE}/login"
