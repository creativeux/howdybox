"""VoIP.ms wizard provisioning provider repository.

Owns the VoIP.ms client for setup-wizard provisioning: credential validation,
catalog reads (locations, rate centers, available DIDs, servers, E911 address
types, registration status), sub-account create/configure, DID ordering, and
E911 validate/provision. Absorbs the former stateless ``VoipmsProvisioningRepository``
translation. Commands raise ``ProviderLookupError`` on generic provider failure;
``order_did``/``create_sub_account`` surface specific domain errors.
"""

import logging
from typing import NoReturn

from app.clients.voipms import VoipMsClient, VoipMsError
from app.models.diagnostics import (
    VoipMsRegistrationStatusResponse,
    VoipMsServerInfo,
)
from app.models.voipms_wizard import (
    VoipMsAvailableDID,
    VoipMsProvincesResponse,
    VoipMsStatesResponse,
)
from app.models.wizard import (
    AvailableNumber,
    DIDNotAvailableError,
    E911AddressType,
    E911NotActivatableError,
    InvalidCredentialsError,
    IpNotWhitelistedError,
    LocationOption,
    RateCenterOption,
    RegistrationStatusResponse,
    ServerOption,
    SubAccountCreateResult,
    SubAccountUsernameTakenError,
)
from app.repositories.protocols import (
    ProviderLookupError,
    WizardProviderRepository,
    classify_provider_error,
)
from app.utils.phone import format_phone_number


