import logging
import uuid

from sqlmodel import Session

from app.models.account import (
    Account,
    AccountInvitation,
    AccountMembership,
    AlreadyMemberError,
    HouseholdTransferNotSupportedError,
    IncomingInvitationDetail,
    InvitationAlreadyPendingError,
    InvitationNotFoundError,
    InvitationStatus,
    LastMemberError,
    MemberNotFoundError,
    SelfInviteError,
    SelfRemoveError,
    TooManyInvitationsError,
)
from app.models.provisioning import ProviderTenancy
from app.models.user import SignInMethod, User
from app.repositories.account import AccountRepository
from app.repositories.password_reset import PasswordResetRepository
from app.repositories.phone import PhoneRepository
from app.repositories.user import UserRepository
from app.repositories.wizard import WizardRepository
from app.services.provisioning import active_strategy
from app.utils.email import normalize_email

logger = logging.getLogger(__name__)

MAX_PENDING_INVITATIONS = 10

# Household names are stripped, then must be 1..HOUSEHOLD_NAME_MAX_LENGTH chars.
HOUSEHOLD_NAME_MAX_LENGTH = 100


class AccountService:
    def __init__(self, session: Session):
        self._session = session
        self._repo = AccountRepository(session)
        self._user_repo = UserRepository(session)
        self._phone_repo = PhoneRepository(session)
        self._wizard_repo = WizardRepository(session)
        self._reset_repo = PasswordResetRepository(session)

    def create_household(self, name: str) -> Account:
        """Create a household with no members. Flushes; does NOT commit — the
        caller owns the transaction.

        The one way core creates a household. ``name`` is stripped and must
        then be 1-100 characters, else ``ValueError``. Core never cleans up an
        empty household: whoever created it owns its lifecycle. An extension
        then passes the new household's id (its own authorised context) to
        ``register_member`` / ``store_external_connection`` — never an
        ``account_id`` taken from request input.
        """
        name = name.strip()
        if not name or len(name) > HOUSEHOLD_NAME_MAX_LENGTH:
            msg = f"Household name must be 1-{HOUSEHOLD_NAME_MAX_LENGTH} characters"
            raise ValueError(msg)
        return self._repo.create_account(name)

    def create_account_for_user(self, user_id: uuid.UUID, name: str) -> Account:
        """Create a new household and add the user as its first member.
        Flushes; does NOT commit."""
        account = self.create_household(name)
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
        email = normalize_email(email)

        # Prevent self-invitation
        inviter = self._user_repo.get_by_id(invited_by)
        if inviter and normalize_email(inviter.email) == email:
            raise SelfInviteError()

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

    def get_members(
        self, account_id: uuid.UUID
    ) -> list[tuple[AccountMembership, User]]:
        """Return memberships with their associated users."""
        return self._repo.get_members_with_users(account_id)

    def get_members_with_sign_in(
        self, account_id: uuid.UUID
    ) -> list[tuple[AccountMembership, User, list[SignInMethod]]]:
        """``get_members``, plus how each member signs in."""
        return [
            (membership, user, self._user_repo.sign_in_methods(user))
            for membership, user in self.get_members(account_id)
        ]

    def get_invitations(
        self, account_id: uuid.UUID
    ) -> list[tuple[AccountInvitation, str, str]]:
        """Return all invitations with inviter info.

        Returns list of (invitation, inviter_id_str, inviter_name).
        """
        invitations = self._repo.get_all_invitations(account_id)

        # Batch-fetch inviters
        inviter_ids = {inv.invited_by_user_id for inv in invitations}
        inviters_map = {
            u.id: u for uid in inviter_ids if (u := self._user_repo.get_by_id(uid))
        }

        result = []
        for inv in invitations:
            inviter = inviters_map.get(inv.invited_by_user_id)
            result.append(
                (
                    inv,
                    str(inviter.id) if inviter else "",
                    inviter.name if inviter else "Unknown",
                )
            )
        return result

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

        # Batch-fetch accounts and inviters to avoid N+1 queries
        account_ids = {inv.account_id for inv in invitations}
        inviter_ids = {inv.invited_by_user_id for inv in invitations}
        accounts_map = {
            a.id: a for aid in account_ids if (a := self._repo.get_account(aid))
        }
        inviters_map = {
            u.id: u for uid in inviter_ids if (u := self._user_repo.get_by_id(uid))
        }

        result = []
        for inv in invitations:
            account = accounts_map.get(inv.account_id)
            inviter = inviters_map.get(inv.invited_by_user_id)
            result.append(
                IncomingInvitationDetail(
                    invitation=inv,
                    account=account,
                    inviter_id=str(inviter.id) if inviter else "",
                    inviter_name=inviter.name if inviter else "Unknown",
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

        Moves the user to the inviting account. Resources are only
        migrated if the user is the sole member of their current
        account (to avoid stealing shared household resources).

        Under ``SHARED`` provider tenancy a household is never merged into
        another: a sole member gets ``HouseholdTransferNotSupportedError``
        and nothing is moved, deleted, fulfilled or cancelled.
        """
        invitation = self._repo.get_invitation(invitation_id)
        if not invitation or invitation.status != InvitationStatus.PENDING:
            raise InvitationNotFoundError()

        user = self._user_repo.get_by_id(user_id)
        if not user or normalize_email(user.email) != normalize_email(invitation.email):
            raise InvitationNotFoundError()

        old_membership = self._repo.get_membership_by_user(user_id)
        old_account_id = old_membership.account_id if old_membership else None

        if old_account_id:
            old_member_count = self._repo.count_members(old_account_id)
            if (
                old_member_count <= 1
                and active_strategy().provider_tenancy is ProviderTenancy.SHARED
            ):
                raise HouseholdTransferNotSupportedError()

            # Only migrate resources if user is the sole member
            if old_member_count <= 1:
                self._repo.migrate_account_resources(
                    old_account_id, invitation.account_id
                )

            self._repo.remove_membership(old_membership)

            # Clean up orphaned account (no members left)
            if old_member_count <= 1:
                self._repo.delete_account(old_account_id)

        self._repo.create_membership(invitation.account_id, user_id)
        self._repo.fulfill_invitation(invitation)
        # A wizard in progress belonged to the household the user is leaving
        # (its sub-account, SIP password, cancel → delete): never carry it.
        self._wizard_repo.deactivate_user_sessions(user_id)
        # So do reset links made in, or for, the household being left.
        self._reset_repo.invalidate_household_links(user_id)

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
        if not user or normalize_email(user.email) != normalize_email(invitation.email):
            raise InvitationNotFoundError()

        self._repo.cancel_invitation(invitation)
        self._session.commit()

    def remove_member(
        self,
        account_id: uuid.UUID,
        target_user_id: uuid.UUID,
        requesting_user_id: uuid.UUID,
    ) -> None:
        """Remove a member from the account.

        Cannot remove yourself or the last member.
        """
        if target_user_id == requesting_user_id:
            raise SelfRemoveError()
        membership = self._repo.get_membership_by_user(target_user_id)
        if not membership or membership.account_id != account_id:
            raise MemberNotFoundError()
        if self._repo.count_members(account_id) <= 1:
            raise LastMemberError()
        self._repo.remove_membership(membership)
        # The removed user's wizard belonged to this household.
        self._wizard_repo.deactivate_user_sessions(target_user_id)
        # Reset links tied to this household end with the membership.
        self._reset_repo.invalidate_household_links(target_user_id)
        self._session.commit()
