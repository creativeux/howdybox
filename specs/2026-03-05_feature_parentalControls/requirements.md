# Parental Controls — Requirements

## Goal

Give parents control over who can reach their child's phone and when, enforced at the VoIP.ms level so the child cannot bypass restrictions. The phone operates in allowlist-only mode: only pre-approved contacts ring through.

## Users

- **Parent** — configures and manages controls via the HowdyBox dashboard
- **Child** — uses the phone; has no access to the dashboard or controls

## Success Criteria

1. Parent can manage an allowlist of approved phone numbers per phone (DID)
2. Inbound calls from non-allowlisted numbers are sent to voicemail
3. Inbound calls from allowlisted numbers ring the phone
4. Parent can set a time-of-day schedule; outside of active hours, all calls (including allowlisted) go to voicemail or get a busy signal
5. International outbound calling is locked at the sub-account level
6. All restrictions are enforced at the VoIP.ms level (not application-layer)
7. Changes take effect immediately (single API call round-trip)
8. Our database is the single source of truth for all parental controls data (contacts, schedules, enabled state). VoIP.ms is a downstream enforcement target — we push configuration to it, never read it back to reconcile. The `voipms_filtering_id` and `voipms_tc_id` columns exist solely to reference VoIP.ms records for updates/deletes.

## Scope — In

- Allowlist management (add/remove/list approved contacts per DID)
- Contact display names (stored locally, linked to DID + phone number)
- Time-of-day schedule (active hours per DID)
- Lock international dialing on sub-account
- Default DID routing to voicemail for non-allowlisted callers

## Scope — Out (Future)

- Outbound call restrictions (no VoIP.ms API support; rotary phone friction is sufficient for MVP)
- Schedule bypass for specific contacts (e.g., parents always ring through)
- Blocklist mode or hybrid allow/block mode
- Voicemail management (separate spec)
- Nomorobo / spam database integration (separate spec)
- Multiple schedules per DID (e.g., weekday vs. weekend)

## Functional Requirements

### FR-1: Allowlist Management

- Parent can add a phone number to a DID's allowlist with a display name
- Parent can remove a phone number from a DID's allowlist
- Parent can view all allowlisted numbers for a DID with display names
- Adding a contact creates a `CallerIDFiltering` rule in VoIP.ms routing to `account:<sub_account>`
- Removing a contact deletes the corresponding `CallerIDFiltering` rule
- Display names are stored in our database, keyed by `(did, phone_number)` — VoIP.ms `note` field may also be set but is not the source of truth for display

### FR-2: Default Routing (Non-Allowlisted Callers)

- When parental controls are enabled, the DID's default routing is set to `vm:<voicemail_id>` (send to voicemail)
- This is configured via `setDIDRouting`
- Requires a voicemail box to exist for the DID (dependency on voicemail setup)

### FR-3: Time-of-Day Schedule

- Parent can define active hours (start time, end time) for a DID
- Outside active hours, all inbound calls route to voicemail or busy signal (parent's choice)
- Implemented via VoIP.ms `setTimeCondition` wrapping the DID routing
- During active hours: normal routing (allowlisted → phone, others → voicemail)
- Outside active hours: all calls → voicemail or busy
- Schedule metadata (label, parent's preferred after-hours behavior) stored in our database, linked to DID

### FR-4: Lock International Dialing

- When parental controls are enabled, the sub-account's `lock_international` setting is turned on via `setSubAccount`
- This is a one-time configuration, verified on controls setup

### FR-5: Controls Toggle

- Parent can enable/disable parental controls for a DID
- **Disabling**: restores DID default routing to `account:<sub_account>` (all calls ring through, bypassing filtering rules). Deletes time conditions (no toggle available in VoIP.ms). CallerIDFiltering rules are left in place — they become inert when the default route already rings the phone. This preserves the allowlist for re-enabling.
- **Enabling**: sets DID default routing to `vm:<voicemail_id>`, re-creates time conditions from local schedule data, verifies international lock. CallerIDFiltering rules are already in place from initial setup (or re-pushed from our DB if missing).
- Enabled/disabled state is stored in our database (not derived from VoIP.ms state)

## Non-Functional Requirements

- **NFR-1**: All VoIP.ms API calls must be idempotent or safely retryable
- **NFR-2**: API errors from VoIP.ms must surface clearly to the parent (e.g., "Failed to add contact — VoIP.ms unreachable")
- **NFR-3**: No PII in logs — phone numbers may appear in structured logs but never in error messages returned to the frontend
- **NFR-4**: Our database is the source of truth for contacts, schedules, and enabled state. VoIP.ms is a write target only — we push to it, never sync back. If VoIP.ms state drifts (e.g., manual portal edits), we accept the drift until the parent next saves in HowdyBox, which re-pushes. No polling or drift detection — VoIP.ms has no webhooks. Revisit if drift becomes a real problem.

## Data Flow Principle

**Our DB → VoIP.ms (push-only, never sync back)**

All parental controls data originates in our database. VoIP.ms is a downstream enforcement target. When the parent adds a contact, we write to our DB first, then push a `CallerIDFiltering` rule to VoIP.ms. We store the returned `filtering_id` as a reference for future updates/deletes — but we never read VoIP.ms state to populate our UI or reconcile data.

If VoIP.ms state drifts (e.g., a rule is manually deleted in the VoIP.ms portal), the fix is to re-push from our DB, not to import from VoIP.ms.

## VoIP.ms API Mapping

All interactions are **write/push**. Read calls are only used for verification or diagnostics, never as a data source for the UI.

| Feature | API Function | Direction |
|---------|-------------|-----------|
| Add to allowlist | `setCallerIDFiltering` | Push |
| Remove from allowlist | `delCallerIDFiltering` | Push |
| Set default routing | `setDIDRouting` | Push |
| Create schedule | `setTimeCondition` | Push |
| Remove schedule | `delTimeCondition` | Push |
| Lock international | `setSubAccount(lock_international=...)` | Push |
| Verify state (diagnostics only) | `getCallerIDFiltering`, `getDIDsInfo`, `getTimeConditions`, `getSubAccounts` | Read (diagnostic) |

## Data Model (Local Database — Source of Truth)

### `parental_controls`
| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key |
| `did` | string | DID number (unique) |
| `sub_account_id` | string | VoIP.ms sub-account ID |
| `enabled` | boolean | Whether controls are currently active |
| `created_at` | datetime | |
| `updated_at` | datetime | |

### `allowed_contact`
| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key |
| `did` | string | DID number (FK to `parental_controls.did`) |
| `phone_number` | string | The allowed phone number |
| `display_name` | string | Parent-assigned contact name |
| `voipms_filtering_id` | string | VoIP.ms CallerIDFiltering ID (reference for push operations) |
| `created_at` | datetime | |

### `phone_schedule`
| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key |
| `did` | string | DID number (FK to `parental_controls.did`) |
| `label` | string | Schedule name (e.g., "School nights") |
| `active_start` | time | Start of active hours (e.g., 08:00) |
| `active_end` | time | End of active hours (e.g., 20:00) |
| `after_hours_action` | enum | `voicemail` or `busy` |
| `voipms_tc_id` | string | VoIP.ms TimeCondition ID (reference for push operations) |
| `created_at` | datetime | |
| `updated_at` | datetime | |
