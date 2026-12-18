"""Settings of a phone the household already has: its name and the values
its adapter needs. Works from the household's own ``phone`` row only, so it
never opens provider access: what it needs from the provider (the adapter's
``line_profile``, an open repository) the caller passes in."""

import uuid
from datetime import UTC, datetime

from sqlmodel import Session

from app.encryption import decrypt
from app.models.line_provisioning import LineProfile
from app.models.parental_controls import DIDOption
from app.models.wizard import (
    ATAConfigResponse,
    Phone,
    PhoneNotOwnedError,
    PhoneSettingsNotAvailableError,
    RegistrationStatusResponse,
)
from app.repositories.phone import PhoneRepository
from app.repositories.protocols import WizardProviderRepository

# Today's values, for callers that pass no profile. Callers pass the
# adapter's ``line_profile``; WS8b-2 P3 makes the argument required and
# removes this default.
_DEFAULT_PROFILE = LineProfile(
    stun_server="stun.voip.ms", nat_traversal="Keep-Alive", random_ports=True
)


def adapter_settings(
    phone: Phone, profile: LineProfile = _DEFAULT_PROFILE
) -> ATAConfigResponse:
    """What to enter in the adapter for ``phone``, with the provider's
    ``profile``. The password is returned to its owner only and must never
    be logged."""
    return ATAConfigResponse(
        primary_sip_server=phone.pop_server,
        sip_user_id=phone.sub_account_name,
        authenticate_id=phone.sub_account_name,
        authenticate_password=decrypt(phone.encrypted_sub_account_password),
        nat_traversal=profile.nat_traversal,
        stun_server=profile.stun_server or "",
        use_random_sip_port=profile.random_ports,
        use_random_rtp_port=profile.random_ports,
    )


def e911_state(phone: Phone) -> bool | None:
    """Whether the phone has a 911 address, as far as this app knows.

    ``None`` for a line that was not set up here (no recorded billing type):
    its address, if any, was set at the provider and is not recorded.
    """
    if phone.e911_configured:
        return True
    return None if phone.billing_type is None else False


def _as_utc(moment: datetime | None) -> datetime | None:
    """Stored times are UTC but come back without an offset; say so, or a
    browser reads them as its own local time."""
    if moment is None or moment.tzinfo is not None:
        return moment
    return moment.replace(tzinfo=UTC)


def phone_option(phone: Phone, description: str) -> DIDOption:
    return DIDOption(
        did=phone.did,
        description=description,
        friendly_name=phone.friendly_name,
        e911_configured=e911_state(phone),
        activated_at=_as_utc(phone.activated_at),
    )


class PhoneSettingsService:
    def __init__(self, session: Session, account_id: uuid.UUID) -> None:
        self._session = session
        self._account_id = account_id
        self._phones = PhoneRepository(session)

    def _owned(self, did: str) -> Phone:
        phone = self._phones.get_by_did(did, self._account_id)
        if phone is None:
            raise PhoneNotOwnedError(did)
        return phone

    def known_line(self, did: str) -> str | None:
        """The provider line (sub-account name) setup recorded for ``did``.

        ``None`` for a number this account does not own and for one adopted
        from outside setup, which has no line recorded. A number's routing
        names its line only while calls go straight to the phone; with the
        caller list on it routes to voicemail or busy and names none, so
        callers that need the line ask here before working it out from the
        routing.
        """
        phone = self._phones.get_by_did(did, self._account_id)
        if phone is None or not phone.sub_account_name:
            return None
        return phone.sub_account_name

    def rename(self, did: str, friendly_name: str) -> None:
        phone = self._owned(did)
        self._phones.update(phone.id, friendly_name=friendly_name)
        self._session.commit()

    def adapter_settings(
        self, did: str, profile: LineProfile = _DEFAULT_PROFILE
    ) -> ATAConfigResponse:
        """``profile`` is the provider's (``get_adapter(...).line_profile``):
        passed in, so this service never opens provider access."""
        phone = self._owned(did)
        if not (
            phone.pop_server
            and phone.sub_account_name
            and phone.encrypted_sub_account_password
        ):
            raise PhoneSettingsNotAvailableError()
        return adapter_settings(phone, profile)

    async def registration_status(
        self, did: str, provisioning: WizardProviderRepository
    ) -> RegistrationStatusResponse:
        """Whether the phone's line is registered, asked of the repository
        the caller opened (``provider.provisioning()``). A number this
        household does not own raises ``PhoneNotOwnedError``; a phone with
        no line answers "not registered" without asking the provider."""
        phone = self._owned(did)
        if not phone.sub_account_name:
            return RegistrationStatusResponse(registered=False)
        return await provisioning.get_registration_status(phone.sub_account_name)
