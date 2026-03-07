# Guided Setup Wizard — Requirements

## Goal

Provide a step-by-step wizard that takes a non-technical parent from "I have nothing" to "my kid's phone rings and can make calls" in a single guided session. The wizard automates VoIP.ms provisioning via API, provides inline hardware assembly guidance, and validates the entire setup with a test call.

## Target User

Parents comfortable with basic home networking (plugging in a device, opening a browser) but not comfortable with SIP configuration, VoIP terminology, or telecom APIs. They should never need to open the VoIP.ms portal during setup.

## Deployment Mode

**Self-hosted (open source) only** for MVP. The user is responsible for:
- Creating their own VoIP.ms account
- Funding it (minimum $15 deposit, done through VoIP.ms portal — no API for self-funding)
- Setting up their API password and IP whitelisting

From there, HowdyBox automates everything else: sub-account creation, DID purchase, routing, E911. The hosted/managed version (v2.0) will use VoIP.ms reseller API to handle account provisioning and funding on the user's behalf.

## Success Criteria

1. A parent with zero VoIP experience can complete setup in under 30 minutes (excluding hardware shipping time).
2. At the end of the wizard, the phone rings on incoming calls and can make outgoing calls.
3. E911 is configured — dialing 911 reaches emergency services.
4. The user never needs to visit the VoIP.ms portal during the wizard flow (all provisioning is API-automated).
5. If any step fails, the user gets a clear error with remediation guidance — no dead ends.

---

## Wizard Steps

### Step 1: Welcome & Prerequisites Check

**Purpose**: Set expectations, verify the user has what they need, and determine which wizard path to follow.

**Requirements**:
- Display what the wizard will accomplish (get a phone number, configure the phone, make a test call).
- Display estimated time to complete (~15-20 minutes of active configuration, assuming hardware is in hand).
- **Wizard path selection**: Ask the user their starting point:
  - **"Starting from scratch"** — Full wizard (all steps). User has no hardware, no VoIP.ms account, nothing.
  - **"I already have hardware set up"** — Skip hardware guide (Step 3). User has an ATA connected and working but needs a new phone number and VoIP.ms configuration. This is also the path for users adding a second (or third, etc.) phone to their account.
- Detect existing state on wizard load: if VoIP.ms account is already connected, auto-advance past Step 2. Call `getDIDsInfo` and `getSubAccounts` to discover DIDs already associated with the user's VoIP.ms account. Display these as "your existing phones" for context, not as an import flow.
- Checklist of prerequisites (adapts based on path):
  - All paths:
    - [ ] VoIP.ms account created (link to sign up if not)
    - [ ] VoIP.ms API password set and API enabled (link to instructions)
    - [ ] At least one IP address whitelisted for API access (guide them through using `getIP`)
    - [ ] VoIP.ms account funded (minimum $15 deposit)
  - "Starting from scratch" adds:
    - [ ] Hardware in hand: ATA (Grandstream HT801), analog phone, pulse-to-tone converter (if rotary), adapter cable (if needed)
- User can check off items as they go or skip to next step.

**Persona notes**:
- **Product Manager**: This step prevents frustration from starting the wizard unprepared. The checklist should be friendly, not intimidating. The path selection should use plain language, not technical jargon — describe the user's situation, not the steps they'll skip.
- **QA**: What if the user has an HT802 instead of HT801? Or a different ATA entirely? The wizard should work for any ATA — hardware guidance may vary but VoIP.ms config is the same. What if a user picks the wrong path? They should be able to go back and change it.

---

### Step 2: VoIP.ms Account Connection

**Purpose**: Connect HowdyBox to the user's VoIP.ms account via API credentials.

**Requirements**:
- Input fields: VoIP.ms email (API username) and API password.
- On submit, call `getBalance` to validate credentials.
  - Success: show current balance, confirm connection. Store credentials (encrypted) in our database.
  - Success but low balance: warn that DID purchase and E911 require funds. Show current balance and estimated cost. Link to VoIP.ms portal to add funds (no API for self-funding).
  - Failure (`invalid_credentials`): clear error message. Link to VoIP.ms API setup instructions.
  - Failure (network/timeout): suggest checking IP whitelist. Offer to call `getIP` to show the server's IP for whitelisting.
- Display the IP address HowdyBox is connecting from (via `getIP` or server config) so the user can whitelist it if needed.
- Credentials are stored per-user, encrypted at rest. Never logged.

**API calls**: `getIP`, `getBalance`

**Persona notes**:
- **Architect**: Credentials flow through the service layer only. Client layer stores raw credential handling. Repository maps VoIP.ms responses to domain models. No credential in logs or error responses.
- **QA**: Test with invalid password, expired API access, non-whitelisted IP, insufficient balance, network timeout. Each should produce a distinct, actionable error.

