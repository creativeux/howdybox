"""The call policy HowdyBox holds for a line (WS8b §3.8).

``build_policy`` is the single place a ``CallPolicy`` is built from the
household's rows: ``ParentalControlsService`` reads it for ``desired`` and
``CallPolicyService.policy_for`` serves it to anything that decides calls as
they arrive. Database only: nothing here opens provider access. Contact
numbers stay in memory and are never logged (compliance-awareness).
"""

import uuid
from collections.abc import Sequence

from sqlmodel import Session, select

from app.config import settings
from app.models.call_policy import CallPolicy, PolicyContact, PolicyWindow
from app.models.parental_controls import (
    AllowedContact,
    ParentalControls,
    PhoneSchedule,
)
from app.models.provider import ProviderAccount
from app.models.wizard import Phone


def build_policy(
    controls: ParentalControls,
    contacts: Sequence[AllowedContact],
    schedules: Sequence[PhoneSchedule],
) -> CallPolicy:
    """The policy one line's rows describe. ``contacts`` in database order
    (created_at)."""
    return CallPolicy(
        number=controls.did,
        line_ref=controls.sub_account_id,
        voicemail_ref=controls.voicemail_id,
        timezone=controls.timezone,
        enabled=controls.enabled,
        allow_all_callers=controls.allow_all_callers,
        after_hours=controls.after_hours_action,
        lock_international=controls.lock_international,
        contacts=tuple(
            PolicyContact(c.id, c.phone_number, c.display_name, c.emergency)
            for c in contacts
        ),
        windows=tuple(
            PolicyWindow(s.schedule_type, s.active_start, s.active_end)
            for s in schedules
        ),
    )


class CallPolicyService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def policy_for(self, provider_account_id: uuid.UUID, did: str) -> CallPolicy | None:
        """The policy for ``did`` as reached through ``provider_account_id``.

        Scoped like ``app.dependencies.get_provider``: the number's phone must
        belong to the provider account's household, and be linked to that
        provider account, or be unlinked while that row is the household's
        account for ``settings.provider`` (the legacy fallback). Anything
        else, or a line without controls, is ``None`` (for a call-time
        provider: ring). At most five indexed queries.
        """
        pa = self._session.get(ProviderAccount, provider_account_id)
        if pa is None:
            return None
        phone = self._session.exec(
            select(Phone).where(Phone.did == did, Phone.account_id == pa.account_id)
        ).first()
        if phone is None:
            return None
        if phone.provider_account_id is None:
            if pa.provider != settings.provider:
                return None
        elif phone.provider_account_id != pa.id:
            return None

        controls = self._session.exec(
            select(ParentalControls).where(
                ParentalControls.did == did,
                ParentalControls.account_id == pa.account_id,
            )
        ).first()
        if controls is None:
            return None
        contacts = self._session.exec(
            select(AllowedContact)
            .where(
                AllowedContact.did == did,
                AllowedContact.account_id == pa.account_id,
            )
            .order_by(AllowedContact.created_at)  # type: ignore[arg-type]
        ).all()
        schedules = self._session.exec(
            select(PhoneSchedule)
            .where(
                PhoneSchedule.did == did,
                PhoneSchedule.account_id == pa.account_id,
            )
            .order_by(PhoneSchedule.schedule_type)  # type: ignore[arg-type]
        ).all()
        return build_policy(controls, contacts, schedules)
