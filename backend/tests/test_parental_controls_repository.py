import uuid
from datetime import time

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.models.parental_controls import (
    AfterHoursAction,
    DuplicateContactError,
    ScheduleType,
)
from app.repositories.parental_controls import (
    ParentalControlsRepository,
)
from tests.conftest import TEST_ACCOUNT_ID


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def repo(session):
    return ParentalControlsRepository(session, TEST_ACCOUNT_ID)


class TestControls:
    def test_create_and_get(self, repo, session):
        repo.create_controls(
            did="5551234567",
            sub_account_id="100001",
            voicemail_id="101",
        )
        session.commit()

        result = repo.get_controls("5551234567")
        assert result is not None
        assert result.did == "5551234567"
        assert result.enabled is True
        assert result.sub_account_id == "100001"

    def test_get_returns_none_for_missing(self, repo):
        assert repo.get_controls("9999999999") is None

    def test_update_enabled(self, repo, session):
        repo.create_controls("5551234567", "100001", "101")
        session.commit()

        result = repo.update_enabled("5551234567", enabled=False)
        session.commit()

        assert result.enabled is False

    def test_update_enabled_raises_for_missing(self, repo):
        with pytest.raises(ValueError):
            repo.update_enabled("9999999999", enabled=True)


class TestContacts:
    def _setup_controls(self, repo, session):
        repo.create_controls("5551234567", "100001", "101")
        session.commit()

    def test_add_and_list(self, repo, session):
        self._setup_controls(repo, session)

        contact = repo.add_contact("5551234567", "5559876543", "Grandma")
        session.commit()

        contacts = repo.get_contacts("5551234567")
        assert len(contacts) == 1
        assert contacts[0].phone_number == "5559876543"
        assert contacts[0].display_name == "Grandma"
        assert contacts[0].id == contact.id

    def test_duplicate_phone_raises(self, repo, session):
        self._setup_controls(repo, session)

        repo.add_contact("5551234567", "5559876543", "Grandma")
        session.commit()

        with pytest.raises(DuplicateContactError):
            repo.add_contact("5551234567", "5559876543", "Also Grandma")

    def test_same_number_different_did(self, repo, session):
        repo.create_controls("5551234567", "100001", "101")
        repo.create_controls("5559999999", "100002", "102")
        session.commit()

        repo.add_contact("5551234567", "5559876543", "Grandma")
        repo.add_contact("5559999999", "5559876543", "Grandma")
        session.commit()

        assert len(repo.get_contacts("5551234567")) == 1
        assert len(repo.get_contacts("5559999999")) == 1

    def test_contacts_scoped_to_did(self, repo, session):
        repo.create_controls("5551234567", "100001", "101")
        repo.create_controls("5559999999", "100002", "102")
        session.commit()

        repo.add_contact("5551234567", "5559876543", "Grandma")
        repo.add_contact("5559999999", "5551111111", "Uncle")
        session.commit()

        contacts = repo.get_contacts("5551234567")
        assert len(contacts) == 1
        assert contacts[0].display_name == "Grandma"

    def test_contact_name_map_keys_by_match_key(self, repo, session):
        self._setup_controls(repo, session)
        # Stored 11-digit; still keys off the 10-digit significant number.
        repo.add_contact("5551234567", "15559876543", "Grandma")
        repo.add_contact("5551234567", "5551112222", "Uncle")
        session.commit()

        names = repo.contact_name_map("5551234567")
        assert names == {"5559876543": "Grandma", "5551112222": "Uncle"}

    def test_contact_name_map_empty_for_did_without_contacts(self, repo, session):
        self._setup_controls(repo, session)
        assert repo.contact_name_map("5551234567") == {}

    def test_update_filtering_id(self, repo, session):
        self._setup_controls(repo, session)

        contact = repo.add_contact("5551234567", "5559876543", "Grandma")
        session.commit()

        repo.update_contact_filtering_id(contact.id, "filter_123")
        session.commit()

        contacts = repo.get_contacts("5551234567")
        assert contacts[0].provider_ref == "filter_123"

    def test_remove_contact(self, repo, session):
        self._setup_controls(repo, session)

        contact = repo.add_contact("5551234567", "5559876543", "Grandma")
        session.commit()

        removed = repo.remove_contact(contact.id)
        session.commit()

        assert removed.phone_number == "5559876543"
        assert len(repo.get_contacts("5551234567")) == 0

    def test_get_contact_by_id(self, repo, session):
        self._setup_controls(repo, session)

        contact = repo.add_contact("5551234567", "5559876543", "Grandma")
        session.commit()

        result = repo.get_contact_by_id(contact.id)
        assert result is not None
        assert result.display_name == "Grandma"

    def test_get_contact_by_id_returns_none(self, repo):
        result = repo.get_contact_by_id(uuid.uuid4())
        assert result is None


