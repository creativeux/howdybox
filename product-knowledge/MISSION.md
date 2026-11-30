<!--
GLaDOS-MANAGED DOCUMENT
Last Updated: 2026-11-30 (two-track privacy stance drafted, openCoreManagedService WS5; pending owner review)
To modify: Edit this file directly. GLaDOS will read the current state before making future updates.
-->

# Product Mission

## Problem

Families with children aged 5-14 face a difficult communication gap. Kids need a way for friends and family to reach them directly, but parents don't want to hand over a smartphone or screen-based device. Current alternatives — flip phones, kid-focused smartphones — still introduce screens, apps, and the portability concerns that come with giving a child a mobile device.

Meanwhile, the home landline has largely disappeared. For families without one, a call to a child rings silently in a parent's pocket. There's no way for a kid to independently answer a phone call at home.

Setting up a VoIP-based home phone is technically feasible and affordable (~$3-4/month), but the process requires researching hardware, configuring network equipment, managing SIP accounts, and navigating a complex API — a multi-day project that's out of reach for most parents.

## Audience

**Primary users**: Parents who are comfortable with basic home networking (setting up a router, following step-by-step instructions) but are not necessarily comfortable with terminal commands, SIP configuration, or telecom APIs. They are willing to take on a lightweight DIY project if the experience is guided, fast, and doesn't require days of research.

**End users**: Children aged 5-14 who use the phone to make and receive calls at home.

**Initial model**: DIY — parents source off-the-shelf hardware and use the application to configure and manage the service. Future potential to bundle hardware kits if demand warrants it.

## Solution

A management application that wraps the VoIP.ms API to provide a simple, guided experience for setting up and managing a rotary phone (or similar analog phone) as a home phone for kids. The application handles the complexity of VoIP provisioning, sub-account management, and hardware configuration so parents don't have to.

### Core Value Propositions

1. **Zero screen time**: A rotary phone has no apps, no notifications, no distractions — just a phone that makes and receives calls.

2. **Parental controls that don't exist elsewhere**: Whitelist-only dialing, time-of-day restrictions, and call logging. No ISP phone service or consumer VoIP provider (Ooma, magicJack, Vonage) offers any of these. Tin Can and Pinwheel Home offer basic whitelisting, but at 3x the monthly cost.

3. **Reliable calls on proven infrastructure**: Built on VoIP.ms — a production-grade VoIP provider, not a startup's proprietary network. No echo, no dropped calls, no Christmas Day outages.

4. **Low-cost foundation**: The underlying VoIP infrastructure costs ~$3-4/month, giving us significant pricing flexibility compared to Tin Can/Pinwheel ($10/month) and cable providers ($20-50/month). Off-the-shelf hardware keeps upfront costs low (~$75-90) with no proprietary markup.

5. **Direct reachability**: Friends and family can call the child directly on a real phone number, rather than routing through a parent's mobile phone or requiring the other party to own a specific device.

6. **No vendor lock-in**: Standard hardware (Grandstream ATA, any analog phone) and an open VoIP provider. Nothing becomes e-waste if a company shuts down or changes terms. Parents own the stack.

7. **Privacy by architecture, on two tracks**:
   <!-- DRAFT (2026-11-30, openCoreManagedService WS5): pending owner review. Replaces the earlier implicit "no intermediary" framing. -->
   > _Draft, pending owner review._

   Calls never pass through HowdyBox, and HowdyBox does not build profiles on minors. What differs between the two ways to run it is who holds the VoIP.ms account:

   - **Self-hosted**: your infrastructure, your own VoIP.ms account, no third party. HowdyBox is software you run; no one but you and your VoIP.ms account sees your configuration or call records.
   - **Managed service**: HowdyBox is the VoIP.ms account holder and runs the software for you, so it necessarily holds your line's telephony configuration and call metadata. In exchange it commits to: no recording of call audio and no call audio passing through HowdyBox systems (calls flow between your phone and VoIP.ms); keeping only the minimum call metadata needed to run the service; and letting you export and delete your data. Retention limits, export and deletion are not implemented yet; they are tracked in `compliance-debt.md` (CD-005, CD-020) and must be in place before the managed service launches.

8. **Guided setup**: What currently takes days of research and technical configuration becomes a streamlined, step-by-step process that a non-technical parent can complete.

9. **Authentic character**: Real vintage phones — rotary dials, mechanical ringers, solid metal construction — have a tactile quality and personality that purpose-built plastic devices can't match. Kids don't outgrow "cool" the way they outgrow "babyish."

### What Makes It Unique

This is not another kid-safe phone or parental control app. It's a fundamentally different model: a **home phone for kids** — a stationary, shared, screen-free device that lives in the house.

Existing alternatives each leave a gap:

- **Kid-focused devices** (Tin Can, Pinwheel Home) offer the concept but with proprietary lock-in, unproven infrastructure, and privacy tradeoffs.
- **ISP phone service** (Xfinity, Spectrum) is the "obvious" option but is significantly more expensive and offers zero parental controls — no whitelisting, no time restrictions, nothing.
- **Consumer VoIP** (Ooma, magicJack) is affordable but offers no parental controls and requires parents to figure out the setup themselves.
- **DIY VoIP** (VoIP.ms directly) has the right cost and capability, but demands days of research, terminal commands, and telecom knowledge.

This product bridges the last gap: it makes the most capable and affordable option accessible to parents who aren't telecom engineers, while delivering parental controls that no other home phone solution provides.
