import uuid
from unittest.mock import patch

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.models.account import (
    Account,
    AccountMembership,
    AlreadyMemberError,
    HouseholdTransferNotSupportedError,
    InvitationAlreadyPendingError,
    InvitationNotFoundError,
    InvitationStatus,
    LastMemberError,
    MemberNotFoundError,
    SelfInviteError,
    SelfRemoveError,
    TooManyInvitationsError,
)
from app.models.user import User
from app.repositories.account import AccountRepository
from app.services.account_service import AccountService


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite://",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def svc(db_session):
    return AccountService(db_session)


@pytest.fixture
def owner(db_session):
    u = User(email="owner@example.com", name="Owner")
    db_session.add(u)
    db_session.flush()
    return u


@pytest.fixture
def account_with_owner(svc, owner):
    account = svc.create_account_for_user(owner.id, "Test House")
    return account


class TestCreateAccountForUser:
    def test_creates_account_and_membership(self, svc, owner):
        acct = svc.create_account_for_user(owner.id, "My House")
        assert acct.name == "My House"
        members = svc.get_members(acct.id)
        assert len(members) == 1
        assert members[0][1].id == owner.id


class TestCreateHousehold:
    def test_creates_household_with_no_membership(self, svc, db_session):
        account = svc.create_household("Empty House")
        assert account.name == "Empty House"
        assert db_session.get(Account, account.id) is not None
        assert svc.get_members(account.id) == []
        assert db_session.exec(select(AccountMembership)).all() == []

    def test_flushes_without_commit(self, svc, db_session):
        with patch.object(db_session, "commit", wraps=db_session.commit) as spy:
            svc.create_household("Empty House")
        spy.assert_not_called()

    def test_strips_name(self, svc):
        assert svc.create_household("  Padded House  ").name == "Padded House"

    @pytest.mark.parametrize("name", ["", "   ", "x" * 101, " " + "x" * 101])
    def test_invalid_name_raises_and_writes_nothing(self, svc, db_session, name):
        with pytest.raises(ValueError):
            svc.create_household(name)
        assert db_session.exec(select(Account)).all() == []

    def test_hundred_character_name_is_allowed(self, svc):
        assert len(svc.create_household("x" * 100).name) == 100

    def test_create_account_for_user_uses_the_same_rules(self, svc, owner):
        with pytest.raises(ValueError):
            svc.create_account_for_user(owner.id, "   ")


class TestInviteMember:
    def test_invite_nonexistent_user_creates_pending(
        self, svc, account_with_owner, owner
    ):
        result = svc.invite_member(account_with_owner.id, owner.id, "new@example.com")
        assert result.status == InvitationStatus.PENDING
        invitations = svc.get_invitations(account_with_owner.id)
        assert len(invitations) == 1
        inv, _, _ = invitations[0]
        assert inv.status == InvitationStatus.PENDING

    def test_invite_existing_user_creates_pending(
        self, svc, account_with_owner, owner, db_session
    ):
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        result = svc.invite_member(account_with_owner.id, owner.id, "other@example.com")
        assert result.status == InvitationStatus.PENDING
        # User is NOT auto-linked — they must accept
        members = svc.get_members(account_with_owner.id)
        assert len(members) == 1

    def test_invite_self_raises(self, svc, account_with_owner, owner):
        with pytest.raises(SelfInviteError):
            svc.invite_member(
                account_with_owner.id,
                owner.id,
                "owner@example.com",
            )

    def test_invite_already_member_raises(
        self, svc, account_with_owner, owner, db_session
    ):
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        repo = AccountRepository(db_session)
        repo.create_membership(account_with_owner.id, other.id)
        with pytest.raises(AlreadyMemberError):
            svc.invite_member(
                account_with_owner.id,
                owner.id,
                "other@example.com",
            )

    def test_invite_user_in_other_account_creates_pending(
        self, svc, account_with_owner, owner, db_session
    ):
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        svc.create_account_for_user(other.id, "Other House")
        result = svc.invite_member(
            account_with_owner.id,
            owner.id,
            "other@example.com",
        )
        assert result.status == InvitationStatus.PENDING
        # User stays in their old account until they accept
        repo = AccountRepository(db_session)
        membership = repo.get_membership_by_user(other.id)
        assert membership is not None
        assert membership.account_id != account_with_owner.id

    def test_duplicate_pending_invitation_raises(self, svc, account_with_owner, owner):
        svc.invite_member(account_with_owner.id, owner.id, "new@example.com")
        with pytest.raises(InvitationAlreadyPendingError):
            svc.invite_member(
                account_with_owner.id,
                owner.id,
                "new@example.com",
            )

    def test_too_many_invitations_raises(self, svc, account_with_owner, owner):
        for i in range(10):
            svc.invite_member(
                account_with_owner.id,
                owner.id,
                f"user{i}@example.com",
            )
        with pytest.raises(TooManyInvitationsError):
            svc.invite_member(
                account_with_owner.id,
                owner.id,
                "onemore@example.com",
            )


