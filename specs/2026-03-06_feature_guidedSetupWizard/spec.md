# Specification: Guided Setup Wizard

## Overview

A multi-step wizard that guides a non-technical parent through setting up a VoIP-based home phone for their child. The wizard automates VoIP.ms provisioning (sub-account, DID purchase, routing, E911) via API, provides inline hardware assembly guidance, and validates the setup with a test call.

Self-hosted (open source) only for MVP. The user is responsible for creating and funding their own VoIP.ms account. HowdyBox automates everything from there.

Two wizard paths:
- **Full**: All steps (starting from scratch)
- **Has hardware**: Skips hardware guide (user already has ATA connected, or is adding another phone)

---

## Data Models

### Enums

```python
# app/models/wizard.py

from enum import StrEnum


class WizardPath(StrEnum):
    FULL = "full"
    HAS_HARDWARE = "has_hardware"


class WizardStep(StrEnum):
    WELCOME = "welcome"
    ACCOUNT_CONNECTION = "account_connection"
    HARDWARE_GUIDE = "hardware_guide"
    DID_PURCHASE = "did_purchase"
    SUB_ACCOUNT = "sub_account"
    ATA_CONFIG = "ata_config"
    E911_SETUP = "e911_setup"
    TEST_CALL = "test_call"
    COMPLETE = "complete"


class PhoneStatus(StrEnum):
    PROVISIONING = "provisioning"  # Wizard in progress
    ACTIVE = "active"              # Setup complete, phone operational
    ERROR = "error"                # Setup failed, needs attention


class BillingType(StrEnum):
    PER_MINUTE = "per_minute"
    FLAT = "flat"
```

### Database Models (SQLModel)

```python
# app/models/wizard.py

import uuid
from datetime import datetime

from sqlmodel import Column, Field, SQLModel
from sqlalchemy import JSON


class VoipmsAccount(SQLModel, table=True):
    """VoIP.ms API credentials for a user. One per user."""

    __tablename__ = "voipms_account"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(index=True, unique=True)
    api_username: str  # VoIP.ms login email
    encrypted_api_password: str  # Fernet-encrypted API password
    voipms_account_id: str = Field(default="")  # e.g., "123456" — discovered from sub-account names
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class Phone(SQLModel, table=True):
    """A configured phone line — one DID + one sub-account.

    User → Phone is 1:many. Each wizard run creates one Phone record.
    All queries filter by user_id (multi-tenant ready).
    """

    __tablename__ = "phone"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(index=True)
    did: str = Field(index=True)  # Phone number, digits only
    friendly_name: str = Field(default="")  # e.g., "Kitchen Rotary"
    sub_account_id: str  # VoIP.ms sub-account numeric ID
    sub_account_name: str  # e.g., "123456_kids-phone"
    encrypted_sub_account_password: str  # Fernet-encrypted
    pop_server: str  # e.g., "denver.voip.ms"
    billing_type: BillingType
    status: PhoneStatus = Field(default=PhoneStatus.PROVISIONING)
    e911_configured: bool = Field(default=False)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class WizardSession(SQLModel, table=True):
    """Tracks wizard progress. One active session per user at a time."""

    __tablename__ = "wizard_session"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(index=True)
    path: WizardPath
    current_step: WizardStep = Field(default=WizardStep.WELCOME)
    phone_id: uuid.UUID | None = Field(default=None)  # Set once DID is purchased
    step_data: dict = Field(default_factory=dict, sa_column=Column(JSON))
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
```