class VoipmsWizardProviderRepository(WizardProviderRepository):
    """Implements ``WizardProviderRepository`` against VoIP.ms."""

    def __init__(self, client: VoipMsClient) -> None:
        self._client = client

    @classmethod
    def from_credentials(
        cls, username: str, password: str
    ) -> "VoipmsWizardProviderRepository":
        """Build a repository over a transient client for the given credentials
        (used to validate unsaved credentials during account connection)."""
        return cls(VoipMsClient(username, password))

    async def close(self) -> None:
        await self._client.close()

    # --- Reads ---

    async def validate_credentials(self) -> tuple[str, str]:
        try:
            balance_resp = await self._client.get_balance()
            ip_resp = await self._client.get_ip()
        except Exception as exc:
            _translate(exc)
        balance = balance_resp.balance.get("current_balance", "0.00")
        return balance, ip_resp.ip

    async def get_balance(self) -> str:
        try:
            resp = await self._client.get_balance()
        except Exception as exc:
            _translate(exc)
        return resp.balance.get("current_balance", "0.00")

    async def list_locations(self, country: str) -> list[LocationOption]:
        try:
            raw = (
                await self._client.get_states()
                if country == "US"
                else await self._client.get_provinces()
            )
        except Exception as exc:
            _translate(exc)
        return self._to_locations(raw)

    async def list_rate_centers(
        self, country: str, location: str
    ) -> list[RateCenterOption]:
        try:
            raw = (
                await self._client.get_rate_centers_usa(location)
                if country == "US"
                else await self._client.get_rate_centers_can(location)
            )
        except Exception as exc:
            _translate(exc)
        return [
            RateCenterOption(value=rc.ratecenter, label=rc.ratecenter.title())
            for rc in raw.ratecenters
            if rc.available == "yes"
        ]

    async def list_available_numbers(
        self, country: str, location: str, rate_center: str
    ) -> list[AvailableNumber]:
        try:
            raw = (
                await self._client.get_dids_usa(location, ratecenter=rate_center)
                if country == "US"
                else await self._client.get_dids_can(location, ratecenter=rate_center)
            )
        except Exception as exc:
            _translate(exc)
        return [self._map_did(d) for d in raw.dids]

    async def list_servers(self) -> list[ServerOption]:
        try:
            raw = await self._client.get_servers_info()
        except Exception as exc:
            _translate(exc)
        return [self._map_server(s) for s in raw.servers]

    async def get_registration_status(
        self, sub_account: str
    ) -> RegistrationStatusResponse:
        try:
            raw = await self._client.get_registration_status(sub_account)
        except Exception as exc:
            _translate(exc)
        return self._to_registration_status(raw)

    async def list_e911_address_types(self) -> list[E911AddressType]:
        try:
            raw = await self._client.e911_address_types()
        except Exception as exc:
            _translate(exc)
        return [
            E911AddressType(code=item.value, label=item.description.title())
            for item in raw.types
        ]

    # --- Writes / commands ---

    async def order_did(
        self,
        *,
        did: str,
        routing: str,
        pop: str,
        dialtime: int,
        cnam: int,
        billing_type: int,
    ) -> None:
        try:
            await self._client.order_did(
                did=did,
                routing=routing,
                pop=pop,
                dialtime=dialtime,
                cnam=cnam,
                billing_type=billing_type,
            )
        except VoipMsError as exc:
            if "not_available" in exc.status:
                raise DIDNotAvailableError() from exc
            _translate(exc)
        except Exception as exc:
            _translate(exc)

    async def create_sub_account(self, **params: str) -> SubAccountCreateResult:
        try:
            result = await self._client.create_sub_account(**params)
        except VoipMsError as exc:
            if "used_username" in exc.status:
                raise SubAccountUsernameTakenError() from exc
            _translate(exc)
        except Exception as exc:
            _translate(exc)
        return SubAccountCreateResult(id=result.id, account=result.account)

    async def configure_sub_account(self, **params: str) -> None:
        try:
            await self._client.set_sub_account(**params)
        except Exception as exc:
            _translate(exc)

    async def validate_e911(self, *, did: str, **addr: str) -> None:
        try:
            await self._client.e911_validate(did=did, **addr)
        except Exception as exc:
            _translate(exc)

    async def provision_e911(self, *, did: str, **addr: str) -> None:
        try:
            await self._client.e911_provision(did=did, **addr)
        except Exception as exc:
            _translate(exc)

    async def delete_sub_account(self, sub_account_id: str) -> None:
        try:
            await self._client.del_sub_account(id=sub_account_id)
        except Exception as exc:
            _translate(exc)

    # --- Translation helpers (moved from VoipmsProvisioningRepository) ---

    def _to_locations(
        self, raw: VoipMsStatesResponse | VoipMsProvincesResponse
    ) -> list[LocationOption]:
        if isinstance(raw, VoipMsStatesResponse):
            return [
                LocationOption(value=item.state, label=item.description.title())
                for item in raw.states
            ]
        return [
            LocationOption(value=item.province, label=item.description.title())
            for item in raw.provinces
        ]

    def _to_registration_status(
        self, raw: VoipMsRegistrationStatusResponse
    ) -> RegistrationStatusResponse:
        registered = raw.registered == "yes"
        server = None
        register_ip = None
        if registered and raw.registrations:
            reg = raw.registrations[0]
            server = reg.server_name
            register_ip = reg.register_ip
        return RegistrationStatusResponse(
            registered=registered, server=server, register_ip=register_ip
        )

    def _map_did(self, d: VoipMsAvailableDID) -> AvailableNumber:
        return AvailableNumber(
            did=d.did,
            display_number=format_phone_number(d.did),
            rate_center=d.ratecenter,
            per_minute_monthly=d.perminute_monthly,
            per_minute_rate=d.perminute_minute,
            flat_monthly=d.flat_monthly,
            flat_rate=d.flat_minute,
            setup_fee=d.perminute_setup,
            sms_capable=d.sms in ("yes", 1),
        )

    def _map_server(self, s: VoipMsServerInfo) -> ServerOption:
        return ServerOption(
            hostname=s.server_hostname,
            name=s.server_name,
            pop=s.server_pop,
            country=s.server_country,
            recommended=s.server_recommended == "yes",
        )


logger = logging.getLogger(__name__)


def _translate(exc: BaseException) -> NoReturn:
    """Map a provider failure to the right domain error.

    Specific VoIP.ms statuses that drive distinct wizard responses become domain
    errors; everything else becomes ``ProviderLookupError``. Provider detail is
    logged server-side only (never surfaced to the client).
    """
    if isinstance(exc, VoipMsError):
        # Log detail server-side; the client only ever sees generic messages.
        if exc.message:
            logger.error("VoIP.ms wizard error (%s): %s", exc.status, exc.message)
        if exc.status == "invalid_credentials":
            raise InvalidCredentialsError() from exc
        if exc.status == "ip_not_enabled":
            raise IpNotWhitelistedError() from exc
        if exc.status == "no_provision":
            raise E911NotActivatableError() from exc
    kind = classify_provider_error(exc)
    if kind is not None:
        raise ProviderLookupError(kind) from exc
    raise exc
