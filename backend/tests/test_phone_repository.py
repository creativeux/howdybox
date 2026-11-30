import uuid

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.models.wizard import BillingType, PhoneStatus
from app.repositories.phone import DidAlreadyRecordedError, PhoneRepository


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


class TestLineAdoptionHelpers:
    def test_create_adopted_records_unknown_billing_type(self, repo, session):
        pa_id = uuid.uuid4()
        phone = repo.create_adopted(USER_ID, "3035551234", pa_id, "100000_kid")
        session.commit()

        stored = repo.get_by_id(phone.id)
        assert stored.billing_type is None
        assert stored.provider_account_id == pa_id
        assert stored.sub_account_name == "100000_kid"
        assert stored.status == PhoneStatus.PROVISIONING

    def test_owners_by_did_spans_accounts(self, repo, session):
        repo.create(USER_ID, "3035551234", BillingType.FLAT)
        repo.create(OTHER_USER_ID, "3035559999", BillingType.FLAT)
        session.commit()

        owners = repo.owners_by_did(["3035551234", "3035559999", "3035550000"])

        assert owners == {
            "3035551234": {USER_ID},
            "3035559999": {OTHER_USER_ID},
        }
        assert repo.owners_by_did([]) == {}

    def test_did_is_unique_and_a_lost_insert_keeps_the_transaction(self, repo, session):
        repo.create(OTHER_USER_ID, "3035551234", BillingType.FLAT)
        kept = repo.create(USER_ID, "3035550000", BillingType.FLAT)  # uncommitted

        with pytest.raises(DidAlreadyRecordedError) as info:
            repo.create_adopted(USER_ID, "3035551234", None)
        assert info.value.owner == OTHER_USER_ID

        # Only the losing insert rolled back (savepoint); earlier work stands.
        session.commit()
        assert repo.get_by_id(kept.id) is not None
        assert repo.owners_by_did(["3035551234"]) == {"3035551234": {OTHER_USER_ID}}

    def test_get_by_sub_account_is_name_only_and_scoped(self, repo, session):
        phone = repo.create(USER_ID, "3035551234", BillingType.FLAT)
        repo.update(phone.id, sub_account_name="100000_kid", sub_account_id="555")
        session.commit()

        assert repo.get_by_sub_account("100000_kid", USER_ID).id == phone.id
        assert repo.get_by_sub_account("555", USER_ID) is None
        assert repo.get_by_sub_account("100000_kid", OTHER_USER_ID) is None
