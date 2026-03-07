import logging
import secrets
import string
import uuid
from datetime import UTC, datetime

from sqlmodel import Session

from app.clients.voipms import VoipMsClient, VoipMsError
from app.encryption import decrypt, encrypt
from app.models.wizard import (
    AccountConnectionResponse,
    AccountNotConnectedError,
    ATAConfigResponse,
    AvailableNumber,
    AvailableNumbersResponse,
    BillingType,
    DIDNotAvailableError,
    E911ConfigResponse,
    InsufficientBalanceError,
    LocationsResponse,
    NoActiveSessionError,
    Phone,
    PhoneStatus,
    PurchaseNumberResponse,
    RateCentersResponse,
    RegistrationStatusResponse,
    ServerOption,
    ServersResponse,
    SubAccountResponse,
    WizardCompleteResponse,
    WizardPath,
    WizardSession,
    WizardStatusResponse,
    WizardStep,
    get_steps,
)
from app.repositories.phone import PhoneRepository
from app.repositories.voipms_account import VoipmsAccountRepository
from app.repositories.voipms_provisioning import (
    VoipmsProvisioningRepository,
)
from app.repositories.wizard import WizardRepository
from app.utils.phone import format_phone_number

logger = logging.getLogger(__name__)

# Estimated minimum balance for setup (DID + E911 + buffer)
MIN_BALANCE_ESTIMATE = "5.00"

PASSWORD_CHARS = string.ascii_letters + string.digits + "!@#$%&*"
PASSWORD_LENGTH = 20


def _generate_password() -> str:
    return "".join(secrets.choice(PASSWORD_CHARS) for _ in range(PASSWORD_LENGTH))


