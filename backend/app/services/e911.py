"""The 911 address of a phone the household already has.

The address lives at the provider and is read from there each time; this app
keeps only whether one is on file (``phone.e911_configured``), which every
read corrects.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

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


# How long after this app recorded 911 service as started it keeps trusting
# that record over the provider's "none on file": the provider's read can lag
# a write, and starting the service again would be billed twice.
E911_SETTLE = timedelta(minutes=15)


def _recently_started(phone: Phone) -> bool:
    """Whether this app recorded 911 service on the phone in the last
    ``E911_SETTLE``. ``updated_at`` moves with any change to the phone, so
    this can run long, never short: at worst a save waits a little longer."""
    if not phone.e911_configured:
        return False
    updated = phone.updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    return datetime.now(UTC) - updated < E911_SETTLE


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

    def _owned(self, did: str, *, for_update: bool = False) -> Phone:
        phone = self._phones.get_by_did(did, self._account_id, for_update=for_update)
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

        Starting 911 service is billed, so it is started only when the
        provider has nothing on file *and* this app has not recorded starting
        it in the last ``E911_SETTLE`` (the provider's read can lag a write).
        Saves for one phone run one at a time: the phone's row stays locked
        until the save ends.
        """
        phone = self._owned(did, for_update=True)
        try:
            await self._provider.validate_e911(did=did, **address.provider_params())
        except E911AddressRejectedError:
            raise
        except E911NotActivatableError as exc:
            raise E911AddressRejectedError() from exc

        # A failure here propagates: nothing has been written yet.
        on_file = await self._provider.fetch_e911_address(did) is not None
        # Started moments ago but not shown yet: replace, never start again.
        settling = not on_file and _recently_started(phone)
        replacing = on_file or settling
        addr = address.provider_params(replacing=replacing)
        try:
            if replacing:
                await self._provider.update_e911(did=did, **addr)
            else:
                await self._provider.provision_e911(did=did, **addr)
        except E911WriteUnconfirmedError as exc:
            # Never log the address: it is a home address.
            logger.warning("911 address was sent but the outcome is not known")
            if not replacing:
                # The service may have started (and been billed): record it,
                # so trying again replaces the address instead of starting
                # the service a second time.
                self._phones.update(phone.id, e911_configured=True)
                self._session.commit()
            raise E911SaveUnconfirmedError() from exc
        except (E911NotActivatableError, *E911_PROVIDER_FAILURES) as exc:
            if settling and isinstance(
                exc, (E911NotActivatableError, ProviderLookupError)
            ):
                # Replacing was refused: the provider has not caught up with
                # the start yet, or the start never happened. Either way,
                # starting it now could bill twice; ask for another try once
                # it has settled.
                logger.warning(
                    "911 address not replaced while service settles (%s)",
                    type(exc).__name__,
                )
                raise E911SaveUnconfirmedError() from exc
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
        if phone.e911_configured != configured and not (
            # Just started here and not shown yet: keep the record, or the
            # next save would start (and bill) the service a second time.
            not configured and _recently_started(phone)
        ):
            # The provider is the truth: a line set up elsewhere may have an
            # address this app never recorded, or have lost the one it did.
            self._phones.update(phone.id, e911_configured=configured)
            self._session.commit()
        return E911StatusResponse(configured=configured, address=address)
