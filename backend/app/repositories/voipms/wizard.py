"""VoIP.ms wizard provisioning provider repository.

Owns the VoIP.ms client for setup-wizard provisioning: credential validation,
catalog reads (locations, rate centers, available DIDs, servers, E911 address
types, registration status), sub-account create/configure, DID ordering, and
E911 validate/provision. Absorbs the former stateless ``VoipMsProvisioningRepository``
translation. Commands raise ``ProviderLookupError`` on generic provider failure;
``order_did``/``create_sub_account`` surface specific domain errors.

Scoped (WS6, shared tenancy), the repository adds the household's scope to
the calls that take one: a line is created for the reseller client (and its
package, when set); a number is ordered for the session's sub-account and
connected to the client with the scope's fees (zero when unset) in the same
``orderDID``; the purchase balance is the client's ledger; and the WS7
sub-account read-back lists only the client's sub-accounts. Catalog reads and
calls keyed by an owned identifier are unchanged.
"""

import logging
import re
from collections.abc import Awaitable, Callable
from typing import NoReturn

from app.clients.voipms import VoipMsError, VoipMsIndeterminateError
from app.models.wizard import (
    AvailableNumber,
    DIDNotAvailableError,
    DIDOrderResult,
    E911Address,
    E911AddressRejectedError,
    E911AddressType,
    E911NotActivatableError,
    InvalidCredentialsError,
    IpNotWhitelistedError,
    LocationOption,
    ProvisionedDID,
    RateCenterOption,
    RegistrationStatusResponse,
    ServerOption,
    SubAccountCreateResult,
    SubAccountUsernameTakenError,
)
from app.repositories.protocols import (
    E911WriteUnconfirmedError,
    NumberOrderUnconfirmedError,
    ProviderLookupError,
    ProviderWriteUnconfirmedError,
    WizardProviderRepository,
)
from app.repositories.voipms import reference_data
from app.repositories.voipms.client_factory import make_client
from app.repositories.voipms.errors import (
    classify_provider_error,
    describe_provider_error,
    raise_if_scope_rejected,
)
from app.repositories.voipms.models.diagnostics import (
    VoipMsRegistrationStatusResponse,
    VoipMsServerInfo,
    VoipMsSubAccount,
)
from app.repositories.voipms.models.wizard import (
    VoipMsAvailableDID,
    VoipMsProvincesResponse,
    VoipMsStatesResponse,
)
from app.repositories.voipms.routing import extract_sub_account_from_routing
from app.repositories.voipms.scope import (
    ZERO_DID_FEES,
    VoipMsAccess,
    VoipMsScope,
    provider_today,
    usable_billing_date,
)
from app.repositories.voipms.write_reliability import (
    create_confirmed,
    read_back_or_unconfirmed,
    require_snapshot,
    retry_once_if_indeterminate,
    snapshot_ids,
    update_confirmed,
)
from app.utils.phone import format_phone_number

# e911Info's status for a number that has no 911 service (observed 2026-12-06).
_E911_NOT_ENABLED = "e911_disable"

# e911Validate statuses that mean "the provider examined this address and
# refused it". BEST READING OF THE DOCS, not an observed list: the API
# reference (docs/voipms/voipms-api-reference.md) does not enumerate
# e911Validate's error statuses. It says only that ``invalid_*`` names a bad
# parameter value and ``missing_*`` an absent one, and this code already took
# ``no_provision`` to mean the address cannot be activated. So a refusal is
# one of the exact statuses below, or an ``invalid_``/``missing_`` status
# whose remaining underscore-separated tokens name a field of the address
# form and none of the request's other parameters. Matching is on whole
# tokens, never substrings: ``invalid_ip_address`` and
# ``invalid_account_state`` are not about the address. Everything else
# (``invalid_did``, rate limits, maintenance, an unreadable answer, …) is a
# provider failure, never the address's fault.
_E911_REFUSAL_STATUSES = frozenset({"no_provision", "invalid_e911"})
_E911_REFUSAL_PREFIXES = ("invalid_", "missing_")
# Each entry is one or more whole tokens, matched in order.
_E911_ADDRESS_FIELD_WORDS = (
    "address",
    "address_number",
    "address_type",
    "street",
    "street_number",
    "city",
    "state",
    "province",
    "country",
    "zip",
    "zip_code",
    "zipcode",
    "postalcode",
    "postal_code",
    "name",
    "full_name",
    "fullname",
    "number",
    "type",
    "email",
    "language",
)
# A token that says the status is about the caller or the line, not the
# address, whatever else it names.
_E911_NOT_ADDRESS_TOKENS = frozenset(
    {"ip", "account", "did", "api", "method", "credentials"}
)
_E911_ADDRESS_FIELD_TOKENS = tuple(
    tuple(word.split("_")) for word in _E911_ADDRESS_FIELD_WORDS
)
# The provider's 911 methods. Their error messages are free text that can
# repeat the home address or its contact email, so they are never logged.
_E911_METHODS = frozenset({"e911Validate", "e911Provision", "e911Update", "e911Info"})


