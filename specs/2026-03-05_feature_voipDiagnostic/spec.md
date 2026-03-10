# Specification: VoIP Diagnostic Tool

## Overview

Extend the existing diagnostics system (`GET /api/diagnostics`, `DiagnosticsCard`, `useDiagnostics`) into a full VoIP snapshot system. The current implementation captures Phase 1 data (registration, sub-account, DID routing, servers). This spec adds CDR data, account balance, all routing configuration targets, anomaly detection, SSE progress streaming, and a dedicated diagnostic page with a structured configuration report.

**Existing code we're extending:**
- `app/clients/voipms.py` — `VoipMsClient` (6 methods exist, ~10 more needed)
- `app/models/diagnostics.py` — Raw API response models + domain models
- `app/repositories/diagnostics.py` — `DiagnosticsRepository` + `build_pop_map`
- `app/services/diagnostics.py` — `DiagnosticsService.run_diagnostics()`
- `app/routers/diagnostics.py` — `GET /api/diagnostics`
- `frontend/src/hooks/useDiagnostics.ts` — TanStack Query hook
- `frontend/src/components/DiagnosticsCard.tsx` — Dashboard card
- `frontend/src/pages/Dashboard.tsx` — Renders DiagnosticsCard

---

## Data Models

### New Raw API Response Models (`app/models/diagnostics.py`)

Add to the existing file alongside `VoipMsRegistrationStatusResponse`, etc.

```python
# --- Additional raw API response models for snapshot ---

class VoipMsBalanceDetail(BaseModel):
    """Balance detail from getBalance with advanced=true."""
    current_balance: str
    spent_total: float
    calls_total: int
    time_total: str
    spent_today: float
    calls_today: int
    time_today: str


class VoipMsBalanceAdvancedResponse(BaseModel):
    """Raw VoIP.ms API response for getBalance(advanced=true)."""
    status: str
    balance: VoipMsBalanceDetail


class VoipMsCallerIDFilter(BaseModel):
    """Single caller ID filter entry."""
    filtering: str = ""
    callerid: str = ""
    did: str = ""
    routing: str = ""
    failover_unreachable: str = ""
    failover_busy: str = ""
    failover_noanswer: str = ""
    note: str = ""


class VoipMsCallerIDFilteringResponse(BaseModel):
    """Raw VoIP.ms API response for getCallerIDFiltering."""
    status: str
    filtering: list[VoipMsCallerIDFilter] = []


class VoipMsTimeCondition(BaseModel):
    """Single time condition entry."""
    timecondition: str = ""
    name: str = ""
    routing_match: str = ""
    routing_nomatch: str = ""
    starthour: str = ""
    startminute: str = ""
    endhour: str = ""
    endminute: str = ""
    weekdaystart: str = ""
    weekdayend: str = ""


class VoipMsTimeConditionsResponse(BaseModel):
    """Raw VoIP.ms API response for getTimeConditions."""
    status: str
    timeconditions: list[VoipMsTimeCondition] = []


class VoipMsVoicemail(BaseModel):
    """Single voicemail box."""
    mailbox: str = ""
    name: str = ""
    password: str = ""
    email: str = ""
    attach_message: str = ""
    say_time: str = ""
    timezone: str = ""
    play_instructions: str = ""


class VoipMsVoicemailsResponse(BaseModel):
    """Raw VoIP.ms API response for getVoicemails."""
    status: str
    voicemails: list[VoipMsVoicemail] = []


class VoipMsRingGroup(BaseModel):
    """Single ring group."""
    ringgroup: str = ""
    name: str = ""
    members: str = ""
    voicemail: str = ""


class VoipMsRingGroupsResponse(BaseModel):
    status: str
    ring_groups: list[VoipMsRingGroup] = []


class VoipMsIVR(BaseModel):
    """Single IVR."""
    ivr: str = ""
    name: str = ""
    recording: str = ""
    timeout: str = ""


class VoipMsIVRsResponse(BaseModel):
    status: str
    ivrs: list[VoipMsIVR] = []


class VoipMsForwarding(BaseModel):
    """Single forwarding entry."""
    forwarding: str = ""
    phone_number: str = ""
    callerid_override: str = ""
    description: str = ""


class VoipMsForwardingsResponse(BaseModel):
    status: str
    forwardings: list[VoipMsForwarding] = []
```

**Note:** Models for `getCallHuntings`, `getQueues`, `getDISAs`, `getSIPURIs` follow the same pattern. Since these are rarely configured, use minimal field extraction:

```python
class VoipMsGenericListResponse(BaseModel):
    """Generic response for routing targets with minimal field extraction."""
    status: str
    items: list[dict] = []
```

For call huntings, queues, DISAs, and SIP URIs, the client normalizes the response into this generic shape since we only need existence + count for the MVP report.

### New Snapshot Domain Models (`app/models/snapshot.py`)

New file. Contains three categories: the database table, the Pydantic API models, and enums.

