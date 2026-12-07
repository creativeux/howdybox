"""Password reset: one-time links, emailed or made by a household member.

Two ways to get a link, one way to use it:

- **Email** (``send_email_reset``): "Forgot password?" emails the person a
  link that works for an hour. Only when this deployment can send email
  (``app.email``). The caller never learns whether the address has an
  account.
- **Member link** (``create_member_link``): another member of the same
  household makes a link that works for 24 hours and passes it on.
- **Extension seam** (``issue_link``): the same link for a household member,
  issued by an extension acting for the household (an operator console, say).
  Flushes only; the caller commits.
- **Use** (``check_token``, ``complete_reset``): the public reset page shows
  whose password it resets, then sets the new one. Using a link ends every
  other outstanding link for that person and signs out their other devices'
  refresh tokens.

Only people who sign in with a password can reset one. Tokens, links,
passwords and email addresses never reach a log line: user ids at most.
"""

import logging
import uuid
from datetime import UTC, timedelta

from sqlmodel import Session

from app.config import settings
from app.db import get_engine
from app.email import EmailSender, active_email_sender, email_available
from app.models.account import MemberNotFoundError
from app.models.email import EmailDeliveryError, OutgoingEmail
from app.models.password_reset import (
    EMAIL_RESET_TTL,
    MEMBER_RESET_TTL,
    EmailResetUnavailableError,
    InvalidResetTokenError,
    IssuedResetLink,
    NoPasswordToResetError,
    PasswordResetSource,
    SelfResetLinkError,
)
from app.models.user import PasswordAuthDisabledError, SignInMethod, User
from app.password import hash_password
from app.rate_limit import password_reset_email_limit
from app.repositories.account import AccountRepository
from app.repositories.password_reset import PasswordResetRepository
from app.repositories.user import UserRepository
from app.utils.email import normalize_email

logger = logging.getLogger(__name__)

RESET_PAGE_PATH = "/reset-password"

_PROVIDER_NAMES = {
    SignInMethod.GOOGLE: "Google",
    SignInMethod.FACEBOOK: "Facebook",
}


def email_reset_available() -> bool:
    """Whether "Forgot password?" can email a link on this deployment."""
    return settings.password_auth_enabled and email_available()


def reset_url(raw_token: str) -> str:
    """The reset page's address for a token. The token rides in the fragment,
    which browsers never send to a server, so it stays out of access logs and
    Referer headers."""
    return f"{settings.frontend_url.rstrip('/')}{RESET_PAGE_PATH}#token={raw_token}"