class TestCancelInvitation:
    def test_cancel_pending(self, svc, account_with_owner, owner):
        svc.invite_member(account_with_owner.id, owner.id, "new@example.com")
        invitations = svc.get_invitations(account_with_owner.id)
        inv, _, _ = invitations[0]
        svc.cancel_invitation(account_with_owner.id, inv.id)
        updated = svc.get_invitations(account_with_owner.id)
        updated_inv, _, _ = updated[0]
        assert updated_inv.status == InvitationStatus.CANCELLED

    def test_cancel_nonexistent_raises(self, svc, account_with_owner):
        with pytest.raises(InvitationNotFoundError):
            svc.cancel_invitation(account_with_owner.id, uuid.uuid4())


class TestRemoveMember:
    def test_remove_member(self, svc, account_with_owner, owner, db_session):
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        # Directly add membership (bypassing invite flow)
        repo = AccountRepository(db_session)
        repo.create_membership(account_with_owner.id, other.id)
        svc.remove_member(account_with_owner.id, other.id, owner.id)
        members = svc.get_members(account_with_owner.id)
        assert len(members) == 1

    def test_remove_self_raises(self, svc, account_with_owner, owner, db_session):
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        repo = AccountRepository(db_session)
        repo.create_membership(account_with_owner.id, other.id)
        with pytest.raises(SelfRemoveError):
            svc.remove_member(account_with_owner.id, owner.id, owner.id)

    def test_remove_last_member_raises(
        self, svc, account_with_owner, owner, db_session
    ):
        # Use a different user as requester to bypass self-remove
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        with pytest.raises(LastMemberError):
            svc.remove_member(account_with_owner.id, owner.id, other.id)

    def test_remove_nonmember_raises(self, svc, account_with_owner, owner):
        random_id = uuid.uuid4()
        with pytest.raises(MemberNotFoundError):
            svc.remove_member(account_with_owner.id, random_id, owner.id)