```python
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel
from sqlmodel import Column, Field, SQLModel
from sqlalchemy import JSON


# --- Enums ---

class SnapshotStatus(StrEnum):
    PENDING = "pending"
    COLLECTING = "collecting"
    COMPLETE = "complete"
    FAILED = "failed"


class SnapshotPhase(StrEnum):
    DID_CONFIG = "did_config"
    CALL_RECORDS = "call_records"
    ACCOUNT_HEALTH = "account_health"
    ROUTING_CONFIG = "routing_config"


class AnomalySeverity(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


# --- Database Table ---

class DiagnosticSnapshot(SQLModel, table=True):
    """Persistent snapshot record. Raw data and anomalies stored as JSON columns."""
    __tablename__ = "diagnostic_snapshots"

    id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        primary_key=True,
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status: SnapshotStatus = Field(default=SnapshotStatus.PENDING)
    did: str = ""
    sub_account: str = ""

    # All API responses, keyed by collection phase/method name.
    # Structure: { "did_config": {...}, "sub_account_config": {...}, ... }
    raw_data: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))

    # Computed anomaly flags, stored so listing doesn't require recomputation.
    # Structure: [{"id": "...", "section": "...", "severity": "...", ...}]
    anomaly_flags: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON)
    )

    # Per-method collection errors: { "getCDR": "Timeout after 10s", ... }
    collection_errors: dict[str, str] = Field(
        default_factory=dict, sa_column=Column(JSON)
    )

    # Human-readable error if the entire capture failed
    error: str | None = None


# --- API Response Models (Pydantic only, not DB tables) ---

class SnapshotProgress(BaseModel):
    """SSE progress event during snapshot capture."""
    phase: SnapshotPhase
    message: str
    phase_number: int    # 1-4
    total_phases: int    # always 4


class AnomalyFlag(BaseModel):
    """A single anomaly detected in the snapshot."""
    id: str                      # unique key, e.g. "server_not_recommended"
    section: str                 # report section, e.g. "DID Configuration"
    severity: AnomalySeverity
    title: str                   # short label
    detail: str                  # explanation


class SnapshotSummary(BaseModel):
    """Lightweight model for listing past snapshots."""
    id: str
    created_at: datetime
    status: SnapshotStatus
    did: str
    sub_account: str
    anomaly_count: int
    collection_error_count: int


class SnapshotReport(BaseModel):
    """Full snapshot data + anomaly flags. The API response for viewing a report."""
    id: str
    created_at: datetime
    status: SnapshotStatus
    did: str
    sub_account: str
    raw_data: dict[str, Any]
    anomalies: list[AnomalyFlag]
    collection_errors: dict[str, str]
    error: str | None = None
```

**Design notes:**
- `raw_data` is a single JSON column containing all API responses organized by key (e.g., `"did_config"`, `"cdr_inbound"`, `"balance"`). This avoids 20+ nullable columns while keeping all data queryable via JSON functions if needed later.
- `anomaly_flags` are computed during capture and stored, so listing snapshots doesn't require recomputing them. If anomaly logic changes, a recompute endpoint can be added later.
- The `SnapshotReport` API model is a flat projection from `DiagnosticSnapshot` — no nesting of the table model itself.

### CDR Summary (computed on frontend, not a separate model)

The CDR summary (inbound counts by disposition, outbound counts) is computed on the frontend from `raw_data.cdr_inbound` and `raw_data.cdr_all`. No backend model needed — the raw CDR entries contain all the data.

### Database Schema

One new table via Alembic migration.

```sql
CREATE TABLE diagnostic_snapshots (
    id          VARCHAR PRIMARY KEY,          -- UUID4
    created_at  TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    status      VARCHAR NOT NULL DEFAULT 'pending',
    did         VARCHAR NOT NULL DEFAULT '',
    sub_account VARCHAR NOT NULL DEFAULT '',
    raw_data    JSONB NOT NULL DEFAULT '{}',
    anomaly_flags JSONB NOT NULL DEFAULT '[]',
    collection_errors JSONB NOT NULL DEFAULT '{}',
    error       VARCHAR
);

CREATE INDEX ix_diagnostic_snapshots_created_at ON diagnostic_snapshots (created_at DESC);
```

**Migration**: `alembic revision --autogenerate -m "add diagnostic_snapshots table"` after adding the model.

---

## API Interface

### Existing Endpoint (Preserved)

**`GET /api/diagnostics`** — unchanged. Returns the lightweight `DiagnosticsResponse` used by the dashboard card for real-time status polling (60s interval). The snapshot system is additive — it does not replace this endpoint.

### New Endpoints

#### `GET /api/diagnostics/snapshot`

Captures a full snapshot. Returns Server-Sent Events (SSE) streaming progress, then the final report.

**Query Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `account` | string | No | `settings.voipms_sub_account` | Sub-account to diagnose |

**SSE Event Stream:**

```
event: progress
data: {"phase": "did_config", "message": "Collecting DID configuration...", "phase_number": 1, "total_phases": 4}

event: progress
data: {"phase": "call_records", "message": "Collecting call records (48h)...", "phase_number": 2, "total_phases": 4}

event: progress
data: {"phase": "account_health", "message": "Checking account health...", "phase_number": 3, "total_phases": 4}

event: progress
data: {"phase": "routing_config", "message": "Collecting routing configuration...", "phase_number": 4, "total_phases": 4}

event: complete
data: {"snapshot": {...}, "anomalies": [...]}
```

**Error Events:**

```
event: error
data: {"detail": "Unable to reach phone service"}
```

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400 | Empty account parameter | `{"detail": "Account parameter cannot be empty"}` |
| 502 | VoIP.ms API credentials invalid | `{"detail": "Unable to reach phone service"}` |
| 504 | VoIP.ms timeout | `{"detail": "Diagnostics request timed out. Please try again."}` |

#### `GET /api/diagnostics/snapshots`

Lists past snapshots (ordered by most recent first).

**Response:** `list[SnapshotSummary]` (200 OK)

```json
[
  {
    "id": "a1b2c3d4-...",
    "created_at": "2026-03-05T04:30:00Z",
    "status": "complete",
    "did": "7207221131",
    "sub_account": "528494_rotary",
    "anomaly_count": 2,
    "collection_error_count": 0
  }
]
```

