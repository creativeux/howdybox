import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.db import get_session
from app.dependencies import get_current_account_id, get_current_user_id
from app.main import app
from app.models.account import Account, AccountMembership
from app.models.user import User

TEST_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000099")
TEST_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000088")

CSRF = {"X-Requested-With": "XMLHttpRequest"}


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
def seeded_session(db_session):
    """DB with account + owner pre-seeded."""
    account = Account(id=TEST_ACCOUNT_ID, name="Test House")
    db_session.add(account)
    owner = User(
        id=TEST_USER_ID,
        email="owner@example.com",
        name="Owner",
    )
    db_session.add(owner)
    db_session.flush()
    membership = AccountMembership(account_id=TEST_ACCOUNT_ID, user_id=TEST_USER_ID)
    db_session.add(membership)
    db_session.commit()
    return db_session


@pytest.fixture
def client(seeded_session):
    app.dependency_overrides[get_session] = lambda: seeded_session
    app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_ID
    app.dependency_overrides[get_current_account_id] = lambda: TEST_ACCOUNT_ID
    yield TestClient(app)
    app.dependency_overrides.clear()


class TestListMembers:
    def test_returns_members(self, client):
        resp = client.get("/api/account/members")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["email"] == "owner@example.com"

    def test_never_lists_an_empty_household_created_elsewhere(
        self, client, seeded_session
    ):
        """S2: a household with no members is unreachable through another
        user's membership-scoped routes."""
        from app.services.account_service import AccountService

        AccountService(seeded_session).create_household("Someone Else's House")
        seeded_session.commit()
        resp = client.get("/api/account/members")
        assert resp.status_code == 200
        assert [m["email"] for m in resp.json()] == ["owner@example.com"]


class TestRemoveMember:
    def test_remove_nonexistent_404(self, client):
        fake_id = uuid.uuid4()
        resp = client.delete(f"/api/account/members/{fake_id}", headers=CSRF)
        assert resp.status_code == 404

    def test_remove_self_400(self, client):
        """Removing yourself is blocked by self-remove guard."""
        resp = client.delete(
            f"/api/account/members/{TEST_USER_ID}",
            headers=CSRF,
        )
        assert resp.status_code == 400
        assert "yourself" in resp.json()["detail"]

    def test_remove_member_success(self, client, seeded_session):
        other = User(email="other@example.com", name="Other")
        seeded_session.add(other)
        seeded_session.flush()
        m = AccountMembership(account_id=TEST_ACCOUNT_ID, user_id=other.id)
        seeded_session.add(m)
        seeded_session.commit()

        resp = client.delete(
            f"/api/account/members/{other.id}",
            headers=CSRF,
        )
        assert resp.status_code == 204


class TestCreateInvitation:
    def test_invite_new_email(self, client):
        resp = client.post(
            "/api/account/invitations",
            json={"email": "new@example.com"},
            headers=CSRF,
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["email"] == "new@example.com"
        assert data["status"] == "pending"

    def test_invite_duplicate_409(self, client):
        client.post(
            "/api/account/invitations",
            json={"email": "dup@example.com"},
            headers=CSRF,
        )
        resp = client.post(
            "/api/account/invitations",
            json={"email": "dup@example.com"},
            headers=CSRF,
        )
        assert resp.status_code == 409

    def test_invite_self_400(self, client):
        resp = client.post(
            "/api/account/invitations",
            json={"email": "owner@example.com"},
            headers=CSRF,
        )
        assert resp.status_code == 400

    def test_invite_existing_member_409(self, client, seeded_session):
        other = User(email="other@example.com", name="Other")
        seeded_session.add(other)
        seeded_session.flush()
        m = AccountMembership(account_id=TEST_ACCOUNT_ID, user_id=other.id)
        seeded_session.add(m)
        seeded_session.commit()
        resp = client.post(
            "/api/account/invitations",
            json={"email": "other@example.com"},
            headers=CSRF,
        )
        assert resp.status_code == 409


class TestListInvitations:
    def test_empty(self, client):
        resp = client.get("/api/account/invitations")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_returns_invitations(self, client):
        client.post(
            "/api/account/invitations",
            json={"email": "inv@example.com"},
            headers=CSRF,
        )
        resp = client.get("/api/account/invitations")
        data = resp.json()
        assert len(data) == 1
        assert data[0]["email"] == "inv@example.com"
        assert "invited_by" in data[0]


class TestCancelInvitation:
    def test_cancel_nonexistent_404(self, client):
        fake_id = uuid.uuid4()
        resp = client.delete(
            f"/api/account/invitations/{fake_id}",
            headers=CSRF,
        )
        assert resp.status_code == 404

    def test_cancel_success(self, client):
        create_resp = client.post(
            "/api/account/invitations",
            json={"email": "cancel@example.com"},
            headers=CSRF,
        )
        inv_id = create_resp.json()["id"]
        resp = client.delete(
            f"/api/account/invitations/{inv_id}",
            headers=CSRF,
        )
        assert resp.status_code == 204


class TestAcceptInvitationSharedTenancy:
    """S6: under SHARED tenancy a sole member's accept is a 409."""

    def _invite(self, session, email: str) -> uuid.UUID:
        from app.models.account import AccountInvitation

        inviting = Account(name="Inviting House")
        inviter = User(email="inviter@example.com", name="Inviter")
        session.add_all([inviting, inviter])
        session.flush()
        session.add(AccountMembership(account_id=inviting.id, user_id=inviter.id))
        invitation = AccountInvitation(
            account_id=inviting.id, invited_by_user_id=inviter.id, email=email
        )
        session.add(invitation)
        session.commit()
        return invitation.id

    def test_sole_member_gets_409_with_a_next_step(
        self, shared_tenancy, client, seeded_session
    ):
        invitation_id = self._invite(seeded_session, "owner@example.com")
        resp = client.post(
            f"/api/account/invitations/{invitation_id}/accept", headers=CSRF
        )
        assert resp.status_code == 409
        assert "decline" in resp.json()["detail"]
        membership = seeded_session.exec(
            select(AccountMembership).where(AccountMembership.user_id == TEST_USER_ID)
        ).one()
        assert membership.account_id == TEST_ACCOUNT_ID

    def test_wrong_email_is_404(self, shared_tenancy, client, seeded_session):
        invitation_id = self._invite(seeded_session, "someone@example.com")
        resp = client.post(
            f"/api/account/invitations/{invitation_id}/accept", headers=CSRF
        )
        assert resp.status_code == 404

    def test_dedicated_sole_member_is_accepted(self, client, seeded_session):
        invitation_id = self._invite(seeded_session, "owner@example.com")
        resp = client.post(
            f"/api/account/invitations/{invitation_id}/accept", headers=CSRF
        )
        assert resp.status_code == 204
