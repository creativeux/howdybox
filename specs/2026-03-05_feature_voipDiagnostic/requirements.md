# Requirements: VoIP Diagnostic Tool

## Problem Statement

Diagnosing VoIP issues requires querying 18+ VoIP.ms API endpoints and cross-referencing the results. Today this was done manually with curl commands to diagnose an incoming call failure (see `docs/voipms/diagnostic-report-2026-03-05.md`). HowdyBox should automate the data collection, present the full configuration state in a readable report, and flag anything that looks anomalous — giving the user (or support) a baseline to reason about before diving into issue-specific analysis.

## Goal

Build a diagnostic snapshot system that:

1. **Collects everything** — Exhaustive VoIP.ms state capture for a DID + sub-account. Always pulls the full picture.
2. **Presents a configuration report** — Renders all collected data in a structured, browsable format in the app. Each configuration section is human-readable, not raw JSON.
3. **Flags anomalies** — Inline annotations on configurations that appear unusual or problematic (e.g., server marked "Not Recommended", DID POP mismatching registration POP, zero balance, missing failovers). These are health-check flags, not root-cause diagnoses.

Issue-specific analysis (e.g., "diagnose why inbound calls fail") is a subsequent step built on top of the snapshot data. The MVP focuses on reliable data collection and clear presentation.

## Success Criteria

1. **Complete state capture**: A snapshot captures every VoIP.ms API response relevant to a DID + sub-account, preserving raw data for current viewing and future analysis.
2. **Readable report**: The snapshot renders as a structured configuration report — not a JSON dump. Each section (DID config, sub-account, registration, routing, CDR summary, balance) is presented with labeled fields and human-friendly formatting.
3. **Anomaly visibility**: Configurations that deviate from expected/healthy norms are visually flagged so they stand out without requiring the user to know what to look for.
4. **VoIP.ms client completeness**: The `VoipMsClient` supports all 18+ API methods after this feature — a forcing function for API coverage.
5. **Triggerable from dashboard**: The phone status card on the main dashboard offers a path to run diagnostics, in addition to a dedicated diagnostic page.

## User Stories

### US-1: Trigger Snapshot from Dashboard
**As** a HowdyBox user,
**I want** to trigger a diagnostic snapshot from the phone status card on the dashboard,
**So that** I can quickly capture system state when something seems wrong without navigating away.

**Acceptance criteria**:
- Phone status card on the dashboard has a "Run Diagnostic" action (button, link, or menu item)
- Clicking it either captures inline (with progress) or navigates to the diagnostic page and starts capture
- After capture completes, user sees the configuration report (on the diagnostic page)

### US-2: Capture Snapshot from Diagnostic Page
**As** a HowdyBox user,
**I want** to capture a diagnostic snapshot from a dedicated diagnostic page,
**So that** I have a focused workspace for viewing diagnostics and past snapshots.

**Acceptance criteria**:
- Dedicated `/diagnostic` page with a "Capture Snapshot" action
- Progress indicator shows which collection phase is running (4 phases)
- Process completes within 30 seconds (API rate limits permitting)
- Snapshot includes all raw API responses, timestamped

### US-3: View Configuration Report
**As** a HowdyBox user or technical support person,
**I want** to view the snapshot as a structured configuration report in the browser,
**So that** I can see the full VoIP state at a glance and spot issues.

**Acceptance criteria**:
- Report is organized by section (not by API method): DID, Sub-account, Registration, Account Health, Routing, Call Records
- Each field is labeled with a human-readable name (not API field names)
- Values are formatted appropriately (phone numbers, dates, durations, currency)
- Anomalous values are visually flagged (color, icon, or badge) with a brief explanation
- Expandable raw JSON available per section for technical users
- Report is timestamped

### US-4: Snapshot History
**As** a HowdyBox user,
**I want** to access previous snapshots,
**So that** I can compare state over time when issues recur.

**Acceptance criteria**:
- List of past snapshots with timestamps on the diagnostic page
- Can re-open any previous snapshot's configuration report
- Snapshots persisted in PostgreSQL (`diagnostic_snapshots` table)