class TestSchedules:
    def _setup_controls(self, repo, session):
        repo.create_controls("5551234567", "100001", "101")
        session.commit()

    def test_upsert_creates_new(self, repo, session):
        self._setup_controls(repo, session)

        repo.upsert_schedule(
            did="5551234567",
            schedule_type=ScheduleType.WEEKDAY,
            active_start=time(8, 0),
            active_end=time(20, 0),
        )
        session.commit()

        schedules = repo.get_schedules("5551234567")
        assert len(schedules) == 1
        assert schedules[0].schedule_type == ScheduleType.WEEKDAY
        assert schedules[0].active_start == time(8, 0)

    def test_upsert_updates_existing(self, repo, session):
        self._setup_controls(repo, session)

        repo.upsert_schedule(
            did="5551234567",
            schedule_type=ScheduleType.WEEKDAY,
            active_start=time(8, 0),
            active_end=time(20, 0),
        )
        session.commit()

        repo.upsert_schedule(
            did="5551234567",
            schedule_type=ScheduleType.WEEKDAY,
            active_start=time(9, 0),
            active_end=time(21, 0),
        )
        session.commit()

        schedules = repo.get_schedules("5551234567")
        assert len(schedules) == 1
        assert schedules[0].active_start == time(9, 0)

    def test_weekday_and_weekend(self, repo, session):
        self._setup_controls(repo, session)

        repo.upsert_schedule(
            "5551234567",
            ScheduleType.WEEKDAY,
            time(8, 0),
            time(20, 0),
        )
        repo.upsert_schedule(
            "5551234567",
            ScheduleType.WEEKEND,
            time(9, 0),
            time(21, 0),
        )
        session.commit()

        schedules = repo.get_schedules("5551234567")
        assert len(schedules) == 2

    def test_update_tc_id(self, repo, session):
        self._setup_controls(repo, session)

        schedule = repo.upsert_schedule(
            "5551234567",
            ScheduleType.WEEKDAY,
            time(8, 0),
            time(20, 0),
        )
        session.commit()

        repo.update_schedule_tc_id(schedule.id, "tc_456")
        session.commit()

        schedules = repo.get_schedules("5551234567")
        assert schedules[0].provider_ref == "tc_456"

    def test_remove_schedules(self, repo, session):
        self._setup_controls(repo, session)

        repo.upsert_schedule(
            "5551234567",
            ScheduleType.WEEKDAY,
            time(8, 0),
            time(20, 0),
        )
        repo.upsert_schedule(
            "5551234567",
            ScheduleType.WEEKEND,
            time(9, 0),
            time(21, 0),
        )
        session.commit()

        removed = repo.remove_schedules("5551234567")
        session.commit()

        assert len(removed) == 2
        assert len(repo.get_schedules("5551234567")) == 0


class TestAllowAllCallers:
    def _setup_controls(self, repo, session):
        repo.create_controls("5551234567", "100001", "101")
        session.commit()

    def test_default_false(self, repo, session):
        self._setup_controls(repo, session)
        controls = repo.get_controls("5551234567")
        assert controls is not None
        assert controls.allow_all_callers is False

    def test_toggle_true(self, repo, session):
        self._setup_controls(repo, session)
        result = repo.update_allow_all_callers("5551234567", True)
        session.commit()
        assert result.allow_all_callers is True

        controls = repo.get_controls("5551234567")
        assert controls is not None
        assert controls.allow_all_callers is True

    def test_toggle_false(self, repo, session):
        self._setup_controls(repo, session)
        repo.update_allow_all_callers("5551234567", True)
        session.commit()

        result = repo.update_allow_all_callers("5551234567", False)
        session.commit()
        assert result.allow_all_callers is False

    def test_raises_for_missing(self, repo):
        with pytest.raises(ValueError):
            repo.update_allow_all_callers("9999999999", True)


class TestAfterHoursAction:
    def _setup_controls(self, repo, session):
        repo.create_controls("5551234567", "100001", "101")
        session.commit()

    def test_update_after_hours_action(self, repo, session):
        self._setup_controls(repo, session)

        result = repo.update_after_hours_action("5551234567", AfterHoursAction.BUSY)
        session.commit()

        assert result.after_hours_action == AfterHoursAction.BUSY

        controls = repo.get_controls("5551234567")
        assert controls is not None
        assert controls.after_hours_action == AfterHoursAction.BUSY

    def test_update_after_hours_action_raises_for_missing(self, repo):
        with pytest.raises(ValueError):
            repo.update_after_hours_action("9999999999", AfterHoursAction.BUSY)


class TestRecordedProviderRefs:
    def test_stored_ids_are_this_accounts_only(self, repo, session):
        other = ParentalControlsRepository(session, uuid.uuid4())
        repo.create_controls("5551234567", "100000_kid", "101")
        other.create_controls("5559876543", "100000_other", "202")
        mine = repo.upsert_schedule(
            "5551234567", ScheduleType.WEEKDAY, time(8, 0), time(20, 0)
        )
        repo.upsert_schedule(
            "5551234567", ScheduleType.WEEKEND, time(9, 0), time(19, 0)
        )  # no provider ref yet
        theirs = other.upsert_schedule(
            "5559876543", ScheduleType.WEEKDAY, time(8, 0), time(20, 0)
        )
        repo.update_schedule_tc_id(mine.id, "42")
        other.update_schedule_tc_id(theirs.id, "43")
        session.commit()

        assert repo.stored_time_condition_ids() == frozenset({"42"})
        assert repo.recorded_voicemail_ids() == frozenset({"101"})
        assert other.stored_time_condition_ids() == frozenset({"43"})
        assert other.recorded_voicemail_ids() == frozenset({"202"})
