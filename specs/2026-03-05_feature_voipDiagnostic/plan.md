# Plan: VoIP Diagnostic Tool

## Overview

Build a diagnostic snapshot system: exhaustive VoIP.ms state collection for a DID + sub-account, rendered as a structured configuration report in the browser with inline anomaly flags. Triggerable from the phone status card on the dashboard and from a dedicated diagnostic page. This is also a **forcing function** for VoIP.ms API client completeness.

The MVP is: **collect everything → show a readable report → flag what looks wrong**. Pluggable analysis modules (inbound call failure diagnosis, etc.) come later on top of this data.

## Architecture Notes

**Architect perspective:**
- Snapshot is a value object — immutable once created. The report is a rendering of the snapshot, not a separate data model.
- Anomaly flags are simple functions: `(snapshot) -> Flag | None`. No framework, no registry — just a list of checks evaluated when rendering.
- Follows the existing three-layer backend pattern. Snapshot collection lives in the service layer (orchestrates client calls). Report rendering is frontend-only (snapshot data is sufficient).
- Extends `VoipMsClient` with ~15 new methods (many are simple GET wrappers)
- SSE for progress streaming during snapshot collection
- No new dependencies — `httpx` handles API calls, SSE is native to FastAPI via `StreamingResponse`
- The snapshot data model is designed to support future `Analyzer` modules without changes

**QA perspective:**
- VoIP.ms API returns `no_filter`, `no_timecondition`, `no_ringgroup`, etc. — these are valid "empty" states, not errors. Snapshot must normalize these to empty collections.
- Anomaly flags must be tested: each flag needs a test case with a synthetic snapshot that triggers it and one that doesn't.
- Snapshot should be serializable — enables test fixtures from real API responses and future persistence.
- SSE connection handling: what happens if the user navigates away mid-capture? Frontend should handle gracefully.

**Product perspective:**
- Primary entry point is the phone status card — where the user already looks when something seems wrong
- The diagnostic page is a full workspace for the report, not a separate tool
- Report should feel like a "system overview" — not a debugging terminal
- Anomaly flags are passive — they highlight, they don't alarm. Think yellow/red badges, not modal alerts.
- Technical audience first. Non-technical simplification is a future layer.

---

## Implementation Steps

### Backend

#### 1. VoIP.ms Client Methods (`app/clients/voipms.py`)

Extend `VoipMsClient` with all methods needed for complete snapshot collection:

```python
# DID & Sub-account
async def get_dids_info(self) -> dict
async def get_sub_accounts(self) -> dict
async def get_registration_status(self, account: str) -> dict
async def get_servers_info(self, server_pop: str | None = None) -> dict

# Call Records (get_cdr may already exist from Call Logging Dashboard)
async def get_cdr(self, date_from: str, date_to: str, **filters) -> dict

# Account
async def get_balance(self, advanced: bool = True) -> dict

# Routing Configuration
async def get_caller_id_filtering(self, account: str) -> dict
async def get_time_conditions(self, account: str) -> dict
async def get_ring_groups(self) -> dict
async def get_ivrs(self) -> dict
async def get_forwardings(self) -> dict
async def get_voicemails(self) -> dict
async def get_call_huntings(self) -> dict
async def get_queues(self) -> dict
async def get_disas(self) -> dict
async def get_sip_uris(self) -> dict
```

Each method handles `no_*` status codes by returning empty results (not raising errors).

#### 2. Snapshot Models (`app/models/snapshot.py`)