def _has_tokens(tokens: list[str], word: tuple[str, ...]) -> bool:
    """True when ``word``'s tokens appear in ``tokens``, adjacent and in order."""
    size = len(word)
    return any(
        tuple(tokens[i : i + size]) == word for i in range(len(tokens) - size + 1)
    )


def _is_e911_refusal_status(status: str) -> bool:
    """True when a provider status reads as a refusal of the address."""
    status = status.lower()
    if status in _E911_REFUSAL_STATUSES:
        return True
    prefix = next((p for p in _E911_REFUSAL_PREFIXES if status.startswith(p)), None)
    if prefix is None:
        return False
    tokens = [token for token in status[len(prefix) :].split("_") if token]
    if _E911_NOT_ADDRESS_TOKENS.intersection(tokens):
        return False
    return any(_has_tokens(tokens, word) for word in _E911_ADDRESS_FIELD_TOKENS)


def _is_e911_address_refusal(exc: BaseException) -> bool:
    """True when ``exc`` is the provider refusing the address itself."""
    if not isinstance(exc, VoipMsError) or isinstance(exc, VoipMsIndeterminateError):
        return False
    return _is_e911_refusal_status(exc.status)


# getDIDsInfo statuses meaning "no such DID on this account" (a definite
# absence, as opposed to a failed read).
_DID_ABSENT_STATUSES = frozenset({"no_did", "invalid_did"})
# getSubAccounts status meaning "no sub-accounts on this account".
# getSubAccounts answers an empty listing with an error status: ``no_account``
# for an account with none, ``no_subaccount`` for a reseller client with none
# (seen live 2026-12-03). Both mean "nothing here yet", not a failed listing;
# a failed listing would stop an indeterminate create from being adopted.
_SUB_ACCOUNT_ABSENT_STATUSES = frozenset({"no_account", "no_subaccount"})


def _is_fax_server(server: VoipMsServerInfo) -> bool:
    """VoIP.ms lists its fax servers (``fax1.voip.ms``, "Fax Server 1") with
    its voice servers. A phone line can't use them, so setup never offers
    them as a place to connect."""
    return server.server_hostname.lower().startswith("fax")


