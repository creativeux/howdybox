"""Tests for auto-linking new users to accounts during registration."""

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.models.account import (
    Account,
    AccountInvitation,
    AccountMembership,
    InvitationStatus,
)
from app.models.user import User
from app.repositories.account import AccountRepository
from app.services.auth import AuthService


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
def auth_svc(db_session):
    return AuthService(db_session)


@pytest.fixture
def account_repo(db_session):
    return AccountRepository(db_session)


class TestRegistrationAutoLink:
    def test_new_user_gets_solo_account(self, auth_svc, db_session):
        user, _ = auth_svc.register_with_refresh(
            "solo@example.com", "Password1!", "Solo User"
        )
        membership = db_session.exec(
            select(AccountMembership).where(AccountMembership.user_id == user.id)
        ).first()
        assert membership is not None
        account = db_session.get(Account, membership.account_id)
        assert account is not None
        assert "solo" in account.name.lower()

    def test_invited_user_joins_existing_account(
        self, auth_svc, db_session, account_repo
    ):
        # Create an existing account with an owner
        owner = User(email="owner@example.com", name="Owner")
        db_session.add(owner)
        db_session.flush()
        account = account_repo.create_account("Family House")
        account_repo.create_membership(account.id, owner.id)

        # Create a pending invitation
        account_repo.create_invitation(account.id, owner.id, "invited@example.com")
        db_session.commit()

        # Register the invited user
        user, _ = auth_svc.register_with_refresh(
            "invited@example.com", "Password1!", "Invited User"
        )

        # Should be in the same account as owner
        membership = db_session.exec(
            select(AccountMembership).where(AccountMembership.user_id == user.id)
        ).first()
        assert membership is not None
        assert membership.account_id == account.id

        # Invitation should be fulfilled
        inv = db_session.exec(
            select(AccountInvitation).where(
                AccountInvitation.email == "invited@example.com"
            )
        ).first()
        assert inv.status == InvitationStatus.FULFILLED


class TestOAuthAutoLink:
    def test_new_oauth_user_gets_solo_account(self, auth_svc, db_session):
        user, _ = auth_svc.oauth_login(
            provider="google",
            provider_account_id="google-123",
            email="oauth@example.com",
            name="OAuth User",
            avatar_url="",
        )
        membership = db_session.exec(
            select(AccountMembership).where(AccountMembership.user_id == user.id)
        ).first()
        assert membership is not None
        account = db_session.get(Account, membership.account_id)
        assert account is not None

    def test_invited_oauth_user_joins_account(self, auth_svc, db_session, account_repo):
        owner = User(email="owner@example.com", name="Owner")
        db_session.add(owner)
        db_session.flush()
        account = account_repo.create_account("Family House")
        account_repo.create_membership(account.id, owner.id)
        account_repo.create_invitation(account.id, owner.id, "oauthinvited@example.com")
        db_session.commit()

        user, _ = auth_svc.oauth_login(
            provider="google",
            provider_account_id="google-456",
            email="oauthinvited@example.com",
            name="Invited OAuth",
            avatar_url="",
        )

        membership = db_session.exec(
            select(AccountMembership).where(AccountMembership.user_id == user.id)
        ).first()
        assert membership is not None
        assert membership.account_id == account.id

    def test_existing_oauth_user_not_relinked(self, auth_svc, db_session):
        """Returning OAuth user should NOT create a new account."""
        user, _ = auth_svc.oauth_login(
            provider="google",
            provider_account_id="google-789",
            email="returning@example.com",
            name="Returning",
            avatar_url="",
        )
        # Login again
        user2, _ = auth_svc.oauth_login(
            provider="google",
            provider_account_id="google-789",
            email="returning@example.com",
            name="Returning",
            avatar_url="",
        )
        assert user.id == user2.id
        memberships = db_session.exec(
            select(AccountMembership).where(AccountMembership.user_id == user.id)
        ).all()
        assert len(memberships) == 1