```python
class VoipSnapshot(BaseModel):
    """Immutable point-in-time capture of all VoIP.ms state for a DID + sub-account."""
    id: str                          # UUID
    timestamp: str                   # ISO 8601
    did: str                         # e.g. "7207221131"
    sub_account: str                 # e.g. "528494_rotary"

    # Phase 1: DID & Sub-account
    did_config: dict                 # getDIDsInfo response (single DID)
    sub_account_config: dict         # getSubAccounts response (single sub-account)
    registration: dict               # getRegistrationStatus response
    server_info: dict                # getServersInfo response for the DID's POP

    # Phase 2: Call Records
    cdr_inbound: list[dict]          # getCDR inbound records (48h)
    cdr_all: list[dict]              # getCDR all records (48h)

    # Phase 3: Account Health
    balance: dict                    # getBalance response

    # Phase 4: Routing Configuration
    caller_id_filters: list[dict]    # empty list if none
    time_conditions: list[dict]
    ring_groups: list[dict]
    ivrs: list[dict]
    forwardings: list[dict]
    voicemails: list[dict]
    call_huntings: list[dict]
    queues: list[dict]
    disas: list[dict]
    sip_uris: list[dict]

    # Meta
    raw_responses: dict[str, dict]   # method_name → full raw API response
    collection_errors: dict[str, str] # method_name → error message (if any call failed)

class SnapshotPhase(StrEnum):
    DID_CONFIG = "did_config"
    CALL_RECORDS = "call_records"
    ACCOUNT_HEALTH = "account_health"
    ROUTING_CONFIG = "routing_config"

class SnapshotProgress(BaseModel):
    phase: SnapshotPhase
    message: str
    phase_number: int        # 1-4
    total_phases: int        # 4

class SnapshotSummary(BaseModel):
    """Lightweight model for listing past snapshots."""
    id: str
    timestamp: str
    did: str
    sub_account: str
    collection_error_count: int
```

#### 3. Anomaly Flag Models (`app/models/snapshot.py`)

```python
class AnomalySeverity(StrEnum):
    CRITICAL = "critical"    # Likely broken
    WARNING = "warning"      # Unusual / worth investigating
    INFO = "info"            # Informational

class AnomalyFlag(BaseModel):
    field: str               # Which config field this applies to (e.g. "did_config.routing")
    section: str             # Report section (e.g. "DID Configuration")
    severity: AnomalySeverity
    title: str               # Short label (e.g. "Server Not Recommended")
    detail: str              # Explanation (e.g. "Denver 1 is not a recommended server...")

class SnapshotReport(BaseModel):
    """Snapshot + computed anomaly flags. Returned by the API for report rendering."""
    snapshot: VoipSnapshot
    anomalies: list[AnomalyFlag]
```

#### 4. Snapshot Repository (`app/repositories/snapshot.py`)

- `SnapshotRepository.normalize_response(method: str, response: dict) -> list[dict] | dict`
  - Handles `no_*` status codes → empty lists
  - Extracts the data payload from each API response
- `SnapshotRepository.build_snapshot(did, sub_account, responses, errors) -> VoipSnapshot`
  - Assembles all normalized responses into the snapshot structure
- `SnapshotRepository.compute_anomalies(snapshot: VoipSnapshot) -> list[AnomalyFlag]`
  - Runs all anomaly flag checks against the snapshot
  - Each check is a simple function, listed in a flat list — no framework needed

#### 5. Snapshot Service (`app/services/snapshot.py`)