class VoipMsWizardProviderRepository(WizardProviderRepository):
    """Implements ``WizardProviderRepository`` against VoIP.ms."""

    def __init__(self, access: VoipMsAccess, *, owns_client: bool = True) -> None:
        self._access = access
        self._client = access.client
        # False when a BoundProvider owns the client (it closes it once).
        self._owns_client = owns_client

    @classmethod
    def from_credentials(
        cls, username: str, password: str
    ) -> "VoipMsWizardProviderRepository":
        """Build a repository over a transient client for the given credentials
        (used to validate unsaved credentials during account connection)."""
        return cls(VoipMsAccess(make_client(username, password)))

    async def close(self) -> None:
        if self._owns_client:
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
        client_id = self._access.client_id
        try:
            if client_id is not None:
                # The household's ledger, never the operator's funds.
                reseller = await self._client.get_reseller_balance(client_id)
                return reseller.balance.get("current_balance", "0.00")
            resp = await self._client.get_balance()
        except Exception as exc:
            _translate(exc)
        return resp.balance.get("current_balance", "0.00")

    async def check_scope(self) -> None:
        """One scoped read proving the household's scope is usable (delegated
        rows, WS6): the reseller client's balance. A rejected client id is
        ``ProviderAccessUnavailableError``; other failures translate as usual.
        """
        client_id = self._access.client_id
        if client_id is None:
            msg = "check_scope requires scoped access"
            raise ValueError(msg)
        try:
            await self._client.get_reseller_balance(client_id)
        except Exception as exc:
            _translate(exc)

    async def list_locations(self, country: str) -> list[LocationOption]:
        try:
            raw = (
                await reference_data.states(self._client)
                if country == "US"
                else await reference_data.provinces(self._client)
            )
        except Exception as exc:
            _translate(exc)
        return self._to_locations(raw)

    async def list_rate_centers(
        self, country: str, location: str
    ) -> list[RateCenterOption]:
        try:
            raw = await reference_data.rate_centers(self._client, country, location)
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
            raw = await reference_data.servers(self._client)
        except Exception as exc:
            _translate(exc)
        return [self._map_server(s) for s in raw.servers if not _is_fax_server(s)]

    async def get_registration_status(
        self, sub_account: str
    ) -> RegistrationStatusResponse:
        try:
            raw = await self._client.get_registration_status(sub_account)
        except Exception as exc:
            _translate(exc)
        return self._to_registration_status(raw)

    async def fetch_e911_address(self, did: str) -> E911Address | None:
        try:
            raw = await self._client.e911_info(did)
        except VoipMsError as exc:
            # The provider's answer for a number with no 911 service.
            if exc.status == _E911_NOT_ENABLED:
                return None
            _translate(exc, e911_method="e911Info")
        except Exception as exc:
            _translate(exc, e911_method="e911Info")
        if not raw.info:
            # A success with no address is not the provider saying there is
            # none (it has its own status for that), so it settles nothing.
            raise ProviderLookupError("upstream", "e911Info: success without info")
        info = raw.info[0]
        return E911Address(
            full_name=info.full_name,
            street_number=info.street_number,
            street_name=info.street_name,
            address_number=info.address_number,
            address_type=info.address_type,
            city=info.city,
            state=info.state,
            zip_code=info.zip_code,
            country=info.country,
            email=info.email,
        )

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
    ) -> DIDOrderResult:
        # Never retried: a second orderDID spends money. An indeterminate
        # answer (the live API has returned an empty body on an order that
        # did buy the number) is resolved by reading provider state.
        scoped: dict[str, str] = {}
        if self._access.scope is not None:
            # One call orders the number AND connects it to the household's
            # reseller client, through the sub-account it is routed to.
            sub_account = extract_sub_account_from_routing(routing)
            if not sub_account:
                msg = "a scoped number order must route to a sub-account"
                raise ValueError(msg)
            fees = self._access.scope.did_fees or ZERO_DID_FEES
            scoped = {
                "account": sub_account,
                "monthly": fees.monthly,
                "setup": fees.setup,
                "minute": fees.minute,
            }
        try:
            await self._client.order_did(
                did=did,
                routing=routing,
                pop=pop,
                dialtime=dialtime,
                cnam=cnam,
                billing_type=billing_type,
                **scoped,
            )
        except VoipMsIndeterminateError as exc:
            logger.warning(
                "VoIP.ms orderDID outcome indeterminate (%s); reading back",
                exc.reason,
            )
            found = await self.find_did(did)
            if found is None:
                raise NumberOrderUnconfirmedError() from exc
            return DIDOrderResult(read_back=found)
        except VoipMsError as exc:
            if "not_available" in exc.status:
                raise DIDNotAvailableError() from exc
            _translate(exc)
        except Exception as exc:
            _translate(exc)
        return DIDOrderResult()

    async def find_did(self, did: str) -> ProvisionedDID | None:
        return await read_back_or_unconfirmed(
            "orderDID", lambda: self._read_did(did), NumberOrderUnconfirmedError
        )

    async def _read_did(self, did: str) -> ProvisionedDID | None:
        try:
            resp = await self._client.get_dids_info(did=did)
        except VoipMsError as exc:
            if exc.status in _DID_ABSENT_STATUSES:
                return None
            raise
        for info in resp.dids:
            if _same_number(info.did, did):
                return ProvisionedDID(
                    did=did,
                    routed_sub_account=extract_sub_account_from_routing(info.routing),
                )
        return None

    async def create_sub_account(self, **params: str) -> SubAccountCreateResult:
        username = params.get("username", "")
        # A sub-account with this name may already exist (the create would
        # then be rejected as used_username). Only a sub-account that is new
        # since before the create can be ours: adopting a pre-existing one
        # would let the wizard reset another live line's SIP password.
        before = await snapshot_ids("createSubAccount", self._sub_account_ids)

        scope = self._access.scope
        if scope is not None:
            # The line belongs to the household's reseller client (and its
            # package, when the scope names one).
            params = {**params, "reseller_client": scope.client_id}
            if scope.package_id is not None:
                params["reseller_package"] = scope.package_id

        async def create() -> SubAccountCreateResult:
            sent = params
            if "reseller_package" in params:
                # A packaged line is refused without a next billing date
                # (invalid_resellernextbilling). Bill from today, taken per
                # attempt so a retry past midnight is not sent yesterday.
                sent = {**params, "reseller_nextbilling": provider_today()}
            result = await self._client.create_sub_account(**sent)
            return SubAccountCreateResult(id=result.id, account=result.account)

        try:
            return await create_confirmed(
                "createSubAccount",
                create,
                lambda: self._read_sub_account(username, require_snapshot(before)),
            )
        except VoipMsError as exc:
            if "used_username" in exc.status:
                raise SubAccountUsernameTakenError() from exc
            _translate(exc)
        except ProviderWriteUnconfirmedError:
            raise
        except Exception as exc:
            _translate(exc)

    async def _list_sub_accounts(self) -> list[VoipMsSubAccount]:
        # Scoped: the household's sub-accounts only, so a same-named
        # sub-account of another household is never adopted (WS7 read-back).
        client_id = self._access.client_id
        try:
            resp = (
                await self._client.get_sub_accounts()
                if client_id is None
                else await self._client.get_sub_accounts(account=client_id)
            )
        except VoipMsError as exc:
            if exc.status in _SUB_ACCOUNT_ABSENT_STATUSES:
                return []
            raise
        return list(resp.accounts)

    async def _sub_account_ids(self) -> set[str]:
        return {a.id for a in await self._list_sub_accounts() if a.id}

    async def _read_sub_account(
        self, username: str, before: frozenset[str]
    ) -> SubAccountCreateResult | None:
        # The create takes the bare username; the provider names the
        # sub-account "<main account>_<username>", which the repository does
        # not know — so list and match on the suffix, among sub-accounts that
        # did not exist before the create.
        if not username:
            return None
        matches = [
            a
            for a in await self._list_sub_accounts()
            if a.id
            and a.id not in before
            and (a.account == username or a.account.endswith(f"_{username}"))
        ]
        if len(matches) != 1:
            # Absent — or ambiguous, which is never resolved by guessing.
            if len(matches) > 1:
                raise ProviderWriteUnconfirmedError()
            return None
        return SubAccountCreateResult(id=matches[0].id, account=matches[0].account)

    async def configure_sub_account(self, **params: str) -> None:
        scope = self._access.scope
        try:
            if scope is not None:
                # setSubAccount replaces every setting: name the household's
                # client and package again, or the line would leave them.
                params = await self._with_reseller_fields(params, scope)
            await update_confirmed(
                "setSubAccount",
                lambda: self._client.set_sub_account(**params),
                lambda: self._has_settings(params),
            )
        except Exception as exc:
            _translate(exc)

    async def sub_account_has(self, **params: str) -> bool:
        try:
            return await self._has_settings(params)
        except Exception as exc:
            _translate(exc)

    async def _has_settings(self, params: dict[str, str]) -> bool:
        """Whether the sub-account reports every setting in ``params`` (which
        include its id and password) as sent."""
        for line in await self._list_sub_accounts():
            if line.id == params.get("id"):
                stored = line.model_dump()
                return all(str(stored.get(k)) == v for k, v in params.items())
        return False

    async def find_sub_account(
        self, *, username: str, password: str
    ) -> SubAccountCreateResult | None:
        try:
            lines = await self._list_sub_accounts()
        except Exception as exc:
            _translate(exc)
        for line in lines:
            named = line.account == username or line.account.endswith(f"_{username}")
            if line.id and named and line.model_dump().get("password") == password:
                return SubAccountCreateResult(id=line.id, account=line.account)
        return None

    async def _with_reseller_fields(
        self, params: dict[str, str], scope: VoipMsScope
    ) -> dict[str, str]:
        params = {**params, "reseller_client": scope.client_id}
        if scope.package_id is None:
            return params
        # Keep the line's billing date (today when it has none or it is past).
        current = next(
            (a for a in await self._list_sub_accounts() if a.id == params.get("id")),
            None,
        )
        stored = ""
        if current is not None:
            stored = str(current.model_dump().get("reseller_nextbilling", ""))
        return {
            **params,
            "reseller_package": scope.package_id,
            "reseller_nextbilling": usable_billing_date(stored),
        }

    async def validate_e911(self, *, did: str, **addr: str) -> None:
        try:
            # Only a check: asking again changes and costs nothing.
            await retry_once_if_indeterminate(
                "e911Validate", lambda: self._client.e911_validate(did=did, **addr)
            )
        except Exception as exc:
            if _is_e911_address_refusal(exc):
                # Status only: the message could repeat the home address.
                logger.info("VoIP.ms refused a 911 address (%s)", exc.status)
                raise E911AddressRejectedError() from exc
            _translate(exc, e911_method="e911Validate")

    async def provision_e911(self, *, did: str, **addr: str) -> None:
        await self._write_e911("e911Provision", self._client.e911_provision, did, addr)

    async def update_e911(self, *, did: str, **addr: str) -> None:
        await self._write_e911("e911Update", self._client.e911_update, did, addr)

    async def _write_e911(
        self,
        operation: str,
        write: Callable[..., Awaitable[object]],
        did: str,
        addr: dict[str, str],
    ) -> None:
        # Not retried: starting 911 service is billed, and the caller can
        # read the address back to see what happened.
        try:
            await write(did=did, **addr)
        except VoipMsIndeterminateError as exc:
            logger.warning(
                "VoIP.ms %s outcome indeterminate (%s)", operation, exc.reason
            )
            raise E911WriteUnconfirmedError() from exc
        except Exception as exc:
            _translate(exc, e911_method=operation)

    async def delete_sub_account(self, sub_account_id: str) -> None:
        try:
            await retry_once_if_indeterminate(
                "delSubAccount",
                lambda: self._client.del_sub_account(id=sub_account_id),
            )
        except Exception as exc:
            _translate(exc)

    # --- Translation helpers (moved from VoipMsProvisioningRepository) ---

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


