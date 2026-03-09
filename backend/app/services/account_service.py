import logging
import uuid

from sqlmodel import Session

from app.models.account import (
    Account,
    AccountInvitation,
    AccountMembership,
    AlreadyMemberError,
    IncomingInvitationDetail,
    InvitationAlreadyPendingError,
    InvitationNotFoundError,
    InvitationStatus,
    LastMemberError,
    MemberNotFoundError,
    TooManyInvitationsError,
)
from app.models.user import User
from app.repositories.account import AccountRepository
from app.repositories.phone import PhoneRepository
from app.repositories.user import UserRepository

logger = logging.getLogger(__name__)

MAX_PENDING_INVITATIONS = 10


class AccountService:
    def __init__(self, session: Session):
        self._session = session
        self._repo = AccountRepository(session)
        self._user_repo = UserRepository(session)
        self._phone_repo = PhoneRepository(session)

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
    ) -> AccountInvitation:
        """Invite a user by email to join the account.

        Returns the created invitation. Always creates a pending
        invitation that must be accepted, except for brand-new users
        with no account (auto-linked on registration via
        _link_user_to_account).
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
            if membership and membership.account_id == account_id:
                raise AlreadyMemberError()

        # Create pending invitation (whether user exists or not)
        invitation = self._repo.create_invitation(account_id, invited_by, email)
        self._session.commit()
        return invitation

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

    def get_incoming_invitations(
        self, user_id: uuid.UUID
    ) -> list[IncomingInvitationDetail]:
        """Return pending invitations addressed to this user's email.

        Includes the user's current phone count and account name so
        the UI can explain what will be migrated on accept.
        """
        user = self._user_repo.get_by_id(user_id)
        if not user:
            return []

        # Resolve user's current account context
        membership = self._repo.get_membership_by_user(user_id)
        your_phone_count = 0
        your_account_name = ""
        if membership:
            your_phone_count = len(
                self._phone_repo.get_by_account(membership.account_id)
            )
            current_account = self._repo.get_account(membership.account_id)
            if current_account:
                your_account_name = current_account.name

        invitations = self._repo.get_pending_invitations_for_email(user.email)
        result = []
        for inv in invitations:
            account = self._repo.get_account(inv.account_id)
            inviter = self._user_repo.get_by_id(inv.invited_by_user_id)
            result.append(
                IncomingInvitationDetail(
                    invitation=inv,
                    account=account,
                    inviter=inviter,
                    your_phone_count=your_phone_count,
                    your_account_name=your_account_name,
                )
            )
        return result

    def accept_invitation(
        self,
        invitation_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        """Accept a pending invitation.

        Moves the user (and their account's resources) to the
        inviting account.
        """
        invitation = self._repo.get_invitation(invitation_id)
        if not invitation or invitation.status != InvitationStatus.PENDING:
            raise InvitationNotFoundError()

        user = self._user_repo.get_by_id(user_id)
        if not user or user.email != invitation.email:
            raise InvitationNotFoundError()

        old_membership = self._repo.get_membership_by_user(user_id)
        old_account_id = old_membership.account_id if old_membership else None

        # Move resources from old account before removing membership
        if old_account_id:
            self._repo.migrate_account_resources(old_account_id, invitation.account_id)
            self._repo.remove_membership(old_membership)

        self._repo.create_membership(invitation.account_id, user_id)
        self._repo.fulfill_invitation(invitation)

        # Cancel any other pending invitations for this email
        other_invitations = self._repo.get_pending_invitations_for_email(user.email)
        for other in other_invitations:
            if other.id != invitation_id:
                self._repo.cancel_invitation(other)

        self._session.commit()

    def decline_invitation(
        self,
        invitation_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        """Decline a pending invitation."""
        invitation = self._repo.get_invitation(invitation_id)
        if not invitation or invitation.status != InvitationStatus.PENDING:
            raise InvitationNotFoundError()

        user = self._user_repo.get_by_id(user_id)
        if not user or user.email != invitation.email:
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
