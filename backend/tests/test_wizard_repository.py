import uuid

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.models.wizard import WizardPath, WizardStep
from app.repositories.wizard import WizardRepository


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def repo(session):
    return WizardRepository(session)


USER_ID = uuid.uuid4()
ACCOUNT_ID = uuid.uuid4()


class TestWizardSession:
    def test_create_session(self, repo, session):
        ws = repo.create_session(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        session.commit()

        assert ws.user_id == USER_ID
        assert ws.path == WizardPath.FULL
        assert ws.current_step == WizardStep.WELCOME
        assert ws.is_active is True

    def test_get_active_session(self, repo, session):
        repo.create_session(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        session.commit()

        result = repo.get_active_session(USER_ID, ACCOUNT_ID)
        assert result is not None
        assert result.user_id == USER_ID

    def test_get_active_returns_none(self, repo):
        assert repo.get_active_session(uuid.uuid4(), ACCOUNT_ID) is None

    def test_deactivate_session(self, repo, session):
        ws = repo.create_session(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        session.commit()

        repo.deactivate_session(ws.id)
        session.commit()

        assert repo.get_active_session(USER_ID, ACCOUNT_ID) is None

    def test_advance_step_with_data(self, repo, session):
        ws = repo.create_session(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        session.commit()

        ws = repo.advance_step(
            ws.id,
            WizardStep.WELCOME,
            step_data={"completed_at": "2026-03-06T14:00:00"},
        )
        session.commit()

        assert ws.step_data["welcome"]["completed_at"] == ("2026-03-06T14:00:00")

    def test_set_current_step(self, repo, session):
        ws = repo.create_session(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        session.commit()

        ws = repo.set_current_step(ws.id, WizardStep.DID_PURCHASE)
        session.commit()

        assert ws.current_step == WizardStep.DID_PURCHASE

    def test_update_phone_id(self, repo, session):
        ws = repo.create_session(USER_ID, ACCOUNT_ID, WizardPath.FULL)
        session.commit()

        phone_id = uuid.uuid4()
        repo.update_phone_id(ws.id, phone_id)
        session.commit()

        active = repo.get_active_session(USER_ID, ACCOUNT_ID)
        assert active is not None
        assert active.phone_id == phone_id
