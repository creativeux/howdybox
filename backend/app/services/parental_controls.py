import logging
import secrets
import uuid
from datetime import time

from sqlmodel import Session

from app.clients.voipms import VoipMsClient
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
    VoicemailOption,
    normalize_phone_number,
)
from app.repositories.parental_controls import (
    ParentalControlsRepository,
)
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


def _no_schedule_routing(allow_all: bool, sub_id: str, vm_id: str) -> str:
    """DID routing when no schedules are configured.

    Routes to the sub-account if allow_all is True, otherwise to voicemail.
    """
    if allow_all:
        return f"account:{sub_id}"
    return f"vm:{vm_id}"


def _nomatch_routing(action: AfterHoursAction, voicemail_id: str) -> str:
    """Routing for calls outside active hours (time condition nomatch)."""
    if action == AfterHoursAction.BUSY:
        return "sys:busy"
    return f"vm:{voicemail_id}"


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
    def __init__(self, session: Session, client: VoipMsClient) -> None:
        self._repo = ParentalControlsRepository(session)
        self._client = client
        self._session = session

    async def close(self) -> None:
        await self._client.close()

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
    ) -> ControlsStatusResponse:
        """Enable parental controls for a DID.

        First-time: creates DB record, resolves sub-account and voicemail,
        pushes routing and lock_international to VoIP.ms.
        Re-enable (after disable): reuses existing config (including
        voicemail_id), sets enabled=True, and re-pushes routing.
        """
        existing = self._repo.get_controls(did)
        if existing is not None and existing.enabled:
            raise AlreadyEnabledError()

        # Resolve sub-account from DID routing
        account_username, sub_account_config = await self._resolve_sub_account(did)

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
                )
            else:
                self._repo.update_enabled(did, enabled=True)

            # Push routing to VoIP.ms
            allow_all = existing.allow_all_callers if existing else False
            routing = _no_schedule_routing(allow_all, account_username, resolved_vm_id)
            await self._client.set_did_routing(
                did=did,
                routing=routing,
            )

            # Lock international — pass through existing config
            # (setSubAccount is a full replace, not partial update)
            sub_params = {
                k: str(v)
                for k, v in sub_account_config.items()
                if k not in ("account", "username")
            }
            lock_intl = existing.lock_international if existing else True
            sub_params["lock_international"] = "1" if lock_intl else "0"
            await self._client.set_sub_account(**sub_params)

            # Re-push any existing contacts with empty
            # filtering IDs
            contacts = self._repo.get_contacts(did)
            for contact in contacts:
                if not contact.voipms_filtering_id:
                    result = await self._client.set_caller_id_filtering(
                        callerid=contact.phone_number,
                        did=did,
                        routing=f"account:{account_username}",
                        note=contact.display_name,
                    )
                    self._repo.update_contact_filtering_id(contact.id, result.filtering)

            self._session.commit()
        except Exception:
            self._session.rollback()
            logger.warning(
                "Failed during enable_controls for DID %s; "
                "VoIP.ms may have been partially modified",
                did,
                exc_info=True,
            )
            raise

        return await self.get_status(did)

    async def _resolve_sub_account(self, did: str) -> tuple[str, dict[str, str]]:
        """Resolve sub-account for this DID.

        Strategy:
        1. If DID routing is ``account:XXX``, look up that sub-account.
        2. Otherwise (e.g. routing is ``vm:...`` or ``tc:...``), fall back
           to finding the sub-account whose callerid_number matches the DID.

        Returns (account_username, sub_account_config) tuple.
        """
        dids_resp = await self._client.get_dids_info(did=did)
        if not dids_resp.dids:
            msg = f"DID {did} not found in VoIP.ms account"
            raise ValueError(msg)

        routing = dids_resp.dids[0].routing

        # Fast path: routing already points to a sub-account
        if routing.startswith("account:"):
            account_username = routing.removeprefix("account:")
            sub_resp = await self._client.get_sub_accounts(
                account=account_username,
            )
            if sub_resp.accounts:
                return account_username, sub_resp.accounts[0].model_dump()

        # Fallback: match by callerid_number across all sub-accounts
        all_subs = await self._client.get_sub_accounts()
        for sub in all_subs.accounts:
            if sub.callerid_number == did:
                return sub.account, sub.model_dump()

        msg = f"No sub-account found for DID {did}"
        raise ValueError(msg)

    async def disable_controls(self, did: str) -> ControlsStatusResponse:
        controls = self._repo.get_controls(did)
        if controls is None:
            raise NotConfiguredError(did)
        if not controls.enabled:
            raise AlreadyDisabledError()

        try:
            # Push routing change first
            await self._client.set_did_routing(
                did=did,
                routing=f"account:{controls.sub_account_id}",
            )

            # Delete time conditions from VoIP.ms
            schedules = self._repo.get_schedules(did)
            for schedule in schedules:
                if schedule.voipms_tc_id:
                    await self._client.del_time_condition(schedule.voipms_tc_id)

            # Update DB after successful pushes
            self._repo.update_enabled(did, enabled=False)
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
        if voicemail_id is not None:
            return voicemail_id

        vm_response = await self._client.get_voicemails()
        voicemails = vm_response.voicemails

        if len(voicemails) == 0:
            # Auto-create a voicemail box
            digits = "101"
            password = secrets.token_hex(4)[:8]
            await self._client.create_voicemail(
                digits=digits,
                name="HowdyBox Voicemail",
                password=password,
            )
            return digits

        if len(voicemails) == 1:
            return voicemails[0].mailbox

        raise MultipleVoicemailsError(
            [VoicemailOption(mailbox=vm.mailbox, name=vm.name) for vm in voicemails]
        )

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
            tc_id = schedules[0].voipms_tc_id
            return f"tc:{tc_id}" if tc_id else None
        for s in schedules:
            if s.schedule_type == ScheduleType.WEEKDAY and s.voipms_tc_id:
                return f"tc:{s.voipms_tc_id}"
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
            if contact.voipms_filtering_id:
                await self._client.del_caller_id_filtering(contact.voipms_filtering_id)
            result = await self._client.set_caller_id_filtering(
                callerid=contact.phone_number,
                did=did,
                routing=routing,
                note=contact.display_name,
            )
            self._repo.update_contact_filtering_id(contact.id, result.filtering)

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
            result = await self._client.set_caller_id_filtering(
                callerid=normalized,
                did=did,
                routing=self._contact_routing(did, controls, emergency),
                note=display_name,
            )
            self._repo.update_contact_filtering_id(contact.id, result.filtering)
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

            # Re-push this contact's filter with the new routing.
            if contact.voipms_filtering_id:
                await self._client.del_caller_id_filtering(contact.voipms_filtering_id)
            result = await self._client.set_caller_id_filtering(
                callerid=contact.phone_number,
                did=did,
                routing=self._contact_routing(did, controls, emergency),
                note=contact.display_name,
            )
            self._repo.update_contact_filtering_id(parsed_id, result.filtering)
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
            if contact.voipms_filtering_id:
                await self._client.del_caller_id_filtering(contact.voipms_filtering_id)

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
                if schedule.voipms_tc_id:
                    await self._client.del_time_condition(schedule.voipms_tc_id)

                wds, wde = _weekday_params(si.schedule_type)
                nomatch = _nomatch_routing(
                    controls.after_hours_action,
                    controls.voicemail_id,
                )

                tc_result = await self._client.set_time_condition(
                    name=_tc_name(did, si.schedule_type),
                    routing_match=f"account:{controls.sub_account_id}",
                    routing_nomatch=nomatch,
                    **_tc_hours(start, end, controls.timezone),
                    weekdaystart=wds,
                    weekdayend=wde,
                )
                self._repo.update_schedule_tc_id(schedule.id, tc_result.timecondition)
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
            schedules = self._repo.get_schedules(did)
            for schedule in schedules:
                if schedule.voipms_tc_id:
                    await self._client.del_time_condition(schedule.voipms_tc_id)

            # Revert DID routing (respects allow_all_callers)
            if controls.enabled:
                routing = _no_schedule_routing(
                    controls.allow_all_callers,
                    controls.sub_account_id,
                    controls.voicemail_id,
                )
                await self._client.set_did_routing(
                    did=did,
                    routing=routing,
                )

            self._repo.remove_schedules(did)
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

            # Re-push all TCs with new nomatch routing
            schedules = self._repo.get_schedules(did)
            if schedules and controls.enabled:
                # Update controls object for routing helper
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
            sub_resp = await self._client.get_sub_accounts(
                account=controls.sub_account_id,
            )
            if not sub_resp.accounts:
                msg = f"Sub-account {controls.sub_account_id} not found"
                raise ValueError(msg)

            sub_config = sub_resp.accounts[0].model_dump()
            sub_params = {
                k: str(v)
                for k, v in sub_config.items()
                if k not in ("account", "username")
            }
            sub_params["lock_international"] = "1" if lock_international else "0"
            await self._client.set_sub_account(**sub_params)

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

            # Re-push DID routing only when enabled and no schedules
            schedules = self._repo.get_schedules(did)
            if controls.enabled and not schedules:
                routing = _no_schedule_routing(
                    allow_all,
                    controls.sub_account_id,
                    controls.voicemail_id,
                )
                await self._client.set_did_routing(did=did, routing=routing)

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
                if not contact.voipms_filtering_id:
                    result = await self._client.set_caller_id_filtering(
                        callerid=contact.phone_number,
                        did=did,
                        routing=f"account:{controls.sub_account_id}",
                        note=contact.display_name,
                    )
                    self._repo.update_contact_filtering_id(contact.id, result.filtering)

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

        Routing chain:
        - No schedules: DID → sub-account (allow_all) or voicemail.
        - One schedule: DID → TC (nomatch → after-hours action).
        - Two schedules: DID → weekday TC (nomatch → weekend TC,
          weekend nomatch → after-hours action).
        """
        schedules = self._repo.get_schedules(did)
        vm_id = controls.voicemail_id
        sub_id = controls.sub_account_id
        allow_all = controls.allow_all_callers

        if not schedules:
            routing = _no_schedule_routing(allow_all, sub_id, vm_id)
            await self._client.set_did_routing(did=did, routing=routing)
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
            if sched.voipms_tc_id:
                await self._client.del_time_condition(sched.voipms_tc_id)
            wds, wde = _weekday_params(sched.schedule_type)
            nomatch = _nomatch_routing(after_hours, vm_id)
            tc_result = await self._client.set_time_condition(
                name=_tc_name(did, sched.schedule_type),
                routing_match=f"account:{sub_id}",
                routing_nomatch=nomatch,
                **_tc_hours(sched.active_start, sched.active_end, controls.timezone),
                weekdaystart=wds,
                weekdayend=wde,
            )
            self._repo.update_schedule_tc_id(sched.id, tc_result.timecondition)
            await self._client.set_did_routing(
                did=did, routing=f"tc:{tc_result.timecondition}"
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
            if weekend_sched.voipms_tc_id:
                await self._client.del_time_condition(weekend_sched.voipms_tc_id)
            wds_we, wde_we = _weekday_params(ScheduleType.WEEKEND)
            we_result = await self._client.set_time_condition(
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
            self._repo.update_schedule_tc_id(weekend_sched.id, we_result.timecondition)

            # Re-create weekday TC with nomatch → weekend TC
            if weekday_sched.voipms_tc_id:
                await self._client.del_time_condition(weekday_sched.voipms_tc_id)
            wds, wde = _weekday_params(ScheduleType.WEEKDAY)
            tc_result = await self._client.set_time_condition(
                name=_tc_name(did, ScheduleType.WEEKDAY),
                routing_match=f"account:{sub_id}",
                routing_nomatch=f"tc:{we_result.timecondition}",
                **_tc_hours(
                    weekday_sched.active_start,
                    weekday_sched.active_end,
                    controls.timezone,
                ),
                weekdaystart=wds,
                weekdayend=wde,
            )
            self._repo.update_schedule_tc_id(weekday_sched.id, tc_result.timecondition)

            # DID routes to weekday TC
            await self._client.set_did_routing(
                did=did,
                routing=f"tc:{tc_result.timecondition}",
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