---

### Step 3: Hardware Assembly Guide

**Purpose**: Walk the user through physically setting up the ATA and phone.

**Requirements**:
- Full inline step-by-step guide with illustrations/diagrams.
- Sections:
  1. **What's in the box** — identify each piece of hardware (ATA, phone, adapter, converter).
  2. **Network connection** — plug HT801 into router via Ethernet. Show topology diagram.
  3. **Phone connection chain** — HT801 → DialGizmo → adapter → phone. Explain signal flow.
  4. **Wiring guide** (for vintage phones) — which wires go where, including the yellow wire discovery for ringers.
  5. **Power on** — plug in HT801, wait for LED indicators.
- This step is **informational only** — no API calls, no form inputs.
- "I've completed this" button to proceed.
- Option to skip if hardware is already assembled ("My hardware is already connected").
- Content should be phone-model-aware in the future, but MVP covers the generic ATA + analog phone case with Western Electric 500 as the primary example.

**Persona notes**:
- **Product Manager**: This is where we deliver on "guided setup." Quality of illustrations and clarity of instructions directly impacts whether parents complete setup or give up. This step should feel like an Apple unboxing experience, not a technical manual.
- **QA**: What about left-handed people looking at the RJ11 jack from the wrong side? Diagrams should be unambiguous. What if the user has a touch-tone phone instead of rotary? They don't need DialGizmo — guide should branch.
- **Architect**: This is static content. Could be markdown rendered from a CMS or just React components. No backend interaction needed.

---

### Step 4: DID (Phone Number) Purchase

**Purpose**: Let the user choose and purchase a local phone number.

**Requirements**:
- Country selection: USA or Canada (MVP).
- For USA: state selection → rate center selection → available numbers list.
- For Canada: province selection → rate center selection → available numbers list.
- API flow:
  1. `getStates` or `getProvinces` — populate state/province dropdown.
  2. `getRateCentersUSA` or `getRateCentersCAN` — populate rate center dropdown based on selection.
  3. `getDIDsUSA` or `getDIDsCAN` — fetch available numbers for the rate center.
- Display available numbers with:
  - Phone number (formatted)
  - Monthly cost
  - Per-minute rate
  - SMS capability (yes/no)
- User selects a number.
- Billing type selection: Per Minute (recommended for low-usage kid phone) vs Flat Rate.
- Display cost summary before confirming.
- On confirm: `orderDID` with routing set to `none:` initially (routing configured in next step).
- On success: store DID in our database, display confirmation with the new phone number.
- On failure: clear error with guidance:
  - `insufficient_balance` → show current balance vs required amount, link to VoIP.ms portal to add funds. Wizard pauses here until balance is sufficient (user can re-check after funding).
  - Number no longer available → return to number list, refresh available numbers.
  - Other API errors → generic error with retry option.

**API calls**: `getStates`/`getProvinces`, `getRateCentersUSA`/`getRateCentersCAN`, `getDIDsUSA`/`getDIDsCAN`, `orderDID`

**Persona notes**:
- **Product Manager**: Choosing a phone number is exciting — this should feel like a moment, not a form. Show the number large and celebrate the purchase.
- **QA**: Race condition — user selects a number, someone else buys it before they confirm. Handle gracefully. What if there are zero numbers available for a rate center? What if the user's balance is too low? Show balance vs cost comparison.
- **Architect**: DID ordering is a financial transaction. Must be idempotent or at least have clear error recovery. Store the order result immediately. If the app crashes after ordering but before storing, the DID is orphaned — consider a reconciliation check (`getDIDsInfo`) on wizard resume.

---

### Step 5: Sub-Account Creation

**Purpose**: Create a VoIP.ms sub-account that the ATA will register against, and route the DID to it.

**Requirements**:
- Minimal user input needed. We set sensible defaults:
  - Username: auto-generated or user-provided (e.g., "kids-phone" or "kitchen-phone")
  - Protocol: SIP (always)
  - Auth type: password
  - Password: auto-generated strong password (displayed to user for HT801 config)
  - Device type: ATA/IP Phone/Softphone
  - Codecs: `ulaw` (primary), optionally `g729`
  - DTMF mode: RFC2833 (standard)
  - NAT: `route` (appropriate for consumer NAT)
  - Lock international: yes (kid's phone shouldn't call internationally)
  - Music on hold: default
- User can optionally name the phone (friendly name stored in our DB, e.g., "Kitchen Rotary").
- On submit: `createSubAccount` → store sub-account details → `setDIDRouting` to route DID to new sub-account.
- Display the created sub-account credentials (SIP User ID + password) — user will need these for HT801 config.
- POP server selection: auto-select nearest based on `getServersInfo` with `server_recommended`, or let user override.

