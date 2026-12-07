"""The 911 address of a phone the household already has.

The address lives at the provider and is read from there each time; this app
keeps only whether one is on file (``phone.e911_configured``), which every
read corrects.
"""

import logging
import uuid

from sqlmodel import Session

from app.models.wizard import (
    ConfigureE911Request,
    E911Address,
    E911AddressRejectedError,
    E911NotActivatableError,
    E911ProvisioningError,
    E911SaveUnconfirmedError,
    E911StatusResponse,
    InvalidCredentialsError,
    IpNotWhitelistedError,
    Phone,
    PhoneNotOwnedError,
)
from app.repositories.phone import PhoneRepository
from app.repositories.protocols import (
    E911WriteUnconfirmedError,
    ProviderLookupError,
    WizardProviderRepository,
)

logger = logging.getLogger(__name__)

# Every way a provider call can fail without having said anything about the
# address: it could not be reached or answered with an error, or it turned
# away this server's credentials or network address. Routers answer all of
# them with the same generic 502.
E911_PROVIDER_FAILURES = (
    ProviderLookupError,
    InvalidCredentialsError,
    IpNotWhitelistedError,
)


def _as_submitted(address: ConfigureE911Request) -> E911Address:
    """The address the household sent, in the shape one on file is shown."""
    return E911Address(
        full_name=address.full_name,
        street_number=address.street_number,
        street_name=address.street_name,
        address_number=address.address_number.strip(),
        address_type=address.address_type,
        city=address.city,
        state=address.state,
        zip_code=address.zip_code,
        country=address.country,
        email=str(address.email),
    )


class E911Service:
    def __init__(
        self,
        session: Session,
        account_id: uuid.UUID,
        provider: WizardProviderRepository,
    ) -> None:
        self._session = session
        self._account_id = account_id
        self._provider = provider
        self._phones = PhoneRepository(session)

    def _owned(self, did: str) -> Phone:
        phone = self._phones.get_by_did(did, self._account_id)
        if phone is None:
            raise PhoneNotOwnedError(did)
        return phone

    async def set(self, did: str, address: ConfigureE911Request) -> E911StatusResponse:
        """Put ``address`` on file for the phone, replacing any that is there.

        The provider checks the address first; nothing changes when it says
        no (``E911AddressRejectedError``) or cannot be asked (one of
        ``E911_PROVIDER_FAILURES``). A write the provider turned down is
        ``E911ProvisioningError``; one whose outcome is unknown is
        ``E911SaveUnconfirmedError``. Once the write has succeeded this
        returns success: the address read back from the provider when that
        works, the address as submitted when the read fails or does not show
        an address yet.
        """
        phone = self._owned(did)
        try:
            await self._provider.validate_e911(did=did, **address.provider_params())
        except E911AddressRejectedError:
            raise
        except E911NotActivatableError as exc:
            raise E911AddressRejectedError() from exc

        # A failure here propagates: nothing has been written yet.
        replacing = await self._provider.fetch_e911_address(did) is not None
        addr = address.provider_params(replacing=replacing)
        try:
            if replacing:
                await self._provider.update_e911(did=did, **addr)
            else:
                await self._provider.provision_e911(did=did, **addr)
        except E911WriteUnconfirmedError as exc:
            # Never log the address: it is a home address.
            logger.warning("911 address was sent but the outcome is not known")
            raise E911SaveUnconfirmedError() from exc
        except (E911NotActivatableError, *E911_PROVIDER_FAILURES) as exc:
            logger.error(
                "911 address passed the provider's check but was not saved (%s)",
                type(exc).__name__,
            )
            raise E911ProvisioningError() from exc

        # The save worked; nothing after this may report it as failed.
        if not phone.e911_configured:
            self._phones.update(phone.id, e911_configured=True)
            self._session.commit()
        # Read straight from the provider, not through ``get``: ``get`` takes
        # "none on file" as the truth and clears the record, but right after
        # a confirmed write "none" only means the provider has not caught up.
        # Reporting it would invite a second, billed, first-time save.
        try:
            on_file = await self._provider.fetch_e911_address(did)
        except E911_PROVIDER_FAILURES as exc:
            logger.warning(
                "911 address saved but could not be read back (%s)",
                type(exc).__name__,
            )
            on_file = None
        else:
            if on_file is None:
                logger.warning("911 address saved but not yet shown as on file")
        return E911StatusResponse(
            configured=True, address=on_file or _as_submitted(address)
        )

    async def get(self, did: str) -> E911StatusResponse:
        phone = self._owned(did)
        # A failed read raises and leaves the record alone: only the
        # provider's outright "none on file" clears it.
        address = await self._provider.fetch_e911_address(did)
        configured = address is not None
        if phone.e911_configured != configured:
            # The provider is the truth: a line set up elsewhere may have an
            # address this app never recorded, or have lost the one it did.
            self._phones.update(phone.id, e911_configured=configured)
            self._session.commit()
        return E911StatusResponse(configured=configured, address=address)
