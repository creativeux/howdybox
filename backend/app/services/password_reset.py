"""Password reset: one-time links, emailed or made by a household member.

Two ways to get a link, one way to use it:

- **Email** (``send_email_reset``): "Forgot password?" emails the person a
  link that works for an hour, but only to a **confirmed** address
  (``User.email_verified_at``), and only when this deployment can send email
  (``app.email``). The caller never learns whether the address has an
  account, or whether it is confirmed.
- **Member link** (``create_member_link``): another member of the same
  household, after re-entering their own password, makes a link that works
  for 24 hours and passes it on.
- **Extension seam** (``issue_link``): the same link for a household member,
  issued by an extension acting for the household (an operator console, say).
  Flushes only; the caller commits, then sends ``notices``.
- **Use** (``check_token``, ``complete_reset``): the public reset page shows
  whose password it resets, then sets the new one. Using a link ends every
  other outstanding link for that person and revokes their refresh tokens.

When email is available and the person's address is confirmed, they are told
by email when a link is made for them and when their password is reset. Those
notices queue on ``notices`` and are sent after the transaction commits
(routers hand them to background tasks; an extension calls
``send_notices()``).

Only people who sign in with a password can reset one. Tokens, links,
passwords and email addresses never reach a log line: user ids at most.
"""

import logging
import uuid
from datetime import UTC, timedelta

from sqlmodel import Session

from app.config import settings
from app.db import get_engine
from app.email import (
    duration_words,
    email_available,
    send_notice,
    site_url,
    template_model,
)
from app.models.account import MemberNotFoundError
from app.models.account_token import TokenPurpose
from app.models.email import EmailTemplate, Notice, OutgoingEmail
from app.models.password_reset import (
    EMAIL_RESET_TTL,
    MEMBER_RESET_TTL,
    EmailResetUnavailableError,
    InvalidResetTokenError,
    IssuedResetLink,
    IssuerPasswordError,
    NoPasswordToResetError,
    PasswordResetSource,
    SelfResetLinkError,
)
from app.models.user import PasswordAuthDisabledError, SignInMethod, User
from app.password import hash_password, verify_password
from app.rate_limit import password_reset_email_limit, reset_link_password_limit
from app.repositories.account import AccountRepository
from app.repositories.account_token import AccountTokenRepository
from app.repositories.user import UserRepository
from app.utils.email import normalize_email

logger = logging.getLogger(__name__)

RESET_PAGE_PATH = "/reset-password"

_PROVIDER_NAMES = {
    SignInMethod.GOOGLE: "Google",
    SignInMethod.FACEBOOK: "Facebook",
}


class TooManyPasswordAttemptsError(Exception):
    """Too many password checks for one issuer in a short time."""

    def __init__(self) -> None:
        super().__init__("Too many attempts")


def email_reset_available() -> bool:
    """Whether "Forgot password?" can email a link on this deployment."""
    return settings.password_auth_enabled and email_available()


def reset_url(raw_token: str) -> str:
    """The reset page's address for a token. The token rides in the fragment,
    which browsers never send to a server, so it stays out of access logs and
    Referer headers."""
    return f"{site_url()}{RESET_PAGE_PATH}#token={raw_token}"


def _login_url() -> str:
    return f"{site_url()}/login"


_NOT_YOU = (
    "If this wasn't you or someone you trust, ask another member of your "
    "family to make you a new reset link, and choose a new password."
)


def _reset_email(to: str, url: str) -> OutgoingEmail:
    return OutgoingEmail(
        to=to,
        subject="Reset your HowdyBox password",
        template=EmailTemplate.PASSWORD_RESET,
        template_model=template_model(
            action_url=url, expires_in=duration_words(EMAIL_RESET_TTL)
        ),
        body=(
            "Someone asked to reset the password for your HowdyBox account.\n\n"
            "To choose a new password, open this link. It works once, for "
            f"{duration_words(EMAIL_RESET_TTL)}:\n\n{url}\n\n"
            "If you didn't ask, you can ignore this email. "
            "Your password stays the same.\n"
        ),
    )