#### `GET /api/diagnostics/snapshots/{snapshot_id}`

Retrieves a specific snapshot with recomputed anomaly flags.

**Response:** `SnapshotReport` (200 OK)

**Error Responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 404 | Snapshot ID not found | `{"detail": "Snapshot not found"}` |

---

## Backend Implementation Details

### Client Layer — New Methods (`app/clients/voipms.py`)

Add to existing `VoipMsClient`. Each method follows the established pattern: call `_call()`, handle `no_*` status codes, return typed Pydantic model.

```python
async def get_balance_advanced(self) -> VoipMsBalanceAdvancedResponse:
    data = await self._call("getBalance", advanced="true")
    return VoipMsBalanceAdvancedResponse(**data)

async def get_caller_id_filtering(
    self, account: str
) -> VoipMsCallerIDFilteringResponse:
    try:
        data = await self._call("getCallerIDFiltering", account=account)
    except VoipMsError as exc:
        if exc.status == "no_filter":
            return VoipMsCallerIDFilteringResponse(status="no_filter")
        raise
    return VoipMsCallerIDFilteringResponse(**data)

async def get_time_conditions(
    self, account: str
) -> VoipMsTimeConditionsResponse:
    try:
        data = await self._call("getTimeConditions", account=account)
    except VoipMsError as exc:
        if exc.status == "no_timecondition":
            return VoipMsTimeConditionsResponse(status="no_timecondition")
        raise
    return VoipMsTimeConditionsResponse(**data)

async def get_voicemails(self) -> VoipMsVoicemailsResponse:
    try:
        data = await self._call("getVoicemails")
    except VoipMsError as exc:
        if exc.status == "no_voicemail":
            return VoipMsVoicemailsResponse(status="no_voicemail")
        raise
    return VoipMsVoicemailsResponse(**data)

async def get_ring_groups(self) -> VoipMsRingGroupsResponse:
    try:
        data = await self._call("getRingGroups")
    except VoipMsError as exc:
        if exc.status == "no_ringgroup":
            return VoipMsRingGroupsResponse(status="no_ringgroup")
        raise
    return VoipMsRingGroupsResponse(**data)

async def get_ivrs(self) -> VoipMsIVRsResponse:
    try:
        data = await self._call("getIVRs")
    except VoipMsError as exc:
        if exc.status == "no_ivr":
            return VoipMsIVRsResponse(status="no_ivr")
        raise
    return VoipMsIVRsResponse(**data)

async def get_forwardings(self) -> VoipMsForwardingsResponse:
    try:
        data = await self._call("getForwardings")
    except VoipMsError as exc:
        if exc.status == "no_forwarding":
            return VoipMsForwardingsResponse(status="no_forwarding")
        raise
    return VoipMsForwardingsResponse(**data)

# Minimal extraction for rarely-used targets
async def _get_generic_list(
    self, method: str, no_status: str, key: str
) -> list[dict]:
    """Fetch a list endpoint, returning [] if no entries."""
    try:
        data = await self._call(method)
    except VoipMsError as exc:
        if exc.status == no_status:
            return []
        raise
    return data.get(key, [])

async def get_call_huntings(self) -> list[dict]:
    return await self._get_generic_list(
        "getCallHuntings", "no_callhunting", "callhuntings"
    )

async def get_queues(self) -> list[dict]:
    return await self._get_generic_list(
        "getQueues", "no_queue", "queues"
    )

async def get_disas(self) -> list[dict]:
    return await self._get_generic_list(
        "getDISAs", "no_disa", "disas"
    )

async def get_sip_uris(self) -> list[dict]:
    return await self._get_generic_list(
        "getSIPURIs", "no_sipuri", "sipuris"
    )
```

**Note on `get_servers_info`**: The existing method takes no parameters. For the snapshot, we need to query the specific POP server. Add an optional `server_pop` parameter:

```python
async def get_servers_info(
    self, server_pop: str | None = None
) -> VoipMsServersInfoResponse:
    params: dict[str, str] = {}
    if server_pop is not None:
        params["server_pop"] = server_pop
    data = await self._call("getServersInfo", **params)
    return VoipMsServersInfoResponse(**data)
```

### Repository Layer (`app/repositories/snapshot.py`)

New file. Handles normalizing API responses into the snapshot structure and computing anomaly flags.

