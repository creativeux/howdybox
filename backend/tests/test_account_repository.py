import uuid

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.models.account import InvitationStatus
from app.models.user import User
from app.repositories.account import AccountRepository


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
def repo(db_session):
    return AccountRepository(db_session)


@pytest.fixture
def user(db_session):
    u = User(email="test@example.com", name="Test User")
    db_session.add(u)
    db_session.flush()
    return u


@pytest.fixture
def account(repo):
    return repo.create_account("Test Household")


class TestAccountCRUD:
    def test_create_and_get(self, repo, db_session):
        acct = repo.create_account("My House")
        db_session.flush()
        fetched = repo.get_account(acct.id)
        assert fetched is not None
        assert fetched.name == "My House"

    def test_get_nonexistent(self, repo):
        assert repo.get_account(uuid.uuid4()) is None


class TestMembership:
    def test_create_and_get(self, repo, account, user):
        m = repo.create_membership(account.id, user.id)
        assert m.account_id == account.id
        assert m.user_id == user.id

    def test_get_membership_by_user(self, repo, account, user):
        repo.create_membership(account.id, user.id)
        m = repo.get_membership_by_user(user.id)
        assert m is not None
        assert m.account_id == account.id

    def test_get_membership_by_user_none(self, repo, user):
        assert repo.get_membership_by_user(user.id) is None

    def test_get_members(self, repo, account, user, db_session):
        u2 = User(email="other@example.com", name="Other")
        db_session.add(u2)
        db_session.flush()
        repo.create_membership(account.id, user.id)
        repo.create_membership(account.id, u2.id)
        members = repo.get_members(account.id)
        assert len(members) == 2

    def test_remove_membership(self, repo, account, user):
        m = repo.create_membership(account.id, user.id)
        assert repo.count_members(account.id) == 1
        repo.remove_membership(m)
        assert repo.count_members(account.id) == 0

    def test_count_members(self, repo, account, user):
        assert repo.count_members(account.id) == 0
        repo.create_membership(account.id, user.id)
        assert repo.count_members(account.id) == 1


class TestInvitations:
    def test_create_and_get(self, repo, account, user):
        inv = repo.create_invitation(account.id, user.id, "invite@example.com")
        fetched = repo.get_invitation(inv.id)
        assert fetched is not None
        assert fetched.email == "invite@example.com"
        assert fetched.status == InvitationStatus.PENDING

    def test_get_pending_invitations(self, repo, account, user):
        repo.create_invitation(account.id, user.id, "a@example.com")
        repo.create_invitation(account.id, user.id, "b@example.com")
        pending = repo.get_pending_invitations(account.id)
        assert len(pending) == 2

    def test_get_pending_by_email(self, repo, account, user):
        repo.create_invitation(account.id, user.id, "a@example.com")
        found = repo.get_pending_invitation_by_email("a@example.com")
        assert found is not None
        assert found.email == "a@example.com"

    def test_get_pending_by_email_not_found(self, repo):
        assert repo.get_pending_invitation_by_email("x@x.com") is None

    def test_get_pending_by_email_and_account(self, repo, account, user):
        repo.create_invitation(account.id, user.id, "a@example.com")
        found = repo.get_pending_invitation_by_email_and_account(
            "a@example.com", account.id
        )
        assert found is not None

    def test_fulfill_invitation(self, repo, account, user):
        inv = repo.create_invitation(account.id, user.id, "a@example.com")
        repo.fulfill_invitation(inv)
        assert inv.status == InvitationStatus.FULFILLED
        assert inv.fulfilled_at is not None

    def test_cancel_invitation(self, repo, account, user):
        inv = repo.create_invitation(account.id, user.id, "a@example.com")
        repo.cancel_invitation(inv)
        assert inv.status == InvitationStatus.CANCELLED
        assert inv.cancelled_at is not None

    def test_fulfilled_not_in_pending(self, repo, account, user):
        inv = repo.create_invitation(account.id, user.id, "a@example.com")
        repo.fulfill_invitation(inv)
        assert repo.count_pending_invitations(account.id) == 0

    def test_count_pending(self, repo, account, user):
        assert repo.count_pending_invitations(account.id) == 0
        repo.create_invitation(account.id, user.id, "a@example.com")
        assert repo.count_pending_invitations(account.id) == 1
