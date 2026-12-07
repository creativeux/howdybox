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
    E911AddressRejectedError,
    E911NotActivatableError,
    E911ProvisioningError,
    E911StatusResponse,
    Phone,
    PhoneNotOwnedError,
)
from app.repositories.phone import PhoneRepository
from app.repositories.protocols import (
    ProviderLookupError,
    WizardProviderRepository,
)

logger = logging.getLogger(__name__)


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
        no. The answer returned is read back from the provider afterwards, so
        it is what is actually on file.
        """
        self._owned(did)
        addr = address.provider_params()
        try:
            await self._provider.validate_e911(did=did, **addr)
        except (E911NotActivatableError, ProviderLookupError) as exc:
            # A provider that answered but said no is talking about the
            # address; one that could not be reached is not.
            if isinstance(exc, ProviderLookupError) and exc.kind != "upstream":
                raise
            raise E911AddressRejectedError() from exc

        existing = await self._provider.fetch_e911_address(did)
        try:
            if existing is None:
                await self._provider.provision_e911(did=did, **addr)
            else:
                await self._provider.update_e911(did=did, **addr)
        except (E911NotActivatableError, ProviderLookupError) as exc:
            # Never log the address: it is a home address.
            logger.error(
                "911 address passed the provider's check but was not saved (%s)",
                type(exc).__name__,
            )
            raise E911ProvisioningError() from exc
        return await self.get(did)

    async def get(self, did: str) -> E911StatusResponse:
        phone = self._owned(did)
        address = await self._provider.fetch_e911_address(did)
        configured = address is not None
        if phone.e911_configured != configured:
            # The provider is the truth: a line set up elsewhere may have an
            # address this app never recorded, or have lost the one it did.
            self._phones.update(phone.id, e911_configured=configured)
            self._session.commit()
        return E911StatusResponse(configured=configured, address=address)
