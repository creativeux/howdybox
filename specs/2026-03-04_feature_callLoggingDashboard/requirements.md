# Requirements: Call Logging Dashboard

## Goal
Give parents a clear, friendly view of their child's phone activity — who called, when, whether it was answered, and whether the caller is known.

## User Stories

### US-1: View call history
**As a** parent, **I want to** see a chronological list of incoming and outgoing calls **so that** I know who my child is talking to and when.

**Acceptance Criteria:**
- Display calls with: date/time, phone number, direction (incoming/outgoing), duration, and disposition (answered, missed, busy, failed)
- Default view shows most recent calls first
- Paginated or infinite-scroll for large histories
- Date range filter to narrow the view

### US-2: Caller identification
**As a** parent, **I want to** see contact names next to phone numbers **so that** I can quickly recognize known callers vs unknown numbers.

**Acceptance Criteria:**
- If a phone number matches a whitelist contact, display the contact name
- Unknown numbers display the raw phone number with a visual indicator (e.g., "Unknown")
- Caller ID from the carrier (`callerid` field) shown as secondary info when available

### US-3: Missed call visibility
**As a** parent, **I want to** quickly see missed calls **so that** I can follow up on calls my child didn't answer.

**Acceptance Criteria:**
- Missed calls (disposition: NOANSWER) are visually distinct (color, icon, or badge)
- Filter/tab to view only missed calls
- Count of missed calls since last viewed (stretch goal)

### US-4: Basic call stats
**As a** parent, **I want to** see simple call activity stats **so that** I understand usage patterns at a glance.

**Acceptance Criteria:**
- Total calls in selected period (incoming vs outgoing breakdown)
- Total talk time in selected period
- Most frequent callers (top 3-5 numbers/contacts)

## Non-Goals (This Phase)
- Call recording playback
- SMS/MMS log
- Real-time call notifications
- Exporting call history (CSV) — deferred to v1.5
- AI-powered call content analysis — deferred to v1.1

## Data Source
- VoIP.ms `getCDR` API endpoint
- Required params: `date_from`, `date_to`, `timezone`
- Available fields: `date`, `callerid`, `destination`, `description`, `account`, `disposition`, `duration`, `seconds`, `rate`, `total`, `uniqueid`

## Success Criteria
Parents can quickly see who called, when, and whether it was answered — without needing to understand telecom terminology or visit the VoIP.ms portal.