```python
class SnapshotService:
    async def capture(self, did: str, sub_account: str) -> AsyncGenerator[SnapshotProgress | SnapshotReport]:
        """Collects all VoIP.ms data. Yields progress events, then the report."""

        # Phase 1: DID & Sub-account Config
        yield SnapshotProgress(phase="did_config", ...)
        did_info = await self.client.get_dids_info()
        sub_accounts = await self.client.get_sub_accounts()
        registration = await self.client.get_registration_status(sub_account)
        server_info = await self.client.get_servers_info(server_pop=did_pop)

        # Phase 2: Call Records
        yield SnapshotProgress(phase="call_records", ...)
        cdr_inbound = await self.client.get_cdr(date_from, date_to, calltype="incoming")
        cdr_all = await self.client.get_cdr(date_from, date_to)

        # Phase 3: Account Health
        yield SnapshotProgress(phase="account_health", ...)
        balance = await self.client.get_balance(advanced=True)

        # Phase 4: Routing Configuration (parallelized)
        yield SnapshotProgress(phase="routing_config", ...)
        routing_results = await asyncio.gather(
            self.client.get_caller_id_filtering(sub_account),
            self.client.get_time_conditions(sub_account),
            self.client.get_ring_groups(),
            self.client.get_ivrs(),
            self.client.get_forwardings(),
            self.client.get_voicemails(),
            self.client.get_call_huntings(),
            self.client.get_queues(),
            self.client.get_disas(),
            self.client.get_sip_uris(),
            return_exceptions=True,
        )

        snapshot = self.repository.build_snapshot(did, sub_account, all_responses, errors)
        anomalies = self.repository.compute_anomalies(snapshot)
        yield SnapshotReport(snapshot=snapshot, anomalies=anomalies)

    def get_report(self, snapshot: VoipSnapshot) -> SnapshotReport:
        """Recompute anomalies for an existing snapshot (for re-viewing)."""
        anomalies = self.repository.compute_anomalies(snapshot)
        return SnapshotReport(snapshot=snapshot, anomalies=anomalies)
```

#### 6. Router (`app/routers/diagnostic.py`)

```python
# Snapshot capture
@router.get("/api/diagnostic/snapshot")
async def capture_snapshot(service: SnapshotService = Depends()):
    """SSE endpoint — streams progress events, then the complete SnapshotReport."""

# Snapshot history
@router.get("/api/diagnostic/snapshots")
async def list_snapshots() -> list[SnapshotSummary]:
    """List past snapshots (MVP: in-memory store)."""

@router.get("/api/diagnostic/snapshots/{snapshot_id}")
async def get_snapshot(snapshot_id: str) -> SnapshotReport:
    """Retrieve a specific snapshot with recomputed anomaly flags."""
```

#### 7. Tests

- `tests/test_voipms_client_methods.py` — Each new client method with mocked HTTP. Test `no_*` status handling.
- `tests/test_snapshot_repository.py` — Response normalization, snapshot assembly, anomaly flag computation.
- `tests/test_snapshot_service.py` — Full capture flow with mocked client, progress event generation, error handling mid-capture.
- `tests/test_anomaly_flags.py` — One test per flag: synthetic snapshot that triggers it and one that doesn't.
- `tests/test_diagnostic_router.py` — SSE format, snapshot retrieval, list endpoint.

### Frontend

#### 8. Type Generation
- Run `pnpm run generate-api` after backend endpoints are live
- Generates TypeScript types for `VoipSnapshot`, `SnapshotReport`, `AnomalyFlag`, `SnapshotProgress`, etc.

#### 9. Custom Hooks

```typescript
// src/hooks/useSnapshot.ts
function useSnapshot() {
  // Connects to SSE endpoint, tracks progress, returns completed SnapshotReport
  // Returns: { capture, status, progress, report, error }
}

function useSnapshots() {
  // Fetches list of past snapshots
  // Returns: { snapshots, isLoading }
}

function useSnapshotReport(snapshotId: string) {
  // Fetches a specific snapshot report (with anomaly flags)
  // Returns: { report, isLoading }
}
```

#### 10. Phone Status Card — Dashboard Entry Point

The phone status card on the dashboard (which shows registration status, DID, etc.) gains a diagnostic action:

```
┌──── Phone Status ─────────────────────┐
│ (720) 722-1131                        │
│ Registered · Denver 1                 │
│ Grandstream HT801V2                   │
│                                       │
│                    [Run Diagnostic ▸]  │
└───────────────────────────────────────┘
```

- **"Run Diagnostic"** navigates to `/diagnostic` and auto-triggers snapshot capture
- Alternatively, could be a link that navigates to the diagnostic page (no auto-trigger) — defer exact interaction to spec phase
- The phone status card itself may not exist yet (dashboard is not built). This feature defines the card's diagnostic affordance; the card's basic display (DID, registration status) may be built alongside or prior.

#### 11. Diagnostic Page (`src/pages/Diagnostic.tsx`)

