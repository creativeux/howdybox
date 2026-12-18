import logging
import re
import secrets
import string
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx
from sqlmodel import Session

from app.encryption import decrypt, encrypt
from app.line_credentials import line_credentials_withheld
from app.models.balance import LOW_BALANCE_THRESHOLD, AccountBalance
from app.models.provider import ProviderAccount
from app.models.provisioning import (
    ProviderAccountNotOwnedError,
    ProviderTenancy,
    PurchaseRequest,
)
from app.models.wizard import (
    AccountConnectionResponse,
    AccountNotConnectedError,
    ATAConfigResponse,
    AvailableNumbersResponse,
    BillingType,
    CallerIdUnconfirmedError,
    ConfigureE911Request,
    DIDNotAvailableError,
    E911AddressTypesResponse,
    E911ConfigResponse,
    E911NotActivatableError,
    InvalidCredentialsError,
    IpNotWhitelistedError,
    LocationsResponse,
    NoActiveSessionError,
    NumberOrderState,
    Phone,
    PhoneStatus,
    ProvisionedDID,
    PurchaseNumberResponse,
    RateCentersResponse,
    RegistrationStatusResponse,
    ServerIPResponse,
    ServersResponse,
    SubAccountCreateResult,
    SubAccountResponse,
    SubAccountUsernameTakenError,
    WizardCompleteResponse,
    WizardNotCancellableError,
    WizardPath,
    WizardSession,
    WizardStateError,
    WizardStatusResponse,
    WizardStep,
    get_steps,
)
from app.providers.base import ProviderAccessUnavailableError, ProviderAdapter
from app.repositories.phone import DidAlreadyRecordedError, PhoneRepository
from app.repositories.protocols import (
    BalanceRepository,
    NumberOrderUnconfirmedError,
    ProviderLookupError,
    ProviderWriteUnconfirmedError,
    WizardProviderRepository,
)
from app.repositories.provider_account import ProviderAccountRepository
from app.repositories.wizard import (
    PENDING_CALLER_ID_KEY,
    PENDING_DID_ORDER_KEY,
    PENDING_SUB_ACCOUNT_KEY,
    WizardRepository,
)
from app.services.balance import is_low_balance
from app.services.e911 import E911Service
from app.services.phones import adapter_settings
from app.services.provisioning import ProvisioningStrategy, active_strategy
from app.utils.phone import format_phone_number

logger = logging.getLogger(__name__)

# Every way a provider command can fail: the generic ProviderLookupError plus
# the status-specific domain errors the provider repository raises. Best-effort
# blocks swallow/wrap all of these so a mid-request provider
# failure never leaks out where the old blanket `except VoipMsError` swallowed it.
_PROVIDER_FAILURES = (
    ProviderLookupError,
    InvalidCredentialsError,
    IpNotWhitelistedError,
    E911NotActivatableError,
)

# Estimated minimum balance for setup (DID + E911 + buffer)
MIN_BALANCE_ESTIMATE = LOW_BALANCE_THRESHOLD

# Monthly cost shown in the purchase response (unchanged display placeholder:
# the per-minute default, whatever the billing type). Not sent to the
# provisioning strategy, which gets ``None`` (unknown) until WS6's DidFees.
MONTHLY_COST = "0.85"

# A number has shown up at VoIP.ms about half a minute after its order timed
# out. One that is still missing after this long was not bought.
_ORDER_SETTLES_AFTER = timedelta(minutes=10)

# How long after setup finished the same request still answers with its phone.
_FINISH_REPEATABLE_FOR = timedelta(hours=1)

PASSWORD_CHARS = string.ascii_letters + string.digits + "!#$%&*[]_:.,{}+-"
PASSWORD_SPECIALS = "!#$%&*[]_:.,{}+-"
PASSWORD_LENGTH = 20


# Every line's settings at the provider. ``setSubAccount`` replaces them all:
# one that is left out goes back to the provider's default, so each write sends
# the full set.
_LINE_SETTINGS = {
    # SIP. 3 is IAX2, which adapters don't speak: the line can still call out,
    # but never rings. It can't be changed once the line exists.
    "protocol": "1",
    "auth_type": "1",
    "device_type": "2",
    "lock_international": "1",
    "international_route": "1",
    "music_on_hold": "default",
    "allowed_codecs": "ulaw;g729",
    "dtmf_mode": "auto",
    "nat": "yes",
    "canada_routing": "1",
}
# Seconds between the adapter's registrations (the default is an hour): short
# enough that the router keeps the way in open. The create call has no
# parameter for it here, so it is set right after.
_LINE_MAX_EXPIRY = "120"


def _generate_password() -> str:
    """Generate a password satisfying VoIP.ms complexity requirements."""
    while True:
        pw = "".join(secrets.choice(PASSWORD_CHARS) for _ in range(PASSWORD_LENGTH))
        if (
            any(c in string.ascii_letters for c in pw)
            and any(c in string.digits for c in pw)
            and any(c in PASSWORD_SPECIALS for c in pw)
        ):
            return pw


def _may_still_arrive(pending: dict) -> bool:
    """Whether an order not seen at the provider was placed too recently to
    call it failed. False for one recorded without its time."""
    try:
        ordered_at = datetime.fromisoformat(pending["ordered_at"])
    except (KeyError, TypeError, ValueError):
        return False
    return datetime.now(UTC) - ordered_at < _ORDER_SETTLES_AFTER