**Constraints:**
- `voipms_account.user_id` is unique — one VoIP.ms account per user
- `phone.did` is indexed but not unique globally — different users could theoretically have the same DID in multi-tenant (shouldn't happen, but the constraint is per-user)
- `wizard_session` uses `is_active` flag — only one active session per user. Completed/abandoned sessions are soft-deactivated.

**`step_data` JSON structure** — stores per-step completion data:

```python
# Example step_data after completing through sub-account creation
{
    "account_connection": {
        "completed_at": "2026-03-06T14:30:00",
        "balance": "45.23"
    },
    "hardware_guide": {
        "completed_at": "2026-03-06T14:35:00"
    },
    "did_purchase": {
        "completed_at": "2026-03-06T14:40:00",
        "did": "5551234567",
        "monthly_cost": "0.85",
        "billing_type": "per_minute"
    },
    "sub_account": {
        "completed_at": "2026-03-06T14:42:00",
        "sub_account_name": "123456_kids-phone",
        "pop_server": "denver.voip.ms"
    }
}
```

### Credential Encryption

```python
# app/core/encryption.py

from cryptography.fernet import Fernet
from app.core.config import settings


def encrypt(plaintext: str) -> str:
    """Encrypt a string using Fernet symmetric encryption."""
    f = Fernet(settings.encryption_key.encode())
    return f.encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    """Decrypt a Fernet-encrypted string."""
    f = Fernet(settings.encryption_key.encode())
    return f.decrypt(ciphertext.encode()).decode()
```

- `ENCRYPTION_KEY` env var — a Fernet key generated via `Fernet.generate_key()`
- Used for `VoipmsAccount.encrypted_api_password` and `Phone.encrypted_sub_account_password`
- Never logged, never in API responses

---

## Raw API Response Models (Client Layer)

```python
# app/models/voipms_wizard.py

from pydantic import BaseModel


# --- Account/Auth ---

class VoipMsIPResponse(BaseModel):
    status: str
    ip: str


class VoipMsBalanceInfo(BaseModel):
    current_balance: str  # String, not float (money convention)
    spent_total: str
    calls_total: int
    time_total: str
    spent_today: str
    calls_today: int
    time_today: str


class VoipMsBalanceResponse(BaseModel):
    status: str
    balance: VoipMsBalanceInfo


# --- Server Info ---

class VoipMsServerInfo(BaseModel):
    server_name: str
    server_shortname: str
    server_hostname: str
    server_ip: str
    server_country: str
    server_pop: str
    server_recommended: str  # "yes"/"no" from API


class VoipMsServersInfoResponse(BaseModel):
    status: str
    servers: list[VoipMsServerInfo]


# --- Locations (States/Provinces/Rate Centers) ---

class VoipMsState(BaseModel):
    value: str  # e.g., "CO"
    description: str  # e.g., "Colorado"


class VoipMsStatesResponse(BaseModel):
    status: str
    states: list[VoipMsState]


class VoipMsProvince(BaseModel):
    value: str
    description: str


class VoipMsProvincesResponse(BaseModel):
    status: str
    provinces: list[VoipMsProvince]


class VoipMsRateCenter(BaseModel):
    value: str  # Rate center name
    description: str


class VoipMsRateCentersResponse(BaseModel):
    status: str
    ratecenters: list[VoipMsRateCenter]


# --- Available DIDs ---

class VoipMsAvailableDID(BaseModel):
    did: str  # e.g., "5551234567"
    ratecenter: str
    province: str | None = None
    state: str | None = None
    perminute_monthly: str  # Money as string
    perminute_minute: str
    perminute_setup: str
    flat_monthly: str
    flat_minute: str
    flat_setup: str
    sms: str  # "yes"/"no"


class VoipMsDIDsResponse(BaseModel):
    status: str
    dids: list[VoipMsAvailableDID]


# --- DID Ordering ---

class VoipMsOrderDIDResponse(BaseModel):
    status: str
    did: str
    order_id: str | None = None


# --- Sub-Account ---

class VoipMsCreateSubAccountResponse(BaseModel):
    status: str
    id: str  # Sub-account numeric ID
    account: str  # e.g., "123456_kids-phone"


class VoipMsRegistrationInfo(BaseModel):
    server_name: str
    server_shortname: str
    server_hostname: str
    server_ip: str
    register_ip: str
    register_port: str
    register_next: str


class VoipMsRegistrationStatusResponse(BaseModel):
    status: str
    registered: str  # "yes"/"no"
    registrations: list[VoipMsRegistrationInfo]


# --- E911 (parameters TBD — see E911 section) ---

class VoipMsE911ValidateResponse(BaseModel):
    status: str
    # Additional fields TBD pending API testing


class VoipMsE911ProvisionResponse(BaseModel):
    status: str
    # Additional fields TBD pending API testing


class VoipMsE911InfoResponse(BaseModel):
    status: str
    # Additional fields TBD pending API testing
```

**Money values** are all strings per type-flow standard. No floats.

---

## Domain Models (API Response Schemas)

```python
# app/models/wizard.py (continued — response schemas)

from pydantic import BaseModel


class ServerOption(BaseModel):
    """A VoIP.ms POP server option for the user to choose from."""
    hostname: str  # e.g., "denver.voip.ms"
    name: str  # e.g., "Denver, CO"
    country: str
    recommended: bool


class AvailableNumber(BaseModel):
    """A phone number available for purchase."""
    did: str  # Digits only
    display_number: str  # Formatted: "+1 (555) 123-4567"
    rate_center: str
    per_minute_monthly: str  # Money as string
    per_minute_rate: str
    flat_monthly: str
    flat_rate: str
    setup_fee: str
    sms_capable: bool


class WizardStatusResponse(BaseModel):
    """Current wizard state."""
    session_id: str
    path: WizardPath
    current_step: WizardStep
    phone_id: str | None = None
    step_data: dict
    account_connected: bool
    existing_phones: list[str]  # DIDs of phones already set up


class AccountConnectionResponse(BaseModel):
    """Result of connecting VoIP.ms account."""
    connected: bool
    balance: str  # Current balance as string
    low_balance_warning: bool  # True if balance < estimated setup cost (~$5)
    server_ip: str  # Our server's IP for whitelisting reference


class LocationsResponse(BaseModel):
    """States or provinces for DID selection."""
    country: str  # "US" or "CA"
    locations: list[dict]  # [{value: "CO", label: "Colorado"}, ...]


class RateCentersResponse(BaseModel):
    """Rate centers for a state/province."""
    rate_centers: list[dict]  # [{value: "DENVER", label: "Denver"}, ...]


class AvailableNumbersResponse(BaseModel):
    """Available DIDs for a rate center."""
    numbers: list[AvailableNumber]
    total: int


class PurchaseNumberResponse(BaseModel):
    """Result of purchasing a DID."""
    did: str
    display_number: str
    monthly_cost: str
    billing_type: BillingType
    phone_id: str  # UUID of created Phone record


class SubAccountResponse(BaseModel):
    """Result of sub-account creation."""
    sub_account_name: str  # e.g., "123456_kids-phone"
    sip_username: str  # Same as sub_account_name
    sip_password: str  # Plaintext — displayed once to user for ATA config
    pop_server: str  # e.g., "denver.voip.ms"


class ATAConfigResponse(BaseModel):
    """Pre-populated ATA configuration values."""
    primary_sip_server: str  # e.g., "denver.voip.ms"
    sip_user_id: str  # e.g., "123456_kids-phone"
    authenticate_id: str  # Same as sip_user_id
    authenticate_password: str  # Plaintext (decrypted for display)
    nat_traversal: str  # "Keep-Alive"
    stun_server: str  # "stun.voip.ms"
    use_random_sip_port: bool  # True
    use_random_rtp_port: bool  # True


class E911ConfigResponse(BaseModel):
    """Result of E911 configuration."""
    configured: bool
    did: str
    address_summary: str  # e.g., "123 Main St, Denver, CO 80202"


class RegistrationStatusResponse(BaseModel):
    """ATA registration check result."""
    registered: bool
    server: str | None = None  # Which POP server the ATA is registered to
    register_ip: str | None = None  # ATA's public IP


class WizardCompleteResponse(BaseModel):
    """Wizard completion summary."""
    phone_id: str
    did: str
    display_number: str
    friendly_name: str
    pop_server: str
    e911_configured: bool
    status: PhoneStatus
```

---

## API Interface

All endpoints under `/api/v1/wizard/`. Wizard is a transient workflow, not a phone sub-resource.

### Wizard Lifecycle

#### `POST /api/v1/wizard/start`

Starts a new wizard session or returns the active one.

**Request Body:**

```json
{
  "path": "full"
}
```

- `path`: `"full"` or `"has_hardware"`
- If an active session already exists, returns it (ignores `path` — user must explicitly restart to change path).

**Response:** `WizardStatusResponse` (200 OK)

```json
{
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "path": "full",
  "current_step": "welcome",
  "phone_id": null,
  "step_data": {},
  "account_connected": false,
  "existing_phones": []
}
```

If VoIP.ms account is already connected (returning user adding another phone):
- `account_connected` is `true`
- `existing_phones` lists DIDs of previously set up phones
- `current_step` auto-advances past `account_connection`

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400 | Invalid path value | `{"detail": "Path must be 'full' or 'has_hardware'"}` |

#### `GET /api/v1/wizard/status`

Returns current wizard state.

**Response:** `WizardStatusResponse` (200 OK)

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 404 | No active wizard session | `{"detail": "No active setup wizard. Start one at POST /api/v1/wizard/start"}` |

#### `POST /api/v1/wizard/restart`

Deactivates current session and starts fresh.

**Request Body:**

```json
{
  "path": "full"
}
```

**Response:** `WizardStatusResponse` (200 OK) — new session

#### `POST /api/v1/wizard/complete`

Marks the wizard as complete. Transitions Phone status to `ACTIVE`.

**Response:** `WizardCompleteResponse` (200 OK)

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400 | Wizard not on test_call step | `{"detail": "Wizard must reach the test call step before completing"}` |
| 404 | No active session | `{"detail": "No active setup wizard"}` |

---

### Step 2: Account Connection

#### `GET /api/v1/wizard/server-ip`

Returns the IP address HowdyBox is connecting from (for VoIP.ms IP whitelisting).

**Response:** (200 OK)

```json
{
  "ip": "174.132.203.114"
}
```

Calls VoIP.ms `getIP` — this endpoint works without IP whitelisting, so it can be called even before credentials are validated.

#### `POST /api/v1/wizard/connect-account`

Validates VoIP.ms API credentials and stores them.

**Request Body:**

```json
{
  "api_username": "user@example.com",
  "api_password": "MyApiPass1"
}
```

**Logic:**
1. Call `getBalance` with provided credentials
2. On success: encrypt password with Fernet, store in `voipms_account` table
3. Check balance against estimated setup cost (~$5: DID $0.85 setup + E911 $1.50 setup + buffer)
4. Advance wizard to next step

**Response:** `AccountConnectionResponse` (200 OK)

```json
{
  "connected": true,
  "balance": "45.23",
  "low_balance_warning": false,
  "server_ip": "174.132.203.114"
}
```

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400 | Missing username or password | `{"detail": "VoIP.ms email and API password are required"}` |
| 401 | VoIP.ms returns `invalid_credentials` | `{"detail": "Invalid credentials. Check your VoIP.ms API password (this is separate from your portal login password). Set it at Main Menu > SOAP & REST/JSON API in the VoIP.ms portal."}` |
| 502 | VoIP.ms returns `ip_not_enabled` | `{"detail": "Your server's IP address is not whitelisted in VoIP.ms. Add this IP to your API whitelist: {server_ip}"}` |
| 502 | VoIP.ms unreachable/timeout | `{"detail": "Unable to reach VoIP.ms. Please try again in a moment."}` |

---

### Step 3: Hardware Guide

#### `POST /api/v1/wizard/hardware-complete`

Marks the hardware guide step as done. No validation — we trust the user.

**Response:** `WizardStatusResponse` (200 OK) — step advanced

---

### Step 4: DID Purchase

#### `GET /api/v1/wizard/locations?country={US|CA}`

Returns states (US) or provinces (CA) for DID selection.

**Query Parameters:**

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `country` | string | Yes | `"US"` or `"CA"` |

**Response:** `LocationsResponse` (200 OK)

```json
{
  "country": "US",
  "locations": [
    {"value": "CO", "label": "Colorado"},
    {"value": "CA", "label": "California"}
  ]
}
```

**VoIP.ms API calls:** `getStates` or `getProvinces`

#### `GET /api/v1/wizard/rate-centers?country={US|CA}&location={state/province}`

Returns rate centers for a state or province.

**Query Parameters:**

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `country` | string | Yes | `"US"` or `"CA"` |
| `location` | string | Yes | State code (e.g., `"CO"`) or province code |

**Response:** `RateCentersResponse` (200 OK)

**VoIP.ms API calls:** `getRateCentersUSA` or `getRateCentersCAN`

#### `GET /api/v1/wizard/available-numbers?country={US|CA}&location={code}&rate_center={name}`

Returns available DIDs for a rate center.

**Query Parameters:**

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `country` | string | Yes | `"US"` or `"CA"` |
| `location` | string | Yes | State/province code |
| `rate_center` | string | Yes | Rate center name |

**Response:** `AvailableNumbersResponse` (200 OK)

```json
{
  "numbers": [
    {
      "did": "3035551234",
      "display_number": "+1 (303) 555-1234",
      "rate_center": "DENVER",
      "per_minute_monthly": "0.85",
      "per_minute_rate": "0.009",
      "flat_monthly": "4.25",
      "flat_rate": "0.00",
      "setup_fee": "0.00",
      "sms_capable": true
    }
  ],
  "total": 15
}
```

**VoIP.ms API calls:** `getDIDsUSA` or `getDIDsCAN`

**Error Responses (shared across location/rate-center/number endpoints):**

| Status | Condition | Body |
|--------|-----------|------|
| 400 | Invalid country | `{"detail": "Country must be 'US' or 'CA'"}` |
| 400 | Missing required param | `{"detail": "Location is required"}` |
| 502 | VoIP.ms error | `{"detail": "Unable to fetch available numbers. Please try again."}` |

#### `POST /api/v1/wizard/purchase-number`

Orders a DID and creates the Phone record.

**Request Body:**

```json
{
  "did": "3035551234",
  "billing_type": "per_minute",
  "friendly_name": "Kitchen Rotary"
}
```

- `friendly_name` is optional, defaults to empty string

**Logic:**
1. Check current balance via `getBalance` — verify sufficient funds
2. Call `orderDID` with:
   - `did`: selected number
   - `routing`: `none:` (routing set in next step)
   - `pop`: auto-selected POP server (nearest recommended)
   - `dialtime`: `60`
   - `cnam`: `0` (no CNAM for kid's phone)
   - `billing_type`: `1` (per minute) or `2` (flat)
   - `test`: omitted (real order)
3. On success: create `Phone` record (status=PROVISIONING), update `WizardSession.phone_id`
4. Store step completion data

**Response:** `PurchaseNumberResponse` (200 OK)

```json
{
  "did": "3035551234",
  "display_number": "+1 (303) 555-1234",
  "monthly_cost": "0.85",
  "billing_type": "per_minute",
  "phone_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400 | Missing DID or billing_type | `{"detail": "Phone number and billing type are required"}` |
| 402 | Insufficient VoIP.ms balance | `{"detail": "Insufficient balance. Your balance is $X.XX. You need at least $Y.YY. Add funds at the VoIP.ms portal.", "balance": "X.XX", "required": "Y.YY", "portal_url": "https://voip.ms/m/funds.php"}` |
| 409 | DID no longer available | `{"detail": "That number is no longer available. Please select a different number."}` |
| 502 | VoIP.ms order failed | `{"detail": "Unable to purchase this number. Please try again."}` |

---

### Step 5: Sub-Account Creation

#### `GET /api/v1/wizard/servers`

Returns available POP servers with a recommended default.

**Response:** (200 OK)

```json
{
  "servers": [
    {"hostname": "denver.voip.ms", "name": "Denver, CO", "country": "US", "recommended": true},
    {"hostname": "chicago.voip.ms", "name": "Chicago, IL", "country": "US", "recommended": false}
  ],
  "default_server": "denver.voip.ms"
}
```

**VoIP.ms API calls:** `getServersInfo` — `server_recommended: "yes"` maps to `recommended: true`

#### `POST /api/v1/wizard/create-sub-account`

Creates a VoIP.ms sub-account and routes the DID to it.

**Request Body:**

```json
{
  "username": "kids-phone",
  "pop_server": "denver.voip.ms"
}
```

- `username` is optional. If omitted, auto-generate from `friendly_name` or use `"phone-{n}"`.
- `pop_server` is optional. If omitted, use the recommended server from `getServersInfo`.

**Logic:**
1. Generate a strong random password (20 chars, alphanumeric + safe symbols)
2. Call `createSubAccount` with:
   - `username`: provided or auto-generated
   - `protocol`: `3` (SIP — from `getProtocols`)
   - `auth_type`: `1` (password — from `getAuthTypes`)
   - `password`: generated password
   - `device_type`: `1` (ATA/IP Phone — from `getDeviceTypes`)
   - `allowed_codecs`: `ulaw;g729`
   - `dtmf_mode`: `auto` (RFC2833 — from `getDTMFModes`)
   - `nat`: `route` (from `getNAT`)
   - `lock_international`: `1` (locked — kid's phone)
   - `music_on_hold`: `default` (from `getMusicOnHold`)
   - `international_route`: `1` (value route)
   - `canada_routing`: `1` (value route)
3. On success: call `setDIDRouting` with `routing=account:{sub_account_name}`
4. Update `Phone` record with sub-account details, encrypt and store password
5. Update `Phone.pop_server`

**Response:** `SubAccountResponse` (200 OK)

```json
{
  "sub_account_name": "123456_kids-phone",
  "sip_username": "123456_kids-phone",
  "sip_password": "xK9#mP2$wQ7nR4vL8jT6",
  "pop_server": "denver.voip.ms"
}
```

**Note:** `sip_password` is returned in plaintext here — the user needs it for ATA configuration. It is also stored encrypted in the `Phone` record for the ATA config display step. The frontend should show a copy button and warn that this is the only time the password is displayed in full.

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 409 | Username already exists | `{"detail": "That username is already taken. Please choose a different name."}` |
| 502 | Sub-account created but routing failed | `{"detail": "Your phone account was created but we couldn't route your number to it. Retrying...", "partial": true, "sub_account_created": true}` |
| 502 | VoIP.ms error | `{"detail": "Unable to create phone account. Please try again."}` |

**Partial failure handling:** If `createSubAccount` succeeds but `setDIDRouting` fails, the service stores the sub-account details and returns a 502 with `partial: true`. The frontend retries routing only (not sub-account creation). On wizard resume, the service detects the existing sub-account and skips creation.

---

### Step 6: ATA Configuration

#### `GET /api/v1/wizard/ata-config`

Returns pre-populated HT801 configuration values.

**Response:** `ATAConfigResponse` (200 OK)

```json
{
  "primary_sip_server": "denver.voip.ms",
  "sip_user_id": "123456_kids-phone",
  "authenticate_id": "123456_kids-phone",
  "authenticate_password": "xK9#mP2$wQ7nR4vL8jT6",
  "nat_traversal": "Keep-Alive",
  "stun_server": "stun.voip.ms",
  "use_random_sip_port": true,
  "use_random_rtp_port": true
}
```

- Password is decrypted from `Phone.encrypted_sub_account_password` for display
- All other values derived from stored Phone and WizardSession data

#### `POST /api/v1/wizard/ata-complete`

Marks ATA configuration step as done.

**Response:** `WizardStatusResponse` (200 OK)

---

### Step 7: E911 Configuration

#### `POST /api/v1/wizard/configure-e911`

Validates and provisions E911 for the DID.

**Request Body:**

```json
{
  "street_number": "123",
  "street_name": "Main St",
  "city": "Denver",
  "state": "CO",
  "zip": "80202"
}
```

**Logic:**
1. Call `e911Validate` with address fields to validate the address
2. On validation success: call `e911Provision` to subscribe the DID to E911
3. On provision success: update `Phone.e911_configured = True`
4. If validation fails: return address suggestions if VoIP.ms provides them, otherwise return descriptive error

**VoIP.ms API calls:** `e911Validate`, `e911Provision`

**Response:** `E911ConfigResponse` (200 OK)

```json
{
  "configured": true,
  "did": "3035551234",
  "address_summary": "123 Main St, Denver, CO 80202"
}
```

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400 | Missing required address fields | `{"detail": "All address fields are required"}` |
| 422 | Address validation failed | `{"detail": "We couldn't validate this address. Make sure it matches your physical location exactly — no P.O. boxes. Try including apartment/unit number if applicable."}` |
| 402 | Insufficient balance for E911 | `{"detail": "Insufficient balance for E911 setup ($1.50). Add funds at the VoIP.ms portal.", "portal_url": "https://voip.ms/m/funds.php"}` |
| 502 | VoIP.ms E911 error | `{"detail": "Unable to configure emergency services. Please try again."}` |

**E911 skip (with warning):**

#### `POST /api/v1/wizard/skip-e911`

Allows the user to skip E911 with explicit acknowledgment.

**Request Body:**

```json
{
  "acknowledged": true
}
```

- `acknowledged` must be `true` — the frontend presents a stern warning before allowing this.
- `Phone.e911_configured` remains `false`.

**Response:** `WizardStatusResponse` (200 OK) — advances to test call

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400 | `acknowledged` is false or missing | `{"detail": "You must acknowledge the safety warning to skip E911 configuration"}` |

---

### Step 8: Test Call & Verification

#### `GET /api/v1/wizard/registration-status`

Checks if the ATA is registered with VoIP.ms.

**Response:** `RegistrationStatusResponse` (200 OK)

```json
{
  "registered": true,
  "server": "denver.voip.ms",
  "register_ip": "98.51.100.42"
}
```

**VoIP.ms API calls:** `getRegistrationStatus`

**Note:** The ATA may take 30-60 seconds to register after reboot. The frontend polls this endpoint with a 5-second interval and shows "Waiting for your phone to connect..." until registered.

---

## Backend Implementation Details

### Client Layer (`app/clients/voipms.py`)

New methods added to the existing `VoipMsClient`:

```python
# Account/Auth
async def get_ip(self) -> VoipMsIPResponse: ...
async def get_balance(self, advanced: bool = True) -> VoipMsBalanceResponse: ...

# Server Info
async def get_servers_info(self) -> VoipMsServersInfoResponse: ...

# DID Location Browsing
async def get_states(self) -> VoipMsStatesResponse: ...
async def get_provinces(self) -> VoipMsProvincesResponse: ...
async def get_rate_centers_usa(self, state: str) -> VoipMsRateCentersResponse: ...
async def get_rate_centers_can(self, province: str) -> VoipMsRateCentersResponse: ...
async def get_dids_usa(self, state: str, ratecenter: str | None = None) -> VoipMsDIDsResponse: ...
async def get_dids_can(self, province: str, ratecenter: str | None = None) -> VoipMsDIDsResponse: ...

# DID Ordering
async def order_did(
    self,
    did: str,
    routing: str,
    pop: str,
    dialtime: int,
    cnam: int,
    billing_type: int,
    test: bool = False,
) -> VoipMsOrderDIDResponse: ...

# Sub-Account
async def create_sub_account(
    self,
    username: str,
    protocol: str,
    auth_type: str,
    password: str,
    device_type: str,
    lock_international: str,
    international_route: str,
    music_on_hold: str,
    allowed_codecs: str,
    dtmf_mode: str,
    nat: str,
    canada_routing: str | None = None,
    description: str | None = None,
) -> VoipMsCreateSubAccountResponse: ...

async def get_registration_status(self, account: str) -> VoipMsRegistrationStatusResponse: ...

# DID Routing (may already exist from parental controls)
async def set_did_routing(self, did: str, routing: str) -> None: ...

# E911 (parameters TBD)
async def e911_validate(self, did: str, **address_params) -> VoipMsE911ValidateResponse: ...
async def e911_provision(self, did: str, **address_params) -> VoipMsE911ProvisionResponse: ...
async def e911_info(self, did: str) -> VoipMsE911InfoResponse: ...
```

The `get_ip` method does **not** require credentials — it's the one VoIP.ms endpoint that works without them.

All other methods use the stored (decrypted) credentials from the user's `VoipmsAccount`.

### Repository Layer

**`app/repositories/voipms_account.py`** — credential storage:

```python
class VoipmsAccountRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_by_user(self, user_id: uuid.UUID) -> VoipmsAccount | None: ...
    def create(self, user_id: uuid.UUID, api_username: str, encrypted_password: str) -> VoipmsAccount: ...
    def update_credentials(self, user_id: uuid.UUID, api_username: str, encrypted_password: str) -> VoipmsAccount: ...
```

**`app/repositories/phone.py`** — phone CRUD:

```python
class PhoneRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_by_id(self, phone_id: uuid.UUID) -> Phone | None: ...
    def get_by_user(self, user_id: uuid.UUID) -> list[Phone]: ...
    def get_by_did(self, did: str, user_id: uuid.UUID) -> Phone | None: ...
    def create(self, user_id: uuid.UUID, did: str, billing_type: BillingType, **kwargs) -> Phone: ...
    def update(self, phone_id: uuid.UUID, **kwargs) -> Phone: ...
```

**`app/repositories/wizard.py`** — wizard session management:

```python
class WizardRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_active_session(self, user_id: uuid.UUID) -> WizardSession | None: ...
    def create_session(self, user_id: uuid.UUID, path: WizardPath) -> WizardSession: ...
    def deactivate_session(self, session_id: uuid.UUID) -> None: ...
    def advance_step(self, session_id: uuid.UUID, step: WizardStep, step_data: dict | None = None) -> WizardSession: ...
    def update_phone_id(self, session_id: uuid.UUID, phone_id: uuid.UUID) -> None: ...
```

**`app/repositories/voipms_provisioning.py`** — translates VoIP.ms responses to domain models:

```python
class VoipmsProvisioningRepository:
    """Maps VoIP.ms API response shapes to domain types.
    No DB interaction — pure transformation."""

    def to_available_numbers(self, raw: VoipMsDIDsResponse) -> list[AvailableNumber]: ...
    def to_server_options(self, raw: VoipMsServersInfoResponse) -> list[ServerOption]: ...
    def to_locations(self, raw: VoipMsStatesResponse | VoipMsProvincesResponse) -> list[dict]: ...
    def to_rate_centers(self, raw: VoipMsRateCentersResponse) -> list[dict]: ...
    def to_registration_status(self, raw: VoipMsRegistrationStatusResponse) -> RegistrationStatusResponse: ...
```

### Service Layer (`app/services/wizard.py`)

```python
class WizardService:
    def __init__(self, session: Session):
        self._account_repo = VoipmsAccountRepository(session)
        self._phone_repo = PhoneRepository(session)
        self._wizard_repo = WizardRepository(session)
        self._provisioning_repo = VoipmsProvisioningRepository()
        self._session = session

    def _get_client(self, user_id: uuid.UUID) -> VoipMsClient:
        """Build a VoIP.ms client with the user's decrypted credentials."""
        account = self._account_repo.get_by_user(user_id)
        if account is None:
            raise AccountNotConnectedError()
        password = decrypt(account.encrypted_api_password)
        return VoipMsClient(account.api_username, password)
```

**Step ordering logic:**

```python
FULL_STEPS = [
    WizardStep.WELCOME,
    WizardStep.ACCOUNT_CONNECTION,
    WizardStep.HARDWARE_GUIDE,
    WizardStep.DID_PURCHASE,
    WizardStep.SUB_ACCOUNT,
    WizardStep.ATA_CONFIG,
    WizardStep.E911_SETUP,
    WizardStep.TEST_CALL,
    WizardStep.COMPLETE,
]

HAS_HARDWARE_STEPS = [
    WizardStep.WELCOME,
    WizardStep.ACCOUNT_CONNECTION,
    WizardStep.DID_PURCHASE,
    WizardStep.SUB_ACCOUNT,
    WizardStep.ATA_CONFIG,
    WizardStep.E911_SETUP,
    WizardStep.TEST_CALL,
    WizardStep.COMPLETE,
]


def _get_steps(self, path: WizardPath) -> list[WizardStep]:
    if path == WizardPath.FULL:
        return FULL_STEPS
    return HAS_HARDWARE_STEPS


def _next_step(self, session: WizardSession) -> WizardStep:
    steps = self._get_steps(session.path)
    current_index = steps.index(session.current_step)
    if current_index + 1 < len(steps):
        return steps[current_index + 1]
    return WizardStep.COMPLETE
```

**Auto-advance logic** (in `start_wizard` and after each step completion):

```python
def _auto_advance(self, session: WizardSession, user_id: uuid.UUID) -> WizardSession:
    """Skip steps that are already complete."""
    next_step = self._next_step(session)

    # Skip account connection if already connected
    if next_step == WizardStep.ACCOUNT_CONNECTION:
        account = self._account_repo.get_by_user(user_id)
        if account is not None:
            session = self._wizard_repo.advance_step(session.id, WizardStep.ACCOUNT_CONNECTION)
            return self._auto_advance(session, user_id)

    return session
```

**Key service methods:**

```python
async def start_wizard(self, user_id: uuid.UUID, path: WizardPath) -> WizardStatusResponse: ...
async def connect_account(self, user_id: uuid.UUID, api_username: str, api_password: str) -> AccountConnectionResponse: ...
async def get_locations(self, user_id: uuid.UUID, country: str) -> LocationsResponse: ...
async def get_rate_centers(self, user_id: uuid.UUID, country: str, location: str) -> RateCentersResponse: ...
async def get_available_numbers(self, user_id: uuid.UUID, country: str, location: str, rate_center: str) -> AvailableNumbersResponse: ...
async def purchase_number(self, user_id: uuid.UUID, did: str, billing_type: BillingType, friendly_name: str = "") -> PurchaseNumberResponse: ...
async def get_servers(self, user_id: uuid.UUID) -> dict: ...
async def create_sub_account(self, user_id: uuid.UUID, username: str | None = None, pop_server: str | None = None) -> SubAccountResponse: ...
async def get_ata_config(self, user_id: uuid.UUID) -> ATAConfigResponse: ...
async def configure_e911(self, user_id: uuid.UUID, address: dict) -> E911ConfigResponse: ...
async def skip_e911(self, user_id: uuid.UUID) -> WizardStatusResponse: ...
async def get_registration_status(self, user_id: uuid.UUID) -> RegistrationStatusResponse: ...
async def complete_wizard(self, user_id: uuid.UUID) -> WizardCompleteResponse: ...
async def mark_step_complete(self, user_id: uuid.UUID, step: WizardStep) -> WizardStatusResponse: ...
```

**Reconciliation on resume** (called during `start_wizard` when active session exists):

```python
async def _reconcile(self, session: WizardSession, user_id: uuid.UUID) -> WizardSession:
    """Verify external state matches our records on wizard resume."""
    if session.phone_id:
        phone = self._phone_repo.get_by_id(session.phone_id)
        if phone:
            client = self._get_client(user_id)
            # Verify DID still exists
            try:
                dids_info = await client.get_dids_info(phone.did)
                # DID exists — check routing
            except VoipMsError:
                # DID was deleted externally — mark phone as error
                self._phone_repo.update(phone.id, status=PhoneStatus.ERROR)
    return session
```

### Router Layer (`app/routers/wizard.py`)

```python
router = APIRouter(prefix="/api/v1/wizard")


@router.post("/start", response_model=WizardStatusResponse)
@router.get("/status", response_model=WizardStatusResponse)
@router.post("/restart", response_model=WizardStatusResponse)
@router.get("/server-ip")
@router.post("/connect-account", response_model=AccountConnectionResponse)
@router.post("/hardware-complete", response_model=WizardStatusResponse)
@router.get("/locations", response_model=LocationsResponse)
@router.get("/rate-centers", response_model=RateCentersResponse)
@router.get("/available-numbers", response_model=AvailableNumbersResponse)
@router.post("/purchase-number", response_model=PurchaseNumberResponse)
@router.get("/servers")
@router.post("/create-sub-account", response_model=SubAccountResponse)
@router.get("/ata-config", response_model=ATAConfigResponse)
@router.post("/ata-complete", response_model=WizardStatusResponse)
@router.post("/configure-e911", response_model=E911ConfigResponse)
@router.post("/skip-e911", response_model=WizardStatusResponse)
@router.get("/registration-status", response_model=RegistrationStatusResponse)
@router.post("/complete", response_model=WizardCompleteResponse)
```

Router catches: `VoipMsError` → 502, `httpx.TimeoutException` → 504, `AccountNotConnectedError` → 401, `InsufficientBalanceError` → 402, `DIDNotAvailableError` → 409.

Register in `app/main.py`:
```python
from app.routers import wizard
app.include_router(wizard.router)
```

### Database Migration

Alembic migration creates three tables: `voipms_account`, `phone`, `wizard_session`.

Indexes:
- `voipms_account.user_id` (unique)
- `phone.user_id`
- `phone.did`
- `wizard_session.user_id`

---

## Frontend Implementation Details

### Custom Hooks

**`src/hooks/useWizard.ts`** — main wizard state hook:

```typescript
interface WizardStatus {
  sessionId: string;
  path: "full" | "has_hardware";
  currentStep: string;
  phoneId: string | null;
  stepData: Record<string, unknown>;
  accountConnected: boolean;
  existingPhones: string[];
}

function useWizard() → {
  status: WizardStatus | undefined;
  isLoading: boolean;
  error: Error | null;
  startWizard: (path: "full" | "has_hardware") => Promise<void>;
  restartWizard: (path: "full" | "has_hardware") => Promise<void>;
}
```

- `useQuery` for status (query key: `["wizard", "status"]`)
- `useMutation` for start/restart, invalidates status on success

**`src/hooks/useWizardAccount.ts`**:

```typescript
function useWizardAccount() → {
  serverIp: string | undefined;
  connectAccount: (username: string, password: string) => Promise<AccountConnection>;
  isConnecting: boolean;
  connectionError: string | null;
}
```

**`src/hooks/useWizardNumbers.ts`**:

```typescript
function useWizardNumbers() → {
  locations: Location[];
  rateCenters: RateCenter[];
  numbers: AvailableNumber[];
  isLoadingLocations: boolean;
  isLoadingRateCenters: boolean;
  isLoadingNumbers: boolean;
  setCountry: (country: "US" | "CA") => void;
  setLocation: (code: string) => void;
  setRateCenter: (name: string) => void;
  purchaseNumber: (did: string, billingType: string, friendlyName?: string) => Promise<PurchaseResult>;
  isPurchasing: boolean;
}
```

- Cascading queries: locations → rate centers → numbers
- Each level enabled only when parent selection is made

**`src/hooks/useWizardSubAccount.ts`**:

```typescript
function useWizardSubAccount() → {
  servers: ServerOption[];
  defaultServer: string;
  createSubAccount: (username?: string, popServer?: string) => Promise<SubAccountResult>;
  isCreating: boolean;
}
```

**`src/hooks/useWizardRegistration.ts`**:

```typescript
function useWizardRegistration() → {
  registrationStatus: RegistrationStatus | undefined;
  isPolling: boolean;
  startPolling: () => void;
  stopPolling: () => void;
}
```

- Uses `useQuery` with `refetchInterval: 5000` when polling is active
- Stops polling automatically when `registered: true`

### Routing (`App.tsx`)

```
/setup                → Wizard root (redirects to current step)
/setup/welcome        → WelcomeStep
/setup/account        → AccountStep
/setup/hardware       → HardwareStep
/setup/number         → NumberStep
/setup/sub-account    → SubAccountStep
/setup/ata-config     → ATAConfigStep
/setup/e911           → E911Step
/setup/test-call      → TestCallStep
/setup/complete       → CompletionStep
```

Route guards prevent accessing steps ahead of current progress. Accessing a completed step shows it in read-only mode.

### Step Components

All step components receive wizard status via `useWizard()` and share a common `WizardLayout` wrapper.

**`WizardLayout`** — shared shell:
- Progress bar at top showing step names, current highlighted, completed checked
- Back/Next navigation (back always available, next requires step completion)
- Step content area

**`WelcomeStep`**:
- Two large cards for path selection: "Starting from scratch" vs "I already have the hardware"
- Adaptive checklist based on selected path
- If existing phones detected, show "You have N phones set up. This wizard will add another."
- "Begin Setup" button

**`AccountStep`**:
- Two input fields: email and API password
- "What's an API password?" expandable help text
- Server IP display with copy button ("Add this IP to your VoIP.ms whitelist")
- Connect button with loading state
- On success: green checkmark, balance display
- Low balance warning with link to VoIP.ms portal

**`HardwareStep`** (full path only):
- Tabbed or accordion sections:
  1. Equipment overview (ATA, phone, converter, adapter) with images
  2. Network setup (topology diagram, Ethernet connection)
  3. Phone connection chain (HT801 → DialGizmo → adapter → phone)
  4. Wiring guide (RJ11 pinout, yellow wire for ringer)
  5. Power on (LED indicators to expect)
- "My hardware is already connected" skip link
- "I've completed this" primary button

**`NumberStep`**:
- Country toggle: US / Canada
- State/province dropdown (populated from API)
- Rate center dropdown (populated on state selection)
- Number grid (populated on rate center selection):
  - Phone number (large, formatted)
  - Monthly cost
  - Per-minute or flat rate
  - SMS badge
- Billing type radio: Per Minute (recommended) / Flat Rate
- Cost summary panel before confirm
- Selected number displayed large with "Get This Number" button

**`SubAccountStep`**:
- Phone name input (optional, pre-filled if set during purchase)
- POP server selector (default: recommended)
- "Create Phone Account" button
- On success: credential card showing SIP username + password with copy buttons
- Warning: "Save this password — you'll need it for the next step"

**`ATAConfigStep`**:
- Configuration values table:
  | Setting | Value | [Copy] |
  |---------|-------|--------|
  | Primary SIP Server | denver.voip.ms | [📋] |
  | SIP User ID | 123456_kids-phone | [📋] |
  | ... | ... | ... |
- "Copy All Settings" button
- Step-by-step instructions:
  1. Find HT801 IP (via router admin, MAC prefix `00:0B:82`)
  2. Open web interface
  3. Login (HT801 vs HT801V2 password note)
  4. Enter settings on FXS Port tab
  5. Change admin password
  6. Save and reboot
- "I've configured my ATA" button

**`E911Step`**:
- Safety message: "Let's make sure 911 works from your kid's phone"
- Cost notice: $1.50 setup + $1.50/month
- Address form: street number, street name, city, state/province, ZIP
- "This must be the physical location of the phone" callout
- Validate + Provision button
- On success: green confirmation with address summary
- "Skip E911" link (small, not prominent) → warning modal with acknowledgment checkbox

**`TestCallStep`**:
- Registration status indicator:
  - Polling: "Waiting for your phone to connect..." with spinner
  - Registered: green "Your phone is connected to {server}"
  - Not registered after timeout (60s): troubleshooting expandable
- Test call instructions:
  1. "Pick up the phone. Do you hear a dial tone?" [Yes/No buttons]
  2. "Dial 4443. Do you hear your voice echoed back?" [Yes/No]
  3. "Call {display_number} from your cell phone. Does the phone ring?" [Yes/No]
- If any "No": expandable troubleshooting guidance per failure mode
- If all "Yes": celebration animation + "Your phone is ready!" 🎉
- Summary card: phone number, name, E911 status
- "Go to Dashboard" button
- "Set up Parental Controls" suggested next step link

---

## Edge Cases & Error Handling

| Scenario | Handling |
|----------|----------|
| User closes browser mid-wizard | Session persisted in DB. On return, `GET /status` returns active session. Frontend shows "Resume where you left off?" |
| User returns days later | Same as above. Reconciliation checks DID/sub-account still exist. |
| DID ordered, app crashes before storing | On resume, call `getDIDsInfo` to discover orphaned DIDs. Match by order timing. |
| Sub-account created, routing fails | Store sub-account details. Retry routing only on next attempt. |
| VoIP.ms API down during wizard | Each step shows specific error. Wizard doesn't lose progress — user retries when API is back. |
| User selects number, someone else buys it | `orderDID` returns error → 409 "no longer available" → user picks another. |
| Insufficient balance at DID purchase | 402 with balance + required amount + link to VoIP.ms portal + "Re-check balance" button. |
| Insufficient balance at E911 | Same pattern. |
| Duplicate sub-account username | 409 → user picks different name. Auto-generated names use random suffix to avoid collisions. |
| HT801 doesn't register after ATA config | Troubleshooting tree in test call step. Poll for 60s, then show: check credentials, reboot device, try different POP server. |
| Echo test works but inbound fails | DID routing issue. Guide: verify DID routing points to sub-account, check POP server match. |
| One-way audio | NAT/firewall issue. Guide: verify STUN server, random ports, check firewall QoS. |
| No ring on incoming (call connects) | Wiring issue (yellow wire). Guide: check phone wiring per hardware guide. |
| E911 address validation fails | 422 with guidance: format, no P.O. boxes, include apt/unit number. |
| User has existing phones (returning user) | `existing_phones` populated in status response. Account connection auto-advanced. |
| VoIP.ms rate limiting | Catch `api_limit_exceeded` → 429 with retry-after guidance. |
| `getIP` called without credentials | Works — it's the one unauthenticated endpoint. Used for server IP display. |
| User changes VoIP.ms password mid-wizard | Next API call fails with `invalid_credentials` → prompt to re-enter credentials. |

---

## Test Plan

### Backend Unit Tests

**`tests/test_encryption.py`:**
- Encrypt then decrypt returns original string
- Different plaintexts produce different ciphertexts
- Invalid key raises error
- Empty string encrypts/decrypts correctly

**`tests/test_voipms_wizard_client.py`:**
- `get_ip` returns IP without credentials
- `get_balance` returns typed response
- `get_states` / `get_provinces` returns location lists
- `get_rate_centers_usa` / `get_rate_centers_can` returns centers
- `get_dids_usa` / `get_dids_can` returns available numbers
- `order_did` returns DID and order ID
- `create_sub_account` returns ID and account name
- `get_registration_status` returns registration state
- `set_did_routing` succeeds silently
- All methods raise `VoipMsError` on API error responses
- Network timeout raises appropriate exception

**`tests/test_voipms_provisioning_repository.py`:**
- Maps raw DID list to `AvailableNumber` with formatted display numbers
- Maps server info to `ServerOption` with recommended flag
- Maps states/provinces to location dicts
- Handles empty responses
- Money values remain strings (no float conversion)

**`tests/test_wizard_repository.py`:**
- Creates wizard session with path
- Returns active session for user
- Returns None when no active session
- Advances step and stores step data
- Deactivates session (is_active = false)
- Only one active session per user enforced

**`tests/test_phone_repository.py`:**
- Creates phone with required fields
- Lists phones by user (doesn't leak other users' phones)
- Updates phone fields (status, e911_configured, etc.)

**`tests/test_wizard_service.py`:**
- Start wizard creates new session
- Start wizard returns existing active session
- Auto-advance skips account connection when already connected
- Auto-advance skips hardware guide for has_hardware path
- Connect account validates credentials via `getBalance`
- Connect account encrypts and stores password
- Connect account returns low balance warning when appropriate
- Purchase number calls `orderDID` and creates Phone record
- Purchase number handles insufficient balance
- Purchase number handles DID not available
- Create sub-account generates password, calls API, sets routing
- Create sub-account handles partial failure (created but routing failed)
- ATA config decrypts and returns sub-account password
- E911 validates then provisions
- E911 skip requires acknowledgment
- Registration status returns poll result
- Complete wizard transitions Phone to ACTIVE
- Reconciliation detects deleted DID on resume

**`tests/test_wizard_router.py`:**
- 200 for all happy paths
- 400 for invalid inputs (bad path, missing fields)
- 401 for invalid VoIP.ms credentials
- 402 for insufficient balance
- 404 for no active session
- 409 for DID not available, duplicate username
- 502 for VoIP.ms errors
- Step ordering enforced (can't skip ahead)

### Frontend Tests

**`src/hooks/useWizard.test.ts`:**
- Returns wizard status on load
- Start creates session
- Restart deactivates old and creates new

**`src/hooks/useWizardNumbers.test.ts`:**
- Cascading queries: locations → rate centers → numbers
- Purchase triggers mutation and advances step

**`src/hooks/useWizardRegistration.test.ts`:**
- Polls at 5s interval
- Stops polling when registered

**`src/pages/wizard/WelcomeStep.test.tsx`:**
- Renders path selection cards
- Shows adaptive checklist per path
- Shows existing phones count for returning users

**`src/pages/wizard/NumberStep.test.tsx`:**
- Renders country toggle
- Populates dropdowns on selection
- Shows number grid with formatted prices
- Shows cost summary on number selection
- Handles purchase error states

**`src/pages/wizard/TestCallStep.test.tsx`:**
- Shows polling state while unregistered
- Shows connected state when registered
- Troubleshooting expandable on test failure
- Celebration on all tests passing

---

## Compliance Notes

- **No PII in logs**: VoIP.ms credentials, phone numbers, and E911 addresses must not appear in application logs. Log only: operation type, step transitions, success/failure, VoIP.ms error codes (without payloads).
- **No PII in error responses**: API errors use generic messages. VoIP.ms internal details never exposed.
- **Encrypted at rest**: API password and sub-account password stored Fernet-encrypted. Encryption key in env var, never in code or logs.
- **Credential display**: Sub-account password shown once in ATA config step. Frontend should not store it in local storage or include it in analytics/error reporting.
- **E911 address**: Stored by VoIP.ms, not by us. We store only the boolean `e911_configured` flag. No compliance obligation for address retention.
- **No new compliance debt**: This feature uses the existing CD-001 (no auth) and CD-002 (env var secrets) entries. No additional debt introduced.

---

## E911 API — Known Endpoints (Parameters TBD)

The VoIP.ms API reference documents these E911 functions:

| Function | Description |
|----------|-------------|
| `e911AddressTypes` | List address types (or specific by code) |
| `e911Validate` | Validate address info to start subscription |
| `e911Provision` | Subscribe DID to E911 emergency services |
| `e911ProvisionManually` | Subscribe with manual validation by VoIP.ms staff |
| `e911Update` | Update E911 information |
| `e911Cancel` | Cancel E911 service for a DID |
| `e911Info` | Get E911 info for a specific DID |

**Wizard flow**: `e911Validate` → `e911Provision`. If validation fails and the address is correct, fallback to `e911ProvisionManually` (VoIP.ms staff reviews manually — may have delay).

**Known error codes**: `e911_disabled` — DID E911 service is not enabled.

**TBD**: Exact parameters for `e911Validate` and `e911Provision` need to be confirmed via VoIP.ms API testing or documentation. The request body fields in this spec (`street_number`, `street_name`, `city`, `state`, `zip`) are best guesses based on the portal flow. Implementation should verify and update.

---

## Future Extensions (Not in Scope)

These are designed for but not implemented:
- `Phone.status` supports `ERROR` state — ready for health monitoring
- `WizardSession.step_data` is flexible JSON — can store additional per-step context without schema changes
- `VoipmsAccount.voipms_account_id` — discovered from sub-account names, used for future features needing the account ID
- Hosted mode (v2.0) — reseller API integration, account provisioning, funding
- Number porting — `getPortability` API exists, deferred
- Non-Grandstream ATA guides — `step_data` could store device type for guide branching
- Multiple phone setup in single wizard run
- Wizard analytics (step completion rates, drop-off points)
