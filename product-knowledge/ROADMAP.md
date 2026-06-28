<!--
GLaDOS-MANAGED DOCUMENT
Last Updated: 2026-03-04
To modify: Edit directly.
-->

# Product Roadmap

## MVP (v1.0) — "Safe Line"

The minimum viable product delivers a complete guided experience from zero to a working, parent-controlled home phone.

### Guided Setup Wizard
- [ ] Hardware preparation guide — what to buy (ATA, analog phone), where to source it, phone modification instructions (e.g., rotary phone wiring for ATA compatibility)
- [ ] Account connection (flow forks by deployment mode):
  - **Self-hosted**: User enters VoIP.ms API credentials, guided through IP whitelisting in VoIP.ms portal
  - **Hosted/managed**: Account provisioned automatically (reseller API)
- [ ] DID (phone number) purchase — area code selection, number preview
- [ ] Sub-account creation for the phone
- [ ] Grandstream HT801 ATA configuration guide (step-by-step with screenshots)
- [ ] Test call — confirm everything works end-to-end

### Balance & Credit Visibility
- [ ] Current VoIP.ms account balance display
- [ ] Low-balance alerts/notifications
- [ ] Usage summary (minutes used, estimated monthly cost)
- [ ] Link to top-up (VoIP.ms portal)

### Call Log Dashboard
- [ ] View incoming/outgoing call history with timestamps
- [ ] Caller identification (matched against whitelist contacts)
- [ ] Missed call visibility
- [ ] Basic call duration and frequency stats

> **Release milestone: v0.1 — "Dial Tone"**
> A functional managed home phone: guided setup, balance visibility, and call log. Usable without parental controls.

### Spam & Robocall Protection
- [ ] Do Not Call Registry — guided registration step in setup flow
- [ ] VoIP.ms CallerID filtering integration (`setCallerIDFiltering` API)
- [ ] Nomorobo integration research and implementation (if API access available)

### Parental Controls
> **Needs spec**: The filtering mode choice (whitelist-only, blacklist-first, tiered trust, etc.) shapes the entire contacts UX. Spec this before implementation — see `/glados:spec-feature`.

- [ ] Filtering mode selection — upfront decision point in setup flow
- [x] Contact management (add/remove, name + phone number)
- [ ] Configurable handling of unrecognized calls (reject, voicemail, parent notification)
- [ ] Bulk import option (paste a list of contacts)
- [x] Time-of-day restrictions — allowed calling hours (e.g., 8am–8pm) — timezone-correct (per-line IANA tz → US Eastern)
- [x] Per-day-of-week schedules (weekday vs weekend)
- [x] Calls outside allowed hours routed to voicemail or rejected
- [x] Override option for emergency/parent numbers — per-contact `emergency` flag (rings any hour); see `specs/2026-06-28_feature_timezoneAndTrustedCallers/`


---

## v1.1 — "Settling In"

Quality-of-life improvements based on early user feedback.

- [ ] Voicemail management (listen, delete, transcription via VoIP.ms API)
- [ ] Call transcription (VoIP.ms provides transcription with speaker separation, summaries)
- [ ] AI-powered call content analysis — flag calls with concerning themes (bullying, sexual content, predatory behavior, distress) and surface to parents as alerts rather than raw transcripts
- [ ] Multiple phone support (siblings, different rooms)
- [ ] Contact groups (family, friends, school)
- [ ] Notification preferences (email, push) for call events and content alerts
- [ ] Setup wizard improvements based on user friction points

## v1.5 — "Growing Up"

Features that expand the product beyond basic phone management.

- [ ] SMS/MMS controls (if hardware supports it via VoIP.ms)
- [ ] Emergency number bypass (911 always allowed regardless of restrictions)
- [ ] Call recording opt-in (with appropriate consent handling)
- [ ] Shared family dashboard (both parents can manage)
- [ ] Export call history (CSV)

## v2.0 — "Hosted Service"

Transition from open-source-only to a managed service option.

- [ ] Multi-tenant architecture (VoIP.ms reseller integration)
- [ ] User registration and OAuth login (Google, Facebook, Apple)
- [ ] Stripe billing integration
- [ ] Automated DID provisioning (no manual VoIP.ms account needed)
- [ ] Managed sub-account lifecycle
- [ ] Self-service onboarding flow

## Future Horizons

Ideas for later exploration, not committed to a timeline.

- **AI-powered features**: Call log summaries, natural language parental rules ("only allow calls from grandma after school"), voicemail transcription
- **Hardware kit bundling**: Pre-configured ATA + curated vintage phone, shipped ready to plug in
- **Mobile companion app**: Push notifications, remote management, quick whitelist additions
- **Nomorobo deep integration**: Real-time spam database, automatic blocking updates
- **Multi-provider support**: Beyond VoIP.ms — support for other SIP providers
- **Community marketplace**: Curated vintage phone listings, setup guides contributed by users
