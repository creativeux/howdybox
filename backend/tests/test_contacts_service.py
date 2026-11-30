import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.services.contacts import ContactDirectoryService


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def test_contact_name_map_delegates_to_repo(session):
    from app.repositories.parental_controls import ParentalControlsRepository

    repo = ParentalControlsRepository(session)
    repo.create_controls("3035550142", "100001", "101")
    repo.add_contact("3035550142", "15559876543", "Grandma")
    session.commit()

    names = ContactDirectoryService(session).contact_name_map("3035550142")
    # Keyed by the trailing-10-digit match key.
    assert names == {"5559876543": "Grandma"}


def test_contact_name_map_empty_when_no_contacts(session):
    names = ContactDirectoryService(session).contact_name_map("3035550142")
    assert names == {}
