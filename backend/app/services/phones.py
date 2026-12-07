"""Settings of a phone the household already has: its name and the values
its adapter needs. Works from the household's own ``phone`` row only, so it
never opens provider access."""

import uuid

from sqlmodel import Session

from app.encryption import decrypt
from app.models.parental_controls import DIDOption
from app.models.wizard import (
    ATAConfigResponse,
    Phone,
    PhoneNotOwnedError,
    PhoneSettingsNotAvailableError,
)
from app.repositories.phone import PhoneRepository

_NAT_TRAVERSAL = "Keep-Alive"
_STUN_SERVER = "stun.voip.ms"


def adapter_settings(phone: Phone) -> ATAConfigResponse:
    """What to enter in the adapter for ``phone``. The password is returned to
    its owner only and must never be logged."""
    return ATAConfigResponse(
        primary_sip_server=phone.pop_server,
        sip_user_id=phone.sub_account_name,
        authenticate_id=phone.sub_account_name,
        authenticate_password=decrypt(phone.encrypted_sub_account_password),
        nat_traversal=_NAT_TRAVERSAL,
        stun_server=_STUN_SERVER,
        use_random_sip_port=True,
        use_random_rtp_port=True,
    )


def e911_state(phone: Phone) -> bool | None:
    """Whether the phone has a 911 address, as far as this app knows.

    ``None`` for a line that was not set up here (no recorded billing type):
    its address, if any, was set at the provider and is not recorded.
    """
    if phone.e911_configured:
        return True
    return None if phone.billing_type is None else False


def phone_option(phone: Phone, description: str) -> DIDOption:
    return DIDOption(
        did=phone.did,
        description=description,
        friendly_name=phone.friendly_name,
        e911_configured=e911_state(phone),
        activated_at=phone.activated_at,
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

    def rename(self, did: str, friendly_name: str) -> DIDOption:
        phone = self._owned(did)
        phone = self._phones.update(phone.id, friendly_name=friendly_name)
        self._session.commit()
        return phone_option(phone, description="")

    def adapter_settings(self, did: str) -> ATAConfigResponse:
        phone = self._owned(did)
        if not (
            phone.pop_server
            and phone.sub_account_name
            and phone.encrypted_sub_account_password
        ):
            raise PhoneSettingsNotAvailableError()
        return adapter_settings(phone)