def _provider_sign_in_email(to: str, methods: list[SignInMethod]) -> OutgoingEmail:
    names = [_PROVIDER_NAMES[m] for m in methods if m in _PROVIDER_NAMES]
    how = " or ".join(names) or "a sign-in provider"
    return OutgoingEmail(
        to=to,
        subject="Signing in to HowdyBox",
        template=EmailTemplate.SIGN_IN_METHOD,
        template_model=template_model(provider_name=how, login_url=_login_url()),
        body=(
            "Someone asked to reset the password for your HowdyBox account.\n\n"
            f"Your account doesn't use a password. You sign in with {how}. "
            f"Go to {_login_url()} and choose Continue with "
            f"{names[0] if names else how}."
            "\n\nIf you didn't ask, you can ignore this email.\n"
        ),
    )


def _link_made_email(to: str, issuer_name: str | None) -> OutgoingEmail:
    who = (
        f"{issuer_name}, a member of your household,"
        if issuer_name
        else ("Someone acting for your household")
    )
    return OutgoingEmail(
        to=to,
        subject="A link to reset your HowdyBox password was made",
        # issuer_name is empty when no member's name is known: the template
        # then says "Someone acting for your household".
        template=EmailTemplate.RESET_LINK_MADE,
        template_model=template_model(
            issuer_name=issuer_name or "",
            expires_in=duration_words(MEMBER_RESET_TTL),
            login_url=_login_url(),
        ),
        body=(
            f"{who} made a one-time link to reset your HowdyBox password. "
            f"It works for {duration_words(MEMBER_RESET_TTL)}. Your password "
            "stays the same unless the link is used.\n\n"
            "If you asked for it, there's nothing to do. If you didn't, sign "
            f"in at {_login_url()} and check Settings > Family, and talk to "
            "your family.\n"
        ),
    )


def _password_changed_email(to: str) -> OutgoingEmail:
    return OutgoingEmail(
        to=to,
        subject="Your HowdyBox password was changed",
        template=EmailTemplate.PASSWORD_CHANGED,
        template_model=template_model(login_url=_login_url()),
        body=(
            "The password for your HowdyBox account was just changed with a "
            "reset link.\n\n"
            f"If this was you, there's nothing to do. {_NOT_YOU}\n\n"
            f"Sign in at {_login_url()}\n"
        ),
    )


