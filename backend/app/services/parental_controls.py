import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import time

from sqlmodel import Session

from app.models.call_policy import (
    CallPolicy,
    PolicyApplyError,
    PolicyAspect,
    PolicyChange,
    PolicyContact,
    PolicyHandles,
)
from app.models.parental_controls import (
    SUPPORTED_TIMEZONE_IDS,
    SUPPORTED_TIMEZONES,
    AfterHoursAction,
    AllowedContact,
    AlreadyDisabledError,
    AlreadyEnabledError,
    ContactListResponse,
    ContactResponse,
    ControlsStatusResponse,
    DuplicateContactError,
    NotConfiguredError,
    PhoneSchedule,
    ScheduleInput,
    ScheduleResponse,
    ScheduleType,
    TimezoneOption,
    normalize_phone_number,
)
from app.providers.base import BoundProvider
from app.repositories.parental_controls import (
    ParentalControlsRepository,
)
from app.schedule_timezone import EmptyWindowError
from app.services.call_policy import build_policy

logger = logging.getLogger(__name__)


def _parse_time(value: str) -> time:
    """Parse HH:MM string to time. Raises ValueError on bad format."""
    parts = value.split(":")
    if len(parts) != 2:
        msg = "Time must be in HH:MM format"
        raise ValueError(msg)
    try:
        hour = int(parts[0])
        minute = int(parts[1])
    except ValueError:
        msg = "Time must be in HH:MM format"
        raise ValueError(msg) from None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        msg = "Time must be in HH:MM format"
        raise ValueError(msg)
    return time(hour, minute)


def _format_time(t: time) -> str:
    return f"{t.hour:02d}:{t.minute:02d}"


def _contact_to_response(contact: AllowedContact) -> ContactResponse:
    return ContactResponse(
        id=str(contact.id),
        phone_number=contact.phone_number,
        display_name=contact.display_name,
        emergency=contact.emergency,
        created_at=contact.created_at.isoformat(),
    )


def _schedule_to_response(
    schedule: PhoneSchedule,
) -> ScheduleResponse:
    return ScheduleResponse(
        schedule_type=schedule.schedule_type,
        active_start=_format_time(schedule.active_start),
        active_end=_format_time(schedule.active_end),
    )