```python
class SnapshotRepository:
    def build_raw_data(
        self,
        *,  # keyword-only
        did_info: VoipMsDIDsInfoResponse | BaseException,
        sub_accounts: VoipMsSubAccountsResponse | BaseException,
        registration: VoipMsRegistrationStatusResponse | BaseException,
        servers: VoipMsServersInfoResponse | BaseException,
        cdr_inbound: VoipMsCDRResponse | BaseException,
        cdr_all: VoipMsCDRResponse | BaseException,
        balance: VoipMsBalanceAdvancedResponse | BaseException,
        caller_id_filters: VoipMsCallerIDFilteringResponse | BaseException,
        time_conditions: VoipMsTimeConditionsResponse | BaseException,
        ring_groups: VoipMsRingGroupsResponse | BaseException,
        ivrs: VoipMsIVRsResponse | BaseException,
        forwardings: VoipMsForwardingsResponse | BaseException,
        voicemails: VoipMsVoicemailsResponse | BaseException,
        call_huntings: list[dict] | BaseException,
        queues: list[dict] | BaseException,
        disas: list[dict] | BaseException,
        sip_uris: list[dict] | BaseException,
    ) -> tuple[dict[str, Any], dict[str, str]]:
        """Assemble all API results into a raw_data dict for JSON storage.

        Each parameter can be either the successful response or an exception.
        Exceptions are logged and recorded in collection_errors.

        Returns (raw_data, collection_errors).

        raw_data keys: "did_config", "sub_account_config", "registration",
        "server_info", "cdr_inbound", "cdr_all", "balance",
        "caller_id_filters", "time_conditions", "ring_groups", "ivrs",
        "forwardings", "voicemails", "call_huntings", "queues", "disas",
        "sip_uris".

        Each value is the Pydantic model serialized via .model_dump(), or
        the raw list[dict] for generic targets. Exceptions produce a None
        value and an entry in collection_errors.
        """
        ...

    def extract_did(
        self,
        did_info: VoipMsDIDsInfoResponse | BaseException,
        sub_account: str,
    ) -> str:
        """Extract the primary DID number from getDIDsInfo results."""
        ...

    def compute_anomalies(
        self, raw_data: dict[str, Any]
    ) -> list[AnomalyFlag]:
        """Run all anomaly checks against the raw_data dict."""
        flags: list[AnomalyFlag] = []
        for check in self._anomaly_checks:
            flag = check(raw_data)
            if flag is not None:
                flags.append(flag)
        return flags
```

#### Anomaly Check Functions

Each is a standalone function: `(raw_data: dict) -> AnomalyFlag | None`. The `raw_data` dict contains serialized API responses keyed by section name.

```python
def _check_not_registered(data: dict) -> AnomalyFlag | None:
    reg = data.get("registration")
    if reg and reg.get("registered") != "yes":
        return AnomalyFlag(
            id="not_registered",
            section="Registration",
            severity=AnomalySeverity.CRITICAL,
            title="Not Registered",
            detail="The phone is not currently registered with VoIP.ms. "
                   "It cannot receive or make calls.",
        )
    return None

def _check_server_not_recommended(data: dict) -> AnomalyFlag | None:
    for server in data.get("server_info", []):
        if server.get("server_recommended") == "No":
            return AnomalyFlag(
                id="server_not_recommended",
                section="DID Configuration",
                severity=AnomalySeverity.WARNING,
                title="Server Not Recommended",
                detail=f"{server.get('server_name', '?')} "
                       f"(POP {server.get('server_pop', '?')}) is not "
                       "a recommended server. Consider switching to a different POP.",
            )
    return None

def _check_pop_mismatch(data: dict) -> AnomalyFlag | None:
    did_config = data.get("did_config")
    registrations = data.get("registrations", [])
    if did_config and registrations:
        did_pop = did_config.get("pop", "")
        reg_pop = registrations[0].get("server_pop", "")
        if did_pop and reg_pop and did_pop != reg_pop:
            return AnomalyFlag(
                id="pop_mismatch",
                section="Registration",
                severity=AnomalySeverity.WARNING,
                title="POP Mismatch",
                detail=f"DID is on POP {did_pop} but phone registered on POP "
                       f"{reg_pop}. This may cause routing issues.",
            )
    return None

def _check_low_balance(data: dict) -> AnomalyFlag | None:
    balance_data = data.get("balance")
    if not balance_data:
        return None
    try:
        balance = float(balance_data.get("current_balance", ""))
    except (ValueError, TypeError):
        return None
    if balance <= 0:
        return AnomalyFlag(
            id="zero_balance",
            section="Account Health",
            severity=AnomalySeverity.CRITICAL,
            title="Zero/Negative Balance",
            detail=f"Account balance is ${balance:.2f}. "
                   "Calls may be suspended.",
        )
    if balance <= 1.0:
        return AnomalyFlag(
            id="low_balance",
            section="Account Health",
            severity=AnomalySeverity.WARNING,
            title="Low Balance",
            detail=f"Account balance is ${balance:.2f}. Consider adding funds.",
        )
    return None

def _check_missing_failovers(data: dict) -> AnomalyFlag | None:
    did_config = data.get("did_config")
    if did_config:
        missing = []
        if not did_config.get("failover_busy"):
            missing.append("busy")
        if not did_config.get("failover_unreachable"):
            missing.append("unreachable")
        if not did_config.get("failover_noanswer"):
            missing.append("no answer")
        if missing:
            return AnomalyFlag(
                id="missing_failovers",
                section="DID Configuration",
                severity=AnomalySeverity.WARNING,
                title="Missing Failovers",
                detail=f"No failover configured for: {', '.join(missing)}. "
                       "Callers may get dead air if the phone is unavailable.",
            )
    return None

def _check_routing_to_system(data: dict) -> AnomalyFlag | None:
    did_config = data.get("did_config")
    if did_config:
        routing = did_config.get("routing", "")
        bad_routes = {"sys:busy", "sys:hangup", "sys:noservice", "sys:disconnected"}
        if routing in bad_routes:
            return AnomalyFlag(
                id="routing_to_system",
                section="DID Configuration",
                severity=AnomalySeverity.CRITICAL,
                title="DID Routing to System Action",
                detail=f"DID is routing to '{routing}'. All incoming calls "
                       "will hear a busy/disconnect tone.",
            )
    return None

def _check_high_inbound_failure_rate(data: dict) -> AnomalyFlag | None:
    inbound = data.get("cdr_inbound", [])
    if len(inbound) < 3:  # need minimum sample size
        return None
    answered = sum(1 for c in inbound if c.get("disposition") == "ANSWERED")
    failure_rate = 1.0 - (answered / len(inbound))
    if failure_rate > 0.5:
        return AnomalyFlag(
            id="high_inbound_failure_rate",
            section="Call Records",
            severity=AnomalySeverity.WARNING,
            title="High Inbound Failure Rate",
            detail=f"{answered}/{len(inbound)} inbound calls answered "
                   f"({failure_rate:.0%} failure rate) in the last 48 hours.",
        )
    return None

def _check_no_inbound_cdr(data: dict) -> AnomalyFlag | None:
    if len(data.get("cdr_inbound", [])) == 0:
        return AnomalyFlag(
            id="no_inbound_cdr",
            section="Call Records",
            severity=AnomalySeverity.INFO,
            title="No Inbound Calls",
            detail="No inbound calls recorded in the last 48 hours.",
        )
    return None
```