def _earlier_order_terms(
    pending: dict,
    billing_type: BillingType,
    friendly_name: str,
    *,
    adopted_other_number: bool,
) -> tuple[BillingType, str]:
    """The billing type and friendly name to record when an unconfirmed
    earlier order turns out to have bought its number.

    The billing type is always the one the earlier order was placed with
    (that is what the provider charges). The friendly name is the earlier
    order's when a *different* number is adopted (the new name was chosen for
    another number); a re-submission of the same number keeps the new name
    unless it is empty. A marker written before these fields were recorded
    (or holding an unknown billing type) falls back to the request's values.
    """
    raw_billing = pending.get("billing_type")
    try:
        if raw_billing is not None:
            billing_type = BillingType(raw_billing)
    except ValueError:
        logger.warning("Pending number order has an unknown billing type")
    earlier_name = pending.get("friendly_name")
    if isinstance(earlier_name, str) and (adopted_other_number or not friendly_name):
        friendly_name = earlier_name
    return billing_type, friendly_name


class _ProvisioningBalance(BalanceRepository):
    """The wizard's balance read, offered to the strategy as a
    ``BalanceRepository``.

    Reads through the same provisioning access (and so the same error
    translation and the same unformatted balance string) the wizard's purchase
    precheck has always used, so the BYO strategy behaves exactly as before.
    Only ``current_balance`` is read from the provider; the call counters are
    not part of a purchase decision and are reported as zero.
    """

    def __init__(self, provider: WizardProviderRepository) -> None:
        self._provider = provider

    async def fetch_balance(self) -> AccountBalance:
        return AccountBalance(
            current_balance=await self._provider.get_balance(),
            calls_in_progress=0,
            calls_total=0,
            time_played="00:00:00",
        )

    async def close(self) -> None:
        # The wizard closes its provider access itself.
        return None