class ParentalControlsService:
    """Parental controls for a household's lines (WS8b §4.2, §5).

    Each operation states the call policy it wants and hands it to the
    provider's ``CallPolicyRepository`` with the handles stored now; the
    provider decides the calls. On success the rows and the new handles are
    committed together (enable first commits its row off, D10). On a
    ``PolicyApplyError`` the rows roll back, the
    handles the provider reports (which exist now) are stored, and the
    original error is raised, so the HTTP mapping is as before.
    """

    def __init__(
        self,
        session: Session,
        provider: BoundProvider,
        account_id: uuid.UUID,
    ) -> None:
        # The DB repository is scoped to the caller's household, so every
        # per-DID read and write below is tenant-isolated (WS1).
        self._repo = ParentalControlsRepository(session, account_id)
        self._bound = provider
        self._provider = provider.call_policy()
        # A call-time provider keeps no rules, so there are no handles to
        # store or orphans to report (§3.9).
        self._stores_rules = provider.capabilities.stores_rules
        self._session = session

    async def close(self) -> None:
        await self._bound.close()

    # --- Status ---

    async def get_status(self, did: str) -> ControlsStatusResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        contacts = self._repo.get_contacts(did)
        schedules = self._repo.get_schedules(did)

        return ControlsStatusResponse(
            did=did,
            enabled=controls.enabled,
            lock_international=controls.lock_international,
            voicemail_id=controls.voicemail_id,
            after_hours_action=controls.after_hours_action,
            allow_all_callers=controls.allow_all_callers,
            timezone=controls.timezone,
            contacts=[_contact_to_response(c) for c in contacts],
            schedules=[_schedule_to_response(s) for s in schedules],
        )

    # --- The write model (§4.2) ---

    def _policy(self, did: str) -> CallPolicy:
        """The policy the line's rows hold now (the repository flushes every
        change it makes, so this includes this request's)."""
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)
        return build_policy(
            controls, self._repo.get_contacts(did), self._repo.get_schedules(did)
        )

    async def _write(
        self,
        did: str,
        operation: str,
        push: Callable[[], Awaitable[PolicyHandles]],
    ) -> PolicyHandles:
        """Run ``push``, then store its handles and commit; on failure roll
        back (storing the handles that exist now) and raise the cause."""
        try:
            handles = await push()
            self._store(did, handles)
            self._session.commit()
            return handles
        except PolicyApplyError as exc:
            self._failed(did, operation)
            self._keep_handles(did, exc)
            # Keep the provider error the cause was raised from.
            raise exc.cause from exc.cause.__cause__
        except Exception:
            self._failed(did, operation)
            raise

    def _failed(self, did: str, operation: str) -> None:
        self._session.rollback()
        logger.warning(
            "Failed during %s for DID %s; the provider may have been "
            "partially modified",
            operation,
            did,
            exc_info=True,
        )

    def _store(self, did: str, handles: PolicyHandles) -> None:
        if self._stores_rules:
            self._repo.store_handles(did, handles)

    def _keep_handles(self, did: str, exc: PolicyApplyError) -> None:
        """Record what exists at the provider after a failed write (D6)."""
        if not self._stores_rules:
            return
        for ref in exc.orphans:
            # did + ref only: never a contact's number (compliance).
            logger.warning("Provider object %s on DID %s may be orphaned", ref, did)
        try:
            self._repo.store_handles(did, exc.handles)
            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Could not store provider handles for DID %s after a failure",
                did,
                exc_info=True,
            )

    # --- Enable / Disable ---

    async def enable_controls(
        self,
        did: str,
        voicemail_id: str | None = None,
        timezone: str | None = None,
    ) -> ControlsStatusResponse:
        """Enable parental controls for a DID (§4.2, D10).

        ``attach_line`` finds the line and the box (the requested one, else
        the recorded one, else the household's only or a new one). The row
        is then committed **off**, holding them, before any rule is pushed:
        a failed first enable leaves controls off with the box recorded, so
        a retry reuses it. On success the row is turned on with the
        handles. On failure the handles are stored, the line is
        reconciled off (best effort, so it rings for everyone again) and
        the original error is raised.

        ``timezone`` sets a first enable's timezone if it is a supported
        one; anything else, and any re-enable, keeps the row's.
        """
        existing = self._repo.get_controls(did)
        if existing is not None and existing.enabled:
            raise AlreadyEnabledError()

        attached = await self._provider.attach_line(
            did,
            requested_voicemail=voicemail_id,
            recorded_voicemail=existing.voicemail_id if existing else None,
        )
        if existing is None:
            self._repo.create_controls(
                did=did,
                sub_account_id=attached.line_ref,
                voicemail_id=attached.voicemail_ref,
                timezone=(timezone if timezone in SUPPORTED_TIMEZONE_IDS else None),
                enabled=False,
            )
        else:
            # D11/D12: the line found now and the chosen box.
            self._repo.update_attachment(did, attached.line_ref, attached.voicemail_ref)
        # D10: committed off before the push, deliberately.
        self._session.commit()

        current = self._repo.handles(did)
        self._repo.update_enabled(did, enabled=True)
        desired = self._policy(did)
        # What exists at the provider, for the restore if anything fails.
        now = current
        try:
            now = await self._provider.reconcile(desired, current)
            self._store(did, now)
            self._session.commit()
        except Exception as exc:
            self._failed(did, "enable_controls")
            cause = exc
            if isinstance(exc, PolicyApplyError):
                cause = exc.cause
                now = exc.handles
                self._keep_handles(did, exc)
            await self._restore_off(did, now, first=existing is None)
            if cause is exc:
                raise
            raise cause from cause.__cause__

        return await self.get_status(did)

    async def _restore_off(
        self, did: str, current: PolicyHandles, *, first: bool
    ) -> None:
        """Best effort after a failed enable: reconcile the line off, so it
        rings for everyone as the row (off) says. The parent's next enable
        converges it if this fails too.

        After a failed **first** enable the line's international lock is
        unknown (it may be the write that failed), while the new row records
        the household's default. So the lock is applied as recorded too,
        and "off" then means what it means after a disable: ringing for
        everyone, with the lock as shown.
        """
        off = self._policy(did)
        try:
            handles = await self._provider.reconcile(off, current)
        except PolicyApplyError as exc:
            self._log_restore_failure(did)
            self._keep_handles(did, exc)
            return
        except Exception:
            self._log_restore_failure(did)
            return
        try:
            self._store(did, handles)
            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Could not store provider handles for DID %s after a restore",
                did,
                exc_info=True,
            )
            return
        if first:
            try:
                await self._provider.apply(
                    off,
                    handles,
                    PolicyChange(aspects=frozenset({PolicyAspect.INTERNATIONAL})),
                )
            except Exception:
                logger.warning(
                    "Could not apply the international lock for DID %s after "
                    "a failed first enable",
                    did,
                    exc_info=True,
                )

    @staticmethod
    def _log_restore_failure(did: str) -> None:
        logger.warning(
            "Could not restore routing for DID %s after a failed enable",
            did,
            exc_info=True,
        )

    async def disable_controls(self, did: str) -> ControlsStatusResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)
        if not controls.enabled:
            raise AlreadyDisabledError()

        current = self._repo.handles(did)
        self._repo.update_enabled(did, enabled=False)
        desired = self._policy(did)
        await self._write(
            did,
            "disable_controls",
            lambda: self._provider.reconcile(desired, current),
        )
        return await self.get_status(did)

    # --- Contacts ---

    async def get_contacts(self, did: str) -> ContactListResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        contacts = self._repo.get_contacts(did)
        return ContactListResponse(
            contacts=[_contact_to_response(c) for c in contacts],
            total=len(contacts),
        )

    async def add_contact(
        self,
        did: str,
        phone_number: str,
        display_name: str,
        emergency: bool = False,
    ) -> ContactResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        normalized = normalize_phone_number(phone_number)
        if self._repo.contact_exists(did, normalized):
            raise DuplicateContactError()

        # The row is written only once the provider holds the contact.
        contact_id = uuid.uuid4()
        current = self._repo.handles(did)
        policy = self._policy(did)
        added = PolicyContact(contact_id, normalized, display_name, emergency)
        desired = replace(policy, contacts=(*policy.contacts, added))
        change = PolicyChange(contacts=frozenset({contact_id}))
        try:
            handles = await self._provider.apply(desired, current, change)
            contact = self._repo.insert_contact(
                contact_id,
                did,
                normalized,
                display_name,
                emergency,
                handles.contacts.get(contact_id, "") if self._stores_rules else "",
            )
            self._session.commit()
        except PolicyApplyError as exc:
            self._failed(did, "add_contact")
            self._keep_handles(did, exc)
            # Keep the provider error the cause was raised from.
            raise exc.cause from exc.cause.__cause__
        except Exception:
            self._failed(did, "add_contact")
            raise

        return _contact_to_response(contact)

    def _owned_contact(self, did: str, contact_id: str) -> uuid.UUID:
        try:
            parsed_id = uuid.UUID(contact_id)
        except ValueError as exc:
            raise ValueError("Invalid contact ID") from exc
        contact = self._repo.get_contact_by_id(parsed_id)
        # Tenant isolation: the contact must belong to this DID. The route
        # only proves the caller owns `did`.
        if contact is None or contact.did != did:
            msg = "Contact not found"
            raise ValueError(msg)
        return parsed_id

    async def set_contact_emergency(
        self, did: str, contact_id: str, emergency: bool
    ) -> ContactResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        parsed_id = uuid.UUID(contact_id)
        contact = self._repo.get_contact_by_id(parsed_id)
        # Tenant isolation: the contact must belong to this DID (mirrors
        # remove_contact). The route only proves the caller owns `did`.
        if contact is None or contact.did != did:
            msg = "Contact not found"
            raise ValueError(msg)

        current = self._repo.handles(did)
        self._repo.update_contact_emergency(parsed_id, emergency)
        desired = self._policy(did)
        change = PolicyChange(contacts=frozenset({parsed_id}))
        await self._write(
            did,
            "set_contact_emergency",
            lambda: self._provider.apply(desired, current, change),
        )

        updated = self._repo.get_contact_by_id(parsed_id)
        if updated is None:
            msg = "Contact not found"
            raise ValueError(msg)
        return _contact_to_response(updated)

    async def remove_contact(self, did: str, contact_id: str) -> None:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        parsed_id = self._owned_contact(did, contact_id)
        current = self._repo.handles(did)
        self._repo.remove_contact(parsed_id)
        desired = self._policy(did)
        change = PolicyChange(contacts=frozenset({parsed_id}))
        await self._write(
            did,
            "remove_contact",
            lambda: self._provider.apply(desired, current, change),
        )

    # --- Schedules ---

    async def _apply_hours(
        self, did: str, operation: str, current: PolicyHandles
    ) -> None:
        desired = self._policy(did)
        change = PolicyChange(aspects=frozenset({PolicyAspect.HOURS}))
        await self._write(
            did, operation, lambda: self._provider.apply(desired, current, change)
        )

    async def set_schedules(
        self, did: str, schedule_inputs: list[ScheduleInput]
    ) -> list[ScheduleResponse]:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        # Validate before any writes (no partial provider state on rejection)
        seen_types: set[str] = set()
        parsed: list[tuple[ScheduleType, time, time]] = []
        for si in schedule_inputs:
            if si.schedule_type in seen_types:
                msg = "Duplicate schedule type"
                raise ValueError(msg)
            seen_types.add(si.schedule_type)
            start = _parse_time(si.active_start)
            end = _parse_time(si.active_end)
            if start == end:
                raise EmptyWindowError
            parsed.append((si.schedule_type, start, end))

        current = self._repo.handles(did)
        for schedule_type, start, end in parsed:
            self._repo.upsert_schedule(
                did=did,
                schedule_type=schedule_type,
                active_start=start,
                active_end=end,
            )
        await self._apply_hours(did, "set_schedules", current)

        # Re-read from DB for accurate response
        final_schedules = self._repo.get_schedules(did)
        return [_schedule_to_response(s) for s in final_schedules]

    async def remove_schedules(self, did: str) -> None:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        current = self._repo.handles(did)
        self._repo.remove_schedules(did)
        await self._apply_hours(did, "remove_schedules", current)

    async def set_after_hours_action(
        self, did: str, action: AfterHoursAction
    ) -> ControlsStatusResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        current = self._repo.handles(did)
        self._repo.update_after_hours_action(did, action)
        # The choice applies outside the ringing hours and to callers who are
        # not on the list, so the number's own routing follows it too.
        if controls.enabled:
            await self._apply_hours(did, "set_after_hours_action", current)
        else:
            self._session.commit()

        return await self.get_status(did)

    async def set_lock_international(
        self, did: str, lock_international: bool
    ) -> ControlsStatusResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        current = self._repo.handles(did)
        self._repo.update_lock_international(did, lock_international)
        desired = self._policy(did)
        change = PolicyChange(aspects=frozenset({PolicyAspect.INTERNATIONAL}))
        await self._write(
            did,
            "set_lock_international",
            lambda: self._provider.apply(desired, current, change),
        )

        return await self.get_status(did)

    async def set_allow_all_callers(
        self, did: str, allow_all: bool
    ) -> ControlsStatusResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        current = self._repo.handles(did)
        self._repo.update_allow_all_callers(did, allow_all)
        # The number's own routing is what an unlisted caller meets, so it
        # follows this setting with or without ringing hours.
        if controls.enabled:
            desired = self._policy(did)
            change = PolicyChange(aspects=frozenset({PolicyAspect.ADMISSION}))
            await self._write(
                did,
                "set_allow_all_callers",
                lambda: self._provider.apply(desired, current, change),
            )
        else:
            self._session.commit()

        return await self.get_status(did)

    def get_supported_timezones(self) -> list[TimezoneOption]:
        """Curated list of selectable phone-line timezones."""
        return SUPPORTED_TIMEZONES

    async def set_timezone(self, did: str, timezone: str) -> ControlsStatusResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)
        if timezone not in SUPPORTED_TIMEZONE_IDS:
            msg = "Unsupported timezone"
            raise ValueError(msg)

        current = self._repo.handles(did)
        updated = self._repo.update_timezone(did, timezone)
        # Re-push the hours converted to the new zone (also re-routes the
        # contacts).
        if updated.enabled:
            await self._apply_hours(did, "set_timezone", current)
        else:
            self._session.commit()

        return await self.get_status(did)

    async def sync_config(self, did: str) -> None:
        """Re-push the line's whole policy to the provider (``reconcile``),
        including the international lock (D7).

        Used by remediation when config drift is detected. A line that is
        off makes no provider call.
        """
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)
        if not controls.enabled:
            return

        current = self._repo.handles(did)
        desired = self._policy(did)
        await self._write(
            did,
            "sync_config",
            lambda: self._provider.reconcile(desired, current),
        )
