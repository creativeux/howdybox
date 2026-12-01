<!--
GLaDOS-MANAGED DOCUMENT
Last Updated: 2026-11-30
To modify: Edit directly.
-->

# Product Roadmap

## MVP (v1.0) — "Safe Line" ✅ COMPLETE

The minimum viable product delivers a complete guided experience from zero to a working, parent-controlled home phone. **The v1.0 MVP is complete and deployed to Railway (staging + production).**

### Guided Setup Wizard
- [x] Hardware preparation guide — what to buy (ATA, analog phone), where to source it, phone modification instructions (e.g., rotary phone wiring for ATA compatibility)
- [x] Account connection (flow forks by deployment mode):
  - **Self-hosted**: User enters VoIP.ms API credentials, guided through IP whitelisting in VoIP.ms portal
  - **Extension-provisioned**: an installed extension supplies the connection (wizard `externalProvisioningStep` slot)
- [x] DID (phone number) purchase — area code selection, number preview
- [x] Sub-account creation for the phone
- [x] Grandstream HT801 ATA configuration guide (step-by-step with screenshots)
- [x] Test call — confirm everything works end-to-end

### Balance & Credit Visibility
- [x] Current VoIP.ms account balance display
- [x] Low-balance alerts/notifications
- [x] Usage summary (minutes used, estimated monthly cost)
- [x] Link to top-up (VoIP.ms portal)

### Call Log Dashboard
- [x] View incoming/outgoing call history with timestamps
- [x] Caller identification (matched against whitelist contacts)
- [x] Missed call visibility
- [x] Basic call duration and frequency stats

> **Release milestone: v0.1 — "Dial Tone" ✅ shipped**
> A functional managed home phone: guided setup, balance visibility, and call log. Usable without parental controls.

### Spam & Robocall Protection
- [ ] Do Not Call Registry — guided registration step in setup flow
- [x] VoIP.ms CallerID filtering integration (`setCallerIDFiltering` API) — shipped as part of Parental Controls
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
- [x] Shared family dashboard (both parents can manage) — effectively delivered by the Invite-a-Family-Member feature (account-scoped tenancy, equal-access parents); see `specs/2026-03-09_feature_inviteFamilyMember/`
- [ ] Export call history (CSV)

## v2.0 — "Extensible Core"

Hooks that let a deployment add capabilities without forking. All of them do nothing unless enabled, so a single-family self-host is unchanged. A managed offering may build on these hooks; its roadmap is not part of this repository.

- [x] User registration and OAuth login — email/password registration + Google & Facebook OAuth shipped (FastAPI authlib, JWT in httpOnly cookies). **Apple OAuth still pending.**
- [x] Invitation onboarding hooks — `REGISTRATION_POLICY=invitation_only`, empty-household creation, member registration with a session, wizard provisioning slot, externally provisioned provider connections, shared-tenancy household guard (`specs/2026-11-30_feature_invitationOnboardingSeams/`, PR #46)
- [x] Extension architecture — app factory + extension protocol, provisioning strategies, edition config, tenancy hardening, provider scope, provider write reliability, provider adapter registry (WS1–WS7, WS8a; `specs/2026-07-11_feature_openCoreManagedService/`, PR #40, v1.3.0)
- [ ] Provider intent contracts (WS8b) — intent-level call-policy and provisioning contracts (`specs/2026-11-30_feature_providerIntentContracts/`; specced, owner decisions pending)

## Future Horizons

Ideas for later exploration, not committed to a timeline.

- **AI-powered features**: Call log summaries, natural language parental rules ("only allow calls from grandma after school"), voicemail transcription
- **Hardware kit bundling**: Pre-configured ATA + curated vintage phone, shipped ready to plug in
- **Mobile companion app**: Push notifications, remote management, quick whitelist additions
- **Nomorobo deep integration**: Real-time spam database, automatic blocking updates
- **Multi-provider support**: Beyond VoIP.ms — support for other SIP providers. _Foundations laid_: the provider-scoped repository layering (2026-06) and the generic `provider_account` credential table (2026-07) mean a second provider = a new client + repositories + `Provider` enum value + credential value object, with **no schema migration**. Remaining is the second provider's actual client/repos and provider selection in the UI/DI. _Update 2026-11-30_: that understates it. The service layer still encodes VoIP.ms mechanics for parental controls and the wizard, and about 50 frontend files name VoIP.ms. The openCoreManagedService spec's WS8a (adapter registry, one provider access point) and WS8b (intent-level call-policy and provisioning contracts, own spec) close the backend gap; a provider-neutral UI, and an inbound call endpoint for providers that decide calls as they arrive, are further work.
- **Community marketplace**: Curated vintage phone listings, setup guides contributed by users