```
┌──────────────────────────────────────────────────────┐
│ VoIP Diagnostic                                       │
│                                                        │
│ [Capture Snapshot]                                     │
│                                                        │
│ ┌─────────────── Capture Progress ──────────────────┐  │
│ │ ■■■■■■■■■░░░░░ Phase 3/4                          │  │
│ │ Checking account health...                         │  │
│ └────────────────────────────────────────────────────┘  │
│                                                        │
│ ┌─────────────── Configuration Report ──────────────┐  │
│ │ Captured: 2026-03-05 04:30 UTC                     │  │
│ │ DID: (720) 722-1131 · Sub: 528494_rotary           │  │
│ │                                                     │  │
│ │ ┌── DID Configuration ──────────────────────────┐  │  │
│ │ │ Routing:    account:528494_rotary              │  │  │
│ │ │ Failover (busy):        Voicemail 1            │  │  │
│ │ │ Failover (unreachable): Voicemail 1            │  │  │
│ │ │ Failover (no answer):   Voicemail 1            │  │  │
│ │ │ POP Server: Denver 1 ⚠ Not Recommended         │  │  │
│ │ │ Dial Time:  60s                                │  │  │
│ │ │ CNAM:       Enabled                            │  │  │
│ │ │ ▶ Raw JSON                                     │  │  │
│ │ └───────────────────────────────────────────────┘  │  │
│ │                                                     │  │
│ │ ┌── Sub-account ────────────────────────────────┐  │  │
│ │ │ Account:  528494_rotary                        │  │  │
│ │ │ Codecs:   ulaw, g729                           │  │  │
│ │ │ NAT:      Yes                                  │  │  │
│ │ │ Max Expiry: 3600s                              │  │  │
│ │ │ Device:   ATA (Grandstream HT801V2)            │  │  │
│ │ │ ▶ Raw JSON                                     │  │  │
│ │ └───────────────────────────────────────────────┘  │  │
│ │                                                     │  │
│ │ ┌── Registration ───────────────────────────────┐  │  │
│ │ │ Status:     ✓ Registered                       │  │  │
│ │ │ Server:     Denver 1 (208.100.60.32)           │  │  │
│ │ │ Transport:  TCP                                │  │  │
│ │ │ Client IP:  76.154.8.5:54294                   │  │  │
│ │ │ User Agent: Grandstream HT801V2 1.0.1.16       │  │  │
│ │ │ Next Reg:   2026-03-05 10:21:05                │  │  │
│ │ │ ▶ Raw JSON                                     │  │  │
│ │ └───────────────────────────────────────────────┘  │  │
│ │                                                     │  │
│ │ ┌── Account Health ─────────────────────────────┐  │  │
│ │ │ Balance:    $11.67                             │  │  │
│ │ │ Spent Today: $0.00 · 1 call · 6s              │  │  │
│ │ │ Spent Total: $0.22 · 29 calls · 22m22s        │  │  │
│ │ │ ▶ Raw JSON                                     │  │  │
│ │ └───────────────────────────────────────────────┘  │  │
│ │                                                     │  │
│ │ ┌── Call Records (48h) ─────────────────────────┐  │  │
│ │ │ Inbound:  16 calls                             │  │  │
│ │ │   Answered:    4 (25%)                         │  │  │
│ │ │   No Answer:  10 (63%) ⚠ High failure rate     │  │  │
│ │ │   Busy:        2 (13%)                         │  │  │
│ │ │ Outbound: 13 calls                             │  │  │
│ │ │   Answered:   12 (92%)                         │  │  │
│ │ │   No Answer:   1 (8%)                          │  │  │
│ │ │ ▶ Full CDR Table                               │  │  │
│ │ │ ▶ Raw JSON                                     │  │  │
│ │ └───────────────────────────────────────────────┘  │  │
│ │                                                     │  │
│ │ ┌── Routing Configuration ──────────────────────┐  │  │
│ │ │ Caller ID Filters: None                        │  │  │
│ │ │ Time Conditions:   None                        │  │  │
│ │ │ Ring Groups:       None                        │  │  │
│ │ │ IVRs:              None                        │  │  │
│ │ │ Forwardings:       None                        │  │  │
│ │ │ Voicemails:        2 boxes (Test, Test2)       │  │  │
│ │ │ Call Huntings:     None                        │  │  │
│ │ │ Queues:            None                        │  │  │
│ │ │ DISAs:             None                        │  │  │
│ │ │ SIP URIs:          None                        │  │  │
│ │ │ ▶ Voicemail Details                            │  │  │
│ │ │ ▶ Raw JSON                                     │  │  │
│ │ └───────────────────────────────────────────────┘  │  │
│ │                                                     │  │
│ │ Anomalies (2)                                      │  │
│ │ ⚠ Server Not Recommended — Denver 1 POP 88         │  │
│ │ ⚠ High Inbound Failure Rate — 75% of calls failed  │  │
│ └────────────────────────────────────────────────────┘  │
│                                                        │
│ Past Snapshots                                         │
│ ┌────────────────────────────────────────────────────┐  │
│ │ 2026-03-05 04:30 · (720) 722-1131 · 2 anomalies   │  │
│ └────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────┘
```

