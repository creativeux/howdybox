import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.services.contacts import ContactDirectoryService
from tests.conftest import TEST_ACCOUNT_ID


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def test_contact_name_map_delegates_to_repo(session):
    from app.repositories.parental_controls import ParentalControlsRepository

    repo = ParentalControlsRepository(session, TEST_ACCOUNT_ID)
    repo.create_controls("3035550142", "100001", "101")
    repo.add_contact("3035550142", "15559876543", "Grandma")
    session.commit()

    names = ContactDirectoryService(session, TEST_ACCOUNT_ID).contact_name_map(
        "3035550142"
    )
    # Keyed by the trailing-10-digit match key.
    assert names == {"5559876543": "Grandma"}


def test_contact_name_map_empty_when_no_contacts(session):
    names = ContactDirectoryService(session, TEST_ACCOUNT_ID).contact_name_map(
        "3035550142"
    )
    assert names == {}


def test_caller_list_is_enforced_only_when_controls_are_on_and_restrict(session):
    from app.repositories.parental_controls import ParentalControlsRepository

    did = "3035550142"
    directory = ContactDirectoryService(session, TEST_ACCOUNT_ID)
    assert directory.caller_list_enforced(did) is False  # never set up

    repo = ParentalControlsRepository(session, TEST_ACCOUNT_ID)
    repo.create_controls(did, "100001", "101")
    session.commit()
    assert directory.caller_list_enforced(did) is True

    repo.update_allow_all_callers(did, True)
    assert directory.caller_list_enforced(did) is False

    repo.update_allow_all_callers(did, False)
    repo.update_enabled(did, False)
    assert directory.caller_list_enforced(did) is False
