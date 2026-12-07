import logging
import secrets
import uuid
from datetime import time

from sqlmodel import Session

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
    MultipleVoicemailsError,
    NotConfiguredError,
    ParentalControls,
    PhoneSchedule,
    ScheduleInput,
    ScheduleResponse,
    ScheduleType,
    TimezoneOption,
    UnknownVoicemailError,
    normalize_phone_number,
)
from app.repositories.parental_controls import (
    ParentalControlsRepository,
)
from app.repositories.protocols import ParentalControlsProviderRepository
from app.schedule_timezone import to_reference_hhmm

logger = logging.getLogger(__name__)

# VoIP.ms weekday encoding: lowercase day abbreviations
WEEKDAY_START_MON = "mon"
WEEKDAY_END_FRI = "fri"
WEEKEND_START_SAT = "sat"
WEEKEND_END_SUN = "sun"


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


def _weekday_params(
    schedule_type: ScheduleType,
) -> tuple[str, str]:
    """Return VoIP.ms weekday start/end abbreviations for the schedule type."""
    if schedule_type == ScheduleType.WEEKDAY:
        return WEEKDAY_START_MON, WEEKDAY_END_FRI
    return WEEKEND_START_SAT, WEEKEND_END_SUN


def _nomatch_routing(action: AfterHoursAction, voicemail_id: str) -> str:
    """Where a call goes that may not ring the phone: the household's choice
    (voicemail or a busy signal). Used for calls outside the ringing hours
    and for callers who are not on the list."""
    if action == AfterHoursAction.BUSY:
        return "sys:busy"
    return f"vm:{voicemail_id}"


def _no_schedule_routing(controls: ParentalControls) -> str:
    """The number's routing when there are no ringing hours."""
    return _number_routing(controls, f"account:{controls.sub_account_id}")


def _number_routing(controls: ParentalControls, open_routing: str) -> str:
    """Where the number itself routes: where a caller goes who matches no
    contact's filter.

    With the list enforced that is the household's choice for calls that may
    not ring (voicemail or busy), whatever the hour. Listed callers never get
    here: their filters carry them to the phone or to the ringing hours. Only
    when anyone may call does the number itself lead to ``open_routing`` (the
    phone, or the ringing hours when there are some).
    """
    if controls.allow_all_callers:
        return open_routing
    return _nomatch_routing(controls.after_hours_action, controls.voicemail_id)


# VoIP.ms truncates time-condition names to 15 characters, so the weekday /
# weekend discriminator must appear within the first 15 chars (placing it at
# the end collides: "HB_<did>_weekday" and "_weekend" both truncate equal).
_TC_NAME_MAX_LEN = 15


def _tc_name(did: str, schedule_type: ScheduleType) -> str:
    """Build a VoIP.ms time-condition name unique within 15 chars."""
    disc = "wd" if schedule_type == ScheduleType.WEEKDAY else "we"
    return f"HB{disc}_{did}"[:_TC_NAME_MAX_LEN]


class ScheduleWrapsMidnightError(ValueError):
    """A schedule window crosses midnight once converted to the VoIP.ms clock.

    VoIP.ms time-condition wrap-around (start > end) is unverified, so rather
    than push inverted hours that would silently misroute calls, we reject the
    window. Tracked for proper overnight support (split into day segments) in
    specs/2026-06-27_bugfix_scheduleTimezone/.
    """

    def __init__(self) -> None:
        super().__init__(
            "Active hours that extend close to midnight aren't supported yet "
            "for this phone's timezone. Please choose an earlier end time."
        )


def _tc_hours(start: time, end: time, tz_name: str) -> dict[str, str]:
    """Convert a line-local window to VoIP.ms reference-clock hour params.

    Raises ScheduleWrapsMidnightError if the converted window crosses midnight
    (start > end in the reference zone), which VoIP.ms cannot be relied on to
    interpret as an overnight window.
    """
    sh, sm = to_reference_hhmm(start, tz_name)
    eh, em = to_reference_hhmm(end, tz_name)
    if (sh, sm) >= (eh, em):
        raise ScheduleWrapsMidnightError
    return {
        "starthour": f"{sh:02d}",
        "startminute": f"{sm:02d}",
        "endhour": f"{eh:02d}",
        "endminute": f"{em:02d}",
    }