The check list:

```python
_anomaly_checks = [
    _check_routing_to_system,      # CRITICAL
    _check_not_registered,         # CRITICAL
    _check_low_balance,            # CRITICAL or WARNING
    _check_missing_failovers,      # WARNING
    _check_server_not_recommended, # WARNING
    _check_pop_mismatch,           # WARNING
    _check_high_inbound_failure_rate,  # WARNING
    _check_no_inbound_cdr,         # INFO
]
```

### Service Layer (`app/services/snapshot.py`)

New file. Orchestrates the full snapshot capture, anomaly computation, and database persistence.

```python
class SnapshotService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._client = VoipMsClient()
        self._repo = SnapshotRepository()

    async def close(self) -> None:
        await self._client.close()

    async def capture(
        self, account: str | None = None
    ) -> AsyncGenerator[SnapshotProgress | SnapshotReport, None]:
        sub_account = account or settings.voipms_sub_account

        # Create pending snapshot row
        snapshot_row = DiagnosticSnapshot(
            sub_account=sub_account,
            status=SnapshotStatus.COLLECTING,
        )
        self._session.add(snapshot_row)
        self._session.commit()
        self._session.refresh(snapshot_row)

        try:
            # Phase 1: DID & Sub-account
            yield SnapshotProgress(
                phase=SnapshotPhase.DID_CONFIG,
                message="Collecting DID configuration...",
                phase_number=1,
                total_phases=4,
            )
            phase1 = await asyncio.gather(
                self._client.get_dids_info(),
                self._client.get_sub_accounts(sub_account),
                self._client.get_registration_status(sub_account),
                self._client.get_servers_info(),
                return_exceptions=True,
            )

            # Phase 2: Call Records
            yield SnapshotProgress(
                phase=SnapshotPhase.CALL_RECORDS,
                message="Collecting call records (48h)...",
                phase_number=2,
                total_phases=4,
            )
            today = date.today()
            date_from = (today - timedelta(days=2)).isoformat()
            date_to = today.isoformat()
            phase2 = await asyncio.gather(
                self._client.get_cdr(
                    date_from, date_to, timezone=0, calltype="incoming"
                ),
                self._client.get_cdr(date_from, date_to, timezone=0),
                return_exceptions=True,
            )

            # Phase 3: Account Health
            yield SnapshotProgress(
                phase=SnapshotPhase.ACCOUNT_HEALTH,
                message="Checking account health...",
                phase_number=3,
                total_phases=4,
            )
            phase3 = await asyncio.gather(
                self._client.get_balance_advanced(),
                return_exceptions=True,
            )

            # Phase 4: Routing Configuration (parallelized)
            yield SnapshotProgress(
                phase=SnapshotPhase.ROUTING_CONFIG,
                message="Collecting routing configuration...",
                phase_number=4,
                total_phases=4,
            )
            phase4 = await asyncio.gather(
                self._client.get_caller_id_filtering(sub_account),
                self._client.get_time_conditions(sub_account),
                self._client.get_ring_groups(),
                self._client.get_ivrs(),
                self._client.get_forwardings(),
                self._client.get_voicemails(),
                self._client.get_call_huntings(),
                self._client.get_queues(),
                self._client.get_disas(),
                self._client.get_sip_uris(),
                return_exceptions=True,
            )

            # Build raw_data dict and collection_errors from results
            raw_data, collection_errors = self._repo.build_raw_data(
                did_info=phase1[0],
                sub_accounts=phase1[1],
                registration=phase1[2],
                servers=phase1[3],
                cdr_inbound=phase2[0],
                cdr_all=phase2[1],
                balance=phase3[0],
                caller_id_filters=phase4[0],
                time_conditions=phase4[1],
                ring_groups=phase4[2],
                ivrs=phase4[3],
                forwardings=phase4[4],
                voicemails=phase4[5],
                call_huntings=phase4[6],
                queues=phase4[7],
                disas=phase4[8],
                sip_uris=phase4[9],
            )

            # Extract DID from results
            did = self._repo.extract_did(phase1[0], sub_account)

            # Compute anomaly flags from raw data
            anomalies = self._repo.compute_anomalies(raw_data)

            # Persist completed snapshot
            snapshot_row.status = SnapshotStatus.COMPLETE
            snapshot_row.did = did
            snapshot_row.raw_data = raw_data
            snapshot_row.anomaly_flags = [a.model_dump() for a in anomalies]
            snapshot_row.collection_errors = collection_errors
            self._session.add(snapshot_row)
            self._session.commit()
            self._session.refresh(snapshot_row)

            yield SnapshotReport(
                id=snapshot_row.id,
                created_at=snapshot_row.created_at,
                status=snapshot_row.status,
                did=did,
                sub_account=sub_account,
                raw_data=raw_data,
                anomalies=anomalies,
                collection_errors=collection_errors,
            )

        except Exception as exc:
            # Mark snapshot as failed
            snapshot_row.status = SnapshotStatus.FAILED
            snapshot_row.error = str(exc)
            self._session.add(snapshot_row)
            self._session.commit()
            raise

    def list_snapshots(self) -> list[SnapshotSummary]:
        statement = (
            select(DiagnosticSnapshot)
            .order_by(DiagnosticSnapshot.created_at.desc())
        )
        snapshots = self._session.exec(statement).all()
        return [
            SnapshotSummary(
                id=s.id,
                created_at=s.created_at,
                status=s.status,
                did=s.did,
                sub_account=s.sub_account,
                anomaly_count=len(s.anomaly_flags),
                collection_error_count=len(s.collection_errors),
            )
            for s in snapshots
        ]

    def get_report(self, snapshot_id: str) -> SnapshotReport | None:
        snapshot = self._session.get(DiagnosticSnapshot, snapshot_id)
        if snapshot is None:
            return None
        return SnapshotReport(
            id=snapshot.id,
            created_at=snapshot.created_at,
            status=snapshot.status,
            did=snapshot.did,
            sub_account=snapshot.sub_account,
            raw_data=snapshot.raw_data,
            anomalies=[
                AnomalyFlag(**f) for f in snapshot.anomaly_flags
            ],
            collection_errors=snapshot.collection_errors,
            error=snapshot.error,
        )
```

