import uuid
from datetime import UTC, datetime

from sqlalchemy import func
from sqlmodel import Session, select

from app.models.account import (
    Account,
    AccountInvitation,
    AccountMembership,
    InvitationStatus,
)
from app.models.parental_controls import AllowedContact, ParentalControls, PhoneSchedule
from app.models.provider import ProviderAccount
from app.models.snapshot import DiagnosticSnapshot
from app.models.user import User
from app.models.wizard import Phone


class AccountRepository:
    def __init__(self, session: Session):
        self._session = session

    # --- Account ---

    def create_account(self, name: str) -> Account:
        account = Account(name=name)
        self._session.add(account)
        self._session.flush()
        return account

    def get_account(
        self, account_id: uuid.UUID, *, for_update: bool = False
    ) -> Account | None:
        """The household, or ``None``. ``for_update=True`` locks its row
        (``SELECT ... FOR UPDATE``) until the transaction ends, serialising
        writers for the same household. SQLite ignores the lock."""
        if not for_update:
            return self._session.get(Account, account_id)
        stmt = select(Account).where(Account.id == account_id).with_for_update()
        return self._session.exec(stmt).first()

    def delete_account(self, account_id: uuid.UUID) -> None:
        """Delete an account. Only call when no members remain."""
        account = self._session.get(Account, account_id)
        if account:
            self._session.delete(account)
            self._session.flush()

    # --- Membership ---

    def get_membership_by_user(self, user_id: uuid.UUID) -> AccountMembership | None:
        stmt = select(AccountMembership).where(AccountMembership.user_id == user_id)
        return self._session.exec(stmt).first()

    def get_members(self, account_id: uuid.UUID) -> list[AccountMembership]:
        stmt = select(AccountMembership).where(
            AccountMembership.account_id == account_id
        )
        return list(self._session.exec(stmt).all())

    def get_members_with_users(
        self, account_id: uuid.UUID
    ) -> list[tuple[AccountMembership, User]]:
        """Return memberships joined with their users in a single query."""
        stmt = (
            select(AccountMembership, User)
            .join(User, AccountMembership.user_id == User.id)
            .where(AccountMembership.account_id == account_id)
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
        stmt = select(func.count()).where(AccountMembership.account_id == account_id)
        return self._session.exec(stmt).one()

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
        stmt = select(func.count()).where(
            AccountInvitation.account_id == account_id,
            AccountInvitation.status == InvitationStatus.PENDING,
        )
        return self._session.exec(stmt).one()

    def migrate_account_resources(
        self,
        from_account_id: uuid.UUID,
        to_account_id: uuid.UUID,
    ) -> None:
        """Move provider creds, phones, per-DID controls and snapshots.

        ProviderAccount records move as-is (accounts can have multiple).
        Phones keep their provider_account_id FK so they stay linked to
        the correct credentials.
        """
        provider_accounts = self._session.exec(
            select(ProviderAccount).where(ProviderAccount.account_id == from_account_id)
        ).all()
        for pa in provider_accounts:
            pa.account_id = to_account_id
            self._session.add(pa)

        phones = self._session.exec(
            select(Phone).where(Phone.account_id == from_account_id)
        ).all()
        for phone in phones:
            phone.account_id = to_account_id
            self._session.add(phone)

        # Per-DID parental-controls rows follow their phones (WS1 tenancy);
        # otherwise they'd be orphaned under the deleted source account.
        per_did_rows: list[ParentalControls | AllowedContact | PhoneSchedule] = []
        for model in (ParentalControls, AllowedContact, PhoneSchedule):
            per_did_rows.extend(
                self._session.exec(
                    select(model).where(model.account_id == from_account_id)
                ).all()
            )
        for row in per_did_rows:
            row.account_id = to_account_id
            self._session.add(row)

        snapshots = self._session.exec(
            select(DiagnosticSnapshot).where(
                DiagnosticSnapshot.account_id == from_account_id
            )
        ).all()
        for snap in snapshots:
            snap.account_id = to_account_id
            self._session.add(snap)

        self._session.flush()