class ParentalControlsService:
    def __init__(
        self,
        session: Session,
        provider: ParentalControlsProviderRepository,
        account_id: uuid.UUID,
    ) -> None:
        # The DB repository is scoped to the caller's household, so every
        # per-DID read and write below is tenant-isolated (WS1).
        self._repo = ParentalControlsRepository(session, account_id)
        self._provider = provider
        self._session = session

    async def close(self) -> None:
        await self._provider.close()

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

    # --- Enable / Disable ---

    async def enable_controls(
        self,
        did: str,
        voicemail_id: str | None = None,
        timezone: str | None = None,
    ) -> ControlsStatusResponse:
        """Enable parental controls for a DID.

        First-time: creates DB record, resolves sub-account and voicemail,
        pushes routing and lock_international to VoIP.ms. ``timezone`` sets
        the phone's timezone if it is a supported one; anything else leaves
        the default.
        Re-enable (after disable): reuses existing config (including
        voicemail_id), sets enabled=True, and re-pushes routing.
        """
        existing = self._repo.get_controls(did)
        if existing is not None and existing.enabled:
            raise AlreadyEnabledError()

        # Resolve sub-account from DID routing
        account_username, sub_account_config = await self._provider.resolve_sub_account(
            did
        )

        # Resolve voicemail — reuse existing if re-enabling
        if voicemail_id is None and existing is not None:
            resolved_vm_id = existing.voicemail_id
        else:
            resolved_vm_id = await self._resolve_voicemail(voicemail_id)

        try:
            if existing is None:
                self._repo.create_controls(
                    did=did,
                    sub_account_id=account_username,
                    voicemail_id=resolved_vm_id,
                    timezone=(timezone if timezone in SUPPORTED_TIMEZONE_IDS else None),
                )
            else:
                self._repo.update_enabled(did, enabled=True)

            # Push routing to VoIP.ms
            if existing is None:
                # A new household starts with the list enforced and voicemail.
                await self._provider.apply_did_routing(did, f"vm:{resolved_vm_id}")
            else:
                # Turning controls back on. Disabling deleted the time
                # conditions at the provider and left every contact's filter
                # pointing wherever it was, so rebuild the lot: the hours,
                # the number's own routing and each filter. Without this the
                # hours are not enforced and listed callers can be routed to
                # a time condition that no longer exists.
                controls = self._repo.get_controls(did)
                if controls is None:  # just updated above; cannot happen
                    raise NotConfiguredError(did)
                await self._update_did_routing_for_schedules(did, controls)

            # Lock international — pass through existing config
            # (setSubAccount is a full replace, not partial update)
            lock_intl = existing.lock_international if existing else True
            await self._provider.set_lock_international(sub_account_config, lock_intl)

            # Re-push any existing contacts with empty
            # filtering IDs
            contacts = self._repo.get_contacts(did)
            for contact in contacts:
                if not contact.provider_ref:
                    filtering_id = await self._provider.set_caller_id_filter(
                        callerid=contact.phone_number,
                        did=did,
                        routing=f"account:{account_username}",
                        note=contact.display_name,
                    )
                    self._repo.update_contact_filtering_id(contact.id, filtering_id)

            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during enable_controls for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            if existing is not None:
                # Turning back on failed, so this app still records controls
                # as off. Put the number back where an "off" phone's goes, so
                # what rings matches what the parent sees and a retry starts
                # from a known state. Best effort: the original error is what
                # the parent needs to see.
                try:
                    await self._provider.apply_did_routing(
                        did, f"account:{account_username}"
                    )
                except Exception:
                    logger.warning(
                        "Could not restore routing for DID %s after a failed re-enable",
                        did,
                        exc_info=True,
                    )
            raise

        return await self.get_status(did)

    async def disable_controls(self, did: str) -> ControlsStatusResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)
        if not controls.enabled:
            raise AlreadyDisabledError()

        try:
            # Push routing change first
            await self._provider.apply_did_routing(
                did, f"account:{controls.sub_account_id}"
            )

            self._repo.update_enabled(did, enabled=False)

            # Contacts' filters lead to the time conditions; point them at
            # the phone before those are deleted, so a listed caller is never
            # routed to one that is gone.
            schedules = self._repo.get_schedules(did)
            if any(schedule.provider_ref for schedule in schedules):
                disabled = self._repo.get_controls(did)
                if disabled is None:  # read at the top; cannot happen
                    raise NotConfiguredError(did)
                await self._refresh_contact_filters(did, disabled)

            # Delete time conditions from VoIP.ms
            for schedule in schedules:
                if schedule.provider_ref:
                    await self._provider.delete_time_condition(schedule.provider_ref)

            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during disable_controls for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

        return await self.get_status(did)

    async def _resolve_voicemail(self, voicemail_id: str | None) -> str:
        voicemails = await self._provider.list_voicemails()

        if voicemail_id is not None:
            # A request-supplied box must be one of the household's own (the
            # provider listing is scoped to them under shared tenancy): never
            # route a line to, or record, another household's mailbox. The
            # same error for "not ours" and "does not exist" (no oracle).
            if voicemail_id not in {v.mailbox for v in voicemails}:
                raise UnknownVoicemailError()
            return voicemail_id

        if len(voicemails) == 0:
            # Auto-create a voicemail box
            digits = "101"
            password = secrets.token_hex(4)[:8]
            # The provider may allocate another number when "101" is taken
            # (shared mailbox namespace, WS6): record the one it created.
            return await self._provider.create_voicemail(
                digits=digits,
                name="HowdyBox Voicemail",
                password=password,
            )

        if len(voicemails) == 1:
            return voicemails[0].mailbox

        raise MultipleVoicemailsError(list(voicemails))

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

    def _entry_tc_routing(self, did: str) -> str | None:
        """Routing string for the DID's operating-hours entry time condition.

        Returns ``tc:<id>`` for the weekday TC (or the single TC), or None when
        no schedules exist (no hours to enforce).
        """
        schedules = self._repo.get_schedules(did)
        if not schedules:
            return None
        if len(schedules) == 1:
            tc_id = schedules[0].provider_ref
            return f"tc:{tc_id}" if tc_id else None
        for s in schedules:
            if s.schedule_type == ScheduleType.WEEKDAY and s.provider_ref:
                return f"tc:{s.provider_ref}"
        return None

    def _contact_routing(
        self, did: str, controls: ParentalControls, emergency: bool
    ) -> str:
        """Where a contact's CallerID filter should route.

        Emergency → straight to the sub-account (rings any hour). Otherwise →
        the operating-hours time condition (or the sub-account when there are no
        schedules, i.e. always-on). When controls are disabled the time
        conditions don't exist in VoIP.ms (their tc ids are stale), so route to
        the sub-account; re-enabling re-pushes filters to the live TCs.
        """
        if not emergency and controls.enabled:
            tc_routing = self._entry_tc_routing(did)
            if tc_routing:
                return tc_routing
        return f"account:{controls.sub_account_id}"

    async def _refresh_contact_filters(
        self, did: str, controls: ParentalControls
    ) -> None:
        """Re-push every contact's CallerID filter to its correct routing.

        Non-emergency filters must follow the current entry TC id, which changes
        whenever schedules are recreated; emergency filters always hit the
        sub-account. Called after the DID/time-condition routing is (re)built.
        """
        for contact in self._repo.get_contacts(did):
            routing = self._contact_routing(did, controls, contact.emergency)
            await self._push_contact_filter(did, contact, routing)

    async def _push_contact_filter(
        self, did: str, contact: AllowedContact, routing: str
    ) -> None:
        """Point one contact's filter at ``routing``.

        An existing filter is changed in place and keeps its id. Deleting and
        recreating it would leave the caller with no filter in between (so an
        emergency contact could be turned away), and would leave this app
        holding a dead id if a later step failed and the change rolled back.
        """
        if contact.provider_ref:
            filtering_id = await self._provider.route_caller_id_filter(
                filtering_id=contact.provider_ref,
                callerid=contact.phone_number,
                did=did,
                routing=routing,
                note=contact.display_name,
            )
        else:
            filtering_id = await self._provider.set_caller_id_filter(
                callerid=contact.phone_number,
                did=did,
                routing=routing,
                note=contact.display_name,
            )
        if filtering_id != contact.provider_ref:
            self._repo.update_contact_filtering_id(contact.id, filtering_id)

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
        contact = self._repo.add_contact(did, normalized, display_name, emergency)

        try:
            filtering_id = await self._provider.set_caller_id_filter(
                callerid=normalized,
                did=did,
                routing=self._contact_routing(did, controls, emergency),
                note=display_name,
            )
            self._repo.update_contact_filtering_id(contact.id, filtering_id)
            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during add_contact for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

        return _contact_to_response(contact)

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

        try:
            self._repo.update_contact_emergency(parsed_id, emergency)

            # Re-point this contact's filter at its new routing.
            await self._push_contact_filter(
                did, contact, self._contact_routing(did, controls, emergency)
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during set_contact_emergency for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

        updated = self._repo.get_contact_by_id(parsed_id)
        if updated is None:
            msg = "Contact not found"
            raise ValueError(msg)
        return _contact_to_response(updated)

    async def remove_contact(self, did: str, contact_id: str) -> None:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        try:
            parsed_id = uuid.UUID(contact_id)
        except ValueError as exc:
            raise ValueError("Invalid contact ID") from exc

        contact = self._repo.get_contact_by_id(parsed_id)
        if contact is None or contact.did != did:
            msg = "Contact not found"
            raise ValueError(msg)

        try:
            # Delete from VoIP.ms first (if we have an ID)
            if contact.provider_ref:
                await self._provider.delete_caller_id_filter(contact.provider_ref)

            self._repo.remove_contact(parsed_id)
            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during remove_contact for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

    # --- Schedules ---

    async def set_schedules(
        self, did: str, schedule_inputs: list[ScheduleInput]
    ) -> list[ScheduleResponse]:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        # Validate before any writes (no partial VoIP.ms state on rejection)
        seen_types: set[str] = set()
        for si in schedule_inputs:
            if si.schedule_type in seen_types:
                msg = "Duplicate schedule type"
                raise ValueError(msg)
            seen_types.add(si.schedule_type)
            # Raises ScheduleWrapsMidnightError if the window crosses midnight
            # once converted to the VoIP.ms reference clock.
            _tc_hours(
                _parse_time(si.active_start),
                _parse_time(si.active_end),
                controls.timezone,
            )

        try:
            schedules = []
            for si in schedule_inputs:
                start = _parse_time(si.active_start)
                end = _parse_time(si.active_end)

                schedule = self._repo.upsert_schedule(
                    did=did,
                    schedule_type=si.schedule_type,
                    active_start=start,
                    active_end=end,
                )

                # Delete old TC then create new
                # (VoIP.ms has no update, only create/delete)
                if schedule.provider_ref:
                    await self._provider.delete_time_condition(schedule.provider_ref)

                wds, wde = _weekday_params(si.schedule_type)
                nomatch = _nomatch_routing(
                    controls.after_hours_action,
                    controls.voicemail_id,
                )

                tc_id = await self._provider.create_time_condition(
                    name=_tc_name(did, si.schedule_type),
                    routing_match=f"account:{controls.sub_account_id}",
                    routing_nomatch=nomatch,
                    **_tc_hours(start, end, controls.timezone),
                    weekdaystart=wds,
                    weekdayend=wde,
                )
                self._repo.update_schedule_tc_id(schedule.id, tc_id)
                schedules.append(schedule)

            # Update DID routing to point to time
            # condition(s)
            if controls.enabled:
                await self._update_did_routing_for_schedules(did, controls)

            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during set_schedules for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

        # Re-read from DB for accurate response
        final_schedules = self._repo.get_schedules(did)
        return [_schedule_to_response(s) for s in final_schedules]

    async def remove_schedules(self, did: str) -> None:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        try:
            stale_refs = [
                schedule.provider_ref
                for schedule in self._repo.get_schedules(did)
                if schedule.provider_ref
            ]
            self._repo.remove_schedules(did)

            # Point the number and every contact's filter away from the time
            # conditions before deleting them, so no caller is ever routed
            # to one that is gone. (When controls are off the number and the
            # filters already lead to the phone.)
            if controls.enabled:
                routing = _no_schedule_routing(controls)
                await self._provider.apply_did_routing(did, routing)
                await self._refresh_contact_filters(did, controls)

            for ref in stale_refs:
                await self._provider.delete_time_condition(ref)

            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during remove_schedules for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

    async def set_after_hours_action(
        self, did: str, action: AfterHoursAction
    ) -> ControlsStatusResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        try:
            self._repo.update_after_hours_action(did, action)

            # The choice applies outside the ringing hours and to callers
            # who are not on the list, so the number's own routing follows
            # it too, with or without hours.
            if controls.enabled:
                controls.after_hours_action = action
                await self._update_did_routing_for_schedules(did, controls)

            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during set_after_hours_action for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

        return await self.get_status(did)

    async def set_lock_international(
        self, did: str, lock_international: bool
    ) -> ControlsStatusResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        try:
            # Fetch current sub-account config (setSubAccount is a full replace)
            config = await self._provider.get_sub_account_config(
                controls.sub_account_id
            )
            await self._provider.set_lock_international(config, lock_international)

            self._repo.update_lock_international(did, lock_international)
            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during set_lock_international for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

        return await self.get_status(did)

    async def set_allow_all_callers(
        self, did: str, allow_all: bool
    ) -> ControlsStatusResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)

        try:
            self._repo.update_allow_all_callers(did, allow_all)

            # The number's own routing is what an unlisted caller meets, so it
            # follows this setting with or without ringing hours. The hours
            # themselves (and each contact's filter) are untouched.
            if controls.enabled:
                entry = self._entry_tc_routing(did)
                if entry is None and self._repo.get_schedules(did):
                    # Hours are set but their time condition is not known
                    # (an earlier push did not finish). Never fall back to
                    # the phone itself, which would ignore the hours:
                    # rebuild them, which routes the number as well.
                    current = self._repo.get_controls(did)
                    if current is None:  # read at the top; cannot happen
                        raise NotConfiguredError(did)
                    await self._update_did_routing_for_schedules(did, current)
                else:
                    open_routing = entry or f"account:{controls.sub_account_id}"
                    controls.allow_all_callers = allow_all
                    routing = _number_routing(controls, open_routing)
                    await self._provider.apply_did_routing(did, routing)

            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during set_allow_all_callers for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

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

        try:
            updated = self._repo.update_timezone(did, timezone)
            # Re-push schedules converted to the new zone (also refreshes
            # contact filters). Rejects windows that now wrap midnight.
            if updated.enabled:
                await self._update_did_routing_for_schedules(did, updated)
            self._session.commit()
        except ScheduleWrapsMidnightError:
            # A refusal, not a failure: the hours don't fit the new zone. It
            # is checked before anything is written, and the person is told.
            self._session.rollback()
            logger.info(
                "Timezone change for DID %s refused: hours would cross midnight",
                did,
            )
            raise
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during set_timezone for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

        return await self.get_status(did)

    async def sync_config(self, did: str) -> None:
        """Re-push full parental controls configuration to VoIP.ms.

        Re-creates DID routing (direct, TC, or VM) and re-creates
        CallerIDFiltering rules only for contacts with empty
        filtering IDs (not stale/outdated ones).
        Used by remediation when config drift is detected.
        """
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)
        if not controls.enabled:
            return

        try:
            # Re-push DID routing (handles schedules, allow_all, etc.)
            await self._update_did_routing_for_schedules(did, controls)

            # Re-sync filtering rules for contacts
            contacts = self._repo.get_contacts(did)
            for contact in contacts:
                if not contact.provider_ref:
                    filtering_id = await self._provider.set_caller_id_filter(
                        callerid=contact.phone_number,
                        did=did,
                        routing=f"account:{controls.sub_account_id}",
                        note=contact.display_name,
                    )
                    self._repo.update_contact_filtering_id(contact.id, filtering_id)

            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during sync_config for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

    async def _update_did_routing_for_schedules(
        self, did: str, controls: ParentalControls
    ) -> None:
        """Set DID routing based on active schedules.

        Routing chain when anyone may call (allow_all):
        - No schedules: DID → sub-account.
        - One schedule: DID → TC (nomatch → after-hours action).
        - Two schedules: DID → weekday TC (nomatch → weekend TC,
          weekend nomatch → after-hours action).

        When only listed callers may ring, the DID itself always routes to
        voicemail: an unlisted caller never reaches the hours check. The time
        conditions are still built, because each contact's filter enters them.
        """
        schedules = self._repo.get_schedules(did)
        vm_id = controls.voicemail_id
        sub_id = controls.sub_account_id

        if not schedules:
            routing = _no_schedule_routing(controls)
            await self._provider.apply_did_routing(did, routing)
            await self._refresh_contact_filters(did, controls)
            return

        # Convert every window up front so a midnight-wrapping schedule raises
        # before any VoIP.ms del/set call — no partial state. This guards the
        # entry points that don't pre-validate (set_after_hours_action,
        # sync_config), not just set_schedules.
        for sched in schedules:
            _tc_hours(sched.active_start, sched.active_end, controls.timezone)

        after_hours = controls.after_hours_action

        # Single schedule: DID → tc:<id>
        if len(schedules) == 1:
            # Re-create with current after_hours_action
            sched = schedules[0]
            if sched.provider_ref:
                await self._provider.delete_time_condition(sched.provider_ref)
            wds, wde = _weekday_params(sched.schedule_type)
            nomatch = _nomatch_routing(after_hours, vm_id)
            tc_id = await self._provider.create_time_condition(
                name=_tc_name(did, sched.schedule_type),
                routing_match=f"account:{sub_id}",
                routing_nomatch=nomatch,
                **_tc_hours(sched.active_start, sched.active_end, controls.timezone),
                weekdaystart=wds,
                weekdayend=wde,
            )
            self._repo.update_schedule_tc_id(sched.id, tc_id)
            await self._provider.apply_did_routing(
                did, _number_routing(controls, f"tc:{tc_id}")
            )
            await self._refresh_contact_filters(did, controls)
            return

        # Two schedules (weekday + weekend):
        # DID → tc:<weekday_tc>, weekday nomatch →
        # tc:<weekend_tc>
        # We need to update the weekday TC's nomatch to chain
        # to the weekend TC.
        weekday_sched = None
        weekend_sched = None
        for s in schedules:
            if s.schedule_type == ScheduleType.WEEKDAY:
                weekday_sched = s
            else:
                weekend_sched = s

        if weekday_sched and weekend_sched:
            # Re-create weekend TC with the final fallback
            # routing (what happens outside ALL active hours).
            final_nomatch = _nomatch_routing(after_hours, vm_id)
            if weekend_sched.provider_ref:
                await self._provider.delete_time_condition(weekend_sched.provider_ref)
            wds_we, wde_we = _weekday_params(ScheduleType.WEEKEND)
            we_tc_id = await self._provider.create_time_condition(
                name=_tc_name(did, ScheduleType.WEEKEND),
                routing_match=f"account:{sub_id}",
                routing_nomatch=final_nomatch,
                **_tc_hours(
                    weekend_sched.active_start,
                    weekend_sched.active_end,
                    controls.timezone,
                ),
                weekdaystart=wds_we,
                weekdayend=wde_we,
            )
            self._repo.update_schedule_tc_id(weekend_sched.id, we_tc_id)

            # Re-create weekday TC with nomatch → weekend TC
            if weekday_sched.provider_ref:
                await self._provider.delete_time_condition(weekday_sched.provider_ref)
            wds, wde = _weekday_params(ScheduleType.WEEKDAY)
            tc_id = await self._provider.create_time_condition(
                name=_tc_name(did, ScheduleType.WEEKDAY),
                routing_match=f"account:{sub_id}",
                routing_nomatch=f"tc:{we_tc_id}",
                **_tc_hours(
                    weekday_sched.active_start,
                    weekday_sched.active_end,
                    controls.timezone,
                ),
                weekdaystart=wds,
                weekdayend=wde,
            )
            self._repo.update_schedule_tc_id(weekday_sched.id, tc_id)

            # DID routes to weekday TC
            await self._provider.apply_did_routing(
                did, _number_routing(controls, f"tc:{tc_id}")
            )
            await self._refresh_contact_filters(did, controls)
        else:
            logger.error(
                "Unexpected schedule state for DID %s: weekday=%s, weekend=%s",
                did,
                weekday_sched,
                weekend_sched,
            )
            msg = "Schedule configuration is incomplete"
            raise ValueError(msg)