def _duration_words(ttl: timedelta) -> str:
    hours = int(ttl.total_seconds() // 3600)
    return "1 hour" if hours == 1 else f"{hours} hours"


def _reset_email(to: str, url: str) -> OutgoingEmail:
    return OutgoingEmail(
        to=to,
        subject="Reset your HowdyBox password",
        body=(
            "Someone asked to reset the password for your HowdyBox account.\n\n"
            "To choose a new password, open this link. It works once, for "
            f"{_duration_words(EMAIL_RESET_TTL)}:\n\n{url}\n\n"
            "If you didn't ask, you can ignore this email. "
            "Your password stays the same.\n"
        ),
    )


def _provider_sign_in_email(to: str, methods: list[SignInMethod]) -> OutgoingEmail:
    names = [_PROVIDER_NAMES[m] for m in methods if m in _PROVIDER_NAMES]
    how = " or ".join(names) or "a sign-in provider"
    sign_in = f"{settings.frontend_url.rstrip('/')}/login"
    return OutgoingEmail(
        to=to,
        subject="Signing in to HowdyBox",
        body=(
            "Someone asked to reset the password for your HowdyBox account.\n\n"
            f"Your account doesn't use a password. You sign in with {how}. "
            f"Go to {sign_in} and choose Continue with {names[0] if names else how}."
            "\n\nIf you didn't ask, you can ignore this email.\n"
        ),
    )


class PasswordResetService:
    def __init__(
        self,
        session: Session,
        *,
        sender: EmailSender | None = None,
    ):
        self._session = session
        self._sender = sender
        self._repo = PasswordResetRepository(session)
        self._users = UserRepository(session)
        self._accounts = AccountRepository(session)

    # --- Email ("Forgot password?") ---

    def send_email_reset(self, email: str) -> None:
        """Email a reset link to ``email`` if it has a password account.

        Does nothing visible to the caller whatever happens: unknown address,
        rate-limited address, delivery failure. A person who signs in only
        with Google or Facebook gets an email saying so instead of a link.
        Commits. Raises ``EmailResetUnavailableError`` when no sender exists.
        """
        sender = self._sender or active_email_sender()
        if sender is None or not settings.password_auth_enabled:
            raise EmailResetUnavailableError()
        address = normalize_email(email)
        if not password_reset_email_limit.hit(address):
            logger.info("Password reset email skipped: address rate-limited")
            return
        user = self._users.get_by_email(address)
        if user is None:
            return
        if user.password_hash:
            raw, _ = self._repo.create(
                user.id, PasswordResetSource.EMAIL, EMAIL_RESET_TTL
            )
            self._repo.delete_finished()
            self._session.commit()
            message = _reset_email(user.email, reset_url(raw))
        else:
            message = _provider_sign_in_email(
                user.email, self._users.sign_in_methods(user)
            )
        try:
            sender.send(message)
        except EmailDeliveryError as exc:
            cause = type(exc.__cause__).__name__ if exc.__cause__ else "unknown"
            logger.warning(
                "Password reset email not delivered (user id=%s, cause=%s)",
                user.id,
                cause,
            )
            return
        logger.info("Password reset email sent (user id=%s)", user.id)

    # --- Links made for a household member ---

    def issue_link(
        self,
        account_id: uuid.UUID,
        target_user_id: uuid.UUID,
        *,
        source: PasswordResetSource = PasswordResetSource.EXTENSION,
        issued_by_user_id: uuid.UUID | None = None,
        ttl: timedelta = MEMBER_RESET_TTL,
    ) -> IssuedResetLink:
        """Make a one-time reset link for a member of ``account_id``.

        Extension seam: flushes; does NOT commit. Take ``account_id`` from
        your own authorised context, never from request input. Raises, before
        any write: ``PasswordAuthDisabledError``; ``MemberNotFoundError`` when
        the person is not a member of that household;
        ``NoPasswordToResetError`` when they sign in only with a provider.
        Show the returned ``url`` once; never log or store it.
        """
        if not settings.password_auth_enabled:
            raise PasswordAuthDisabledError()
        membership = self._accounts.get_membership_by_user(target_user_id)
        if membership is None or membership.account_id != account_id:
            raise MemberNotFoundError()
        user = self._users.get_by_id(target_user_id)
        if user is None:
            raise MemberNotFoundError()
        if not user.password_hash:
            raise NoPasswordToResetError(self._users.sign_in_methods(user))
        raw, row = self._repo.create(
            user.id, source, ttl, issued_by_user_id=issued_by_user_id
        )
        self._repo.delete_finished()
        logger.info(
            "Password reset link made (user id=%s, source=%s, by=%s)",
            user.id,
            source.value,
            issued_by_user_id,
        )
        return IssuedResetLink(
            url=reset_url(raw), expires_at=row.expires_at.replace(tzinfo=UTC)
        )

    def create_member_link(
        self,
        account_id: uuid.UUID,
        requesting_user_id: uuid.UUID,
        target_user_id: uuid.UUID,
    ) -> IssuedResetLink:
        """A member makes a link for another member of their household.
        Never for themselves (``SelfResetLinkError``). Commits."""
        if target_user_id == requesting_user_id:
            raise SelfResetLinkError()
        link = self.issue_link(
            account_id,
            target_user_id,
            source=PasswordResetSource.MEMBER,
            issued_by_user_id=requesting_user_id,
        )
        self._session.commit()
        return link

    # --- Using a link ---

    def check_token(self, raw_token: str) -> str:
        """The email address whose password the link resets.
        ``InvalidResetTokenError`` when it is unknown, used or expired."""
        token = self._repo.get_valid(raw_token)
        if token is None:
            raise InvalidResetTokenError()
        user = self._users.get_by_id(token.user_id)
        if user is None or not user.password_hash:
            raise InvalidResetTokenError()
        return user.email

    def complete_reset(self, raw_token: str, password: str) -> tuple[User, str]:
        """Use the link: set the new password, end every other reset link for
        the person, revoke their refresh tokens (other devices are signed out
        when their access token expires), and start a new session here.

        ``password`` must already meet the registration rules (the request
        model checks them). Commits. Returns (user, raw_refresh_token).
        """
        if not settings.password_auth_enabled:
            raise PasswordAuthDisabledError()
        token = self._repo.consume(raw_token)
        if token is None:
            raise InvalidResetTokenError()
        user = self._users.get_by_id(token.user_id)
        if user is None or not user.password_hash:
            self._session.rollback()
            raise InvalidResetTokenError()
        self._users.set_password_hash(user, hash_password(password))
        self._repo.invalidate_for_user(user.id)
        self._users.revoke_user_refresh_tokens(user.id)
        raw_refresh = self._users.create_refresh_token(user.id)
        self._session.commit()
        logger.info("Password reset (user id=%s)", user.id)
        return user, raw_refresh


def send_email_reset_detached(email: str) -> None:
    """``send_email_reset`` in its own database session, for a background task
    run after the response is sent: "Forgot password?" answers in the same
    time whether or not the address has an account. Never raises; logs the
    error type only (database errors can echo the address)."""
    try:
        with Session(get_engine()) as session:
            PasswordResetService(session).send_email_reset(email)
    except Exception as exc:  # a background task has no caller to raise to
        logger.error("Password reset email failed (%s)", type(exc).__name__)