## Snapshot Data Requirements

The snapshot captures the complete VoIP.ms state. Collection is organized into phases for progress reporting, but the output is a single unified data structure.

### Phase 1: DID & Sub-account Configuration
| API Method | Data Captured |
|------------|---------------|
| `getDIDsInfo` | DID routing, failovers, POP, billing, order status |
| `getSubAccounts` | Sub-account config (codecs, NAT, device type, restrictions) |
| `getRegistrationStatus` | Registration state, POP, transport, user agent, IP |
| `getServersInfo` | POP server details and recommended status |

### Phase 2: Call Records
| API Method | Data Captured |
|------------|---------------|
| `getCDR` (inbound, 48h) | Inbound call records — dispositions, durations, call logs |
| `getCDR` (all, 48h) | All call records for cross-direction correlation |

### Phase 3: Account Health
| API Method | Data Captured |
|------------|---------------|
| `getBalance` (advanced) | Account balance, spend, call counts |

### Phase 4: Routing Configuration
| API Method | Data Captured |
|------------|---------------|
| `getCallerIDFiltering` | Caller ID filter rules |
| `getTimeConditions` | Time-based routing rules |
| `getRingGroups` | Ring group members and failure actions |
| `getIVRs` | IVR timeout/invalid actions |
| `getForwardings` | Forwarding destinations |
| `getVoicemails` | Voicemail box existence and config |
| `getCallHuntings` | Call hunting members and failure actions |
| `getQueues` | Queue join-when-empty behavior |
| `getDISAs` | DISA existence |
| `getSIPURIs` | SIP URI existence |

## Anomaly Flags (MVP)

These are inline health-check annotations on the configuration report. Not a diagnosis engine — just "this looks unusual" flags.

| Flag | Condition | Display |
|------|-----------|---------|
| Server not recommended | POP server has `server_recommended: "No"` | Warning badge on server info |
| POP mismatch | DID POP ≠ registration POP | Warning badge on both sections |
| Low/zero balance | Account balance ≤ $1.00 | Warning/critical badge on balance |
| Not registered | `registered: "no"` | Critical badge on registration |
| Missing failovers | Any failover field is empty or `noservice` | Warning badge on DID config |
| DID routing to system action | Routing = `sys:busy`/`hangup`/`noservice`/`disconnected` | Critical badge on DID routing |
| High inbound failure rate | > 50% of inbound CDR in 48h are non-ANSWERED | Warning badge on CDR summary |
| No inbound CDR | Zero inbound records in 48h | Info badge on CDR section |

Additional flags can be added over time without architectural changes — each is just a `(snapshot) -> Flag | None` function.

## Future: Pluggable Analyzers (Not MVP)

The snapshot data model is designed to support future focused analysis modules:
- **Inbound Call Failure Analysis** — Decision tree for diagnosing incoming call issues (see `docs/voipms/diagnostic-report-2026-03-05.md` for the manual version)
- **Outbound Call Quality** — CDR analysis for outbound failures
- **Configuration Audit** — Best-practice checks
- **Cost Analysis** — Balance burn rate, per-call costs

These will implement an `Analyzer` protocol: `analyze(snapshot) -> AnalysisReport`. The snapshot data model won't need to change.

## Future: Guided Collection (Not MVP)

Eventually, the system could accept a problem description and optimize collection order or skip irrelevant phases. For now, always pull everything — it's fast enough and ensures no data is missed.

## Non-Goals (Deferred)

- Issue-specific root-cause analysis engine (future analyzer layer)
- Non-technical user presentation (future simplification layer)
- Automatic remediation (changing VoIP.ms settings via API)
- Continuous monitoring / alerting
- ATA-side diagnostics (Grandstream admin page scraping)

## Dependencies

- Extends `VoipMsClient` (shared with Call Logging Dashboard)
- Requires phone status card on dashboard (may need to be built or exist as a placeholder)
- No database dependency for MVP (snapshots stored in-memory or local storage)
- No dependency on other features (contacts, parental controls)