**API calls**: `createSubAccount`, `setDIDRouting`, `getServersInfo`

**Persona notes**:
- **Architect**: The sub-account password is sensitive. Display it once for the user to copy, store it encrypted. Consider a "copy to clipboard" button. The SIP User ID format is `{account_id}_{username}` — make this clear.
- **QA**: What if `createSubAccount` succeeds but `setDIDRouting` fails? The sub-account exists but the DID isn't routed. Wizard should detect this partial state and offer retry for just the routing step. Test with duplicate username.
- **Product Manager**: The user doesn't need to understand SIP, codecs, or NAT. Present this as "Setting up your phone's connection" with minimal jargon.

---

### Step 6: ATA Configuration Guide

**Purpose**: Guide the user through configuring the Grandstream HT801 to connect to VoIP.ms.

**Requirements**:
- Step-by-step guide to access HT801 web interface:
  1. Find HT801 IP address (via router admin page — explain how, mention `00:0B:82` MAC prefix).
  2. Open `http://{ip}` in browser.
  3. Login with default credentials (explain HT801 vs HT801V2 difference).
- Display the exact values to enter, pre-populated from the sub-account just created:
  - Primary SIP Server: `{selected_pop}.voip.ms`
  - SIP User ID: `{account_id}_{username}`
  - Authenticate ID: same
  - Authenticate Password: `{generated_password}`
  - Other settings: NAT Traversal = Keep-Alive, STUN = `stun.voip.ms`, random ports = Yes