class PasswordResetService:
    def __init__(self, session: Session):
        self._session = session
        self._tokens = AccountTokenRepository(session)
        self._users = UserRepository(session)
        self._accounts = AccountRepository(session)
        # Emails to send once the caller's transaction has committed.
        self.notices: list[Notice] = []

    def _notify(self, user: User, email: OutgoingEmail, kind: str) -> None:
        """Queue ``email`` for ``user`` if it can be sent and their address
        is confirmed (an unconfirmed address may not be theirs)."""
        if user.email_verified_at is not None and email_available():
            self.notices.append(Notice(email=email, user_id=user.id, kind=kind))

    def send_notices(self) -> None:
        """Send the queued notices now (after committing), then forget them."""
        for notice in self.notices:
            send_notice(notice)
        self.notices = []

    # --- Email ("Forgot password?") ---

    def send_email_reset(self, email: str) -> None:
        """Email a reset link to ``email`` if it is the **confirmed** address
        of a password account.

        Does nothing visible to the caller whatever happens: unknown or
        unconfirmed address, rate-limited address, delivery failure. A
        provider-only person with a confirmed address gets an email saying how
        they sign in instead of a link. Commits. Raises
        ``EmailResetUnavailableError`` when no sender exists.
        """
        if not email_reset_available():
            raise EmailResetUnavailableError()
        address = normalize_email(email)
        if not password_reset_email_limit.hit(address):
            logger.info("Password reset email skipped: address rate-limited")
            return
        user = self._users.get_by_email(address)
        if user is None:
            return
        if user.email_verified_at is None:
            logger.info(
                "Password reset email skipped: unconfirmed (user id=%s)", user.id
            )
            return
        if user.password_hash:
            raw, _ = self._tokens.create(
                user.id,
                TokenPurpose.PASSWORD_RESET,
                EMAIL_RESET_TTL,
                source=PasswordResetSource.EMAIL,
            )
            self._tokens.delete_finished()
            self._session.commit()
            message = _reset_email(user.email, reset_url(raw))
        else:
            message = _provider_sign_in_email(
                user.email, self._users.sign_in_methods(user)
            )
        send_notice(Notice(email=message, user_id=user.id, kind="password_reset"))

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
        your own authorised context, never from request input, and
        authenticate whoever asks before calling. Raises, before any write:
        ``PasswordAuthDisabledError``; ``MemberNotFoundError`` when the
        person is not a member of that household; ``NoPasswordToResetError``
        when they sign in only with a provider. Queues a notice to the person
        (see ``notices``). Show the returned ``url`` once; never log or store
        it.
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
        raw, row = self._tokens.create(
            user.id,
            TokenPurpose.PASSWORD_RESET,
            ttl,
            source=source,
            issued_by_user_id=issued_by_user_id,
        )
        self._tokens.delete_finished()
        issuer = self._users.get_by_id(issued_by_user_id) if issued_by_user_id else None
        issuer_name = (issuer.name or issuer.email) if issuer else None
        self._notify(user, _link_made_email(user.email, issuer_name), "reset_link_made")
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
        issuer_password: str,
    ) -> IssuedResetLink:
        """A member makes a link for another member of their household,
        after confirming their own current password. Commits.

        Raises ``SelfResetLinkError`` (never for themselves);
        ``TooManyPasswordAttemptsError`` (5 checks per 15 minutes per
        issuer); ``IssuerPasswordError`` when the password is wrong, or when
        the issuer has none (they sign in only with Google/Facebook, and so
        cannot re-confirm who they are); then ``issue_link``'s errors.
        """
        if target_user_id == requesting_user_id:
            raise SelfResetLinkError()
        if not reset_link_password_limit.hit(str(requesting_user_id)):
            raise TooManyPasswordAttemptsError()
        issuer = self._users.get_by_id(requesting_user_id)
        if issuer is None or not issuer.password_hash:
            raise IssuerPasswordError(has_password=False)
        try:
            ok = verify_password(issuer_password, issuer.password_hash)
        except ValueError:
            ok = False
        if not ok:
            logger.info("Reset link refused: wrong password (by=%s)", issuer.id)
            raise IssuerPasswordError(has_password=True)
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

        ``PasswordAuthDisabledError`` when password sign-in is off;
        ``InvalidResetTokenError`` when the link is unknown, used or expired.
        """
        if not settings.password_auth_enabled:
            raise PasswordAuthDisabledError()
        token = self._tokens.get_valid(raw_token, TokenPurpose.PASSWORD_RESET)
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
        Queues a "password changed" notice.

        ``password`` must already meet the registration rules (the request
        model checks them). Commits. Returns (user, raw_refresh_token).
        """
        if not settings.password_auth_enabled:
            raise PasswordAuthDisabledError()
        token = self._tokens.consume(raw_token, TokenPurpose.PASSWORD_RESET)
        if token is None:
            raise InvalidResetTokenError()
        user = self._users.get_by_id(token.user_id)
        if user is None or not user.password_hash:
            self._session.rollback()
            raise InvalidResetTokenError()
        self._users.set_password_hash(user, hash_password(password))
        self._tokens.invalidate_for_user(user.id, TokenPurpose.PASSWORD_RESET)
        self._users.revoke_user_refresh_tokens(user.id)
        raw_refresh = self._users.create_refresh_token(user.id)
        self._session.commit()
        self._notify(user, _password_changed_email(user.email), "password_changed")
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