Key UX points:
- **Configuration report, not analysis report** — presents what *is*, flags what looks *unusual*
- Each section has human-readable fields with expandable raw JSON
- Anomaly badges appear inline next to the relevant field AND in a summary at the bottom
- CDR section shows a disposition summary, not individual records (full CDR table is expandable)
- Phone status card on dashboard provides the entry point; this page is the destination

#### 12. Routing
- Add `/diagnostic` route in `App.tsx`
- Phone status card links to `/diagnostic` (with optional `?autoCapture=true` query param)

#### 13. Frontend Tests
- `src/hooks/useSnapshot.test.ts` — SSE connection, progress tracking, report completion
- `src/pages/Diagnostic.test.tsx` — Component render tests for each state (idle, capturing, report, history)
- Test anomaly flag rendering (badge placement, severity colors)

---

## Open Questions

1. **CDR calltype parameter**: Today's diagnostic used `calltype=incoming` which worked, but `calltype=1` and `calltype=2` returned `invalid_calltype`. Need to verify the valid values from the API reference.
2. **Snapshot persistence**: In-memory for MVP is lost on restart. Options: localStorage on frontend, or skip persistence and just show the latest. Defer to spec phase.
3. **API rate limiting**: 18+ calls in ~10 seconds. Phase 4 parallelization with `asyncio.gather` helps speed but may worsen rate limit risk. Need to test empirically.
4. **Phone status card prerequisite**: The dashboard and phone status card don't exist yet. Do we build a minimal card as part of this feature, or does this depend on a dashboard feature being built first?
5. **Dashboard capture UX**: Should "Run Diagnostic" on the status card (a) navigate to `/diagnostic` and auto-start, (b) navigate to `/diagnostic` without auto-starting, or (c) show a modal/inline progress on the dashboard? Option (a) seems simplest.

## Dependencies

- Extends `VoipMsClient` (shared with Call Logging Dashboard)
- Phone status card on dashboard (may need to be a minimal placeholder if dashboard isn't built yet)
- No dependency on other features (contacts, parental controls)
- No new Python dependencies
- No database tables for MVP

## Risks

- **API rate limiting**: Mitigated by Phase 4 parallelization (fewer wall-clock seconds) and optional inter-phase delays
- **Snapshot staleness**: A snapshot is a point-in-time capture. Mitigated by showing timestamp prominently and making re-capture easy.
- **Anomaly flag noise**: Too many false-positive flags could erode trust. Start conservative — only flag things that are clearly unusual. Can always add more flags later.
- **VoIP.ms API instability**: API is unversioned. Mitigated by per-method error handling — a single failed call populates `collection_errors` but doesn't break the snapshot.