def _same_number(a: str, b: str) -> bool:
    """Compare two DIDs ignoring formatting and a leading country code."""
    da, db = re.sub(r"\D", "", a), re.sub(r"\D", "", b)
    return da[-10:] == db[-10:] if len(da) >= 10 and len(db) >= 10 else da == db


def _translate(exc: BaseException, *, e911_method: str = "") -> NoReturn:
    """Map a provider failure to the right domain error.

    Specific VoIP.ms statuses that drive distinct wizard responses become domain
    errors; everything else becomes ``ProviderLookupError``. Provider detail is
    logged server-side only (never surfaced to the client).

    ``e911_method`` names the 911 method the caller was making. For those the
    provider's message is never logged; a failure stamped with a 911 method by
    the transport is treated the same way whoever the caller is.
    """
    raise_if_scope_rejected(exc)
    if isinstance(exc, VoipMsError):
        # Log detail server-side; the client only ever sees generic messages.
        method = e911_method or (exc.method if exc.method in _E911_METHODS else "")
        if method:
            # Method and status only: the message is free text that can
            # repeat the home address or its contact email.
            logger.error("VoIP.ms wizard error (%s: %s)", method, exc.status)
        elif exc.message:
            logger.error("VoIP.ms wizard error (%s): %s", exc.status, exc.message)
        if exc.status == "invalid_credentials":
            raise InvalidCredentialsError() from exc
        if exc.status == "ip_not_enabled":
            raise IpNotWhitelistedError() from exc
        if exc.status == "no_provision":
            raise E911NotActivatableError() from exc
    kind = classify_provider_error(exc)
    if kind is not None:
        raise ProviderLookupError(kind, describe_provider_error(exc)) from exc
    raise exc
