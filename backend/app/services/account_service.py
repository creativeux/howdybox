import logging
import uuid

from sqlmodel import Session

from app.models.account import (
    Account,
    AccountMembership,
    AlreadyMemberError,
    InvitationAlreadyPendingError,
    InvitationNotFoundError,
    InvitationStatus,
    InviteResult,
    LastMemberError,
    MemberNotFoundError,
    TooManyInvitationsError,
    UserBelongsToAnotherAccountError,
)
from app.models.user import User
from app.repositories.account import AccountRepository
from app.repositories.user import UserRepository

logger = logging.getLogger(__name__)

MAX_PENDING_INVITATIONS = 10


class AccountService:
    def __init__(self, session: Session):
        self._session = session
        self._repo = AccountRepository(session)
        self._user_repo = UserRepository(session)

    def create_account_for_user(self, user_id: uuid.UUID, name: str) -> Account:
        """Create a new account and add the user as first member."""
        account = self._repo.create_account(name)
        self._repo.create_membership(account.id, user_id)
        return account

    def invite_member(
        self,
        account_id: uuid.UUID,
        invited_by: uuid.UUID,
        email: str,
    ) -> InviteResult:
        """Invite a user by email to join the account.

        If user exists and has no account: link immediately.
        If user exists and is already in this account:
            raise AlreadyMemberError.
        If user exists and is in another account:
            raise UserBelongsToAnotherAccountError.
        If user does not exist: create pending invitation.
        If pending invitation already exists for this email+account:
            raise InvitationAlreadyPendingError.
        """
        pending_count = self._repo.count_pending_invitations(account_id)
        if pending_count >= MAX_PENDING_INVITATIONS:
            raise TooManyInvitationsError()

        existing_invite = self._repo.get_pending_invitation_by_email_and_account(
            email, account_id
        )
        if existing_invite:
            raise InvitationAlreadyPendingError()

        user = self._user_repo.get_by_email(email)
        if user:
            membership = self._repo.get_membership_by_user(user.id)
            if membership:
                if membership.account_id == account_id:
                    raise AlreadyMemberError()
                raise UserBelongsToAnotherAccountError()
            # User exists but has no account — link immediately
            self._repo.create_membership(account_id, user.id)
            # Create a fulfilled invitation for the audit trail
            invitation = self._repo.create_invitation(account_id, invited_by, email)
            self._repo.fulfill_invitation(invitation)
            self._session.commit()
            return InviteResult(status="linked", email=email)

        # User does not exist — create pending invitation
        self._repo.create_invitation(account_id, invited_by, email)
        self._session.commit()
        return InviteResult(status="invited", email=email)

    def fulfill_pending_invitation(self, user_id: uuid.UUID, email: str) -> bool:
        """Check for pending invitation and fulfill it.

        Called during registration. Returns True if invitation
        was found and fulfilled.
        Does NOT commit — caller owns the transaction.
        """
        invitation = self._repo.get_pending_invitation_by_email(email)
        if not invitation:
            return False
        self._repo.create_membership(invitation.account_id, user_id)
        self._repo.fulfill_invitation(invitation)
        return True

    def get_members(
        self, account_id: uuid.UUID
    ) -> list[tuple[AccountMembership, User]]:
        """Return memberships with their associated users."""
        memberships = self._repo.get_members(account_id)
        result = []
        for m in memberships:
            user = self._user_repo.get_by_id(m.user_id)
            if user:
                result.append((m, user))
        return result

    def get_invitations(self, account_id: uuid.UUID) -> list:
        """Return all invitations for the account."""
        return self._repo.get_all_invitations(account_id)

    def cancel_invitation(
        self,
        account_id: uuid.UUID,
        invitation_id: uuid.UUID,
    ) -> None:
        """Cancel a pending invitation."""
        invitation = self._repo.get_invitation(invitation_id)
        if not invitation or invitation.account_id != account_id:
            raise InvitationNotFoundError()
        if invitation.status != InvitationStatus.PENDING:
            raise InvitationNotFoundError()
        self._repo.cancel_invitation(invitation)
        self._session.commit()

    def remove_member(
        self,
        account_id: uuid.UUID,
        target_user_id: uuid.UUID,
    ) -> None:
        """Remove a member from the account.

        Cannot remove the last member.
        """
        membership = self._repo.get_membership_by_user(target_user_id)
        if not membership or membership.account_id != account_id:
            raise MemberNotFoundError()
        if self._repo.count_members(account_id) <= 1:
            raise LastMemberError()
        self._repo.remove_membership(membership)
        self._session.commit()
