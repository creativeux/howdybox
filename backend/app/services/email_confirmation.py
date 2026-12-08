"""Email confirmation: prove a person receives mail at their address.

Only when this deployment can send email (``app.email``); otherwise nothing
here runs and nobody is asked to confirm anything.

- At registration, the router sends a confirmation link in a background task
  (``send_confirmation_detached``).
- A signed-in person can ask for another (``prepare_confirmation``, 3 per
  hour); the router sends the returned notice after the response.
- The public confirm page uses the link (``confirm``): single use, 24 hours,
  its own token purpose, so a password-reset token can never confirm an
  address and a confirmation token can never reset a password.

Google sign-in also confirms the address Google verified
(``AuthService.oauth_login``). Facebook asserts nothing, so it doesn't.
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlmodel import Session

from app.db import get_engine
from app.email import (
    duration_words,
    email_available,
    send_notice,
    site_url,
    template_model,
)
from app.models.account_token import TokenPurpose
from app.models.email import EmailTemplate, Notice, OutgoingEmail
from app.models.email_confirmation import (
    CONFIRMATION_TTL,
    ConfirmationRateLimitedError,
    EmailAlreadyConfirmedError,
    EmailConfirmationUnavailableError,
    InvalidConfirmationTokenError,
)
from app.models.user import UserNotFoundError
from app.rate_limit import email_confirmation_limit
from app.repositories.account_token import AccountTokenRepository
from app.repositories.user import UserRepository

logger = logging.getLogger(__name__)

CONFIRM_PAGE_PATH = "/confirm-email"


def confirm_url(raw_token: str) -> str:
    """The confirm page's address; the token rides in the fragment."""
    return f"{site_url()}{CONFIRM_PAGE_PATH}#token={raw_token}"


def _confirmation_email(to: str, url: str) -> OutgoingEmail:
    return OutgoingEmail(
        to=to,
        subject="Confirm your email for HowdyBox",
        template=EmailTemplate.CONFIRM_EMAIL,
        template_model=template_model(
            action_url=url, expires_in=duration_words(CONFIRMATION_TTL)
        ),
        body=(
            "Please confirm that this is your email address for HowdyBox. "
            "Then, if you ever forget your password, we can email you a link "
            "to choose a new one.\n\n"
            "Open this link to confirm. It works once, for "
            f"{duration_words(CONFIRMATION_TTL)}:\n\n"
            f"{url}\n\n"
            "If you didn't sign up for HowdyBox, you can ignore this email.\n"
        ),
    )


class EmailConfirmationService:
    def __init__(self, session: Session):
        self._session = session
        self._tokens = AccountTokenRepository(session)
        self._users = UserRepository(session)

    def prepare_confirmation(self, user_id: uuid.UUID) -> Notice:
        """Make a confirmation link for the person and return the email to
        send once this has committed. Commits.

        Raises ``EmailConfirmationUnavailableError`` (no sender),
        ``UserNotFoundError``, ``EmailAlreadyConfirmedError``,
        ``ConfirmationRateLimitedError`` (3 per hour per person).
        """
        if not email_available():
            raise EmailConfirmationUnavailableError()
        user = self._users.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError()
        if user.email_verified_at is not None:
            raise EmailAlreadyConfirmedError()
        if not email_confirmation_limit.hit(str(user.id)):
            raise ConfirmationRateLimitedError()
        raw, _ = self._tokens.create(
            user.id, TokenPurpose.EMAIL_CONFIRMATION, CONFIRMATION_TTL
        )
        self._tokens.delete_finished()
        self._session.commit()
        return Notice(
            email=_confirmation_email(user.email, confirm_url(raw)),
            user_id=user.id,
            kind="email_confirmation",
        )

    def confirm(self, raw_token: str) -> None:
        """Use a confirmation link: the person's address is now confirmed.
        Commits.

        The page confirms as it loads, so a mail scanner that opens links may
        use the link first. A link that was used or has expired therefore
        still succeeds when its person's address is confirmed: what the
        holder asked for is done. ``InvalidConfirmationTokenError`` when it
        is unknown, or used or expired with the address still unconfirmed.
        """
        token = self._tokens.consume(raw_token, TokenPurpose.EMAIL_CONFIRMATION)
        if token is None:
            if self._already_confirmed(raw_token):
                return
            raise InvalidConfirmationTokenError()
        user = self._users.get_by_id(token.user_id)
        if user is None:
            self._session.rollback()
            raise InvalidConfirmationTokenError()
        if user.email_verified_at is None:
            self._users.mark_email_verified(user, datetime.now(UTC))
        self._tokens.invalidate_for_user(user.id, TokenPurpose.EMAIL_CONFIRMATION)
        self._session.commit()
        logger.info("Email confirmed (user id=%s)", user.id)

    def _already_confirmed(self, raw_token: str) -> bool:
        spent = self._tokens.find(raw_token, TokenPurpose.EMAIL_CONFIRMATION)
        if spent is None:
            return False
        user = self._users.get_by_id(spent.user_id)
        return user is not None and user.email_verified_at is not None


def send_confirmation_detached(user_id: uuid.UUID) -> None:
    """Send a confirmation link in its own session, after a response (used at
    registration). Does nothing without email or for a confirmed address.
    Never raises; logs the error type only."""
    if not email_available():
        return
    try:
        with Session(get_engine()) as session:
            notice = EmailConfirmationService(session).prepare_confirmation(user_id)
    except (EmailAlreadyConfirmedError, ConfirmationRateLimitedError):
        return
    except Exception as exc:  # a background task has no caller to raise to
        logger.error("Confirmation email failed (%s)", type(exc).__name__)
        return
    send_notice(notice)