- "Copy all settings" button for easy reference.
- Remind user to change HT801 admin password from default.
- Remind user to save and reboot the HT801 after configuration.
- This step is **display + guidance only** — we cannot configure the HT801 via API (it's a local device).
- "I've configured my ATA" button to proceed.

**Persona notes**:
- **Product Manager**: This is the most technically demanding step for the user. The values should be copy-pasteable. Consider a printable "cheat sheet" view.
- **QA**: What if the user has a different ATA model? MVP targets HT801, but we should note that other Grandstream models (HT802, HT812) have similar interfaces. Different brands (Cisco SPA112, Obihai) would need different guides — future work.
- **Architect**: No backend calls in this step. All data comes from state already gathered in previous steps.

---

### Step 7: E911 Configuration

**Purpose**: Configure emergency services for the phone number — mandatory for a child's phone.

**Requirements**:
- Explain why E911 matters: without it, 911 calls fail or incur $75 charges.
- Display cost: $1.50 setup + $1.50/month.
- Collect physical address where the phone is located:
  - Street address, city, state/province, ZIP/postal code.
  - Emphasize: this must be the address where the phone physically is (not a mailing address).
- API call to configure E911 for the DID.
  - Note: need to verify which VoIP.ms API endpoints handle E911. The API reference mentions `e911` category but details may need research.
- Address validation step (VoIP.ms validates the address).
- On success: confirmation that 911 will route to the correct dispatch center.
- On failure: explain common issues (invalid address format, P.O. box not accepted).
- **This step cannot be skipped** — it's presented as mandatory. If the user insists on skipping, show a stern warning about the safety implications and require explicit acknowledgment.

**API calls**: E911-related endpoints (to be confirmed from VoIP.ms API — may be `setE911`)

**Persona notes**:
- **Product Manager**: This is about child safety. The tone should be serious but not scary. "Let's make sure 911 works from your kid's phone."
- **QA**: What if the address validation fails? User needs clear guidance on address format. What about apartments, suite numbers? Test with edge-case addresses.
- **Architect**: E911 has compliance implications. Log the fact that E911 was configured (not the address itself) for audit purposes.

---

### Step 8: Test Call & Verification

**Purpose**: Confirm the entire setup works end-to-end.

**Requirements**:
- Check sub-account registration status via `getRegistrationStatus`.
  - If registered: proceed to test call.
  - If not registered: troubleshooting guidance (reboot HT801, check credentials, check network). Poll periodically or offer manual retry.
- Guide user through test calls:
  1. **Echo test**: Dial `4443` — hear your voice echoed back. Confirms audio path works both directions.
  2. **Inbound test**: Display the new phone number and ask the user to call it from their cell phone. Confirm the phone rings and audio works.
- After successful tests:
  - Celebration screen! "Your phone is ready!"
  - Summary of what was set up: phone number, sub-account, E911 status.
  - Link to dashboard.
  - Suggest next steps: set up parental controls, add contacts to allowlist.
- If tests fail: troubleshooting decision tree:
  - No dial tone → check HT801 registration, credentials, network
  - Dial tone but calls fail → check DID routing, POP server
  - One-way audio → NAT/firewall issue, check STUN settings
  - No ring on incoming → check DID routing, check phone wiring (yellow wire!)

**API calls**: `getRegistrationStatus`

**Persona notes**:
- **Product Manager**: The test call is the payoff moment. When it works, celebrate! This is when the parent realizes "my kid can get phone calls now." Make it emotional.
- **QA**: What if the echo test works but inbound calls don't? What if audio works in one direction only? The troubleshooting tree must cover all common failure modes from our hardware research notes.
- **Architect**: `getRegistrationStatus` may have latency — the HT801 might take 30-60 seconds to register after reboot. Implement polling with timeout and clear "waiting for your device to connect..." state.

---

## Non-Functional Requirements

### Wizard State Persistence
- Wizard progress must be saved at each step. If the user closes the browser or navigates away, they should resume where they left off.
- Store wizard state in the database, not just browser local storage (survives device switches).
- Each step's completion state includes: timestamp, API call results, user inputs.

### Error Recovery
- Every API call must have clear error handling with user-friendly messages.
- Partial completion must be recoverable:
  - DID ordered but sub-account not created → resume at step 5
  - Sub-account created but routing not set → retry routing
  - Everything done but test call failed → re-enter step 8
- On wizard re-entry, detect existing state: check for existing DIDs, sub-accounts, etc. via `getDIDsInfo` and `getSubAccounts`.

### Security
- VoIP.ms API credentials encrypted at rest.
- Sub-account passwords displayed once, stored encrypted.
- No credentials in logs, error messages, or API responses.
- HTTPS only for all API communication.

### Accessibility
- Wizard must be keyboard-navigable.
- All images/diagrams must have alt text.
- Color is not the only indicator of status (use icons + text).
- Step progress indicator visible at all times.

### Performance
- VoIP.ms API calls may be slow (1-3 seconds). Show loading states.
- Number availability lists may be large — implement pagination or virtual scrolling.
- Prefetch next step's data where possible (e.g., fetch states/provinces while user reads hardware guide).

---

## Data Model: DID Ownership

The wizard creates records in a `Phone` table that associates DIDs with users. This is the foundation for both single-user self-hosted and future multi-tenant deployments.

| Table | Key Fields | Purpose |
|-------|------------|---------|
| `User` | id, email, ... | Account owner (single user for self-hosted, many for multi-tenant) |
| `VoipmsAccount` | id, user_id, api_username, encrypted_api_password | VoIP.ms API credentials per user |
| `Phone` | id, user_id, did, sub_account_id, sub_account_name, friendly_name, pop_server, status, e911_configured | A configured phone line — one DID + one sub-account |
| `WizardSession` | id, user_id, path, current_step, step_data (JSON), phone_id (nullable) | Wizard progress tracking |

Key design points:
- **User → Phone is 1:many**. A user can run the wizard multiple times to add multiple phones (siblings, different rooms).
- **Phone owns the DID**. The `did` field is the phone number string. We also store the VoIP.ms sub-account ID and name for API operations.
- **Discovery, not import**: On wizard start, we call `getDIDsInfo` and `getSubAccounts` to discover what already exists on the VoIP.ms account. DIDs not yet in our `Phone` table are "unmanaged" — visible but not tracked by HowdyBox. The wizard always creates new DIDs/sub-accounts; it doesn't adopt existing ones (future feature: number porting).
- **Multi-tenant ready**: All queries filter by `user_id`. Self-hosted with one user works identically to hosted with many — no special-casing needed.

---

## Out of Scope (MVP)

- Hosted/managed deployment mode (v2.0)
- Non-Grandstream ATA configuration guides
- Automatic HT801 configuration (device is on local network, not API-accessible from our backend)
- Number porting (bringing an existing number to VoIP.ms)
- Adopting/managing existing VoIP.ms DIDs not created by HowdyBox
- Multiple phone setup in a single wizard run (user runs the wizard once per phone)
- Parental controls configuration (separate feature, wizard suggests it as next step)
- Touch-tone vs rotary phone branching in hardware guide (note: documented as future improvement)

---

## Open Questions

1. **E911 API**: The VoIP.ms API reference mentions an `e911` category but the available endpoints need verification. Can we fully automate E911 setup, or does it require portal interaction?
2. **Wizard resume UX**: If a user abandons mid-wizard and returns days later, should we show a "resume where you left off?" prompt or start fresh? (Recommend: resume with option to restart.)
3. **Phone naming**: Should we ask the user to name the phone in the wizard or defer to post-setup? (Recommend: include it — it personalizes the experience and is needed for the dashboard.)
