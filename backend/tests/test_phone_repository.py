import uuid

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.models.wizard import BillingType, PhoneStatus
from app.repositories.phone import PhoneRepository


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def repo(session):
    return PhoneRepository(session)


USER_ID = uuid.uuid4()
OTHER_USER_ID = uuid.uuid4()


class TestPhoneRepository:
    def test_create_and_get_by_id(self, repo, session):
        phone = repo.create(
            account_id=USER_ID,
            did="3035551234",
            billing_type=BillingType.PER_MINUTE,
            friendly_name="Kitchen Rotary",
        )
        session.commit()

        result = repo.get_by_id(phone.id)
        assert result is not None
        assert result.did == "3035551234"
        assert result.friendly_name == "Kitchen Rotary"
        assert result.status == PhoneStatus.PROVISIONING

    def test_get_by_account(self, repo, session):
        repo.create(USER_ID, "3035551111", BillingType.PER_MINUTE)
        repo.create(USER_ID, "3035552222", BillingType.FLAT)
        repo.create(OTHER_USER_ID, "3035553333", BillingType.PER_MINUTE)
        session.commit()

        phones = repo.get_by_account(USER_ID)
        assert len(phones) == 2
        dids = {p.did for p in phones}
        assert dids == {"3035551111", "3035552222"}

    def test_get_by_did(self, repo, session):
        repo.create(USER_ID, "3035551234", BillingType.PER_MINUTE)
        session.commit()

        result = repo.get_by_did("3035551234", USER_ID)
        assert result is not None

        # Other user can't see it
        assert repo.get_by_did("3035551234", OTHER_USER_ID) is None

    def test_update(self, repo, session):
        phone = repo.create(USER_ID, "3035551234", BillingType.PER_MINUTE)
        session.commit()

        updated = repo.update(
            phone.id,
            status=PhoneStatus.ACTIVE,
            e911_configured=True,
        )
        session.commit()

        assert updated.status == PhoneStatus.ACTIVE
        assert updated.e911_configured is True

    def test_update_nonexistent_raises(self, repo):
        with pytest.raises(ValueError):
            repo.update(uuid.uuid4(), status=PhoneStatus.ERROR)