class WizardService:
    def __init__(
        self,
        session: Session,
        provider_factory: Callable[[uuid.UUID], WizardProviderRepository],
        *,
        adapter: ProviderAdapter,
        strategy: ProvisioningStrategy | None = None,
    ):
        # ``adapter`` is the deployment's provider (``Settings.provider``): it
        # verifies typed credentials before a row exists and labels a stored
        # connection. ``provider_factory`` gives provider access for a stored row.
        # ``strategy`` is the deployment's provisioning strategy (default: the
        # active one, ``Settings.provisioning_strategy``).
        self._strategy = strategy if strategy is not None else active_strategy()
        self._adapter = adapter
        self._provider_account_repo = ProviderAccountRepository(session)
        self._phone_repo = PhoneRepository(session)
        self._wizard_repo = WizardRepository(session)
        self._provider_factory = provider_factory
        self._session = session
        self._provider: WizardProviderRepository | None = None

    async def close(self) -> None:
        if self._provider is not None:
            await self._provider.close()

    def _provider_for(self, account_id: uuid.UUID) -> WizardProviderRepository:
        # Built lazily per request (the factory raises AccountNotConnectedError
        # when no account is connected, preserving the old _get_client behavior).
        # Stored on the instance so close() releases the last-built provider —
        # mirrors _get_client, which likewise replaced self._client each call.
        self._provider = self._provider_factory(account_id)
        return self._provider

    def _get_active_session(
        self, user_id: uuid.UUID, account_id: uuid.UUID
    ) -> WizardSession:
        ws = self._wizard_repo.get_active_session(user_id, account_id)
        if ws is None:
            raise NoActiveSessionError()
        return ws

    def _get_phone(self, ws: WizardSession) -> Phone:
        if ws.phone_id is None:
            raise WizardStateError(
                "No phone associated with this wizard session. "
                "Complete the number purchase step first."
            )
        phone = self._phone_repo.get_by_id(ws.phone_id)
        if phone is None or phone.account_id != ws.account_id:
            # Only the session's own household's line, ever.
            raise WizardStateError("Phone record not found.")
        return phone

    def _next_step(self, ws: WizardSession) -> WizardStep:
        steps = get_steps(ws.path)
        idx = steps.index(ws.current_step)
        if idx + 1 < len(steps):
            return steps[idx + 1]
        return WizardStep.COMPLETE

    # Keys in step_data that must never be sent to the frontend
    _SENSITIVE_STEP_DATA_KEYS = frozenset({"encrypted_sub_account_password"})
    # ... and those withheld where the deployment manages line credentials
    _LINE_STEP_DATA_KEYS = frozenset(
        {"sub_account_name", "sub_account_id", "pop_server", "server_pop"}
    )

    def _sanitize_step_data(self, raw: dict) -> dict:
        """Return step_data with sensitive keys stripped."""
        sensitive = self._SENSITIVE_STEP_DATA_KEYS
        if line_credentials_withheld():
            sensitive |= self._LINE_STEP_DATA_KEYS
        return {
            step: (
                {k: v for k, v in data.items() if k not in sensitive}
                if isinstance(data, dict)
                else data
            )
            for step, data in raw.items()
            if step not in (PENDING_SUB_ACCOUNT_KEY, PENDING_CALLER_ID_KEY)
        }

    def _build_status(
        self,
        ws: WizardSession,
        account_id: uuid.UUID,
    ) -> WizardStatusResponse:
        account = self._provider_account_repo.get(account_id, self._adapter.slug)
        phones = self._phone_repo.get_by_account(account_id)
        account_username = (
            self._adapter.describe_connection(account).label if account else None
        )
        return WizardStatusResponse(
            session_id=str(ws.id),
            path=ws.path,
            current_step=ws.current_step,
            phone_id=str(ws.phone_id) if ws.phone_id else None,
            step_data=self._sanitize_step_data(ws.step_data or {}),
            account_connected=account is not None,
            account_username=account_username,
            existing_phones=[p.did for p in phones if p.status == PhoneStatus.ACTIVE],
        )

    def _auto_advance(
        self,
        ws: WizardSession,
        account_id: uuid.UUID,
    ) -> WizardSession:
        """Skip steps that are already complete.

        Note: ACCOUNT_CONNECTION is never auto-advanced — users should always
        see this step so they can verify or change their VoIP.ms credentials.
        """
        return ws

    # --- Wizard lifecycle ---

    async def start_wizard(
        self,
        user_id: uuid.UUID,
        account_id: uuid.UUID,
        path: WizardPath,
    ) -> WizardStatusResponse:
        existing = self._wizard_repo.get_active_session(user_id, account_id)
        if existing is not None:
            return self._build_status(existing, account_id)

        ws = self._wizard_repo.create_session(user_id, account_id, path)
        # Welcome step is complete once the user picks a path — advance past it
        ws = self._wizard_repo.advance_step(
            ws.id,
            WizardStep.WELCOME,
            step_data={"completed_at": datetime.now(UTC).isoformat()},
        )
        next_step = self._next_step(ws)
        ws = self._wizard_repo.set_current_step(ws.id, next_step)
        ws = self._auto_advance(ws, account_id)
        self._session.commit()
        return self._build_status(ws, account_id)

    async def get_status(
        self, user_id: uuid.UUID, account_id: uuid.UUID
    ) -> WizardStatusResponse:
        ws = self._get_active_session(user_id, account_id)
        return self._build_status(ws, account_id)

    async def restart_wizard(
        self,
        user_id: uuid.UUID,
        account_id: uuid.UUID,
        path: WizardPath,
    ) -> WizardStatusResponse:
        existing = self._wizard_repo.get_active_session(user_id, account_id)
        if existing is not None:
            self._wizard_repo.deactivate_session(existing.id)

        ws = self._wizard_repo.create_session(user_id, account_id, path)
        ws = self._wizard_repo.advance_step(
            ws.id,
            WizardStep.WELCOME,
            step_data={"completed_at": datetime.now(UTC).isoformat()},
        )
        next_step = self._next_step(ws)
        ws = self._wizard_repo.set_current_step(ws.id, next_step)
        ws = self._auto_advance(ws, account_id)
        self._session.commit()
        return self._build_status(ws, account_id)

    # --- Cancel ---

    # Steps where cancel is allowed (before DID purchase)
    _CANCELLABLE_STEPS = frozenset(
        {
            WizardStep.WELCOME,
            WizardStep.ACCOUNT_CONNECTION,
            WizardStep.HARDWARE_GUIDE,
            WizardStep.SUB_ACCOUNT,
            WizardStep.DID_PURCHASE,
        }
    )

    async def cancel_wizard(self, user_id: uuid.UUID, account_id: uuid.UUID) -> None:
        ws = self._get_active_session(user_id, account_id)

        if ws.current_step not in self._CANCELLABLE_STEPS:
            raise WizardNotCancellableError()

        # Clean up VoIP.ms sub-account if one was created
        sub_data = ws.step_data.get("sub_account", {})
        sub_account_id = sub_data.get("sub_account_id")
        if sub_account_id:
            try:
                provider = self._provider_for(account_id)
                await provider.delete_sub_account(sub_account_id)
            except (*_PROVIDER_FAILURES, AccountNotConnectedError):
                logger.error(
                    "Failed to delete sub-account %s during wizard "
                    "cancel. Manual cleanup may be required.",
                    sub_account_id,
                    exc_info=True,
                )

        self._wizard_repo.deactivate_session(ws.id)
        self._session.commit()

    # --- Continue account step ---

    async def continue_account_step(
        self, user_id: uuid.UUID, account_id: uuid.UUID
    ) -> WizardStatusResponse:
        """Advance past account_connection without re-validating credentials."""
        ws = self._get_active_session(user_id, account_id)
        account = self._provider_account_repo.get(account_id, self._adapter.slug)
        if account is None:
            raise AccountNotConnectedError()

        ws = self._wizard_repo.advance_step(
            ws.id,
            WizardStep.ACCOUNT_CONNECTION,
            step_data={"completed_at": datetime.now(UTC).isoformat()},
        )
        next_step = self._next_step(ws)
        ws = self._wizard_repo.set_current_step(ws.id, next_step)
        self._session.commit()
        return self._build_status(ws, account_id)

    # --- Strategy-agnostic account connection (WS3) ---

    async def complete_account_connection(
        self,
        user_id: uuid.UUID,
        account_id: uuid.UUID,
        provider_account_id: uuid.UUID,
    ) -> WizardStatusResponse:
        """Mark the account_connection step done for an externally-provisioned
        ``provider_account`` row and advance the wizard.

        The contract a provisioning strategy's own endpoint calls once it has
        written the row. Validates that the row belongs to ``account_id``
        (otherwise ``ProviderAccountNotOwnedError`` → 404, before any provider
        call) and that it gives working provider access (the adapter's
        ``check_connection``; a direct row fails with the connect step's
        errors, e.g. ``InvalidCredentialsError``). A row for a provider other
        than the deployment's is ``ProviderAccessUnavailableError`` (→ 503).
        No active wizard session → ``NoActiveSessionError``.

        Idempotent: once ``account_connection`` is complete and the session has
        moved past it, a repeat call returns the current status unchanged (no
        rewind, no provider call). The BYO ``connect_account`` keeps its
        UI-driven behaviour of re-running the step.
        """
        ws = self._get_active_session(user_id, account_id)
        row = self._provider_account_repo.get_by_id(provider_account_id)
        if row is None or row.account_id != account_id:
            raise ProviderAccountNotOwnedError()
        if row.provider != self._adapter.slug:
            raise ProviderAccessUnavailableError(row.provider)

        if self._account_connection_done(ws):
            # A retry after the household moved on: never rewind the wizard
            # (a rewind would lead to a second sub-account). The row is already
            # own-checked; no provider call is needed to report the status.
            return self._build_status(ws, account_id)

        await self._adapter.check_connection(
            self._session, row, tenancy=self._strategy.provider_tenancy
        )

        # Advance exactly as the BYO connect step does.
        ws = self._wizard_repo.set_current_step(ws.id, WizardStep.ACCOUNT_CONNECTION)
        ws = self._wizard_repo.advance_step(
            ws.id,
            WizardStep.ACCOUNT_CONNECTION,
            step_data={"completed_at": datetime.now(UTC).isoformat()},
        )
        next_step = self._next_step(ws)
        ws = self._wizard_repo.set_current_step(ws.id, next_step)
        self._session.commit()
        return self._build_status(ws, account_id)

    @staticmethod
    def _account_connection_done(ws: WizardSession) -> bool:
        """``account_connection`` is recorded complete and the session has
        moved past it."""
        if WizardStep.ACCOUNT_CONNECTION.value not in (ws.step_data or {}):
            return False
        if ws.current_step == WizardStep.COMPLETE:
            return True
        steps = get_steps(ws.path)
        if ws.current_step not in steps:
            return False
        return steps.index(ws.current_step) > steps.index(WizardStep.ACCOUNT_CONNECTION)

    # --- Step 2: Account Connection ---

    async def get_server_ip(self) -> ServerIPResponse:
        """Fetch this server's public IP via ipify (no VoIP.ms credentials needed)."""
        try:
            async with httpx.AsyncClient(timeout=10.0) as http:
                resp = await http.get("https://api.ipify.org?format=json")
                resp.raise_for_status()
                return ServerIPResponse(ip=resp.json()["ip"])
        except (httpx.HTTPError, httpx.TimeoutException, KeyError) as exc:
            logger.error("Failed to determine server IP via ipify: %s", exc)
            raise WizardStateError(
                "Unable to determine server IP address. Please try again."
            ) from exc

    async def connect_account(
        self,
        user_id: uuid.UUID,
        account_id: uuid.UUID,
        api_username: str,
        api_password: str,
    ) -> AccountConnectionResponse:
        ws = self._get_active_session(user_id, account_id)

        # Verify the typed credentials with the provider before storing them.
        verified = await self._adapter.verify_connection(
            {"api_username": api_username, "api_password": api_password}
        )
        balance, server_ip = verified.balance, verified.server_ip

        # Store the adapter's payload encrypted, without reading it.
        encrypted_credentials = encrypt(verified.credential_payload)
        slug = self._adapter.slug
        existing = self._provider_account_repo.get(account_id, slug)
        if existing is not None:
            self._provider_account_repo.update_credentials(
                account_id, slug, encrypted_credentials
            )
        else:
            self._provider_account_repo.create(
                account_id,
                slug,
                encrypted_credentials=encrypted_credentials,
                provider_native_id=verified.provider_native_id,
            )

        # Advance wizard
        ws = self._wizard_repo.set_current_step(ws.id, WizardStep.ACCOUNT_CONNECTION)
        ws = self._wizard_repo.advance_step(
            ws.id,
            WizardStep.ACCOUNT_CONNECTION,
            step_data={
                "completed_at": datetime.now(UTC).isoformat(),
                "balance": balance,
            },
        )
        next_step = self._next_step(ws)
        ws = self._wizard_repo.set_current_step(ws.id, next_step)
        self._session.commit()

        return AccountConnectionResponse(
            connected=True,
            balance=balance,
            low_balance_warning=is_low_balance(balance),
            server_ip=server_ip,
        )

    # --- Step 3: Hardware Guide ---

    async def mark_step_complete(
        self,
        user_id: uuid.UUID,
        account_id: uuid.UUID,
        step: WizardStep,
    ) -> WizardStatusResponse:
        ws = self._get_active_session(user_id, account_id)
        ws = self._wizard_repo.advance_step(
            ws.id,
            step,
            step_data={"completed_at": datetime.now(UTC).isoformat()},
        )
        next_step = self._next_step(ws)
        ws = self._wizard_repo.set_current_step(ws.id, next_step)
        ws = self._auto_advance(ws, account_id)
        self._session.commit()
        return self._build_status(ws, account_id)

    # --- Step 4: DID Purchase ---

    async def get_locations(
        self, account_id: uuid.UUID, country: str
    ) -> LocationsResponse:
        provider = self._provider_for(account_id)
        locations = await provider.list_locations(country)
        return LocationsResponse(country=country, locations=locations)

    async def get_rate_centers(
        self,
        account_id: uuid.UUID,
        country: str,
        location: str,
    ) -> RateCentersResponse:
        provider = self._provider_for(account_id)
        rate_centers = await provider.list_rate_centers(country, location)
        return RateCentersResponse(rate_centers=rate_centers)

    async def get_available_numbers(
        self,
        account_id: uuid.UUID,
        country: str,
        location: str,
        rate_center: str,
    ) -> AvailableNumbersResponse:
        provider = self._provider_for(account_id)
        numbers = await provider.list_available_numbers(country, location, rate_center)
        return AvailableNumbersResponse(numbers=numbers, total=len(numbers))

    async def purchase_number(
        self,
        user_id: uuid.UUID,
        account_id: uuid.UUID,
        did: str,
        billing_type: BillingType,
        friendly_name: str = "",
    ) -> PurchaseNumberResponse:
        ws = self._get_active_session(user_id, account_id)
        provider = self._provider_for(account_id)

        # Read sub-account info from previous step
        sub_data = ws.step_data.get("sub_account", {})
        sub_account_name = sub_data.get("sub_account_name", "")
        if not sub_account_name:
            raise WizardStateError(
                "Sub-account must be created before purchasing a number."
            )
        # The phone was named when its line was created.
        earlier_name = sub_data.get("friendly_name")
        if not friendly_name and isinstance(earlier_name, str):
            friendly_name = earlier_name

        # A previous order in this session was never confirmed: resolve it by
        # reading provider state before ever ordering again (a second order
        # spends money).
        adopted_earlier_order = False
        pending, read_back = await self._earlier_order(ws, provider)
        if pending is not None and read_back is not None:
            if read_back.did != did:
                # The earlier order did buy its number: record that one
                # rather than buy a second, and say so in the response.
                logger.warning(
                    "Unconfirmed earlier order was bought; adopting it "
                    "instead of the newly requested number"
                )
                adopted_earlier_order = True
            did = read_back.did
            billing_type, friendly_name = _earlier_order_terms(
                pending,
                billing_type,
                friendly_name,
                adopted_other_number=adopted_earlier_order,
            )

        if read_back is None:
            # ``phone.did`` is unique: never buy a number another household
            # already holds a row for (it could not be recorded afterwards).
            if self._phone_repo.owners_by_did([did]).get(did, set()) - {account_id}:
                raise DIDNotAvailableError()

            # The deployment's provisioning strategy may veto the purchase
            # (BYO: today's balance precheck) before anything is ordered.
            await self._strategy.authorize_purchase(
                account_id,
                PurchaseRequest(did=did, billing_type=billing_type),
                _ProvisioningBalance(provider),
            )

            # Order DID — route to sub-account (raises DIDNotAvailableError if
            # taken). Never retried. The order is recorded before it is sent,
            # so a reload or a second request meanwhile sees it, and cleared
            # again only when the provider definitely refused it.
            self._wizard_repo.set_pending_did_order(
                ws.id,
                did,
                billing_type=billing_type.value,
                friendly_name=friendly_name,
            )
            self._session.commit()
            bt_code = 1 if billing_type == BillingType.PER_MINUTE else 2
            try:
                order = await provider.order_did(
                    did=did,
                    routing=f"account:{sub_account_name}",
                    pop=sub_data.get("server_pop", ""),
                    dialtime=60,
                    cnam=0,
                    billing_type=bt_code,
                )
            except ProviderWriteUnconfirmedError:
                raise
            except Exception:
                self._wizard_repo.set_pending_did_order(ws.id, None)
                self._session.commit()
                raise
            read_back = order.read_back

        return await self._record_number(
            ws,
            account_id,
            provider,
            did=did,
            billing_type=billing_type,
            friendly_name=friendly_name,
            read_back=read_back,
            adopted_earlier_order=adopted_earlier_order,
        )

    async def confirm_number_order(
        self, user_id: uuid.UUID, account_id: uuid.UUID
    ) -> NumberOrderState:
        """Finish a number order whose answer never came, once the provider
        shows the number. Never orders anything, and is safe to repeat."""
        ws = self._get_active_session(user_id, account_id)
        provider = self._provider_for(account_id)
        try:
            pending, read_back = await self._earlier_order(ws, provider)
        except ProviderWriteUnconfirmedError:
            return NumberOrderState.CONFIRMING
        if pending is None or read_back is None:
            self._session.commit()
            return NumberOrderState.NONE
        sub_data = ws.step_data.get("sub_account", {})
        billing_type, friendly_name = _earlier_order_terms(
            pending,
            BillingType.PER_MINUTE,
            "",
            adopted_other_number=False,
        )
        await self._record_number(
            ws,
            account_id,
            provider,
            did=read_back.did,
            billing_type=billing_type,
            friendly_name=friendly_name or sub_data.get("friendly_name") or "",
            read_back=read_back,
        )
        return NumberOrderState.BOUGHT

    async def _earlier_order(
        self, ws: WizardSession, provider: WizardProviderRepository
    ) -> tuple[dict | None, ProvisionedDID | None]:
        """This session's order that was never confirmed, and its number if
        the provider has it now; ``(None, None)`` when there is none.

        A number can show up well after its order. Until the order has had
        time to settle, one that is not there is still unconfirmed
        (``NumberOrderUnconfirmedError``); after that it did not go through,
        and is forgotten."""
        pending = (ws.step_data or {}).get(PENDING_DID_ORDER_KEY)
        if not isinstance(pending, dict) or not pending.get("did"):
            return None, None
        read_back = await provider.find_did(str(pending["did"]))
        if read_back is None:
            if _may_still_arrive(pending):
                raise NumberOrderUnconfirmedError()
            self._wizard_repo.set_pending_did_order(ws.id, None)
            return None, None
        return pending, read_back

    async def _record_number(
        self,
        ws: WizardSession,
        account_id: uuid.UUID,
        provider: WizardProviderRepository,
        *,
        did: str,
        billing_type: BillingType,
        friendly_name: str,
        read_back: ProvisionedDID | None,
        adopted_earlier_order: bool = False,
    ) -> PurchaseNumberResponse:
        """Record a bought number as the household's phone and move on."""
        # Another request may have recorded this same order meanwhile.
        self._session.refresh(ws)
        recorded = (ws.step_data or {}).get(WizardStep.DID_PURCHASE.value) or {}
        if ws.phone_id is not None and recorded.get("did") == did:
            return PurchaseNumberResponse(
                did=did,
                display_number=format_phone_number(did),
                monthly_cost=MONTHLY_COST,
                billing_type=BillingType(recorded["billing_type"]),
                phone_id=str(ws.phone_id),
                adopted_earlier_order=adopted_earlier_order,
            )
        sub_data = ws.step_data.get("sub_account", {})
        sub_account_name = sub_data.get("sub_account_name", "")
        monthly_cost = MONTHLY_COST

        if read_back is not None:
            # Confirmed by reading provider state, not by the order's answer:
            # adopt only a number that is this household's.
            try:
                self._assert_did_adoptable(account_id, read_back, sub_account_name)
            except DIDNotAvailableError:
                self._wizard_repo.set_pending_did_order(ws.id, None)
                self._session.commit()
                raise

        # DID purchased — persist immediately so state is recoverable
        # even if subsequent operations fail
        pa = self._provider_account_repo.get(account_id, self._adapter.slug)
        phone = self._phone_repo.get_by_did(did, account_id)
        if phone is None:
            try:
                phone = self._phone_repo.create(
                    account_id=account_id,
                    did=did,
                    billing_type=billing_type,
                    friendly_name=friendly_name,
                    provider_account_id=pa.id if pa else None,
                )
            except DidAlreadyRecordedError as exc:
                if exc.owner != account_id:
                    # Lost a race to another household after the precheck.
                    # The number is bought; say so in the logs (no DID: PII).
                    logger.error(
                        "Purchased number is already recorded for another "
                        "account; not recorded for this one"
                    )
                    raise DIDNotAvailableError() from exc
                # A concurrent request (the line listing's adoption) recorded
                # it for this household first: complete that row below.
                phone = self._phone_repo.get_by_did(did, account_id)
                if phone is None:  # pragma: no cover - the row was just seen
                    raise
                self._complete_recorded_phone(phone, billing_type, friendly_name, pa)
        else:
            # Already recorded for this household (e.g. adopted from the line
            # listing while the order was unconfirmed): complete that row.
            self._complete_recorded_phone(phone, billing_type, friendly_name, pa)
        self._wizard_repo.set_pending_did_order(ws.id, None)
        self._phone_repo.update(
            phone.id,
            sub_account_id=sub_data.get("sub_account_id", ""),
            sub_account_name=sub_account_name,
            encrypted_sub_account_password=sub_data.get(
                "encrypted_sub_account_password", ""
            ),
            pop_server=sub_data.get("pop_server", ""),
        )
        self._wizard_repo.update_phone_id(ws.id, phone.id)
        purchase_data: dict[str, object] = {
            "completed_at": datetime.now(UTC).isoformat(),
            "did": did,
            "monthly_cost": monthly_cost,
            "billing_type": billing_type.value,
        }
        if adopted_earlier_order:
            purchase_data["adopted_earlier_order"] = True
        self._wizard_repo.advance_step(
            ws.id, WizardStep.DID_PURCHASE, step_data=purchase_data
        )
        next_step = self._next_step(ws)
        ws = self._wizard_repo.set_current_step(ws.id, next_step)
        # The provider can take minutes to save it, so nobody waits for it
        # here: ``save_caller_id`` follows, after the answer.
        self._wizard_repo.set_pending_caller_id(ws.id, did)
        self._session.commit()

        return PurchaseNumberResponse(
            did=did,
            display_number=format_phone_number(did),
            monthly_cost=monthly_cost,
            billing_type=billing_type,
            phone_id=str(phone.id),
            adopted_earlier_order=adopted_earlier_order,
        )

    async def save_caller_id(
        self, user_id: uuid.UUID, account_id: uuid.UUID, *, check_first: bool = True
    ) -> None:
        """Have the phone's calls show its number, unless that is done.

        Started when the number is bought, without anyone waiting, and again
        after later steps and before the phone is called ready.
        ``check_first`` looks whether an earlier attempt took before sending
        it again. Raises the provider's error when it can't be confirmed;
        safe to repeat."""
        ws = self._get_active_session(user_id, account_id)
        if not (ws.step_data or {}).get(PENDING_CALLER_ID_KEY):
            return
        session_id, phone = ws.id, self._get_phone(ws)
        settings = {
            "id": phone.sub_account_id,
            **_LINE_SETTINGS,
            "max_expiry": _LINE_MAX_EXPIRY,
            "password": decrypt(phone.encrypted_sub_account_password),
            "callerid_number": phone.did,
        }
        provider = self._provider_for(account_id)
        self._session.commit()  # nothing held while the provider answers
        if not (check_first and await self._line_has(provider, settings)):
            await provider.configure_sub_account(**settings)
        # Another number may have been bought meanwhile, and this one saved
        # over it: then the newer one is to be saved (again).
        self._session.refresh(ws)
        current = self._get_phone(ws).did
        self._wizard_repo.set_pending_caller_id(
            session_id, None if current == settings["callerid_number"] else current
        )
        self._session.commit()

    @staticmethod
    async def _line_has(
        provider: WizardProviderRepository, settings: dict[str, str]
    ) -> bool:
        """False when it can't be read: sending the settings again is safe."""
        try:
            return await provider.sub_account_has(**settings)
        except _PROVIDER_FAILURES:
            return False

    def _complete_recorded_phone(
        self,
        phone: Phone,
        billing_type: BillingType,
        friendly_name: str,
        pa: ProviderAccount | None,
    ) -> None:
        """Fill in a ``phone`` row this household already had for the number."""
        self._phone_repo.update(
            phone.id,
            billing_type=billing_type,
            friendly_name=friendly_name or phone.friendly_name,
            provider_account_id=pa.id if pa else phone.provider_account_id,
        )

    def _assert_did_adoptable(
        self,
        account_id: uuid.UUID,
        read_back: ProvisionedDID,
        session_sub_account: str,
    ) -> None:
        """Gate adopting a number confirmed only by reading provider state.

        Presence alone is not proof of purchase: on a shared provider account
        the read-back finds a number owned by *any* household. Adopt only when
        no other HowdyBox account holds the DID; otherwise it is the existing
        "taken" path, never adoption.
        """
        owners = self._phone_repo.owners_by_did([read_back.did]).get(
            read_back.did, set()
        )
        if owners - {account_id}:
            raise DIDNotAvailableError()
        # Shared tenancy (WS6): the provider account holds every household's
        # numbers, so the read-back number must also be assigned to the
        # sub-account this wizard session created. A dedicated provider
        # account is the household's own; no such check.
        if self._strategy.provider_tenancy == ProviderTenancy.SHARED and (
            not session_sub_account
            or read_back.routed_sub_account != session_sub_account
        ):
            raise DIDNotAvailableError()

    # --- Step 5: Sub-Account ---

    async def get_servers(self, account_id: uuid.UUID) -> ServersResponse:
        provider = self._provider_for(account_id)
        servers = await provider.list_servers()

        default = next(
            (s.hostname for s in servers if s.recommended),
            servers[0].hostname if servers else "",
        )
        return ServersResponse(servers=servers, default_server=default)

    async def create_sub_account(
        self,
        user_id: uuid.UUID,
        account_id: uuid.UUID,
        username: str | None = None,
        pop_server: str | None = None,
        *,
        friendly_name: str = "",
    ) -> SubAccountResponse:
        ws = self._get_active_session(user_id, account_id)
        provider = self._provider_for(account_id)

        # VoIP.ms requires alphanumeric usernames only. The phone's name is
        # never made into one: a family's label (often a child's name) would
        # then sit at the provider and travel in every registration, and
        # stay there after a rename. ``friendly_name`` is display-only.
        if username:
            username = re.sub(r"[^a-zA-Z0-9]", "", username)
        if not username:
            username = f"phone{secrets.randbelow(9999):04d}"

        # Resolve POP server hostname → pop name for orderDID
        servers_resp = await self.get_servers(account_id)
        if not pop_server:
            pop_server = servers_resp.default_server
        server_pop = ""
        for s in servers_resp.servers:
            if s.hostname == pop_server:
                server_pop = s.pop
                break

        result, password = await self._create_line(ws, provider, username)

        await provider.configure_sub_account(
            id=result.id,
            **_LINE_SETTINGS,
            max_expiry=_LINE_MAX_EXPIRY,
            password=password,
        )

        # Store sub-account info in step_data (no phone record yet)
        self._wizard_repo.advance_step(
            ws.id,
            WizardStep.SUB_ACCOUNT,
            step_data={
                "completed_at": datetime.now(UTC).isoformat(),
                "sub_account_name": result.account,
                "sub_account_id": result.id,
                "encrypted_sub_account_password": encrypt(password),
                "pop_server": pop_server,
                "server_pop": server_pop,
                "friendly_name": friendly_name,
            },
        )
        self._wizard_repo.set_pending_sub_account(ws.id, None)
        next_step = self._next_step(ws)
        self._wizard_repo.set_current_step(ws.id, next_step)
        self._session.commit()

        return SubAccountResponse(
            sub_account_name=result.account,
            sip_username=result.account,
            sip_password=password,
            pop_server=pop_server,
        )

    async def _create_line(
        self, ws: WizardSession, provider: WizardProviderRepository, username: str
    ) -> tuple[SubAccountCreateResult, str]:
        """The line at the provider, and its password. Its name and password
        are stored first: an earlier attempt may have created it and stopped
        before it was set up, and is then carried on with the same line."""
        password = _generate_password()
        pending = (ws.step_data or {}).get(PENDING_SUB_ACCOUNT_KEY)
        if pending:
            earlier = decrypt(pending["encrypted_password"])
            found = await provider.find_sub_account(
                username=pending["username"], password=earlier
            )
            if found is not None:
                logger.info("Carrying on with the line an earlier attempt created")
                return found, earlier

        # Retry with a fresh random name on username collision
        max_attempts = 3
        for attempt in range(max_attempts):
            self._wizard_repo.set_pending_sub_account(
                ws.id,
                {"username": username, "encrypted_password": encrypt(password)},
            )
            self._session.commit()
            try:
                result = await provider.create_sub_account(
                    username=username, **_LINE_SETTINGS, password=password
                )
                return result, password
            except SubAccountUsernameTakenError:
                if attempt == max_attempts - 1:
                    raise
                username = f"phone{secrets.randbelow(9999):04d}"
                logger.info("Username taken, retrying with %s", username)
        raise AssertionError("unreachable")

    # --- Step 6: ATA Config ---

    async def get_ata_config(
        self, user_id: uuid.UUID, account_id: uuid.UUID
    ) -> ATAConfigResponse:
        ws = self._get_active_session(user_id, account_id)
        phone = self._get_phone(ws)

        return adapter_settings(phone, self._adapter.line_profile)

    # --- Step 7: E911 ---

    async def get_e911_address_types(
        self, account_id: uuid.UUID
    ) -> E911AddressTypesResponse:
        provider = self._provider_for(account_id)
        address_types = await provider.list_e911_address_types()
        return E911AddressTypesResponse(address_types=address_types)

    async def configure_e911(
        self,
        user_id: uuid.UUID,
        account_id: uuid.UUID,
        address: ConfigureE911Request,
    ) -> E911ConfigResponse:
        ws = self._get_active_session(user_id, account_id)
        phone = self._get_phone(ws)
        provider = self._provider_for(account_id)

        # The same save Settings uses. Starting 911 service is billed, and a
        # retry here is common (a slow answer, a reload, Back then Next), so
        # it reads what is on file first and replaces an address that is
        # already there instead of starting the service a second time. It
        # also records ``e911_configured``. A save whose outcome is unknown is
        # ``E911SaveUnconfirmedError``; trying again after one is safe.
        await E911Service(self._session, account_id, provider).set(phone.did, address)

        ws = self._wizard_repo.advance_step(
            ws.id,
            WizardStep.E911_SETUP,
            step_data={"completed_at": datetime.now(UTC).isoformat()},
        )
        next_step = self._next_step(ws)
        ws = self._wizard_repo.set_current_step(ws.id, next_step)
        self._session.commit()

        summary = (
            f"{address.street_number} "
            f"{address.street_name}, "
            f"{address.city}, "
            f"{address.state} "
            f"{address.zip_code}"
        )
        return E911ConfigResponse(
            configured=True,
            did=phone.did,
            address_summary=summary,
        )

    async def skip_e911(
        self, user_id: uuid.UUID, account_id: uuid.UUID
    ) -> WizardStatusResponse:
        ws = self._get_active_session(user_id, account_id)
        ws = self._wizard_repo.advance_step(
            ws.id,
            WizardStep.E911_SETUP,
            step_data={
                "completed_at": datetime.now(UTC).isoformat(),
                "skipped": True,
            },
        )
        next_step = self._next_step(ws)
        ws = self._wizard_repo.set_current_step(ws.id, next_step)
        self._session.commit()
        return self._build_status(ws, account_id)

    # --- Step 8: Test Call ---

    async def get_registration_status(
        self, user_id: uuid.UUID, account_id: uuid.UUID
    ) -> RegistrationStatusResponse:
        ws = self._get_active_session(user_id, account_id)
        phone = self._get_phone(ws)
        provider = self._provider_for(account_id)

        return await provider.get_registration_status(phone.sub_account_name)

    # --- Complete ---

    async def complete_wizard(
        self, user_id: uuid.UUID, account_id: uuid.UUID
    ) -> WizardCompleteResponse:
        """Put the phone in service. Safe to repeat: this can take minutes
        while the provider is slow, and the answer may not reach the person."""
        ws = self._wizard_repo.get_active_session(user_id, account_id)
        if ws is None:
            return self._completed(self._just_finished(user_id, account_id))
        phone = self._get_phone(ws)
        try:
            await self.save_caller_id(user_id, account_id)
        except ProviderLookupError as exc:
            # Until it is saved, calls (911 included) don't show the number.
            # What trying again can't help (a changed password, say) is
            # raised as it is.
            logger.warning("Caller ID not confirmed (%s)", exc.kind)
            raise CallerIdUnconfirmedError() from exc

        # Transition phone to active
        self._phone_repo.update(
            phone.id, status=PhoneStatus.ACTIVE, activated_at=datetime.now(UTC)
        )
        self._wizard_repo.deactivate_session(ws.id)
        self._session.commit()

        # Re-read updated phone
        return self._completed(self._phone_repo.get_by_id(phone.id))

    def _just_finished(self, user_id: uuid.UUID, account_id: uuid.UUID) -> Phone:
        """The phone whose setup an earlier request finished just now."""
        ws = self._wizard_repo.get_last_session(user_id, account_id)
        if ws is None or ws.phone_id is None:
            raise NoActiveSessionError()
        finished = ws.updated_at
        if finished.tzinfo is None:
            finished = finished.replace(tzinfo=UTC)
        phone = self._get_phone(ws)
        if (
            phone.status != PhoneStatus.ACTIVE
            or datetime.now(UTC) - finished > _FINISH_REPEATABLE_FOR
        ):
            raise NoActiveSessionError()
        return phone

    @staticmethod
    def _completed(phone: Phone) -> WizardCompleteResponse:
        return WizardCompleteResponse(
            phone_id=str(phone.id),
            did=phone.did,
            display_number=format_phone_number(phone.did),
            friendly_name=phone.friendly_name,
            pop_server=phone.pop_server,
            e911_configured=phone.e911_configured,
            status=phone.status,
        )