class TestAcceptDeclineInvitation:
    def test_accept_moves_user_and_resources(
        self, svc, account_with_owner, owner, db_session
    ):
        # Create another user with their own account
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        svc.create_account_for_user(other.id, "Other House")

        # Invite and accept
        svc.invite_member(account_with_owner.id, owner.id, "other@example.com")
        invitations = svc.get_incoming_invitations(other.id)
        assert len(invitations) == 1
        inv = invitations[0].invitation
        svc.accept_invitation(inv.id, other.id)

        # Verify user moved to new account
        repo = AccountRepository(db_session)
        membership = repo.get_membership_by_user(other.id)
        assert membership is not None
        assert membership.account_id == account_with_owner.id
        members = svc.get_members(account_with_owner.id)
        assert len(members) == 2

    def test_accept_keeps_moved_line_controls_readable(
        self, svc, account_with_owner, owner, db_session
    ):
        """WS1 regression: a sole member's lines move with their parental
        controls; nothing is left under the deleted source account."""
        from app.models.wizard import BillingType
        from app.repositories.parental_controls import ParentalControlsRepository
        from app.repositories.phone import PhoneRepository

        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        old = svc.create_account_for_user(other.id, "Other House")
        PhoneRepository(db_session).create(old.id, "3035551234", BillingType.PER_MINUTE)
        pc_old = ParentalControlsRepository(db_session, old.id)
        pc_old.create_controls("3035551234", "100000_kid", "101")
        pc_old.add_contact("3035551234", "5559876543", "Grandma")
        db_session.commit()

        svc.invite_member(account_with_owner.id, owner.id, "other@example.com")
        inv = svc.get_incoming_invitations(other.id)[0].invitation
        svc.accept_invitation(inv.id, other.id)

        pc_new = ParentalControlsRepository(db_session, account_with_owner.id)
        controls = pc_new.get_controls("3035551234")
        assert controls is not None and controls.enabled
        assert len(pc_new.get_contacts("3035551234")) == 1
        assert PhoneRepository(db_session).get_by_did(
            "3035551234", account_with_owner.id
        )
        assert pc_old.get_controls("3035551234") is None

    def test_accept_cancels_other_pending_invitations(
        self, svc, account_with_owner, owner, db_session
    ):
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        svc.create_account_for_user(other.id, "Other House")

        # Create a second account that also invites the user
        third_owner = User(email="third@example.com", name="Third")
        db_session.add(third_owner)
        db_session.flush()
        third_account = svc.create_account_for_user(third_owner.id, "Third House")
        svc.invite_member(account_with_owner.id, owner.id, "other@example.com")
        svc.invite_member(third_account.id, third_owner.id, "other@example.com")

        invitations = svc.get_incoming_invitations(other.id)
        assert len(invitations) == 2

        # Accept the first one
        inv = invitations[0].invitation
        svc.accept_invitation(inv.id, other.id)

        # The other invitation should be cancelled
        remaining = svc.get_incoming_invitations(other.id)
        assert len(remaining) == 0

    def test_decline_invitation(self, svc, account_with_owner, owner, db_session):
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        svc.create_account_for_user(other.id, "Other House")

        svc.invite_member(account_with_owner.id, owner.id, "other@example.com")
        invitations = svc.get_incoming_invitations(other.id)
        assert len(invitations) == 1
        inv = invitations[0].invitation

        svc.decline_invitation(inv.id, other.id)

        # No more incoming invitations
        remaining = svc.get_incoming_invitations(other.id)
        assert len(remaining) == 0
        # User stays in their old account
        repo = AccountRepository(db_session)
        membership = repo.get_membership_by_user(other.id)
        assert membership is not None
        assert membership.account_id != account_with_owner.id

    def test_decline_matches_email_like_accept(
        self, svc, account_with_owner, owner, db_session
    ):
        # Decline compares normalized addresses, the same rule accept uses.
        other = User(email="Other@Example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        svc.create_account_for_user(other.id, "Other House")
        svc.invite_member(account_with_owner.id, owner.id, "other@example.com")
        inv = AccountRepository(db_session).get_pending_invitation_by_email(
            "other@example.com"
        )
        assert inv is not None

        svc.decline_invitation(inv.id, other.id)

        assert (
            AccountRepository(db_session).get_pending_invitation_by_email(
                "other@example.com"
            )
            is None
        )

    def test_accept_wrong_user_raises(self, svc, account_with_owner, owner, db_session):
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()

        svc.invite_member(account_with_owner.id, owner.id, "other@example.com")
        invitations = svc.get_incoming_invitations(other.id)
        inv = invitations[0].invitation

        # Owner tries to accept an invitation meant for "other"
        with pytest.raises(InvitationNotFoundError):
            svc.accept_invitation(inv.id, owner.id)


# --- S6: shared tenancy keeps households whole ---


def _row_counts(session, account_ids) -> dict[tuple[str, uuid.UUID], int]:
    """Rows per household in every table accept_invitation may touch."""
    from sqlmodel import func

    from app.models.parental_controls import (
        AllowedContact,
        ParentalControls,
        PhoneSchedule,
    )
    from app.models.provider import ProviderAccount
    from app.models.wizard import Phone

    counts: dict[tuple[str, uuid.UUID], int] = {}
    for account_id in account_ids:
        counts[("account", account_id)] = session.exec(
            select(func.count()).where(Account.id == account_id)
        ).one()
        for model in (
            AccountMembership,
            Phone,
            ParentalControls,
            AllowedContact,
            PhoneSchedule,
            ProviderAccount,
        ):
            counts[(model.__tablename__, account_id)] = session.exec(
                select(func.count()).where(model.account_id == account_id)
            ).one()
    return counts


@pytest.fixture
def sole_member_with_resources(svc, account_with_owner, owner, db_session):
    """``other`` is the sole member of a household with a phone, every per-DID
    row, a provider row and an active wizard session, and holds an invitation
    from ``account_with_owner``."""
    from datetime import time

    from app.models.parental_controls import ScheduleType
    from app.models.provider import ProviderAccount
    from app.models.wizard import BillingType, WizardPath
    from app.repositories.parental_controls import ParentalControlsRepository
    from app.repositories.phone import PhoneRepository
    from app.repositories.wizard import WizardRepository

    other = User(email="other@example.com", name="Other")
    db_session.add(other)
    db_session.flush()
    old = svc.create_account_for_user(other.id, "Other House")
    PhoneRepository(db_session).create(old.id, "5555550100", BillingType.PER_MINUTE)
    pc = ParentalControlsRepository(db_session, old.id)
    pc.create_controls("5555550100", "100000_kid", "101")
    pc.add_contact("5555550100", "5555550199", "Grandma")
    pc.upsert_schedule("5555550100", ScheduleType.WEEKDAY, time(8), time(20))
    db_session.add(
        ProviderAccount(
            account_id=old.id, provider="voipms", encrypted_credentials="opaque"
        )
    )
    wizard = WizardRepository(db_session).create_session(
        other.id, old.id, WizardPath.FULL
    )
    db_session.commit()
    svc.invite_member(account_with_owner.id, owner.id, "other@example.com")
    inv = svc.get_incoming_invitations(other.id)[0].invitation
    return other, old, inv, wizard


class TestSharedTenancyAccept:
    def test_sole_member_refused_and_nothing_changes(
        self,
        shared_tenancy,
        svc,
        account_with_owner,
        db_session,
        sole_member_with_resources,
    ):
        other, old, inv, wizard = sole_member_with_resources
        ids = [old.id, account_with_owner.id]
        before = _row_counts(db_session, ids)
        assert before[("phone", old.id)] == 1
        assert before[("phone_schedule", old.id)] == 1
        assert before[("allowed_contact", old.id)] == 1
        assert before[("parental_controls", old.id)] == 1
        assert before[("provider_account", old.id)] == 1

        with pytest.raises(HouseholdTransferNotSupportedError):
            svc.accept_invitation(inv.id, other.id)
        db_session.rollback()

        assert _row_counts(db_session, ids) == before
        db_session.refresh(inv)
        assert inv.status == InvitationStatus.PENDING
        db_session.refresh(wizard)
        assert wizard.is_active is True
        assert AccountRepository(db_session).get_membership_by_user(
            other.id
        ).account_id == (old.id)

    def test_refused_before_any_write(
        self, shared_tenancy, svc, db_session, sole_member_with_resources
    ):
        other, _old, inv, _wizard = sole_member_with_resources
        from app.repositories.wizard import WizardRepository

        writers = {
            name: patch.object(AccountRepository, name)
            for name in (
                "migrate_account_resources",
                "remove_membership",
                "delete_account",
                "create_membership",
                "fulfill_invitation",
                "cancel_invitation",
            )
        }
        writers["deactivate_user_sessions"] = patch.object(
            WizardRepository, "deactivate_user_sessions"
        )
        mocks = {name: p.start() for name, p in writers.items()}
        try:
            with pytest.raises(HouseholdTransferNotSupportedError):
                svc.accept_invitation(inv.id, other.id)
        finally:
            for p in writers.values():
                p.stop()
        for name, mock in mocks.items():
            assert not mock.called, name

    def test_not_sole_member_accepted_and_nothing_moved(
        self, shared_tenancy, svc, account_with_owner, owner, db_session
    ):
        other = User(email="other@example.com", name="Other")
        partner = User(email="partner@example.com", name="Partner")
        db_session.add_all([other, partner])
        db_session.flush()
        old = svc.create_account_for_user(other.id, "Other House")
        AccountRepository(db_session).create_membership(old.id, partner.id)
        from app.models.wizard import BillingType
        from app.repositories.phone import PhoneRepository

        PhoneRepository(db_session).create(old.id, "5555550100", BillingType.PER_MINUTE)
        db_session.commit()
        svc.invite_member(account_with_owner.id, owner.id, "other@example.com")
        inv = svc.get_incoming_invitations(other.id)[0].invitation

        svc.accept_invitation(inv.id, other.id)

        repo = AccountRepository(db_session)
        assert repo.get_membership_by_user(other.id).account_id == (
            account_with_owner.id
        )
        assert repo.get_account(old.id) is not None
        assert PhoneRepository(db_session).get_by_did("5555550100", old.id)

    def test_wrong_email_is_still_not_found(
        self, shared_tenancy, svc, db_session, sole_member_with_resources
    ):
        _other, _old, inv, _wizard = sole_member_with_resources
        stranger = User(email="stranger@example.com", name="Stranger")
        db_session.add(stranger)
        db_session.flush()
        svc.create_account_for_user(stranger.id, "Stranger House")
        with pytest.raises(InvitationNotFoundError):
            svc.accept_invitation(inv.id, stranger.id)

    def test_dedicated_sole_member_still_migrated_and_deleted(
        self, svc, account_with_owner, db_session, sole_member_with_resources
    ):
        other, old, inv, wizard = sole_member_with_resources
        svc.accept_invitation(inv.id, other.id)
        counts = _row_counts(db_session, [old.id, account_with_owner.id])
        assert counts[("account", old.id)] == 0
        assert counts[("phone", old.id)] == 0
        assert counts[("phone", account_with_owner.id)] == 1
        assert counts[("provider_account", account_with_owner.id)] == 1
        db_session.refresh(wizard)
        assert wizard.is_active is False


def test_shared_user_with_no_membership_accepts_as_today(
    shared_tenancy, svc, account_with_owner, owner, db_session
):
    loner = User(email="loner@example.com", name="Loner")
    db_session.add(loner)
    db_session.commit()
    svc.invite_member(account_with_owner.id, owner.id, "loner@example.com")
    inv = svc.get_incoming_invitations(loner.id)[0].invitation
    svc.accept_invitation(inv.id, loner.id)
    membership = AccountRepository(db_session).get_membership_by_user(loner.id)
    assert membership.account_id == account_with_owner.id
    db_session.refresh(inv)
    assert inv.status == InvitationStatus.FULFILLED