class WizardService:
    def __init__(self, session: Session):
        self._account_repo = VoipmsAccountRepository(session)
        self._phone_repo = PhoneRepository(session)
        self._wizard_repo = WizardRepository(session)
        self._provisioning_repo = VoipmsProvisioningRepository()
        self._session = session
        self._client: VoipMsClient | None = None

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()

    def _get_client(self, user_id: uuid.UUID) -> VoipMsClient:
        account = self._account_repo.get_by_user(user_id)
        if account is None:
            raise AccountNotConnectedError()
        password = decrypt(account.encrypted_api_password)
        self._client = VoipMsClient(account.api_username, password)
        return self._client

    def _get_active_session(self, user_id: uuid.UUID) -> WizardSession:
        ws = self._wizard_repo.get_active_session(user_id)
        if ws is None:
            raise NoActiveSessionError()
        return ws

    def _get_phone(self, ws: WizardSession) -> Phone:
        if ws.phone_id is None:
            msg = "No phone associated with this wizard session"
            raise ValueError(msg)
        phone = self._phone_repo.get_by_id(ws.phone_id)
        if phone is None:
            msg = "Phone record not found"
            raise ValueError(msg)
        return phone

    def _next_step(self, ws: WizardSession) -> WizardStep:
        steps = get_steps(ws.path)
        idx = steps.index(ws.current_step)
        if idx + 1 < len(steps):
            return steps[idx + 1]
        return WizardStep.COMPLETE

    def _build_status(
        self,
        ws: WizardSession,
        user_id: uuid.UUID,
    ) -> WizardStatusResponse:
        account = self._account_repo.get_by_user(user_id)
        phones = self._phone_repo.get_by_user(user_id)
        return WizardStatusResponse(
            session_id=str(ws.id),
            path=ws.path,
            current_step=ws.current_step,
            phone_id=str(ws.phone_id) if ws.phone_id else None,
            step_data=ws.step_data or {},
            account_connected=account is not None,
            existing_phones=[p.did for p in phones if p.status == PhoneStatus.ACTIVE],
        )

    def _auto_advance(
        self,
        ws: WizardSession,
        user_id: uuid.UUID,
    ) -> WizardSession:
        """Skip steps that are already complete."""
        steps = get_steps(ws.path)
        idx = steps.index(ws.current_step)

        # Check if the current step can be auto-advanced
        if ws.current_step == WizardStep.ACCOUNT_CONNECTION:
            account = self._account_repo.get_by_user(user_id)
            if account is not None:
                ws = self._wizard_repo.advance_step(
                    ws.id,
                    WizardStep.ACCOUNT_CONNECTION,
                    step_data={
                        "completed_at": datetime.now(UTC).isoformat(),
                        "auto_advanced": True,
                    },
                )
                # Move to the next step
                if idx + 1 < len(steps):
                    ws = self._wizard_repo.set_current_step(ws.id, steps[idx + 1])
                return self._auto_advance(ws, user_id)

        return ws

    # --- Wizard lifecycle ---

    async def start_wizard(
        self,
        user_id: uuid.UUID,
        path: WizardPath,
    ) -> WizardStatusResponse:
        existing = self._wizard_repo.get_active_session(user_id)
        if existing is not None:
            return self._build_status(existing, user_id)

        ws = self._wizard_repo.create_session(user_id, path)
        ws = self._auto_advance(ws, user_id)
        self._session.commit()
        return self._build_status(ws, user_id)

    async def get_status(self, user_id: uuid.UUID) -> WizardStatusResponse:
        ws = self._get_active_session(user_id)
        return self._build_status(ws, user_id)

    async def restart_wizard(
        self,
        user_id: uuid.UUID,
        path: WizardPath,
    ) -> WizardStatusResponse:
        existing = self._wizard_repo.get_active_session(user_id)
        if existing is not None:
            self._wizard_repo.deactivate_session(existing.id)

        ws = self._wizard_repo.create_session(user_id, path)
        ws = self._auto_advance(ws, user_id)
        self._session.commit()
        return self._build_status(ws, user_id)

    # --- Step 2: Account Connection ---

    async def get_server_ip(self) -> dict:
        client = VoipMsClient()
        try:
            result = await client.get_ip()
            return {"ip": result.ip}
        finally:
            await client.close()

    async def connect_account(
        self,
        user_id: uuid.UUID,
        api_username: str,
        api_password: str,
    ) -> AccountConnectionResponse:
        ws = self._get_active_session(user_id)

        # Validate credentials by calling getBalance
        client = VoipMsClient(api_username, api_password)
        try:
            balance_resp = await client.get_balance()
            ip_resp = await client.get_ip()
        finally:
            await client.close()

        balance = balance_resp.balance.get("current_balance", "0.00")

        # Store encrypted credentials
        encrypted = encrypt(api_password)
        existing = self._account_repo.get_by_user(user_id)
        if existing is not None:
            self._account_repo.update_credentials(user_id, api_username, encrypted)
        else:
            self._account_repo.create(user_id, api_username, encrypted)

        # Advance wizard
        self._wizard_repo.set_current_step(ws.id, WizardStep.ACCOUNT_CONNECTION)
        self._wizard_repo.advance_step(
            ws.id,
            WizardStep.ACCOUNT_CONNECTION,
            step_data={
                "completed_at": datetime.now(UTC).isoformat(),
                "balance": balance,
            },
        )
        next_step = self._next_step(ws)
        self._wizard_repo.set_current_step(ws.id, next_step)
        self._session.commit()

        low_balance = float(balance) < float(MIN_BALANCE_ESTIMATE)
        return AccountConnectionResponse(
            connected=True,
            balance=balance,
            low_balance_warning=low_balance,
            server_ip=ip_resp.ip,
        )

    # --- Step 3: Hardware Guide ---

    async def mark_step_complete(
        self,
        user_id: uuid.UUID,
        step: WizardStep,
    ) -> WizardStatusResponse:
        ws = self._get_active_session(user_id)
        self._wizard_repo.advance_step(
            ws.id,
            step,
            step_data={"completed_at": datetime.now(UTC).isoformat()},
        )
        next_step = self._next_step(ws)
        ws = self._wizard_repo.set_current_step(ws.id, next_step)
        ws = self._auto_advance(ws, user_id)
        self._session.commit()
        return self._build_status(ws, user_id)

    # --- Step 4: DID Purchase ---

    async def get_locations(
        self, user_id: uuid.UUID, country: str
    ) -> LocationsResponse:
        client = self._get_client(user_id)
        if country == "US":
            raw = await client.get_states()
        else:
            raw = await client.get_provinces()

        locations = self._provisioning_repo.to_locations(raw)
        return LocationsResponse(country=country, locations=locations)

    async def get_rate_centers(
        self,
        user_id: uuid.UUID,
        country: str,
        location: str,
    ) -> RateCentersResponse:
        client = self._get_client(user_id)
        if country == "US":
            raw = await client.get_rate_centers_usa(location)
        else:
            raw = await client.get_rate_centers_can(location)

        rate_centers = self._provisioning_repo.to_rate_centers(raw)
        return RateCentersResponse(rate_centers=rate_centers)

    async def get_available_numbers(
        self,
        user_id: uuid.UUID,
        country: str,
        location: str,
        rate_center: str,
    ) -> AvailableNumbersResponse:
        client = self._get_client(user_id)
        if country == "US":
            raw = await client.get_dids_usa(location, ratecenter=rate_center)
        else:
            raw = await client.get_dids_can(location, ratecenter=rate_center)

        numbers_raw = self._provisioning_repo.to_available_numbers(raw)
        numbers = [AvailableNumber(**n) for n in numbers_raw]
        return AvailableNumbersResponse(numbers=numbers, total=len(numbers))

    async def purchase_number(
        self,
        user_id: uuid.UUID,
        did: str,
        billing_type: BillingType,
        friendly_name: str = "",
    ) -> PurchaseNumberResponse:
        ws = self._get_active_session(user_id)
        client = self._get_client(user_id)

        # Check balance
        balance_resp = await client.get_balance()
        balance = balance_resp.balance.get("current_balance", "0.00")
        if float(balance) < 1.00:
            raise InsufficientBalanceError(balance, "1.00")

        # Order DID
        bt_code = 1 if billing_type == BillingType.PER_MINUTE else 2
        try:
            await client.order_did(
                did=did,
                routing="none:",
                pop="",
                dialtime=60,
                cnam=0,
                billing_type=bt_code,
            )
        except VoipMsError as exc:
            if "not_available" in exc.status:
                raise DIDNotAvailableError() from exc
            raise

        # Create phone record
        phone = self._phone_repo.create(
            user_id=user_id,
            did=did,
            billing_type=billing_type,
            friendly_name=friendly_name,
        )
        self._wizard_repo.update_phone_id(ws.id, phone.id)

        # Determine monthly cost
        monthly_cost = "0.85"  # default per-minute

        self._wizard_repo.advance_step(
            ws.id,
            WizardStep.DID_PURCHASE,
            step_data={
                "completed_at": datetime.now(UTC).isoformat(),
                "did": did,
                "monthly_cost": monthly_cost,
                "billing_type": billing_type.value,
            },
        )
        next_step = self._next_step(ws)
        self._wizard_repo.set_current_step(ws.id, next_step)
        self._session.commit()

        return PurchaseNumberResponse(
            did=did,
            display_number=format_phone_number(did),
            monthly_cost=monthly_cost,
            billing_type=billing_type,
            phone_id=str(phone.id),
        )

    # --- Step 5: Sub-Account ---

    async def get_servers(self, user_id: uuid.UUID) -> ServersResponse:
        client = self._get_client(user_id)
        raw = await client.get_servers_info()
        servers_raw = self._provisioning_repo.to_server_options(raw)
        servers = [ServerOption(**s) for s in servers_raw]

        default = next(
            (s.hostname for s in servers if s.recommended),
            servers[0].hostname if servers else "",
        )
        return ServersResponse(servers=servers, default_server=default)

    async def create_sub_account(
        self,
        user_id: uuid.UUID,
        username: str | None = None,
        pop_server: str | None = None,
    ) -> SubAccountResponse:
        ws = self._get_active_session(user_id)
        phone = self._get_phone(ws)
        client = self._get_client(user_id)

        # Generate username if not provided
        if not username:
            safe_name = phone.friendly_name.lower().replace(" ", "-").replace("_", "-")
            username = safe_name or f"phone-{secrets.randbelow(9999):04d}"

        # Get POP server
        if not pop_server:
            servers_resp = await self.get_servers(user_id)
            pop_server = servers_resp.default_server

        password = _generate_password()

        result = await client.create_sub_account(
            username=username,
            protocol="3",
            auth_type="1",
            password=password,
            device_type="1",
            lock_international="1",
            international_route="1",
            music_on_hold="default",
            allowed_codecs="ulaw;g729",
            dtmf_mode="auto",
            nat="route",
            canada_routing="1",
        )

        # Route DID to sub-account
        try:
            await client.set_did_routing(
                did=phone.did,
                routing=f"account:{result.account}",
            )
        except VoipMsError:
            logger.warning(
                "DID routing failed for %s after sub-account creation",
                phone.did,
                exc_info=True,
            )
            # Store what we have — routing can be retried
            self._phone_repo.update(
                phone.id,
                sub_account_id=result.id,
                sub_account_name=result.account,
                encrypted_sub_account_password=encrypt(password),
                pop_server=pop_server,
            )
            self._session.commit()
            raise

        # Update phone record
        self._phone_repo.update(
            phone.id,
            sub_account_id=result.id,
            sub_account_name=result.account,
            encrypted_sub_account_password=encrypt(password),
            pop_server=pop_server,
        )

        self._wizard_repo.advance_step(
            ws.id,
            WizardStep.SUB_ACCOUNT,
            step_data={
                "completed_at": datetime.now(UTC).isoformat(),
                "sub_account_name": result.account,
                "pop_server": pop_server,
            },
        )
        next_step = self._next_step(ws)
        self._wizard_repo.set_current_step(ws.id, next_step)
        self._session.commit()

        return SubAccountResponse(
            sub_account_name=result.account,
            sip_username=result.account,
            sip_password=password,
            pop_server=pop_server,
        )

    # --- Step 6: ATA Config ---

    async def get_ata_config(self, user_id: uuid.UUID) -> ATAConfigResponse:
        ws = self._get_active_session(user_id)
        phone = self._get_phone(ws)

        password = decrypt(phone.encrypted_sub_account_password)

        return ATAConfigResponse(
            primary_sip_server=phone.pop_server,
            sip_user_id=phone.sub_account_name,
            authenticate_id=phone.sub_account_name,
            authenticate_password=password,
            nat_traversal="Keep-Alive",
            stun_server="stun.voip.ms",
            use_random_sip_port=True,
            use_random_rtp_port=True,
        )

    # --- Step 7: E911 ---

    async def configure_e911(
        self,
        user_id: uuid.UUID,
        address: dict,
    ) -> E911ConfigResponse:
        ws = self._get_active_session(user_id)
        phone = self._get_phone(ws)
        client = self._get_client(user_id)

        # Validate then provision
        await client.e911_validate(did=phone.did, **address)
        await client.e911_provision(did=phone.did, **address)

        self._phone_repo.update(phone.id, e911_configured=True)
        self._wizard_repo.advance_step(
            ws.id,
            WizardStep.E911_SETUP,
            step_data={"completed_at": datetime.now(UTC).isoformat()},
        )
        next_step = self._next_step(ws)
        self._wizard_repo.set_current_step(ws.id, next_step)
        self._session.commit()

        summary = (
            f"{address.get('street_number', '')} "
            f"{address.get('street_name', '')}, "
            f"{address.get('city', '')}, "
            f"{address.get('state', '')} "
            f"{address.get('zip', '')}"
        )
        return E911ConfigResponse(
            configured=True,
            did=phone.did,
            address_summary=summary,
        )

    async def skip_e911(self, user_id: uuid.UUID) -> WizardStatusResponse:
        ws = self._get_active_session(user_id)
        self._wizard_repo.advance_step(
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
        return self._build_status(ws, user_id)

    # --- Step 8: Test Call ---

    async def get_registration_status(
        self, user_id: uuid.UUID
    ) -> RegistrationStatusResponse:
        ws = self._get_active_session(user_id)
        phone = self._get_phone(ws)
        client = self._get_client(user_id)

        raw = await client.get_registration_status(phone.sub_account_name)
        result = self._provisioning_repo.to_registration_status(raw)
        return RegistrationStatusResponse(**result)

    # --- Complete ---

    async def complete_wizard(self, user_id: uuid.UUID) -> WizardCompleteResponse:
        ws = self._get_active_session(user_id)
        phone = self._get_phone(ws)

        # Transition phone to active
        self._phone_repo.update(phone.id, status=PhoneStatus.ACTIVE)
        self._wizard_repo.deactivate_session(ws.id)
        self._session.commit()

        # Re-read updated phone
        phone = self._phone_repo.get_by_id(phone.id)

        return WizardCompleteResponse(
            phone_id=str(phone.id),
            did=phone.did,
            display_number=format_phone_number(phone.did),
            friendly_name=phone.friendly_name,
            pop_server=phone.pop_server,
            e911_configured=phone.e911_configured,
            status=phone.status,
        )
