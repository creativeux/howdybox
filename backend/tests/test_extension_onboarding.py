"""Cross-cutting: the extension onboarding seams are flush-only (S2, S3, S5).

An extension calls ``create_household``, ``register_member`` and
``store_external_connection`` inside one transaction it owns, then commits
once (or rolls back). These tests run on SQLite with foreign keys on and the
pysqlite savepoint workaround (``tests/onboarding_db.py``), so they behave as
on PostgreSQL.
"""

from unittest.mock import patch

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models.account import Account, AccountMembership
from app.models.provider import ProviderAccount
from app.models.user import RefreshToken, User
from app.services.account_service import AccountService
from app.services.auth import AuthService
from app.services.provider_connection import ProviderConnectionService
from tests.onboarding_db import fernet_key, fk_engine

PAYLOAD = '{"kind":"delegated","resolver":"test","scope":{"client_id":"555"}}'


@pytest.fixture(autouse=True)
def _encryption(monkeypatch):
    with fernet_key(monkeypatch):
        yield


@pytest.fixture
def engine():
    return fk_engine()


def _onboard(session: Session) -> None:
    """What an extension does in one transaction: S2, then S3, then S5."""
    household = AccountService(session).create_household("Onboarded House")
    AuthService(session).register_member(
        household.id, "parent@example.com", "pass1234", "Parent"
    )
    ProviderConnectionService(session).store_external_connection(
        household.id, "voipms", PAYLOAD, provider_native_id="555"
    )


def _counts(engine) -> dict[str, int]:
    with Session(engine) as s:
        return {
            model.__tablename__: len(s.exec(select(model)).all())
            for model in (
                Account,
                User,
                AccountMembership,
                RefreshToken,
                ProviderAccount,
            )
        }


def test_foreign_keys_are_enforced(engine):
    with Session(engine) as s:
        assert s.exec(text("PRAGMA foreign_keys")).one()[0] == 1
        s.add(AccountMembership(account_id=Account().id, user_id=User().id))
        with pytest.raises(IntegrityError):
            s.flush()


def test_no_seam_ever_commits(engine):
    with Session(engine) as session:
        with patch.object(session, "commit", wraps=session.commit) as spy:
            _onboard(session)
        spy.assert_not_called()
        # Flushed, so visible inside the transaction...
        assert len(session.exec(select(ProviderAccount)).all()) == 1
    # ...but closing the session without a commit leaves nothing behind.
    assert set(_counts(engine).values()) == {0}


def test_caller_commit_keeps_everything(engine):
    with Session(engine) as session:
        _onboard(session)
        session.commit()
    assert _counts(engine) == {
        "account": 1,
        "user": 1,
        "account_membership": 1,
        "refresh_token": 1,
        "provider_account": 1,
    }


def test_extension_onboarding_rollback(engine):
    """S2 creates a household, S3 registers a member, S5 stores a connection;
    the caller then fails and rolls back. Nothing remains."""

    class ExtensionFailure(Exception):
        pass

    with Session(engine) as session:
        with pytest.raises(ExtensionFailure):
            try:
                _onboard(session)
                raise ExtensionFailure("the extension's own write failed")
            except ExtensionFailure:
                session.rollback()
                raise
    assert _counts(engine) == {
        "account": 0,
        "user": 0,
        "account_membership": 0,
        "refresh_token": 0,
        "provider_account": 0,
    }