**Key differences from in-memory approach:**
- Service receives a `Session` (injected via FastAPI `Depends(get_session)`)
- Snapshot row is created as `COLLECTING` before API calls start, then updated to `COMPLETE` or `FAILED`
- `list_snapshots` and `get_report` are simple DB queries — no recomputation needed
- Anomaly flags are stored at capture time, not recomputed on every read

### Router Layer (`app/routers/diagnostics.py`)

Extend the existing file with new snapshot endpoints. The existing `GET /api/diagnostics` endpoint remains unchanged.

```python
from sqlmodel import Session
from app.db import get_session

# --- Existing endpoint (unchanged) ---
@router.get("/api/diagnostics", response_model=DiagnosticsResponse)
async def get_diagnostics(...): ...

# --- New snapshot endpoints ---

@router.get("/api/diagnostics/snapshot")
async def capture_snapshot(
    account: str | None = None,
    session: Session = Depends(get_session),
):
    """SSE endpoint: streams progress events, then the complete report."""
    if account is not None and not account.strip():
        raise HTTPException(400, detail="Account parameter cannot be empty")

    service = SnapshotService(session)

    async def event_stream():
        try:
            async for event in service.capture(account=account):
                if isinstance(event, SnapshotProgress):
                    yield f"event: progress\ndata: {event.model_dump_json()}\n\n"
                else:  # SnapshotReport
                    yield f"event: complete\ndata: {event.model_dump_json()}\n\n"
        except Exception as exc:
            logger.error("Snapshot capture failed: %s", exc)
            error_data = json.dumps({"detail": "Unable to complete diagnostic"})
            yield f"event: error\ndata: {error_data}\n\n"
        finally:
            await service.close()

    return StreamingResponse(
        event_stream(), media_type="text/event-stream"
    )

@router.get(
    "/api/diagnostics/snapshots",
    response_model=list[SnapshotSummary],
)
async def list_snapshots(
    session: Session = Depends(get_session),
):
    service = SnapshotService(session)
    return service.list_snapshots()

@router.get(
    "/api/diagnostics/snapshots/{snapshot_id}",
    response_model=SnapshotReport,
)
async def get_snapshot(
    snapshot_id: str,
    session: Session = Depends(get_session),
):
    service = SnapshotService(session)
    report = service.get_report(snapshot_id)
    if report is None:
        raise HTTPException(404, detail="Snapshot not found")
    return report
```

---

## Frontend Implementation Details

### Type Generation

Run `pnpm run generate-api` after backend changes. Generates TypeScript types for `VoipSnapshot`, `SnapshotReport`, `SnapshotProgress`, `AnomalyFlag`, `SnapshotSummary`, etc. in `src/api/generated/models/`.

### Custom Hooks

#### `src/hooks/useSnapshot.ts`

```typescript
type SnapshotStatus = "idle" | "capturing" | "complete" | "error";

interface SnapshotProgress {
  phase: string;
  message: string;
  phase_number: number;
  total_phases: number;
}

function useSnapshot() {
  // State
  const [status, setStatus] = useState<SnapshotStatus>("idle");
  const [progress, setProgress] = useState<SnapshotProgress | null>(null);
  const [report, setReport] = useState<SnapshotReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  const capture = useCallback(() => {
    setStatus("capturing");
    setError(null);

    const eventSource = new EventSource("/api/diagnostics/snapshot");

    eventSource.addEventListener("progress", (e) => {
      setProgress(JSON.parse(e.data));
    });

    eventSource.addEventListener("complete", (e) => {
      setReport(JSON.parse(e.data));
      setStatus("complete");
      eventSource.close();
    });

    eventSource.addEventListener("error", (e) => {
      setError(JSON.parse(e.data).detail);
      setStatus("error");
      eventSource.close();
    });

    // Handle connection errors
    eventSource.onerror = () => {
      setError("Connection lost during diagnostic capture");
      setStatus("error");
      eventSource.close();
    };

    // Cleanup on unmount
    return () => eventSource.close();
  }, []);

  return { capture, status, progress, report, error };
}
```

#### `src/hooks/useSnapshots.ts`

