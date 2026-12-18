import uuid
from datetime import UTC, datetime, time

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select
from sqlmodel.sql.expression import SelectOfScalar

from app.models.call_policy import PolicyHandles
from app.models.parental_controls import (
    AfterHoursAction,
    AllowedContact,
    DuplicateContactError,
    ParentalControls,
    PhoneSchedule,
    ScheduleType,
)
from app.phone import phone_match_key


class ParentalControlsRepository:
    """DB persistence for the per-DID parental-controls tables.

    Scoped to one household: every query carries an ``account_id`` predicate
    (including lookups by primary key) and every insert stamps it, so rows of
    another account are invisible even when a ``did`` collides (WS1 tenancy).
    """

    def __init__(self, session: Session, account_id: uuid.UUID):
        self._session = session
        self._account_id = account_id

    # --- Controls ---

    def get_controls(self, did: str) -> ParentalControls | None:
        stmt = select(ParentalControls).where(
            ParentalControls.did == did,
            ParentalControls.account_id == self._account_id,
        )
        return self._session.exec(stmt).first()

    def create_controls(
        self,
        did: str,
        sub_account_id: str,
        voicemail_id: str,
        timezone: str | None = None,
        *,
        enabled: bool = True,
    ) -> ParentalControls:
        controls = ParentalControls(
            account_id=self._account_id,
            did=did,
            sub_account_id=sub_account_id,
            voicemail_id=voicemail_id,
            enabled=enabled,
        )
        if timezone is not None:
            controls.timezone = timezone
        self._session.add(controls)
        self._session.flush()
        return controls

    def update_enabled(self, did: str, enabled: bool) -> ParentalControls:
        controls = self.get_controls(did)
        if controls is None:
            msg = f"No controls for DID {did}"
            raise ValueError(msg)
        controls.enabled = enabled
        controls.updated_at = datetime.now(UTC)
        self._session.add(controls)
        self._session.flush()
        return controls

    def update_attachment(
        self, did: str, line_ref: str, voicemail_ref: str
    ) -> ParentalControls:
        """Record the line and the voicemail box the provider attached."""
        controls = self.get_controls(did)
        if controls is None:
            msg = f"No controls for DID {did}"
            raise ValueError(msg)
        controls.sub_account_id = line_ref
        controls.voicemail_id = voicemail_ref
        controls.updated_at = datetime.now(UTC)
        self._session.add(controls)
        self._session.flush()
        return controls

    # --- Contacts ---

    def get_contacts(self, did: str) -> list[AllowedContact]:
        stmt = (
            select(AllowedContact)
            .where(
                AllowedContact.did == did,
                AllowedContact.account_id == self._account_id,
            )
            .order_by(AllowedContact.created_at)
        )
        return list(self._session.exec(stmt).all())

    def contact_name_map(self, did: str) -> dict[str, str]:
        """Map of phone match-key → display name for a DID's saved contacts.

        Used to annotate the call log with contact names. Keyed by
        ``phone_match_key`` so it lines up with CDR number matching. On a key
        collision the later contact (by ``created_at``) wins.
        """
        names: dict[str, str] = {}
        for contact in self.get_contacts(did):
            key = phone_match_key(contact.phone_number)
            if key is not None:
                names[key] = contact.display_name
        return names

    def add_contact(
        self,
        did: str,
        phone_number: str,
        display_name: str,
        emergency: bool = False,
    ) -> AllowedContact:
        contact = AllowedContact(
            account_id=self._account_id,
            did=did,
            phone_number=phone_number,
            display_name=display_name,
            emergency=emergency,
        )
        self._session.add(contact)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise DuplicateContactError() from exc
        return contact

    def update_contact_emergency(
        self,
        contact_id: uuid.UUID,
        emergency: bool,
    ) -> AllowedContact:
        stmt = self._contact_by_id(contact_id)
        contact = self._session.exec(stmt).one()
        contact.emergency = emergency
        self._session.add(contact)
        self._session.flush()
        return contact

    def update_contact_filtering_id(
        self,
        contact_id: uuid.UUID,
        filtering_id: str,
    ) -> None:
        stmt = self._contact_by_id(contact_id)
        contact = self._session.exec(stmt).one()
        contact.provider_ref = filtering_id
        self._session.add(contact)
        self._session.flush()

    def _contact_by_id(self, contact_id: uuid.UUID) -> SelectOfScalar[AllowedContact]:
        return select(AllowedContact).where(
            AllowedContact.id == contact_id,
            AllowedContact.account_id == self._account_id,
        )

    def get_contact_by_id(self, contact_id: uuid.UUID) -> AllowedContact | None:
        stmt = self._contact_by_id(contact_id)
        return self._session.exec(stmt).first()

    def remove_contact(self, contact_id: uuid.UUID) -> AllowedContact:
        stmt = self._contact_by_id(contact_id)
        contact = self._session.exec(stmt).one()
        self._session.delete(contact)
        self._session.flush()
        return contact

    def contact_exists(self, did: str, phone_number: str) -> bool:
        stmt = select(AllowedContact.id).where(
            AllowedContact.did == did,
            AllowedContact.account_id == self._account_id,
            AllowedContact.phone_number == phone_number,
        )
        return self._session.exec(stmt).first() is not None

    def insert_contact(
        self,
        contact_id: uuid.UUID,
        did: str,
        phone_number: str,
        display_name: str,
        emergency: bool,
        provider_ref: str,
    ) -> AllowedContact:
        """Insert a contact whose provider work is done (WS8b §4.2). The
        unique constraint stays as the backstop for a duplicate."""
        contact = AllowedContact(
            id=contact_id,
            account_id=self._account_id,
            did=did,
            phone_number=phone_number,
            display_name=display_name,
            emergency=emergency,
            provider_ref=provider_ref,
        )
        self._session.add(contact)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise DuplicateContactError() from exc
        return contact

    # --- Provider handles (WS8b §2.3) ---

    def handles(self, did: str) -> PolicyHandles:
        """The stored handle of every contact and window row of ``did``."""
        return PolicyHandles(
            contacts={c.id: c.provider_ref for c in self.get_contacts(did)},
            windows={s.schedule_type: s.provider_ref for s in self.get_schedules(did)},
        )

    def store_handles(self, did: str, handles: PolicyHandles) -> None:
        """Write refs onto the rows that exist. A key with no row (a contact
        removed, a window kind not saved) is skipped."""
        contacts = {c.id: c for c in self.get_contacts(did)}
        for contact_id, ref in handles.contacts.items():
            contact = contacts.get(contact_id)
            if contact is not None and contact.provider_ref != ref:
                contact.provider_ref = ref
                self._session.add(contact)
        windows = {s.schedule_type: s for s in self.get_schedules(did)}
        for kind, ref in handles.windows.items():
            window = windows.get(kind)
            if window is not None and window.provider_ref != ref:
                window.provider_ref = ref
                self._session.add(window)
        self._session.flush()

    # --- Provider references recorded for the account (WS6) ---

    def stored_time_condition_ids(self) -> frozenset[str]:
        """Every provider time-condition id stored for this account."""
        stmt = select(PhoneSchedule.provider_ref).where(
            PhoneSchedule.account_id == self._account_id
        )
        return frozenset(ref for ref in self._session.exec(stmt).all() if ref)

    def recorded_voicemail_ids(self) -> frozenset[str]:
        """Every voicemail box recorded for this account's lines."""
        stmt = select(ParentalControls.voicemail_id).where(
            ParentalControls.account_id == self._account_id
        )
        return frozenset(box for box in self._session.exec(stmt).all() if box)

    # --- Schedules ---

    def get_schedules(self, did: str) -> list[PhoneSchedule]:
        stmt = (
            select(PhoneSchedule)
            .where(
                PhoneSchedule.did == did,
                PhoneSchedule.account_id == self._account_id,
            )
            .order_by(PhoneSchedule.schedule_type)
        )
        return list(self._session.exec(stmt).all())

    def upsert_schedule(
        self,
        did: str,
        schedule_type: ScheduleType,
        active_start: time,
        active_end: time,
    ) -> PhoneSchedule:
        stmt = select(PhoneSchedule).where(
            PhoneSchedule.did == did,
            PhoneSchedule.account_id == self._account_id,
            PhoneSchedule.schedule_type == schedule_type,
        )
        existing = self._session.exec(stmt).first()

        if existing is not None:
            existing.active_start = active_start
            existing.active_end = active_end
            existing.updated_at = datetime.now(UTC)
            self._session.add(existing)
            self._session.flush()
            return existing

        schedule = PhoneSchedule(
            account_id=self._account_id,
            did=did,
            schedule_type=schedule_type,
            active_start=active_start,
            active_end=active_end,
        )
        self._session.add(schedule)
        self._session.flush()
        return schedule

    def update_lock_international(
        self, did: str, lock_international: bool
    ) -> ParentalControls:
        controls = self.get_controls(did)
        if controls is None:
            msg = f"No controls for DID {did}"
            raise ValueError(msg)
        controls.lock_international = lock_international
        controls.updated_at = datetime.now(UTC)
        self._session.add(controls)
        self._session.flush()
        return controls

    def update_allow_all_callers(
        self, did: str, allow_all_callers: bool
    ) -> ParentalControls:
        controls = self.get_controls(did)
        if controls is None:
            msg = f"No controls for DID {did}"
            raise ValueError(msg)
        controls.allow_all_callers = allow_all_callers
        controls.updated_at = datetime.now(UTC)
        self._session.add(controls)
        self._session.flush()
        return controls

    def update_timezone(self, did: str, timezone: str) -> ParentalControls:
        controls = self.get_controls(did)
        if controls is None:
            msg = f"No controls for DID {did}"
            raise ValueError(msg)
        controls.timezone = timezone
        controls.updated_at = datetime.now(UTC)
        self._session.add(controls)
        self._session.flush()
        return controls

    def update_after_hours_action(
        self, did: str, action: AfterHoursAction
    ) -> ParentalControls:
        controls = self.get_controls(did)
        if controls is None:
            msg = f"No controls for DID {did}"
            raise ValueError(msg)
        controls.after_hours_action = action
        controls.updated_at = datetime.now(UTC)
        self._session.add(controls)
        self._session.flush()
        return controls

    def update_schedule_tc_id(
        self,
        schedule_id: uuid.UUID,
        tc_id: str,
    ) -> None:
        stmt = select(PhoneSchedule).where(
            PhoneSchedule.id == schedule_id,
            PhoneSchedule.account_id == self._account_id,
        )
        schedule = self._session.exec(stmt).one()
        schedule.provider_ref = tc_id
        self._session.add(schedule)
        self._session.flush()

    def remove_schedules(self, did: str) -> list[PhoneSchedule]:
        schedules = self.get_schedules(did)
        for schedule in schedules:
            self._session.delete(schedule)
        self._session.flush()
        return schedules
