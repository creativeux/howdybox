import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.models.account import (
    Account,
    AccountInvitation,
    AccountMembership,
    InvitationStatus,
)
from app.models.snapshot import DiagnosticSnapshot
from app.models.wizard import Phone, VoipmsAccount


class AccountRepository:
    def __init__(self, session: Session):
        self._session = session

    # --- Account ---

    def create_account(self, name: str) -> Account:
        account = Account(name=name)
        self._session.add(account)
        self._session.flush()
        return account

    def get_account(self, account_id: uuid.UUID) -> Account | None:
        return self._session.get(Account, account_id)

    # --- Membership ---

    def get_membership_by_user(self, user_id: uuid.UUID) -> AccountMembership | None:
        stmt = select(AccountMembership).where(AccountMembership.user_id == user_id)
        return self._session.exec(stmt).first()

    def get_members(self, account_id: uuid.UUID) -> list[AccountMembership]:
        stmt = select(AccountMembership).where(
            AccountMembership.account_id == account_id
        )
        return list(self._session.exec(stmt).all())

    def create_membership(
        self,
        account_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> AccountMembership:
        membership = AccountMembership(account_id=account_id, user_id=user_id)
        self._session.add(membership)
        self._session.flush()
        return membership

    def remove_membership(self, membership: AccountMembership) -> None:
        self._session.delete(membership)
        self._session.flush()

    def count_members(self, account_id: uuid.UUID) -> int:
        members = self.get_members(account_id)
        return len(members)

    # --- Invitations ---

    def create_invitation(
        self,
        account_id: uuid.UUID,
        invited_by: uuid.UUID,
        email: str,
    ) -> AccountInvitation:
        invitation = AccountInvitation(
            account_id=account_id,
            invited_by_user_id=invited_by,
            email=email,
        )
        self._session.add(invitation)
        self._session.flush()
        return invitation

    def get_invitation(self, invitation_id: uuid.UUID) -> AccountInvitation | None:
        return self._session.get(AccountInvitation, invitation_id)

    def get_pending_invitations(self, account_id: uuid.UUID) -> list[AccountInvitation]:
        stmt = select(AccountInvitation).where(
            AccountInvitation.account_id == account_id,
            AccountInvitation.status == InvitationStatus.PENDING,
        )
        return list(self._session.exec(stmt).all())

    def get_all_invitations(self, account_id: uuid.UUID) -> list[AccountInvitation]:
        stmt = (
            select(AccountInvitation)
            .where(
                AccountInvitation.account_id == account_id,
            )
            .order_by(AccountInvitation.created_at.desc())
        )
        return list(self._session.exec(stmt).all())

    def get_pending_invitation_by_email(self, email: str) -> AccountInvitation | None:
        stmt = select(AccountInvitation).where(
            AccountInvitation.email == email,
            AccountInvitation.status == InvitationStatus.PENDING,
        )
        return self._session.exec(stmt).first()

    def get_pending_invitation_by_email_and_account(
        self, email: str, account_id: uuid.UUID
    ) -> AccountInvitation | None:
        stmt = select(AccountInvitation).where(
            AccountInvitation.email == email,
            AccountInvitation.account_id == account_id,
            AccountInvitation.status == InvitationStatus.PENDING,
        )
        return self._session.exec(stmt).first()

    def fulfill_invitation(self, invitation: AccountInvitation) -> None:
        invitation.status = InvitationStatus.FULFILLED
        invitation.fulfilled_at = datetime.now(UTC)
        self._session.add(invitation)
        self._session.flush()

    def cancel_invitation(self, invitation: AccountInvitation) -> None:
        invitation.status = InvitationStatus.CANCELLED
        invitation.cancelled_at = datetime.now(UTC)
        self._session.add(invitation)
        self._session.flush()

    def get_pending_invitations_for_email(self, email: str) -> list[AccountInvitation]:
        stmt = select(AccountInvitation).where(
            AccountInvitation.email == email,
            AccountInvitation.status == InvitationStatus.PENDING,
        )
        return list(self._session.exec(stmt).all())

    def count_pending_invitations(self, account_id: uuid.UUID) -> int:
        return len(self.get_pending_invitations(account_id))

    def migrate_account_resources(
        self,
        from_account_id: uuid.UUID,
        to_account_id: uuid.UUID,
    ) -> None:
        """Move VoIP.ms creds, phones, and snapshots between accounts.

        VoipmsAccount records move as-is (accounts can have multiple).
        Phones keep their voipms_account_id FK so they stay linked to
        the correct credentials.
        """
        voipms_accounts = self._session.exec(
            select(VoipmsAccount).where(VoipmsAccount.account_id == from_account_id)
        ).all()
        for va in voipms_accounts:
            va.account_id = to_account_id
            self._session.add(va)

        phones = self._session.exec(
            select(Phone).where(Phone.account_id == from_account_id)
        ).all()
        for phone in phones:
            phone.account_id = to_account_id
            self._session.add(phone)

        snapshots = self._session.exec(
            select(DiagnosticSnapshot).where(
                DiagnosticSnapshot.account_id == from_account_id
            )
        ).all()
        for snap in snapshots:
            snap.account_id = to_account_id
            self._session.add(snap)

        self._session.flush()
