import uuid

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.models.account import (
    AlreadyMemberError,
    InvitationAlreadyPendingError,
    InvitationNotFoundError,
    InvitationStatus,
    LastMemberError,
    MemberNotFoundError,
    TooManyInvitationsError,
    UserBelongsToAnotherAccountError,
)
from app.models.user import User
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


class TestInviteMember:
    def test_invite_nonexistent_user_creates_pending(
        self, svc, account_with_owner, owner
    ):
        result = svc.invite_member(account_with_owner.id, owner.id, "new@example.com")
        assert result.status == "invited"
        invitations = svc.get_invitations(account_with_owner.id)
        assert len(invitations) == 1
        assert invitations[0].status == InvitationStatus.PENDING

    def test_invite_existing_user_links_immediately(
        self, svc, account_with_owner, owner, db_session
    ):
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        result = svc.invite_member(account_with_owner.id, owner.id, "other@example.com")
        assert result.status == "linked"
        members = svc.get_members(account_with_owner.id)
        assert len(members) == 2

    def test_invite_already_member_raises(self, svc, account_with_owner, owner):
        with pytest.raises(AlreadyMemberError):
            svc.invite_member(
                account_with_owner.id,
                owner.id,
                "owner@example.com",
            )

    def test_invite_user_in_other_account_raises(
        self, svc, account_with_owner, owner, db_session
    ):
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        svc.create_account_for_user(other.id, "Other House")
        with pytest.raises(UserBelongsToAnotherAccountError):
            svc.invite_member(
                account_with_owner.id,
                owner.id,
                "other@example.com",
            )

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


class TestFulfillPendingInvitation:
    def test_fulfills_invitation(self, svc, account_with_owner, owner, db_session):
        svc.invite_member(account_with_owner.id, owner.id, "new@example.com")
        new_user = User(email="new@example.com", name="New")
        db_session.add(new_user)
        db_session.flush()
        result = svc.fulfill_pending_invitation(new_user.id, "new@example.com")
        assert result is True
        members = svc.get_members(account_with_owner.id)
        assert len(members) == 2

    def test_no_invitation_returns_false(self, svc):
        assert svc.fulfill_pending_invitation(uuid.uuid4(), "x@x.com") is False


class TestCancelInvitation:
    def test_cancel_pending(self, svc, account_with_owner, owner):
        svc.invite_member(account_with_owner.id, owner.id, "new@example.com")
        invitations = svc.get_invitations(account_with_owner.id)
        svc.cancel_invitation(account_with_owner.id, invitations[0].id)
        updated = svc.get_invitations(account_with_owner.id)
        assert updated[0].status == InvitationStatus.CANCELLED

    def test_cancel_nonexistent_raises(self, svc, account_with_owner):
        with pytest.raises(InvitationNotFoundError):
            svc.cancel_invitation(account_with_owner.id, uuid.uuid4())


class TestRemoveMember:
    def test_remove_member(self, svc, account_with_owner, owner, db_session):
        other = User(email="other@example.com", name="Other")
        db_session.add(other)
        db_session.flush()
        svc.invite_member(account_with_owner.id, owner.id, "other@example.com")
        svc.remove_member(account_with_owner.id, other.id)
        members = svc.get_members(account_with_owner.id)
        assert len(members) == 1

    def test_remove_last_member_raises(self, svc, account_with_owner, owner):
        with pytest.raises(LastMemberError):
            svc.remove_member(account_with_owner.id, owner.id)

    def test_remove_nonmember_raises(self, svc, account_with_owner):
        with pytest.raises(MemberNotFoundError):
            svc.remove_member(account_with_owner.id, uuid.uuid4())