```typescript
function useSnapshots() {
  return useQuery({
    queryKey: ["snapshots"],
    queryFn: () => apiFetch<SnapshotSummary[]>("/api/diagnostics/snapshots"),
  });
}

function useSnapshotReport(snapshotId: string | null) {
  return useQuery({
    queryKey: ["snapshot", snapshotId],
    queryFn: () => apiFetch<SnapshotReport>(
      `/api/diagnostics/snapshots/${snapshotId}`
    ),
    enabled: !!snapshotId,
  });
}
```

### DiagnosticsCard Enhancement (`src/components/DiagnosticsCard.tsx`)

Add a "Run Full Diagnostic" link/button to the existing card. This navigates to `/diagnostic`.

```
┌──── Phone Status ─────────────────────┐
│ (720) 722-1131                        │
│ ✓ Registered · Denver 1               │
│ Routing: account:528494_rotary        │
│                                       │
│            [Run Full Diagnostic ▸]    │
└───────────────────────────────────────┘
```

Implementation: add a `Link` to `/diagnostic?autoCapture=true` at the bottom of the existing card.

### Diagnostic Page (`src/pages/Diagnostic.tsx`)

New page. See plan.md for the full ASCII wireframe. Key implementation notes:

**Report sections** — each is a collapsible card component:
- `SnapshotReportSection` — generic wrapper with title, anomaly badge count, expand/collapse, raw JSON toggle
- `DIDConfigSection` — DID fields with human labels
- `SubAccountSection` — sub-account fields
- `RegistrationSection` — registration status with server details
- `AccountHealthSection` — balance and usage
- `CallRecordsSection` — CDR disposition summary + expandable full table
- `RoutingConfigSection` — all routing targets with existence/count

**Anomaly rendering:**
- Inline: anomaly badge (severity-colored dot or icon) next to the relevant field label
- Summary: anomaly list at the bottom or top of the report
- Colors: critical = red, warning = amber, info = blue

**Progress bar:**
- Shows during capture: phase name, filled segments (1-4)
- Disappears when complete

**URL behavior:**
- `/diagnostic` — shows page with capture button and history
- `/diagnostic?autoCapture=true` — auto-triggers capture on mount (used by dashboard link)

### Routing (`App.tsx`)

Add route:
```typescript
<Route path="/diagnostic" element={<Diagnostic />} />
```

Navigation: add "Diagnostic" link under existing nav items, or group under "Tools" if adding more items later.

---

## Edge Cases & Error Handling

| Scenario | Handling |
|----------|----------|
| VoIP.ms API down mid-capture | Individual failed calls populate `collection_errors`. Snapshot still created with available data. Anomaly flags skip checks for missing data. |
| Single API call times out | `asyncio.gather(return_exceptions=True)` captures the timeout. Field gets default value. Error logged in `collection_errors`. |
| No DID configured | `did_config` is `None`. Anomaly flags that reference DID config check for `None` first. |
| Multiple DIDs on account | Use the first DID that routes to the target sub-account. If none found, use the first DID. |
| SSE connection drops mid-capture | Frontend `onerror` handler shows error state with retry button. |
| User navigates away mid-capture | `EventSource` closed via cleanup callback. Backend continues to completion (fire-and-forget), snapshot persisted to DB. |
| Balance value has many decimals | Display as `$X.XX` (2 decimal places). Store as string per money convention. |
| CDR returns `no_cdr` | `cdr_inbound` / `cdr_all` default to empty lists. This is a valid state. |
| VoIP.ms rate limit (`api_limit_exceeded`) | Propagated as `VoipMsError`. SSE error event sent. User retries manually. |
| Unknown/new VoIP.ms response fields | Pydantic models use `model_config = {"extra": "ignore"}` — unknown fields are silently dropped. |
| Snapshot store grows unbounded | MVP: no limit. Future: TTL-based expiry (see CD-006). |
| Database unavailable during capture | Snapshot row creation fails, 500 error returned before any VoIP.ms calls are made. |
| Capture fails mid-collection | Snapshot row updated to `FAILED` with error message. Partial data is not persisted. |

---

## Test Plan

### Backend Unit Tests

**`tests/test_voipms_client_snapshot.py`** — New client methods:
- Each new method with mocked HTTP response (success case)
- Each `no_*` status code returns empty/default model (not an error)
- `_get_generic_list` handles various `no_*` statuses
- HTTP timeout raises `httpx.TimeoutException`
- `get_servers_info` with `server_pop` parameter

**`tests/test_snapshot_repository.py`:**
- `build_raw_data` assembles correctly from all-success results
- `build_raw_data` handles exceptions in individual results (populates `collection_errors`)
- `extract_did` returns correct DID for sub-account
- `compute_anomalies` returns empty list for healthy raw_data
- Each anomaly check triggers with synthetic raw_data dict (one test per flag):
  - `test_flag_not_registered`
  - `test_flag_server_not_recommended`
  - `test_flag_pop_mismatch`
  - `test_flag_zero_balance`
  - `test_flag_low_balance`
  - `test_flag_missing_failovers`
  - `test_flag_routing_to_system`
  - `test_flag_high_inbound_failure_rate`
  - `test_flag_no_inbound_cdr`
- Each anomaly check returns `None` for healthy data (negative test)

**`tests/test_snapshot_service.py`:**
- Uses a test SQLite database session (in-memory or tmp file)
- Full capture flow with mocked client, verify progress events emitted in order
- Verify `DiagnosticSnapshot` row persisted with `status=COMPLETE` after capture
- Verify `DiagnosticSnapshot` row has `status=FAILED` and `error` set on failure
- `list_snapshots` returns summaries sorted by `created_at` descending
- `get_report` returns `None` for unknown ID
- `get_report` returns `SnapshotReport` with anomalies deserialized from DB

**`tests/test_diagnostics_router.py`** — Extend existing file:
- Existing tests remain unchanged
- SSE endpoint returns correct event format (progress events + complete event)
- SSE endpoint returns error event on failure
- `GET /api/diagnostics/snapshots` returns list
- `GET /api/diagnostics/snapshots/{id}` returns 200 with report
- `GET /api/diagnostics/snapshots/{bad_id}` returns 404

### Frontend Tests

**`src/hooks/useSnapshot.test.ts`:**
- SSE connection opened on `capture()`
- Progress events update state
- Complete event sets report and status
- Error event sets error state
- Cleanup closes EventSource

**`src/pages/Diagnostic.test.tsx`:**
- Renders capture button in idle state
- Shows progress bar during capture
- Renders report sections after completion
- Shows error state with retry
- `autoCapture=true` query param triggers capture on mount
- Past snapshots list renders

---

## Compliance Notes

- **No PII in logs**: CDR data (phone numbers, caller IDs) must not appear in application logs. Log only: snapshot ID, phase name, error types (without payloads).
- **CDR data in database**: Snapshots persist CDR records (phone numbers, caller IDs, call times) in the `diagnostic_snapshots` table's `raw_data` JSON column. This creates a data retention obligation. See new compliance debt entry CD-006 below.
- **Generic errors**: SSE error events never expose VoIP.ms response details, phone numbers, or account info.
- **Credential safety**: `VoipMsClient` credentials from env vars only. Never included in snapshot data.
- **New compliance debt**: CD-006 — CDR data retention in diagnostic snapshots. Add to `product-knowledge/compliance-debt.md`:

```markdown
## CD-006: CDR Data in Diagnostic Snapshots (P2)
**Added**: 2026-03-05
**Feature**: VoIP Diagnostic Tool
**Risk**: Diagnostic snapshots persist CDR records (phone numbers, caller IDs,
call times) in the database indefinitely. No TTL, no automated cleanup, no
user-facing deletion.
**Remediation**:
- Add TTL-based expiry (e.g., 90 days) with a background cleanup task
- Add manual snapshot deletion endpoint
- Consider stripping or hashing PII in CDR data after analysis window
```

---

## Standards Gate

| Standard | Status | Notes |
|----------|--------|-------|
| Backend Layered Architecture | **PASS** | Client → Repository → Service → Router. New methods follow existing pattern. |
| Frontend State Management | **PASS** | Custom hooks with `useQuery` + `EventSource`. No Redux/Zustand. Components consume hooks only. |
| Type Flow | **PASS** | Python models → OpenAPI → orval → TypeScript. No hand-written API types. |
| Quality Gate | **PENDING** | Must pass all lint/format/test checks before completion. |
| Compliance Awareness | **PASS** | No PII in logs, transient storage, generic errors. No new compliance debt. |

---

## Task Breakdown

### Backend (9 tasks)

1. **Add VoipMsServerInfo.server_recommended field** — Existing model is missing `server_recommended`. Add it.
2. **Add VoipMsRegistrationEntry fields** — Existing model is missing `server_pop`, `register_transport`, `register_useragent`, `server_shortname`, `server_hostname`, `server_country`. Add needed fields.
3. **Add new raw API response models** to `app/models/diagnostics.py` — Balance advanced, caller ID filtering, time conditions, voicemails, ring groups, IVRs, forwardings.
4. **Add new client methods** to `app/clients/voipms.py` — 10+ new methods. Update `get_servers_info` signature.
5. **Create snapshot models** — `app/models/snapshot.py` with `DiagnosticSnapshot` (SQLModel table), `SnapshotProgress`, `AnomalyFlag`, `SnapshotSummary`, `SnapshotReport` (Pydantic API models), enums.
6. **Create Alembic migration** — `alembic revision --autogenerate -m "add diagnostic_snapshots table"`. Verify generated SQL matches spec.
7. **Create snapshot repository** — `app/repositories/snapshot.py` with `build_raw_data`, `extract_did`, `compute_anomalies`, all anomaly check functions.
8. **Create snapshot service** — `app/services/snapshot.py` with `capture` (async generator + DB persistence), `list_snapshots`, `get_report`. Receives `Session` via DI.
9. **Add snapshot endpoints** to `app/routers/diagnostics.py` — SSE capture, list, get. Inject `Session` via `Depends(get_session)`.

### Backend Tests (4 tasks)

10. **Client method tests** — `tests/test_voipms_client_snapshot.py`
11. **Snapshot repository tests** — `tests/test_snapshot_repository.py` (including all anomaly flag tests against `raw_data` dicts)
12. **Snapshot service tests** — `tests/test_snapshot_service.py` (uses test DB session, verifies rows persisted with correct status)
13. **Snapshot router tests** — Extend `tests/test_diagnostics_router.py`

### Frontend (5 tasks)

14. **Type generation** — Run orval after backend endpoints are live
15. **Snapshot hooks** — `useSnapshot.ts`, `useSnapshots.ts`
16. **Diagnostic page** — `src/pages/Diagnostic.tsx` with report sections
17. **DiagnosticsCard enhancement** — Add "Run Full Diagnostic" link
18. **Routing** — Add `/diagnostic` route to `App.tsx`

### Frontend Tests (2 tasks)

19. **Hook tests** — `useSnapshot.test.ts`
20. **Page tests** — `Diagnostic.test.tsx`

### Quality Gate (1 task)

21. **Run all lint/format/test checks** and fix violations.
